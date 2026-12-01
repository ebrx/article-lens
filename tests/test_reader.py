import io
import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from article import ArticleError, article_data, clean_url, public_addresses, read_article
from server import Handler, dispatch, translate


class ExtractTest(unittest.TestCase):
    def test_keeps_all_authored_content_in_order_and_removes_page_controls(self):
        html = b"""<html><head><meta name="author" content="A. Writer">
        <meta property="article:published_time" content="2026-11-03"></head><body>
        <header><a>Home</a></header><main>
        <article><h1>Original title</h1><nav>Menu</nav>
        <p>A short introduction with <em>emphasis</em>.</p>
        <div class="share-buttons"><a>Share on X</a></div>
        <h2>Details</h2><div>Text set directly in a <span>div</span>.</div>
        <p>As explained by <a href="/research">the source</a>, this matters.</p>
        <p>The article repeats this deliberately.</p>
        <p>The article repeats this deliberately.</p>
        <aside><p>An author's note belongs here.</p></aside>
        <figure><img src="/diagram.png"><figcaption>A diagram caption.</figcaption></figure>
        <pre>line one\n  line two</pre>
        <div class="related-posts"><p>Recommended content</p></div>
        <div class="comment-list"><p>A reader comment</p></div>
        <footer><p>Author's <a href="/references">references</a>.</p></footer>
        <!-- template diagnostic shouldn't be shown -->
        </article><p>A large irrelevant block outside the article.</p>
        </main><footer>Site Footer</footer></body></html>"""
        source = "https://example.org/original"
        result = article_data(html, None, source, source)
        self.assertEqual(result["title"], "Original title")
        self.assertEqual(result["author"], "A. Writer")
        self.assertEqual(result["date"], "2026-11-03")
        blocks = result["blocks"]
        self.assertEqual([block["text"] for block in blocks], [
            "A short introduction with emphasis.", "Details", "Text set directly in a div.",
            "As explained by the source, this matters.", "The article repeats this deliberately.",
            "The article repeats this deliberately.", "An author's note belongs here.",
            "原文图片", "A diagram caption.", "line one\n  line two", "Author's references."
        ])
        self.assertEqual(blocks[3]["links"][0]["url"], "https://example.org/research")
        self.assertEqual(blocks[7]["links"][0]["url"], "https://example.org/diagram.png")
        self.assertEqual(blocks[-1]["links"][0]["url"], "https://example.org/references")

    def test_x_archive_keeps_original_and_actual_extraction_url(self):
        source = clean_url("https://x.com/example/status/123?s=46&utm_medium=chat")
        archive = "https://threadnavigator.com/thread/123/"
        html = b"<main><article><h1>Title</h1><p>A short post.</p></article></main>"
        with patch("article.fetch_html", side_effect=[ArticleError("HTTP 403"), (html, None, archive)]) as fetch:
            result = read_article(source)
        self.assertEqual([call.args[0] for call in fetch.call_args_list], [source, archive])
        self.assertEqual(result["sourceUrl"], "https://x.com/example/status/123")
        self.assertEqual(result["extractionUrl"], archive)
        self.assertEqual(result["blocks"][0]["text"], "A short post.")

    def test_private_network_is_rejected(self):
        with patch("article.socket.getaddrinfo", return_value=[(0, 0, 0, "", ("192.168.1.8", 443))]):
            with self.assertRaises(ArticleError):
                public_addresses("example.org", 443)


class ModelTest(unittest.TestCase):
    def test_rejects_missing_translation_and_accepts_all_ids(self):
        blocks = [{"id": 1, "kind": "paragraph", "text": "First."},
                  {"id": 2, "kind": "paragraph", "text": "Second."}]
        first = {"id": 1, "text": "第一段。"}
        second = {"id": 2, "text": "第二段。"}
        with patch("server.chat", return_value=[first]):
            with self.assertRaisesRegex(ArticleError, "漏译"):
                translate("qwen3.8", blocks)
        with patch("server.chat", return_value=[second, first]):
            self.assertEqual(translate("qwen3.8", blocks), {1: "第一段。", 2: "第二段。"})

    def test_paste_keeps_every_paragraph_and_original_source(self):
        result = dispatch("/api/extract", {"url": "https://example.org/a", "title": "Example",
                                          "text": "# Heading\n\nSetup paragraph.\n\nConclusion."})
        self.assertEqual(result["sourceUrl"], "https://example.org/a")
        self.assertEqual([block["text"] for block in result["blocks"]],
                         ["Heading", "Setup paragraph.", "Conclusion."])


class MemoryHandler(Handler):
    def setup(self):
        self.rfile = io.BytesIO(self.request)
        self.wfile = io.BytesIO()

    def finish(self):
        self.output = self.wfile.getvalue()

    def log_message(self, *_):
        pass


def exchange(method, path, data=None, origin="http://127.0.0.1:8765"):
    body = json.dumps(data).encode() if data is not None else b""
    headers = [f"{method} {path} HTTP/1.1", "Host: 127.0.0.1:8765",
               f"Origin: {origin}", "Content-Type: application/json", f"Content-Length: {len(body)}",
               "Connection: close", "", ""]
    request = "\r\n".join(headers).encode() + body
    output = MemoryHandler(request, ("127.0.0.1", 10000), SimpleNamespace(server_port=8765)).output
    return output.split(b"\r\n\r\n", 1)


class HandlerTest(unittest.TestCase):
    def test_local_frontend_and_translation_pipeline(self):
        headers, html = exchange("GET", "/")
        self.assertIn(b"200 OK", headers)
        self.assertIn(b"./app.js", html)
        _, source = exchange("POST", "/api/extract", {"text": "One paragraph.\n\nA second paragraph."})
        blocks = json.loads(source)["blocks"]
        response = {"message": {"content": json.dumps({"translations": [
            {"id": 1, "text": "第一段。"}, {"id": 2, "text": "第二段。"}
        ]})}}
        with patch("server.ollama_request", return_value=response) as request:
            headers, result = exchange("POST", "/api/translate", {"model": "qwen3.8:27b-q8-cn", "blocks": blocks})
        self.assertIn(b"200 OK", headers)
        self.assertEqual(json.loads(result)["translations"], {"1": "第一段。", "2": "第二段。"})
        self.assertEqual(request.call_args.args[0], "/api/chat")
        self.assertFalse(request.call_args.args[1]["stream"])

    def test_external_pages_cannot_submit_requests_to_local_service(self):
        headers, _ = exchange("POST", "/api/extract", {"text": "test"}, origin="https://example.org")
        self.assertIn(b"403 Forbidden", headers)


if __name__ == "__main__":
    unittest.main()
