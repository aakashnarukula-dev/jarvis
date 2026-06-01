"""Perception layer: turn the live screen into structured context, fast.

Two paths, fastest first:

1. **Accessibility (AX) tree** — walks the macOS Accessibility API (~tens of ms,
   fully local) to get a structured, labelled, *coordinate-bearing* view of the
   on-screen UI. This is the preferred perception path, and it can also ACT:
   ``click_label`` / ``set_value`` operate on elements by their visible label
   (via the AX press action, or a click at the element's centre).
2. **Vision fallback** — ``screen_text`` OCRs a screenshot (local Apple Vision)
   when the AX tree is empty (canvas / custom-drawn apps). Slower, last resort.

Both degrade gracefully: missing pyobjc / no Accessibility permission yield empty
results rather than raising.
"""

from __future__ import annotations

import subprocess
from typing import Any


_INVISIBLE = "‎‏‪‫‬‭‮﻿​"


def _norm_name(s: str | None) -> str:
    """Normalise an app name for matching: strip bidi/zero-width marks, lowercase.
    (macOS apps like WhatsApp prefix their name with an invisible LTR mark.)"""
    return "".join(c for c in (s or "") if c not in _INVISIBLE).strip().lower()


def _osascript(script: str) -> str:
    try:
        proc = subprocess.run(["osascript", "-e", script], capture_output=True, text=True)
        return (proc.stdout or "").strip() if proc.returncode == 0 else ""
    except Exception:
        return ""


class Perception:
    """Read-only observation of, and fast action on, the current GUI state."""

    def active_app(self) -> str:
        return _osascript(
            'tell application "System Events" to '
            "get name of first application process whose frontmost is true"
        )

    def front_window_title(self) -> str:
        return _osascript(
            'tell application "System Events" to '
            "get title of front window of "
            "(first application process whose frontmost is true)"
        )

    # ---- AX tree (fast local perception) -----------------------------------

    def _collect(self, app: str | None = None, limit: int = 300) -> list[dict] | None:
        """Flatten the AX tree of `app` (or frontmost) into element dicts that
        carry coordinates and a live element ref (`_ref`). None if pyobjc is
        unavailable; [] if the app/permission isn't there."""
        try:
            from AppKit import NSWorkspace
            from ApplicationServices import (
                AXUIElementCopyAttributeValue,
                AXUIElementCreateApplication,
                AXValueGetValue,
                kAXValueCGPointType,
                kAXValueCGSizeType,
            )
        except Exception:
            return None

        ws = NSWorkspace.sharedWorkspace()
        target = None
        want = _norm_name(app) if app else None
        for r in ws.runningApplications():
            if app is None:
                if r.isActive():
                    target = r
                    break
            else:
                name = _norm_name(r.localizedName())
                if name == want or (want and want in name):
                    target = r
                    break
        if target is None:
            return []
        ax = AXUIElementCreateApplication(target.processIdentifier())

        def attr(el, name):
            try:
                err, v = AXUIElementCopyAttributeValue(el, name, None)
                return v if err == 0 else None
            except Exception:
                return None

        def point(v):
            try:
                ok, p = AXValueGetValue(v, kAXValueCGPointType, None)
                return (float(p.x), float(p.y)) if ok else (None, None)
            except Exception:
                return (None, None)

        def size(v):
            try:
                ok, s = AXValueGetValue(v, kAXValueCGSizeType, None)
                return (float(s.width), float(s.height)) if ok else (None, None)
            except Exception:
                return (None, None)

        # Walk the window CONTENT first (chats, fields, buttons) rather than the
        # menu bar, which otherwise eats the element budget on every app.
        roots = []
        fw = attr(ax, "AXFocusedWindow")
        if fw is not None:
            roots.append(fw)
        else:
            for w in list(attr(ax, "AXWindows") or [])[:3]:
                roots.append(w)
        if not roots:
            roots = [ax]

        out: list[dict] = []
        stack = [(r, 0) for r in roots]
        while stack and len(out) < limit:
            el, depth = stack.pop()
            if depth > 30:
                continue
            role = attr(el, "AXRole")
            if role is not None:
                x, y = point(attr(el, "AXPosition"))
                w, h = size(attr(el, "AXSize"))
                out.append({
                    "role": str(role), "title": str(attr(el, "AXTitle") or ""),
                    "value": str(attr(el, "AXValue") or ""),
                    "x": x, "y": y, "w": w, "h": h, "_ref": el,
                })
            children = attr(el, "AXChildren") or []
            try:
                for c in children:
                    stack.append((c, depth + 1))
            except Exception:
                pass
        return out

    @staticmethod
    def _public(rows: list[dict]) -> list[dict]:
        return [{k: v for k, v in e.items() if k != "_ref"} for e in rows]

    def elements(self, app: str | None = None, limit: int = 300) -> list[dict]:
        rows = self._collect(app, limit)
        return self._public(rows) if rows else []

    def ax_tree(self, app: str | None = None) -> list[dict[str, Any]]:
        rows = self._collect(app)
        if rows is None:
            return [{"role": "_note", "title": "ax_unavailable",
                     "value": "install pyobjc to enable Accessibility perception; "
                              "falling back to vision (screen_text)."}]
        return self._public(rows)

    def _match(self, label: str, app: str | None = None) -> dict | None:
        rows = self._collect(app)
        if not rows:
            return None
        ll = label.lower()
        for e in rows:  # exact title first
            if e["title"].lower() == ll:
                return e
        for e in rows:  # then substring on title/value
            if ll in e["title"].lower() or (e["value"] and ll in e["value"].lower()):
                return e
        return None

    def click_label(self, label: str, app: str | None = None) -> bool:
        """Click a UI element by its visible label via the AX press action,
        falling back to a click at its centre."""
        e = self._match(label, app)
        if not e:
            return False
        try:
            from ApplicationServices import AXUIElementPerformAction
            if AXUIElementPerformAction(e["_ref"], "AXPress") == 0:
                return True
        except Exception:
            pass
        if e.get("x") is None:
            return False
        try:
            import pyautogui
            pyautogui.click(e["x"] + (e.get("w") or 0) / 2, e["y"] + (e.get("h") or 0) / 2)
            return True
        except Exception:
            return False

    def set_value(self, label: str, text: str, app: str | None = None) -> bool:
        """Set the value of a labelled text field via Accessibility."""
        e = self._match(label, app)
        if not e:
            return False
        try:
            from ApplicationServices import AXUIElementSetAttributeValue
            return AXUIElementSetAttributeValue(e["_ref"], "AXValue", text) == 0
        except Exception:
            return False

    # ---- vision fallback ----------------------------------------------------

    def screen_text(self, path: str | None = None) -> str:
        try:
            import Quartz  # noqa: F401
            import Vision
        except Exception:
            return ""
        shot = path
        if shot is None:
            try:
                from jarvis.tools.computer import ScreenshotTool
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


def _ocr_image(path: str, Vision: Any) -> str:
    from Foundation import NSURL

    url = NSURL.fileURLWithPath_(path)
    handler = Vision.VNImageRequestHandler.alloc().initWithURL_options_(url, None)
    collected: list[str] = []

    def _completion(request, error):  # pragma: no cover - real Vision callback
        for obs in request.results() or []:
            candidate = obs.topCandidates_(1)
            if candidate:
                collected.append(candidate[0].string())

    request = Vision.VNRecognizeTextRequest.alloc().initWithCompletionHandler_(_completion)
    handler.performRequests_error_([request], None)
    return "\n".join(collected)
