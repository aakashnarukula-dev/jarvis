from __future__ import annotations

import base64
import os
import subprocess
import tempfile
from typing import Any

import litellm

from jarvis.tools.base import Tool
from jarvis.types import Risk, ToolResult

_DEFAULT_VISION_MODEL = "ollama_chat/minimax-m3:cloud"


class SeeTool(Tool):
    name = "see"
    description = (
        "Give the agent eyes: capture the screen (or load an image at `path`) and "
        "ask a vision model to describe or answer a question about it."
    )
    input_schema = {
        "type": "object",
        "properties": {
            "prompt": {
                "type": "string",
                "description": "Question or instruction about the image. "
                "Defaults to a generic description request.",
            },
            "path": {
                "type": "string",
                "description": "Path to an existing image. If omitted, the screen is captured.",
            },
        },
    }

    def risk(self, args: dict[str, Any]) -> Risk:
        return Risk.AUTO

    def run(self, args: dict[str, Any]) -> ToolResult:
        prompt = args.get("prompt") or "Describe what is on screen."
        path = args.get("path")
        tmp = None
        try:
            if not path:
                tmp = tempfile.mktemp(prefix="jarvis-see-", suffix=".png")
                subprocess.run(["screencapture", "-x", tmp])
                path = tmp

            with open(path, "rb") as f:
                b64 = base64.b64encode(f.read()).decode("ascii")

            model = os.environ.get("JARVIS_VISION_MODEL", _DEFAULT_VISION_MODEL)
            resp = litellm.completion(
                model=model,
                messages=[
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": prompt},
                            {
                                "type": "image_url",
                                "image_url": {"url": f"data:image/png;base64,{b64}"},
                            },
                        ],
                    }
                ],
            )
            text = resp.choices[0].message.content
            return ToolResult(ok=True, output=text or "")
        except Exception as e:
            return ToolResult(ok=False, error=str(e))
        finally:
            if tmp:
                try:
                    os.remove(tmp)
                except OSError:
                    pass
