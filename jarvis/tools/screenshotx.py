from __future__ import annotations

from typing import Any

from jarvis.tools.base import Tool
from jarvis.types import Risk, ToolResult


class TakeScreenshotTool(Tool):
    name = "take_screenshot"
    description = (
        "Take a screenshot using ScreenshotX, the user's own screenshot app. Use "
        "this whenever the USER asks to take/capture a screenshot — it launches "
        "ScreenshotX for capture and saves to ~/Desktop/ScreenshotX."
    )
    input_schema = {"type": "object", "properties": {}}

    def risk(self, args: dict[str, Any]) -> Risk:
        return Risk.AUTO

    def run(self, args: dict[str, Any]) -> ToolResult:
        from jarvis.screenshots import launch, screenshotx_app
        if screenshotx_app() is None:
            return ToolResult(ok=False, error="ScreenshotX app not found (build it in ~/Developer/screenshotx).")
        if launch():
            return ToolResult(ok=True, output="Opened ScreenshotX — capture your screenshot; it saves to ~/Desktop/ScreenshotX.")
        return ToolResult(ok=False, error="Could not launch ScreenshotX.")
