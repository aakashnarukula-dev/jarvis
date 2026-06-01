"""Perception layer: turn the live screen into structured context.

Two paths, fastest first:

1. Accessibility (AX) tree -- ``ax_tree`` walks the macOS Accessibility API
   (~50ms) to get a structured, labelled view of on-screen UI elements. This is
   the preferred, cheap perception path.
2. Vision fallback -- ``screen_text`` OCRs a screenshot when the AX tree is empty
   or unavailable (e.g. apps that don't expose accessibility). Slower and less
   reliable, used only as a last resort.

Both paths degrade gracefully: missing optional deps (pyobjc) yield empty
results with a note rather than raising.
"""

from __future__ import annotations

import subprocess
from typing import Any


def _osascript(script: str) -> str:
    """Run an AppleScript snippet and return trimmed stdout (empty on error)."""
    try:
        proc = subprocess.run(
            ["osascript", "-e", script], capture_output=True, text=True
        )
        if proc.returncode != 0:
            return ""
        return (proc.stdout or "").strip()
    except Exception:
        return ""


class Perception:
    """Read-only observation of the current GUI state."""

    def active_app(self) -> str:
        """Name of the frontmost application (empty string on failure)."""
        return _osascript(
            'tell application "System Events" to '
            "get name of first application process whose frontmost is true"
        )

    def front_window_title(self) -> str:
        """Title of the frontmost window (empty string on failure)."""
        return _osascript(
            'tell application "System Events" to '
            "get title of front window of "
            "(first application process whose frontmost is true)"
        )

    def ax_tree(self, app: str | None = None) -> list[dict[str, Any]]:
        """Structured Accessibility tree for ``app`` (or the frontmost app).

        Fast (~50ms) primary perception path. Returns a flat list of element
        dicts ({role, title, value, position, size}). Returns an empty list with
        a note element when pyobjc is unavailable -- callers should fall back to
        ``screen_text`` (vision) in that case.
        """
        try:
            from ApplicationServices import (  # noqa: PLC0415
                AXUIElementCopyAttributeValue,
                AXUIElementCreateApplication,
            )
            from AppKit import NSWorkspace  # noqa: PLC0415
        except Exception:
            return [
                {
                    "role": "_note",
                    "title": "ax_unavailable",
                    "value": "pyobjc not installed; install pyobjc to enable the "
                    "Accessibility perception path. Falling back to vision "
                    "(screen_text).",
                }
            ]

        try:
            ws = NSWorkspace.sharedWorkspace()
            target = None
            for running in ws.runningApplications():
                name = running.localizedName()
                if app is None:
                    if running.isActive():
                        target = running
                        break
                elif name == app:
                    target = running
                    break
            if target is None:
                return []

            pid = target.processIdentifier()
            ax_app = AXUIElementCreateApplication(pid)
            return _walk_ax(ax_app, AXUIElementCopyAttributeValue)
        except Exception:
            return []

    def screen_text(self, path: str | None = None) -> str:
        """Best-effort OCR of the screen -- the vision fallback path.

        Lazy-imports the macOS Vision framework via pyobjc. Returns an empty
        string if Vision is unavailable or no text is recognized. This is the
        slow fallback used when ``ax_tree`` is empty.
        """
        try:
            import Quartz  # noqa: F401, PLC0415
            import Vision  # noqa: PLC0415
        except Exception:
            return ""

        shot = path
        if shot is None:
            try:
                from jarvis.tools.computer import ScreenshotTool  # noqa: PLC0415

                res = ScreenshotTool().run({})
                if not res.ok:
                    return ""
                shot = res.meta.get("path") or res.output
            except Exception:
                return ""

        try:
            return _ocr_image(shot, Vision)
        except Exception:
            return ""


def _walk_ax(element: Any, copy_attr: Any, depth: int = 0, limit: int = 200) -> list[dict[str, Any]]:
    """Best-effort depth-first flatten of an AXUIElement into element dicts."""
    out: list[dict[str, Any]] = []
    if depth > 25 or len(out) >= limit:
        return out

    def attr(name: str) -> Any:
        try:
            err, value = copy_attr(element, name, None)
            return value if err == 0 else None
        except Exception:
            return None

    role = attr("AXRole")
    if role is not None:
        out.append(
            {
                "role": str(role) if role is not None else "",
                "title": str(attr("AXTitle") or ""),
                "value": str(attr("AXValue") or ""),
            }
        )

    children = attr("AXChildren") or []
    try:
        for child in children:
            if len(out) >= limit:
                break
            out.extend(_walk_ax(child, copy_attr, depth + 1, limit))
    except Exception:
        pass
    return out


def _ocr_image(path: str, Vision: Any) -> str:
    """Run Apple Vision text recognition on an image file path."""
    from Foundation import NSURL  # noqa: PLC0415

    url = NSURL.fileURLWithPath_(path)
    handler = Vision.VNImageRequestHandler.alloc().initWithURL_options_(url, None)

    collected: list[str] = []

    def _completion(request, error):  # pragma: no cover - real Vision callback
        for obs in request.results() or []:
            candidate = obs.topCandidates_(1)
            if candidate:
                collected.append(candidate[0].string())

    request = Vision.VNRecognizeTextRequest.alloc().initWithCompletionHandler_(
        _completion
    )
    handler.performRequests_error_([request], None)
    return "\n".join(collected)
