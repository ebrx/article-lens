"""Use the official OpenAI API from the local reader service."""
import json
import os
import urllib.error
import urllib.request
from article import ArticleError


class RejectRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


client = urllib.request.build_opener(RejectRedirect())


def request_translations(model, items, instructions, key):
    key = key or os.getenv("OPENAI_API_KEY", "").strip()
    if not key:
        raise ArticleError("请填写 API Key，或为本机服务配置 OPENAI_API_KEY。")
    if len(key) > 2048 or not all(33 <= ord(c) <= 126 for c in key):
        raise ArticleError("API Key 格式无效。")
    data = {
        "model": model, "store": False, "max_completion_tokens": 5000,
        "response_format": {"type": "json_object"},
        "messages": [{"role": "system", "content": instructions},
                     {"role": "user", "content": json.dumps(items, ensure_ascii=False)}]
    }
    req = urllib.request.Request("https://api.openai.com/v1/chat/completions",
                                 data=json.dumps(data).encode(),
                                 headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"})
    try:
        with client.open(req, timeout=120) as response:
            choice = json.load(response)["choices"][0]
        if choice.get("finish_reason") != "stop":
            raise ArticleError("OpenAI 本批翻译未完成，请重试。")
        result = json.loads(choice["message"]["content"])["translations"]
        if not isinstance(result, list):
            raise TypeError
        return result
    except urllib.error.HTTPError as error:
        hints = {400:"请检查模型是否支持 JSON 输出。", 401:"请检查密钥。", 403:"请检查访问权限。",
                 404:"请检查模型 ID。", 429:"请检查额度或稍后重试。"}
        raise ArticleError(f"OpenAI 返回 HTTP {error.code}。{hints.get(error.code, '请稍后重试。')}") from error
    except OSError as error:
        raise ArticleError("无法连接 OpenAI，请检查网络。") from error
    except (KeyError, IndexError, TypeError, json.JSONDecodeError) as error:
        raise ArticleError("OpenAI 返回的译文格式异常，请重试。") from error
