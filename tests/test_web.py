from __future__ import annotations

import httpx
import pytest

from jarvis.tools import web
from jarvis.tools.web import WebFetchTool, WebSearchTool
from jarvis.types import Risk

PAGE_HTML = """
<html><head><title>T</title>
<style>.a{color:red}</style>
<script>var x = 1 < 2;</script>
</head>
<body>
  <h1>Hello&nbsp;World</h1>
  <p>Some   readable    text &amp; more.</p>
</body></html>
"""

DDG_HTML = """
<div class="result">
  <a class="result__a" href="https://duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.com%2Fone">First &amp; Title</a>
  <a class="result__snippet" href="x">Snippet one here.</a>
</div>
<div class="result">
  <a class="result__a" href="https://duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.org%2Ftwo">Second Title</a>
  <a class="result__snippet" href="y">Snippet two here.</a>
</div>
<div class="result">
  <a class="result__a" href="https://duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.net%2Fthree">Third Title</a>
  <a class="result__snippet" href="z">Snippet three.</a>
</div>
"""


class _FakeResponse:
    def __init__(self, text: str) -> None:
        self.text = text

    def raise_for_status(self) -> None:
        pass


class _FakeClient:
    """Stand-in for httpx.Client that returns canned responses."""

    def __init__(self, text: str, *args, **kwargs) -> None:
        self._text = text

    def __enter__(self) -> "_FakeClient":
        return self

    def __exit__(self, *exc) -> None:
        pass

    def get(self, *args, **kwargs) -> _FakeResponse:
        return _FakeResponse(self._text)

    def post(self, *args, **kwargs) -> _FakeResponse:
        return _FakeResponse(self._text)


def _patch_client(monkeypatch, text: str) -> None:
    monkeypatch.setattr(
        web.httpx, "Client", lambda *a, **k: _FakeClient(text, *a, **k)
    )


def test_web_fetch_strips_html(monkeypatch):
    _patch_client(monkeypatch, PAGE_HTML)
    res = WebFetchTool().run({"url": "https://x.test"})
    assert res.ok
    assert "Hello World" in res.output
    assert "readable text & more." in res.output
    # script/style contents removed, no tags remain
    assert "color:red" not in res.output
    assert "var x" not in res.output
    assert "<" not in res.output


def test_web_fetch_truncates(monkeypatch):
    big = "<p>" + ("z " * 8000) + "</p>"
    _patch_client(monkeypatch, big)
    res = WebFetchTool().run({"url": "https://x.test"})
    assert res.ok
    assert res.output.endswith("…[truncated]")
    assert len(res.output) <= web._MAX_TEXT + len("…[truncated]")


def test_web_search_parses_results(monkeypatch):
    _patch_client(monkeypatch, DDG_HTML)
    res = WebSearchTool().run({"query": "test", "max": 2})
    assert res.ok
    lines = res.output.splitlines()
    assert "First & Title" in lines[0]
    assert "https://example.com/one" in res.output
    assert "https://example.org/two" in res.output
    # max=2 means the third result must be absent
    assert "example.net" not in res.output
    assert "Snippet one here." in res.output


def test_web_search_default_max(monkeypatch):
    _patch_client(monkeypatch, DDG_HTML)
    res = WebSearchTool().run({"query": "test"})
    assert res.ok
    # all three canned results fit under the default max of 5
    assert "example.net/three" in res.output


def test_both_tools_risk_auto():
    assert WebFetchTool().risk({"url": "https://x.test"}) is Risk.AUTO
    assert WebSearchTool().risk({"query": "x"}) is Risk.AUTO


def test_web_fetch_network_error(monkeypatch):
    def boom(*args, **kwargs):
        raise httpx.ConnectError("dns failure")

    monkeypatch.setattr(web.httpx, "Client", boom)
    res = WebFetchTool().run({"url": "https://x.test"})
    assert res.ok is False
    assert "dns failure" in (res.error or "")


def test_web_search_network_error(monkeypatch):
    class _ErrClient(_FakeClient):
        def post(self, *args, **kwargs):
            raise httpx.ReadTimeout("timed out")

    monkeypatch.setattr(web.httpx, "Client", lambda *a, **k: _ErrClient("", *a, **k))
    res = WebSearchTool().run({"query": "x"})
    assert res.ok is False
    assert "timed out" in (res.error or "")
