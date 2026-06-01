from __future__ import annotations

import html
import re
from typing import Any

import httpx

from jarvis.tools.base import Tool
from jarvis.types import Risk, ToolResult

USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)

_TIMEOUT = 20.0
_MAX_TEXT = 6000

_SCRIPT_STYLE_RE = re.compile(r"<(script|style)\b[^>]*>.*?</\1>", re.IGNORECASE | re.DOTALL)
_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")


def _strip_html(raw: str) -> str:
    """Reduce an HTML document to collapsed, readable plain text."""
    text = _SCRIPT_STYLE_RE.sub(" ", raw)
    text = _TAG_RE.sub(" ", text)
    text = html.unescape(text)
    return _WS_RE.sub(" ", text).strip()


class WebFetchTool(Tool):
    name = "web_fetch"
    description = "Fetch a URL over HTTP and return its page content as readable plain text."
    input_schema = {
        "type": "object",
        "properties": {
            "url": {"type": "string", "description": "The URL to fetch."},
        },
        "required": ["url"],
    }

    def risk(self, args: dict[str, Any]) -> Risk:
        return Risk.AUTO

    def run(self, args: dict[str, Any]) -> ToolResult:
        url = args["url"]
        try:
            with httpx.Client(
                follow_redirects=True,
                timeout=_TIMEOUT,
                headers={"User-Agent": USER_AGENT},
            ) as client:
                resp = client.get(url)
                resp.raise_for_status()
                text = _strip_html(resp.text)
        except Exception as e:
            return ToolResult(ok=False, error=str(e))

        if len(text) > _MAX_TEXT:
            text = text[:_MAX_TEXT] + "…[truncated]"
        return ToolResult(ok=True, output=text)


_RESULT_RE = re.compile(
    r'<a[^>]*class="[^"]*result__a[^"]*"[^>]*href="(?P<url>[^"]+)"[^>]*>(?P<title>.*?)</a>',
    re.IGNORECASE | re.DOTALL,
)
_SNIPPET_RE = re.compile(
    r'<a[^>]*class="[^"]*result__snippet[^"]*"[^>]*>(?P<snippet>.*?)</a>',
    re.IGNORECASE | re.DOTALL,
)


def _clean(fragment: str) -> str:
    return _WS_RE.sub(" ", html.unescape(_TAG_RE.sub("", fragment))).strip()


def _unwrap_ddg_url(url: str) -> str:
    """DuckDuckGo wraps results in a redirect; recover the real target."""
    m = re.search(r"[?&]uddg=([^&]+)", url)
    if m:
        return httpx.URL(url).params.get("uddg", url)
    if url.startswith("//"):
        return "https:" + url
    return url


class WebSearchTool(Tool):
    name = "web_search"
    description = "Search the web and return a ranked list of result titles, URLs, and snippets."
    input_schema = {
        "type": "object",
        "properties": {
            "query": {"type": "string", "description": "The search query."},
            "max": {
                "type": "integer",
                "description": "Maximum number of results to return (default 5).",
            },
        },
        "required": ["query"],
    }

    def risk(self, args: dict[str, Any]) -> Risk:
        return Risk.AUTO

    def run(self, args: dict[str, Any]) -> ToolResult:
        query = args["query"]
        max_results = int(args.get("max") or 5)
        try:
            with httpx.Client(
                follow_redirects=True,
                timeout=_TIMEOUT,
                headers={"User-Agent": USER_AGENT},
            ) as client:
                resp = client.post(
                    "https://html.duckduckgo.com/html/",
                    data={"q": query},
                )
                resp.raise_for_status()
                snippets = [_clean(m.group("snippet")) for m in _SNIPPET_RE.finditer(resp.text)]
                results = []
                for i, m in enumerate(_RESULT_RE.finditer(resp.text)):
                    if len(results) >= max_results:
                        break
                    title = _clean(m.group("title"))
                    url = _unwrap_ddg_url(html.unescape(m.group("url")))
                    if not title or not url:
                        continue
                    snippet = snippets[i] if i < len(snippets) else ""
                    results.append((title, url, snippet))
        except Exception as e:
            return ToolResult(ok=False, error=str(e))

        if not results:
            return ToolResult(ok=True, output="No results found.")

        lines = []
        for n, (title, url, snippet) in enumerate(results, 1):
            block = f"{n}. {title}\n   {url}"
            if snippet:
                block += f"\n   {snippet}"
            lines.append(block)
        return ToolResult(ok=True, output="\n".join(lines))
