"""Read the user's REAL browser without a headless stack.

This is a *reading* tool, not browser automation: it answers "what's on the page
the user is looking at?" by talking to the already-running Chrome/Safari via
AppleScript (active tab URL + title + DOM ``innerText``), with a macOS
Accessibility-tree fallback for the browser window's text when scripting is
blocked. Everything fails soft into a clear, actionable error so the agent can
adapt instead of silently seeing nothing.

Contrast with ``jarvis.tools.browser`` (``browser_open``/``browser_do``), which
drives a *separate* headless Playwright Chromium. Prefer this tool when the user
asks about a page they already have open."""

from __future__ import annotations

import subprocess
from typing import Any

from jarvis.tools.base import Tool
from jarvis.types import Risk, ToolResult

_DEFAULT_LIMIT = 8000

# AppleScript snippet to read Chrome's active tab. Chrome can run JS in the tab
# via Apple Events (returns innerText); requires Chrome > View > Developer >
# "Allow JavaScript from Apple Events" — when off, JS yields '' and we still get
# title/URL.
_CHROME_SCRIPT = (
    'tell application "Google Chrome"\n'
    "  if (count of windows) is 0 then return \"__NO_WINDOW__\"\n"
    "  set t to active tab of front window\n"
    "  set theURL to URL of t\n"
    "  set theTitle to title of t\n"
    "  try\n"
    "    set theText to execute t javascript "
    '"document.body.innerText"\n'
    "  on error\n"
    '    set theText to ""\n'
    "  end try\n"
    '  return theTitle & "\\n__URL__" & theURL & "\\n__TEXT__" & theText\n'
    "end tell"
)

# Safari exposes the rendered text directly as "text of document"; running JS
# needs "Allow JavaScript from Apple Events" in Safari's Develop menu, so we use
# the document text which works without it.
_SAFARI_SCRIPT = (
    'tell application "Safari"\n'
    "  if (count of documents) is 0 then return \"__NO_WINDOW__\"\n"
    "  set d to front document\n"
    "  set theURL to URL of d\n"
    "  set theTitle to name of d\n"
    "  try\n"
    "    set theText to text of d\n"
    "  on error\n"
    '    set theText to ""\n'
    "  end try\n"
    '  return theTitle & "\\n__URL__" & theURL & "\\n__TEXT__" & theText\n'
    "end tell"
)

# Browser app name -> (AppleScript app id, script). Order = preference.
_BROWSERS: dict[str, tuple[str, str]] = {
    "chrome": ("Google Chrome", _CHROME_SCRIPT),
    "safari": ("Safari", _SAFARI_SCRIPT),
}


def _osascript(script: str) -> tuple[bool, str]:
    """Run AppleScript; return (ok, stdout-or-stderr). Never raises."""
    try:
        proc = subprocess.run(
            ["osascript", "-e", script], capture_output=True, text=True, timeout=20
        )
        if proc.returncode != 0:
            return False, (proc.stderr or "").strip() or "osascript failed"
        return True, (proc.stdout or "").strip()
    except Exception as e:  # FileNotFoundError (no osascript), timeout, etc.
        return False, str(e)


def _running(app_name: str) -> bool | None:
    """Is the named browser app running? None if we can't tell."""
    ok, out = _osascript(
        'tell application "System Events" to return (exists '
        f'(processes where name is "{app_name}"))'
    )
    if not ok:
        return None
    return out.strip().lower() == "true"


def _parse(raw: str) -> dict[str, str]:
    """Split the ``title\\n__URL__url\\n__TEXT__text`` payload."""
    title = url = text = ""
    rest = raw
    if "\n__URL__" in rest:
        title, rest = rest.split("\n__URL__", 1)
    if "\n__TEXT__" in rest:
        url, text = rest.split("\n__TEXT__", 1)
    else:
        url = rest
    return {"title": title.strip(), "url": url.strip(), "text": text.strip()}


def _ax_fallback(app_name: str, limit: int) -> str:
    """Read the browser window's text via the Accessibility tree (works even when
    Apple-Events JS is disabled). Returns '' on any failure."""
    try:
        from jarvis.perception import Perception
    except Exception:
        return ""
    try:
        els = Perception().elements(app_name)
    except Exception:
        return ""
    seen: set[str] = set()
    out: list[str] = []
    for e in els:
        t = (e.get("value") or e.get("title") or "").strip()
        if t and t not in seen:
            seen.add(t)
            out.append(t)
    return "\n".join(out)[:limit]


class BrowserReadTool(Tool):
    """Read the page the user is currently looking at in Chrome or Safari."""

    name = "browser_read"
    description = (
        "Read the CURRENT page in the user's open browser (Chrome or Safari): "
        "returns the active tab's title, URL and visible page text (DOM "
        "innerText). Use this to answer questions about what's on screen in the "
        "browser. Reads the real browser the user is using (not a headless one); "
        "for fetching an arbitrary URL the user is NOT viewing, use web_fetch or "
        "browser_open instead."
    )
    input_schema = {
        "type": "object",
        "properties": {
            "browser": {
                "type": "string",
                "enum": ["chrome", "safari", "auto"],
                "description": "Which browser to read. 'auto' (default) tries the running one.",
            },
            "max_chars": {
                "type": "integer",
                "description": f"Truncate page text to this many chars (default {_DEFAULT_LIMIT}).",
            },
        },
    }

    def risk(self, args: dict[str, Any]) -> Risk:
        return Risk.AUTO

    def _read_one(self, key: str, limit: int) -> ToolResult:
        app_name, script = _BROWSERS[key]
        ok, raw = _osascript(script)
        if not ok or raw == "__NO_WINDOW__":
            # AppleScript blocked/failed or no window: try the AX tree before giving up.
            ax = _ax_fallback(app_name, limit)
            if ax:
                return ToolResult(
                    ok=True,
                    output=f"[{app_name} — Accessibility-tree text]\n{ax}",
                    meta={"browser": key, "source": "ax"},
                )
            if raw == "__NO_WINDOW__":
                return ToolResult(ok=False, error=f"{app_name} has no open window/tab to read.")
            return ToolResult(
                ok=False,
                error=(f"couldn't read {app_name} via AppleScript ({raw}); grant Automation "
                       "permission (System Settings > Privacy & Security > Automation) or "
                       "enable 'Allow JavaScript from Apple Events'."),
            )
        parsed = _parse(raw)
        text = parsed["text"]
        if not text:
            # Title/URL came through but no body text (JS-from-Apple-Events off):
            # fall back to the AX tree for the actual page text.
            ax = _ax_fallback(app_name, limit)
            if ax:
                text = ax
        text = (text or "")[:limit]
        header = f"{parsed['title']}\n{parsed['url']}".strip()
        body = f"{header}\n\n{text}".strip() if text else (header or f"{app_name}: (empty page)")
        return ToolResult(
            ok=True, output=body,
            meta={"browser": key, "url": parsed["url"], "title": parsed["title"]},
        )

    def run(self, args: dict[str, Any]) -> ToolResult:
        try:
            limit = int(args.get("max_chars") or _DEFAULT_LIMIT)
        except (TypeError, ValueError):
            limit = _DEFAULT_LIMIT
        choice = (args.get("browser") or "auto").strip().lower()

        if choice in _BROWSERS:
            return self._read_one(choice, limit)

        # auto: prefer a running browser; fall back to trying each in turn.
        order = ["chrome", "safari"]
        running = [k for k in order if _running(_BROWSERS[k][0]) is True]
        tried = running or order
        last: ToolResult | None = None
        for key in tried:
            res = self._read_one(key, limit)
            if res.ok:
                return res
            last = res
        if last is not None:
            return last
        return ToolResult(
            ok=False,
            error="no supported browser (Chrome/Safari) responded; is one open?",
        )
