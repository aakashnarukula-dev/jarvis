"""Agent tool to draw to the Live Canvas / A2UI workspace.

Lets the model render html / markdown / json / images into the canvas the
Desktop GUI shows live, so requests like "draw me a bar chart of X" surface
visually. Writes through ``jarvis.canvas.render`` (the shared persisted store).
Risk is AUTO (safe): it only writes a local file the GUI reads.
"""
from __future__ import annotations

from typing import Any

from jarvis.tools.base import Tool
from jarvis.types import Risk, ToolResult

_VALID_KINDS = ("html", "markdown", "json", "image")


class CanvasRenderTool(Tool):
    name = "canvas_render"
    description = (
        "Render content into the Live Canvas the Desktop GUI shows in real time. "
        "Use this to show the user a visual: an HTML page/chart (kind='html', e.g. "
        "an inline <svg> bar chart or a styled table), formatted markdown "
        "(kind='markdown'), pretty JSON (kind='json'), or an image by URL or "
        "data-URI (kind='image'). Overwrites whatever is currently on the canvas."
    )
    input_schema = {
        "type": "object",
        "properties": {
            "content": {
                "type": "string",
                "description": (
                    "The body to render: an HTML document/fragment, markdown text, "
                    "a JSON string, or an image URL/data-URI depending on 'kind'."
                ),
            },
            "kind": {
                "type": "string",
                "enum": list(_VALID_KINDS),
                "description": "How to render 'content'. Defaults to 'html'.",
            },
            "title": {
                "type": "string",
                "description": "Optional title shown in the canvas toolbar.",
            },
        },
        "required": ["content"],
    }

    def risk(self, args: dict[str, Any]) -> Risk:
        return Risk.AUTO

    def run(self, args: dict[str, Any]) -> ToolResult:
        content = args.get("content", "")
        kind = (args.get("kind") or "html").lower()
        if kind not in _VALID_KINDS:
            kind = "html"
        title = args.get("title", "") or ""
        try:
            from jarvis import canvas

            canvas.render(content, kind=kind, title=title)
        except Exception as e:
            return ToolResult(ok=False, error=str(e))
        label = f" titled {title!r}" if title else ""
        return ToolResult(
            ok=True,
            output=f"Rendered {kind} content{label} to the Live Canvas.",
        )
