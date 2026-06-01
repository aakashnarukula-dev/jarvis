from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Callable

from jarvis.tools.base import Tool
from jarvis.types import Risk, ToolResult

_PROFILE_DIR = Path.home() / ".jarvis" / "browser"
_NOT_INSTALLED = (
    "playwright not installed: pip install playwright && playwright install chromium"
)

# Module-level singletons so the persistent context (and thus logins) survive
# across tool calls within one process.
_playwright = None
_context = None
_page = None


def _import_sync_playwright():
    """Lazy import so playwright stays an optional dependency."""
    from playwright.sync_api import sync_playwright

    return sync_playwright


def _headless() -> bool:
    return os.environ.get("JARVIS_BROWSER_HEADLESS", "true").lower() not in (
        "0",
        "false",
        "no",
    )


def _get_page():
    """Return a reused page from a persistent chromium context, launching once."""
    global _playwright, _context, _page
    if _page is not None:
        return _page
    sync_playwright = _import_sync_playwright()
    _PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    _playwright = sync_playwright().start()
    _context = _playwright.chromium.launch_persistent_context(
        str(_PROFILE_DIR),
        channel="chromium",
        headless=_headless(),
    )
    _page = _context.pages[0] if _context.pages else _context.new_page()
    return _page


def _with_page(fn: Callable[[Any], ToolResult]) -> ToolResult:
    """Run ``fn(page)`` with the persistent page, mapping failures to ToolResult."""
    try:
        page = _get_page()
    except ImportError:
        return ToolResult(ok=False, error=_NOT_INSTALLED)
    try:
        return fn(page)
    except Exception as e:
        return ToolResult(ok=False, error=str(e))


class BrowserNavigateTool(Tool):
    name = "browser_open"
    description = "Open a URL in a headless browser and return the page title and visible text."
    input_schema = {
        "type": "object",
        "properties": {
            "url": {"type": "string", "description": "URL to navigate to."},
        },
        "required": ["url"],
    }

    def risk(self, args: dict[str, Any]) -> Risk:
        return Risk.AUTO

    def run(self, args: dict[str, Any]) -> ToolResult:
        url = args["url"]

        def go(page: Any) -> ToolResult:
            page.goto(url)
            title = page.title()
            text = page.inner_text("body")
            return ToolResult(ok=True, output=f"{title}\n\n{text}", meta={"url": url})

        return _with_page(go)


class BrowserActionTool(Tool):
    name = "browser_do"
    description = (
        "Act on the current browser page: click, fill, extract text, or navigate."
    )
    input_schema = {
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": ["click", "fill", "extract", "navigate"],
                "description": "What to do on the page.",
            },
            "selector": {
                "type": "string",
                "description": "CSS selector for click/fill/extract.",
            },
            "text": {"type": "string", "description": "Text to type when action is fill."},
            "url": {"type": "string", "description": "URL when action is navigate."},
        },
        "required": ["action"],
    }

    def risk(self, args: dict[str, Any]) -> Risk:
        return Risk.ASK

    def run(self, args: dict[str, Any]) -> ToolResult:
        action = args.get("action")
        selector = args.get("selector")
        text = args.get("text")
        url = args.get("url")

        def act(page: Any) -> ToolResult:
            if action == "click":
                if not selector:
                    return ToolResult(ok=False, error="click requires 'selector'")
                page.click(selector)
                return ToolResult(ok=True, output=f"clicked {selector}")
            if action == "fill":
                if not selector:
                    return ToolResult(ok=False, error="fill requires 'selector'")
                page.fill(selector, text or "")
                return ToolResult(ok=True, output=f"filled {selector}")
            if action == "extract":
                content = (
                    page.inner_text(selector) if selector else page.inner_text("body")
                )
                return ToolResult(ok=True, output=content)
            if action == "navigate":
                if not url:
                    return ToolResult(ok=False, error="navigate requires 'url'")
                page.goto(url)
                return ToolResult(ok=True, output=f"navigated to {url}")
            return ToolResult(ok=False, error=f"unknown action: {action!r}")

        return _with_page(act)
