from __future__ import annotations

from typing import Any

from jarvis.tools.base import Tool
from jarvis.types import Risk, ToolResult
from jarvis.voice.tts import TTS


class SpeakTool(Tool):
    name = "speak"
    description = "Speak text aloud so the agent can talk to the user mid-task."
    input_schema = {
        "type": "object",
        "properties": {
            "text": {"type": "string", "description": "Text to speak aloud."},
        },
        "required": ["text"],
    }

    def risk(self, args: dict[str, Any]) -> Risk:
        return Risk.AUTO

    def run(self, args: dict[str, Any]) -> ToolResult:
        text = args["text"]
        try:
            ok = TTS().speak(text)
        except Exception as e:
            return ToolResult(ok=False, error=str(e))
        if not ok:
            return ToolResult(ok=False, error="tts failed to speak")
        return ToolResult(ok=True, output=f"Spoke: {text}")
