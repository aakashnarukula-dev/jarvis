from __future__ import annotations

import subprocess
import tempfile
from typing import Any

from jarvis.tools.base import Tool
from jarvis.types import Risk, ToolResult

_PYAUTOGUI_HINT = (
    "pyautogui not available; install it ('pip install pyautogui') and grant "
    "Accessibility + Screen Recording permissions to enable GUI control."
)


def _pyautogui():
    """Lazy-import pyautogui; raise ImportError with a helpful hint if missing."""
    try:
        import pyautogui  # noqa: PLC0415
    except Exception as e:  # ImportError or platform/display errors
        raise ImportError(_PYAUTOGUI_HINT) from e
    return pyautogui


class ScreenshotTool(Tool):
    name = "screenshot"
    description = "Capture the screen to a PNG file using the macOS screencapture utility."
    input_schema = {
        "type": "object",
        "properties": {
            "path": {
                "type": "string",
                "description": "Destination PNG path. A temp file is used if omitted.",
            },
        },
    }

    def risk(self, args: dict[str, Any]) -> Risk:
        return Risk.AUTO

    def run(self, args: dict[str, Any]) -> ToolResult:
        path = args.get("path")
        if not path:
            path = tempfile.mktemp(prefix="jarvis-shot-", suffix=".png")
        try:
            proc = subprocess.run(
                ["screencapture", "-x", path], capture_output=True, text=True
            )
            if proc.returncode != 0:
                return ToolResult(
                    ok=False,
                    error=(proc.stderr or "").strip() or "screencapture failed",
                )
            return ToolResult(ok=True, output=path, meta={"path": path})
        except Exception as e:
            return ToolResult(ok=False, error=str(e))


class ClickTool(Tool):
    name = "click"
    description = "Move the mouse to (x, y) and click. Requires pyautogui."
    input_schema = {
        "type": "object",
        "properties": {
            "x": {"type": "integer", "description": "X pixel coordinate."},
            "y": {"type": "integer", "description": "Y pixel coordinate."},
        },
        "required": ["x", "y"],
    }

    def risk(self, args: dict[str, Any]) -> Risk:
        return Risk.ASK

    def run(self, args: dict[str, Any]) -> ToolResult:
        try:
            gui = _pyautogui()
        except ImportError as e:
            return ToolResult(ok=False, error=str(e))
        try:
            x = int(args["x"])
            y = int(args["y"])
            gui.click(x=x, y=y)
            return ToolResult(ok=True, output=f"Clicked ({x}, {y})")
        except Exception as e:
            return ToolResult(ok=False, error=str(e))


class TypeTextTool(Tool):
    name = "type_text"
    description = "Type literal text at the current focus. Requires pyautogui."
    input_schema = {
        "type": "object",
        "properties": {
            "text": {"type": "string", "description": "Text to type."},
        },
        "required": ["text"],
    }

    def risk(self, args: dict[str, Any]) -> Risk:
        return Risk.ASK

    def run(self, args: dict[str, Any]) -> ToolResult:
        try:
            gui = _pyautogui()
        except ImportError as e:
            return ToolResult(ok=False, error=str(e))
        try:
            text = args["text"]
            gui.typewrite(text)
            return ToolResult(ok=True, output=f"Typed {len(text)} chars")
        except Exception as e:
            return ToolResult(ok=False, error=str(e))


class KeyPressTool(Tool):
    name = "key_press"
    description = "Press a key combination (hotkey), e.g. ['cmd', 's']. Requires pyautogui."
    input_schema = {
        "type": "object",
        "properties": {
            "keys": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Keys to press together, e.g. ['cmd', 'c'].",
            },
        },
        "required": ["keys"],
    }

    def risk(self, args: dict[str, Any]) -> Risk:
        return Risk.ASK

    def run(self, args: dict[str, Any]) -> ToolResult:
        try:
            gui = _pyautogui()
        except ImportError as e:
            return ToolResult(ok=False, error=str(e))
        try:
            keys = args["keys"]
            if isinstance(keys, str):
                keys = [keys]
            gui.hotkey(*keys)
            return ToolResult(ok=True, output=f"Pressed {'+'.join(keys)}")
        except Exception as e:
            return ToolResult(ok=False, error=str(e))
