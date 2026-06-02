from __future__ import annotations

from typing import Any

from jarvis.tools.base import Tool
from jarvis.types import Risk, ToolResult


class TakeScreenshotTool(Tool):
    name = "take_screenshot"
    description = (
        "Take a screenshot now. Captures the screen, saves it to the user's "
        "~/Desktop/ScreenshotX folder, and copies it to the clipboard (the "
        "ScreenshotX behavior). Set region=true to let the user drag-select an "
        "area; otherwise the full screen is captured. Use whenever the user asks "
        "to take/capture a screenshot."
    )
    input_schema = {
        "type": "object",
        "properties": {
            "region": {"type": "boolean",
                       "description": "True = interactive drag-select; false (default) = full screen."},
        },
    }

    def risk(self, args: dict[str, Any]) -> Risk:
        return Risk.AUTO

    def run(self, args: dict[str, Any]) -> ToolResult:
        from jarvis.screenshots import capture
        name = capture(region=bool(args.get("region")))
        if name:
            return ToolResult(ok=True, output=f"Screenshot saved to ~/Desktop/ScreenshotX/{name} and copied to the clipboard.")
        return ToolResult(ok=False, error="Screenshot failed or was cancelled.")
