from __future__ import annotations

from typing import Any

from jarvis.perception import Perception
from jarvis.tools.base import Tool
from jarvis.types import Risk, ToolResult


class ReadScreenTool(Tool):
    """Fast, local 'see the screen': reads the macOS Accessibility tree of the
    front app (labelled, coordinate-bearing UI elements). Falls back to local
    OCR only when the AX tree is empty (canvas/custom apps)."""

    name = "read_screen"
    description = ("Read the on-screen UI of the front app via the macOS Accessibility "
                   "tree (fast, local). Returns labelled elements you can click/type "
                   "into. Prefer this over the slower `see` vision tool.")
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
            labelled = [e for e in els if e.get("title") or e.get("value")]
            if not labelled:
                txt = p.screen_text()
                if txt:
                    return ToolResult(ok=True, output="[vision OCR fallback]\n" + txt[:3000])
                return ToolResult(ok=False,
                                  error="no AX elements (grant Accessibility permission) and no OCR text")
            lines = []
            for e in labelled[:120]:
                label = (e.get("title") or e.get("value") or "")[:60]
                pos = f"@({int(e['x'])},{int(e['y'])})" if e.get("x") is not None else ""
                lines.append(f"{e['role']}: {label} {pos}".rstrip())
            return ToolResult(ok=True, output="\n".join(lines))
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
        return ToolResult(ok=False, error=f"no text field matching {args['label']!r}")
