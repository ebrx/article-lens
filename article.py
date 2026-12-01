"""Retrieve a public article and turn its readable content into ordered blocks."""

import http.client
import ipaddress
import re
import socket
import ssl
from urllib.parse import parse_qsl, quote, urlencode, urljoin, urlsplit, urlunsplit

from bs4 import BeautifulSoup, Comment, NavigableString, Tag


class ArticleError(ValueError):
    pass


MAX_HTML = 5_000_000
MAX_TEXT = 180_000
MAX_BLOCK = 1800
HEADINGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
BLOCK_TAGS = HEADINGS | {"p", "li", "blockquote", "pre", "figcaption", "tr", "img"}
INLINE_TAGS = {"a", "abbr", "b", "br", "cite", "code", "em", "i", "kbd", "mark", "s", "small", "span", "strong", "sub", "sup", "time", "u", "wbr"}
TRACKING = {"fbclid", "gclid", "mc_cid", "mc_eid"}
X_HOSTS = {"x.com", "www.x.com", "twitter.com", "www.twitter.com"}


def public_url(value):
    if not isinstance(value, str) or len(value) > 4096 or re.search(r"[\x00-\x20\\]", value):
        raise ArticleError("请输入有效的 HTTP 或 HTTPS 链接。")
    try:
        parsed = urlsplit(value)
        port = parsed.port
    except ValueError as error:
        raise ArticleError("链接格式有误。") from error
    if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username is not None:
        raise ArticleError("请输入公开的 HTTP 或 HTTPS 链接。")
    if port not in {None, 443 if parsed.scheme == "https" else 80}:
        raise ArticleError("文章链接需使用标准 HTTP 或 HTTPS 端口。")
    return parsed


def clean_url(value):
    parsed = public_url(value)
    pairs = parse_qsl(parsed.query, keep_blank_values=True)
    tracking = TRACKING | ({"a", "s", "t", "ref_src"} if parsed.hostname in X_HOSTS else set())
    remaining = [(key, value) for key, value in pairs if key.lower() not in tracking and not key.lower().startswith("utm_")]
    query = parsed.query
    if len(remaining) != len(pairs):
        query = urlencode(remaining)
    return urlunsplit(parsed._replace(query=query, fragment=""))


def public_addresses(host, port):
    try:
        addresses = list(dict.fromkeys(info[4][0] for info in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)))
    except OSError as error:
        raise ArticleError("域名无法解析。") from error
    for address in addresses:
        ip = ipaddress.ip_address(address)
        if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        if not ip.is_global or ip.is_multicast or ip.is_reserved:
            raise ArticleError("文章链接须指向公网，不能访问内网或本机地址。")
    if not addresses:
        raise ArticleError("域名没有可用的公网地址。")
    return addresses


def fetch_html(url):
    for _ in range(6):
        parsed = public_url(url)
        try:
            host = parsed.hostname.encode("idna").decode("ascii")
        except UnicodeError as error:
            raise ArticleError("链接的域名无效。") from error
        secure = parsed.scheme == "https"
        port = 443 if secure else 80
        addresses = public_addresses(host, port)
        connection_class = http.client.HTTPSConnection if secure else http.client.HTTPConnection
        for address in addresses[:3]:
            options = {"context": ssl.create_default_context()} if secure else {}
            conn = connection_class(host, port=port, timeout=8, **options)

            def connect(_, timeout, source_address, target=address):
                return socket.create_connection((target, port), timeout, source_address)

            conn._create_connection = connect
            path = quote(parsed.path or "/", safe="/%:@!$&'()*+,;=-._~")
            query = quote(parsed.query, safe="/%?:@!$&'()*+,;=-._~")
            target = urlunsplit(("", "", path, query, ""))
            try:
                conn.request("GET", target, headers={
                    "User-Agent": "ArticleLens/1.0 (local reading tool)",
                    "Accept": "text/html,application/xhtml+xml",
                    "Accept-Encoding": "identity",
                })
                response = conn.getresponse()
                redirect = response.getheader("Location")
                if response.status in {301, 302, 303, 307, 308} and redirect:
                    url = urljoin(url, redirect)
                    break
                if response.status != 200:
                    raise ArticleError(f"网页返回 HTTP {response.status}。")
                media = response.getheader("Content-Type", "").lower()
                if not any(kind in media for kind in ("text/html", "application/xhtml+xml")):
                    raise ArticleError("当前支持 HTML 文章网页。")
                raw = response.read(MAX_HTML + 1)
                if len(raw) > MAX_HTML:
                    raise ArticleError("网页超过 5 MB，请粘贴正文。")
                encoding = response.headers.get_content_charset()
                return raw, encoding, url
            except (OSError, http.client.HTTPException) as error:
                last_error = error
            finally:
                conn.close()
        else:
            raise ArticleError("无法连接文章网页，检查网络或使用正文链接。") from last_error
    raise ArticleError("文章链接重定向次数过多。")


def metadata(soup, selectors):
    for selector in selectors:
        node = soup.select_one(selector)
        if node:
            value = node.get("content") or node.get("datetime") or node.get_text(" ", strip=True)
            if value:
                return value
    return ""


def normalize(text):
    return re.sub(r"\s+", " ", text).strip()


def split_text(text):
    while len(text) > MAX_BLOCK:
        window = text[:MAX_BLOCK]
        stops = list(re.finditer(r"[。！？]|[.!?](?=\s)|\s", window))
        sentences = [match.end() for match in stops if match.group().strip() and match.end() > MAX_BLOCK // 2]
        split = sentences[-1] if sentences else (stops[-1].end() if stops and stops[-1].end() > MAX_BLOCK // 2 else MAX_BLOCK)
        yield text[:split].strip()
        text = text[split:].strip()
    if text:
        yield text


def safe_link(href, base):
    try:
        target = urljoin(base, href)
        public_url(target)
        return target
    except (ArticleError, ValueError, TypeError):
        return None


def fragments(container):
    inline = []
    for node in container.children:
        if isinstance(node, Comment):
            continue
        if isinstance(node, NavigableString) or (isinstance(node, Tag) and node.name in INLINE_TAGS):
            inline.append(node)
        elif isinstance(node, Tag):
            if inline:
                yield "p", inline
                inline = []
            if node.name in BLOCK_TAGS:
                yield node.name, [node]
            else:
                yield from fragments(node)
    if inline:
        yield "p", inline


def node_text(node):
    if isinstance(node, Comment):
        return ""
    if isinstance(node, NavigableString):
        return str(node)
    if node.name == "br":
        return "\n"
    if node.name == "img":
        return node.get("alt", "")
    return "".join(node_text(child) for child in node.children)


def extract_blocks(container, article_title, base):
    blocks = []
    for tag, nodes in fragments(container):
        if tag == "pre":
            text = nodes[0].get_text().strip("\n")
        elif tag == "tr":
            text = " | ".join(normalize(cell.get_text(" ", strip=True))
                              for cell in nodes[0].find_all(["th", "td"], recursive=False))
        elif tag in {"li", "blockquote"}:
            text = normalize(nodes[0].get_text(" ", strip=True))
        else:
            text = normalize("".join(node_text(node) for node in nodes))
        links = {}
        anchors = []
        for node in nodes:
            if isinstance(node, Tag):
                anchors.extend([node] if node.name == "a" and node.has_attr("href") else node.select("a[href]"))
                for img in ([node] if node.name == "img" else node.select("img")):
                    target = safe_link(img.get("data-src") or img.get("src") or "", base)
                    if target and target != base:
                        links[target] = img.get("alt") or "原文图片"
        for anchor in anchors:
            url = safe_link(anchor["href"], base)
            if url:
                links[url] = normalize(anchor.get_text(" ", strip=True)) or url
        if not text and links:
            text = " · ".join(links.values())
        if not text or (tag == "h1" and normalize(article_title).casefold() == text.casefold()):
            continue
        if tag == "pre":
            kind = "code"
        elif tag in HEADINGS:
            kind = "heading"
        elif tag in {"li", "blockquote", "figcaption"}:
            kind = {"li": "list", "blockquote": "quote", "figcaption": "caption"}[tag]
        else:
            kind = "paragraph"
        for chunk in ([text] if kind == "code" else split_text(text)):
            blocks.append({"kind": kind, "text": chunk, "links": [{"url": url, "text": label} for url, label in links.items()]})
    return blocks


def article_data(body, encoding, extraction_url, source_url):
    soup = BeautifulSoup(body, "html.parser", from_encoding=encoding)
    title = metadata(soup, ['main h1', 'article h1', 'meta[property="og:title"]', "h1", "title"]) or "Untitled article"
    author = metadata(soup, ['meta[name="author"]', '[rel="author"]', '[itemprop="author"]'])
    date = metadata(soup, ['meta[property="article:published_time"]', '[itemprop="datePublished"]', 'article time[datetime]', 'main time[datetime]'])
    for node in reversed(soup.select(
        "script,style,noscript,nav,form,dialog,iframe,button,svg,"
        '[hidden],[aria-hidden="true"],[role="navigation"],[role="complementary"],'
        '[role="menu"],.related-posts,.comments,.comment-list,.share-buttons,.social-share,'
        ".share-bar,.share-toolbar,.post-share,.advertisement,.newsletter-signup,.sidebar,"
        ".modal,.cookie-banner,.site-header,.site-footer,header[role=banner],footer[role=contentinfo]"
    )):
        node.decompose()
    groups = (
        '[itemprop="articleBody"],.article-body,.post-content,.entry-content',
        'article,[data-testid="article"],[data-testid="tweetText"]',
    )
    if urlsplit(extraction_url).hostname not in X_HOSTS:
        groups += ('main,[role="main"]',)
    for selectors in groups:
        candidates = [extract_blocks(node, title, extraction_url) for node in soup.select(selectors)]
        blocks = max(candidates, key=prose_length, default=[])
        if prose_length(blocks):
            return finish_article(title, author, date, source_url, extraction_url, blocks)
    if soup.body and urlsplit(extraction_url).hostname not in X_HOSTS:
        for node in soup.body.find_all(["header", "aside", "footer"], recursive=False):
            node.decompose()
        blocks = extract_blocks(soup.body, title, extraction_url)
        if prose_length(blocks) >= 40:
            return finish_article(title, author, date, source_url, extraction_url, blocks)
    raise ArticleError("没有提取到可用正文，网页可能需要登录或依赖浏览器渲染。")


def prose_length(blocks):
    return sum(len(block["text"]) for block in blocks if block["kind"] != "heading")


def finish_article(title, author, date, source_url, extraction_url, blocks):
    if not blocks:
        raise ArticleError("正文为空。")
    if len(blocks) > 900 or sum(len(block["text"]) for block in blocks) > MAX_TEXT:
        raise ArticleError("正文太长，请分篇导入。")
    return {
        "title": title,
        "author": author,
        "date": date,
        "sourceUrl": source_url,
        "extractionUrl": extraction_url,
        "blocks": [{"id": index, **block} for index, block in enumerate(blocks, 1)],
    }


def pasted_article(text, title, source_url):
    blocks = []
    for paragraph in re.split(r"\n\s*\n", text.strip()):
        paragraph = paragraph.strip()
        if not paragraph:
            continue
        heading = re.fullmatch(r"#{1,6}\s+([^\n]+)", paragraph)
        if heading:
            blocks.append({"kind": "heading", "text": heading[1], "links": []})
            continue
        for part in split_text(paragraph):
            blocks.append({"kind": "paragraph", "text": part, "links": []})
    return finish_article(title or "粘贴的文章", "", "", source_url, "", blocks)


def read_article(source_url, alternate_url=""):
    paths = [alternate_url or source_url]
    parsed = public_url(source_url)
    match = re.fullmatch(r"/(?:[\w]+|i/web)/status/(\d+)/?", parsed.path)
    if not alternate_url and match and parsed.hostname in X_HOSTS:
        paths.append(f"https://threadnavigator.com/thread/{match[1]}/")
    errors = []
    for url in paths:
        try:
            body, encoding, final_url = fetch_html(url)
            return article_data(body, encoding, final_url, source_url)
        except ArticleError as error:
            errors.append(str(error))
    message = "；".join(dict.fromkeys(errors))
    raise ArticleError(f"{message} 可在「备用正文」中添加可访问的正文链接或粘贴正文。")
