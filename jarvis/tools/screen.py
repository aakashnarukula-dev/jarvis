from __future__ import annotations

from typing import Any

from jarvis.perception import Perception
from jarvis.tools.base import Tool
from jarvis.types import Risk, ToolResult

# Clear, user-facing instruction shown whenever macOS hasn't granted the
# Accessibility (AX) entitlement. Without it the AX tree is silently empty, so
# the agent would otherwise "see nothing" and wrongly conclude it can't read an
# app. We surface this as an actionable error instead.
_AX_PERMISSION_HINT = (
    "Accessibility permission not granted: I can't read app windows via the "
    "macOS Accessibility tree. Grant it in System Settings > Privacy & Security "
    "> Accessibility (enable 'Jarvis Voice', or your terminal/host app), then "
    "try again."
)


def _ax_trusted() -> bool | None:
    """Return whether this process is trusted for the macOS Accessibility API.

    True/False when ``AXIsProcessTrusted`` is callable; ``None`` when pyobjc is
    unavailable (so callers can't distinguish "untrusted" from "can't check" and
    should fall through to the normal AX/OCR path rather than hard-failing)."""
    try:
        from ApplicationServices import AXIsProcessTrusted
    except Exception:
        return None
    try:
        return bool(AXIsProcessTrusted())
    except Exception:
        return None


def _format_elements(els: list[dict], limit: int = 120) -> str:
    """Render labelled AX elements as one ``role: label @(x,y)`` line each."""
    lines = []
    for e in els[:limit]:
        label = (e.get("title") or e.get("value") or "")[:80]
        pos = f"@({int(e['x'])},{int(e['y'])})" if e.get("x") is not None else ""
        lines.append(f"{e['role']}: {label} {pos}".rstrip())
    return "\n".join(lines)


def _labelled(els: list[dict]) -> list[dict]:
    return [e for e in els if e.get("title") or e.get("value")]


class ReadScreenTool(Tool):
    """Fast, local 'see the screen': reads the macOS Accessibility tree of the
    front app (labelled, coordinate-bearing UI elements). Falls back to local
    OCR only when the AX tree is empty (canvas/custom apps).

    Pass ``app`` to read a specific app's front window instead of the frontmost
    app — e.g. ``read_screen({"app": "Claude"})`` after ``open_app`` to inspect
    what an app is showing without having to bring it to the foreground first."""

    name = "read_screen"
    description = ("Read the on-screen UI of an app via the macOS Accessibility "
                   "tree (fast, local). Defaults to the frontmost app; pass `app` "
                   "to read a named app's front window. Returns labelled elements "
                   "you can click/type into. Use this right after opening an app to "
                   "see what it shows. Prefer this over the slower `see` vision tool.")
    input_schema = {
        "type": "object",
        "properties": {"app": {"type": "string", "description": "App name; default frontmost."}},
    }

    def risk(self, args: dict[str, Any]) -> Risk:
        return Risk.AUTO

    def run(self, args: dict[str, Any]) -> ToolResult:
        try:
            p = Perception()
            els = p.elements(args.get("app"))
            labelled = _labelled(els)
            if not labelled:
                txt = p.screen_text()
                if txt:
                    return ToolResult(ok=True, output="[vision OCR fallback]\n" + txt[:3000])
                # Nothing readable: distinguish "not permitted" (actionable) from
                # a genuinely empty/unsupported window.
                if _ax_trusted() is False:
                    return ToolResult(ok=False, error=_AX_PERMISSION_HINT)
                return ToolResult(ok=False,
                                  error="no AX elements (grant Accessibility permission) and no OCR text")
            return ToolResult(ok=True, output=_format_elements(labelled))
        except Exception as e:
            return ToolResult(ok=False, error=str(e))


class ReadAppTool(Tool):
    """Read what a NAMED app is showing: returns the readable text/labels/values
    from that app's front window via the Accessibility tree, so the agent can
    answer "what does <app> show?" after opening it — instead of giving up."""

    name = "read_app"
    description = ("Read the front window of a NAMED macOS app via the Accessibility "
                   "tree and return its visible text, labels and field values. Use "
                   "this after `open_app` to inspect/answer what an app is showing "
                   "(e.g. read the Claude or Messages window). Does NOT require the "
                   "app to be frontmost.")
    input_schema = {
        "type": "object",
        "properties": {
            "app": {"type": "string", "description": "App name to read, e.g. 'Claude'."},
        },
        "required": ["app"],
    }

    def risk(self, args: dict[str, Any]) -> Risk:
        return Risk.AUTO

    def run(self, args: dict[str, Any]) -> ToolResult:
        app = (args.get("app") or "").strip()
        if not app:
            return ToolResult(ok=False, error="read_app requires an 'app' name")
        try:
            p = Perception()
            els = p.elements(app)
            labelled = _labelled(els)
            if not labelled:
                if _ax_trusted() is False:
                    return ToolResult(ok=False, error=_AX_PERMISSION_HINT)
                if not els:
                    return ToolResult(
                        ok=False,
                        error=(f"can't read {app!r}: no Accessibility elements (is it "
                               "open and is its window in front of its own app?)"),
                    )
                # Elements exist but none are labelled (canvas/custom-drawn UI).
                txt = p.screen_text()
                if txt:
                    return ToolResult(ok=True, output=f"[{app} — vision OCR fallback]\n" + txt[:3000])
                return ToolResult(
                    ok=False,
                    error=f"{app!r} window has no labelled AX elements and no OCR text",
                )
            # Readable summary: distinct text/labels for answering questions, plus
            # the coordinate-bearing element listing for follow-up clicks/typing.
            seen: set[str] = set()
            texts: list[str] = []
            for e in labelled:
                t = (e.get("value") or e.get("title") or "").strip()
                if t and t not in seen:
                    seen.add(t)
                    texts.append(t)
            body = "\n".join(texts[:200])
            elements = _format_elements(labelled)
            output = (f"{app} — front window content:\n{body}\n\n"
                      f"Clickable/typeable elements:\n{elements}")
            return ToolResult(ok=True, output=output, meta={"app": app, "count": len(labelled)})
        except Exception as e:
            return ToolResult(ok=False, error=str(e))


class ClickElementTool(Tool):
    """Click a UI element by its visible label via Accessibility (no pixel guessing)."""

    name = "click_element"
    description = ("Click a UI element by its visible label/title in the front app, using "
                   "the fast Accessibility path (AX press, or a click at its centre).")
    input_schema = {
        "type": "object",
        "properties": {
            "label": {"type": "string", "description": "Visible text/label of the element."},
            "app": {"type": "string"},
        },
        "required": ["label"],
    }

    def risk(self, args: dict[str, Any]) -> Risk:
        return Risk.ASK

    def run(self, args: dict[str, Any]) -> ToolResult:
        ok = Perception().click_label(args["label"], args.get("app"))
        if ok:
            return ToolResult(ok=True, output=f"clicked {args['label']!r}")
        if _ax_trusted() is False:
            return ToolResult(ok=False, error=_AX_PERMISSION_HINT)
        return ToolResult(ok=False, error=f"no clickable element matching {args['label']!r}")


class TypeIntoTool(Tool):
    """Type text into a labelled text field via Accessibility."""

    name = "type_into"
    description = "Type text into a labelled text field in the front app via Accessibility."
    input_schema = {
        "type": "object",
        "properties": {
            "label": {"type": "string"},
            "text": {"type": "string"},
            "app": {"type": "string"},
        },
        "required": ["label", "text"],
    }

    def risk(self, args: dict[str, Any]) -> Risk:
        return Risk.ASK

    def run(self, args: dict[str, Any]) -> ToolResult:
        ok = Perception().set_value(args["label"], args["text"], args.get("app"))
        if ok:
            return ToolResult(ok=True, output=f"typed into {args['label']!r}")
        if _ax_trusted() is False:
            return ToolResult(ok=False, error=_AX_PERMISSION_HINT)
        return ToolResult(ok=False, error=f"no text field matching {args['label']!r}")
