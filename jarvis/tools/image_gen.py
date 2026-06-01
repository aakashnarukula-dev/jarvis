from __future__ import annotations

import base64
import os
import time
from pathlib import Path
from typing import Any

import httpx

from jarvis.tools.base import Tool
from jarvis.types import Risk, ToolResult

_TIMEOUT = 120.0
_DEFAULT_DIR = Path.home() / ".jarvis" / "images"


def _default_path() -> Path:
    return _DEFAULT_DIR / f"{int(time.time())}.png"


def _openai_png(prompt: str, api_key: str) -> bytes:
    """Generate an image via the OpenAI images API and return PNG bytes."""
    with httpx.Client(timeout=_TIMEOUT) as client:
        resp = client.post(
            "https://api.openai.com/v1/images/generations",
            headers={"Authorization": f"Bearer {api_key}"},
            json={"model": "gpt-image-1", "prompt": prompt, "n": 1, "size": "1024x1024"},
        )
        resp.raise_for_status()
        data = resp.json()["data"][0]
    return base64.b64decode(data["b64_json"])


def _fal_png(prompt: str, api_key: str) -> bytes:
    """Generate an image via FAL and return PNG bytes."""
    with httpx.Client(timeout=_TIMEOUT) as client:
        resp = client.post(
            "https://fal.run/fal-ai/flux/schnell",
            headers={"Authorization": f"Key {api_key}"},
            json={"prompt": prompt},
        )
        resp.raise_for_status()
        url = resp.json()["images"][0]["url"]
        img = client.get(url)
        img.raise_for_status()
    return img.content


class ImageGenTool(Tool):
    name = "generate_image"
    description = "Generate an image from a text prompt and save it to disk; returns the path."
    input_schema = {
        "type": "object",
        "properties": {
            "prompt": {"type": "string", "description": "Text description of the image."},
            "out": {"type": "string", "description": "Optional output path for the PNG."},
        },
        "required": ["prompt"],
    }

    def risk(self, args: dict[str, Any]) -> Risk:
        return Risk.ASK

    def run(self, args: dict[str, Any]) -> ToolResult:
        prompt = args["prompt"]
        out = Path(args["out"]) if args.get("out") else _default_path()

        openai_key = os.environ.get("OPENAI_API_KEY")
        fal_key = os.environ.get("FAL_KEY")
        if openai_key:
            generate = lambda: _openai_png(prompt, openai_key)
        elif fal_key:
            generate = lambda: _fal_png(prompt, fal_key)
        else:
            return ToolResult(
                ok=False,
                error="no image backend configured: set OPENAI_API_KEY or FAL_KEY",
            )

        try:
            png = generate()
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(png)
        except Exception as e:
            return ToolResult(ok=False, error=str(e))
        return ToolResult(ok=True, output=str(out))
