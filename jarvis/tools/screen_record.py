from __future__ import annotations

import signal
import subprocess
import time
from pathlib import Path
from typing import Any

from jarvis.tools.base import Tool
from jarvis.types import Risk, ToolResult


def _desktop(name: str) -> str:
    return str(Path.home() / "Desktop" / name)


class SaveScreenshotTool(Tool):
    name = "save_screenshot"
    description = "Capture the screen and SAVE it to a PNG file (e.g. on the Desktop)."
    input_schema = {
        "type": "object",
        "properties": {
            "path": {"type": "string",
                     "description": "Output PNG path. Defaults to ~/Desktop/jarvis-shot.png."},
        },
    }

    def risk(self, args: dict[str, Any]) -> Risk:
        return Risk.AUTO

    def run(self, args: dict[str, Any]) -> ToolResult:
        path = args.get("path") or _desktop("jarvis-shot.png")
        try:
            proc = subprocess.run(["screencapture", "-x", path], capture_output=True, text=True)
            if proc.returncode != 0:
                return ToolResult(ok=False, error=(proc.stderr or "").strip() or "screencapture failed")
            return ToolResult(ok=True, output=f"Saved screenshot to {path}")
        except Exception as e:
            return ToolResult(ok=False, error=str(e))


class ScreenRecordTool(Tool):
    name = "screen_record"
    description = (
        "Record the screen to a .mov video for a number of seconds, then save it. "
        "Needs Screen Recording permission for Jarvis (System Settings → Privacy)."
    )
    input_schema = {
        "type": "object",
        "properties": {
            "seconds": {"type": "number", "description": "How long to record (default 10)."},
            "path": {"type": "string",
                     "description": "Output .mov path. Defaults to ~/Desktop/jarvis-recording.mov."},
        },
    }

    def risk(self, args: dict[str, Any]) -> Risk:
        return Risk.AUTO

    def run(self, args: dict[str, Any]) -> ToolResult:
        seconds = float(args.get("seconds") or 10)
        seconds = max(1.0, min(seconds, 600.0))
        path = args.get("path") or _desktop("jarvis-recording.mov")
        try:
            # `screencapture -v` records until interrupted; SIGINT finalizes the file.
            proc = subprocess.Popen(["screencapture", "-v", path])
            time.sleep(seconds)
            proc.send_signal(signal.SIGINT)
            try:
                proc.wait(timeout=10)
            except Exception:
                proc.terminate()
            return ToolResult(ok=True, output=f"Recorded {seconds:g}s to {path}")
        except Exception as e:
            return ToolResult(ok=False, error=str(e))
