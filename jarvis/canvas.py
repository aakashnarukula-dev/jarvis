"""Live Canvas / A2UI backend (agent-driven visual workspace).

A tiny persisted store the agent writes into and the Desktop GUI watches live.
The agent can RENDER html/markdown/json/images into a canvas the React app shows
in real time (OpenClaw "Live Canvas" style). State lives in ``~/.jarvis/canvas.json``
so it survives restarts and is shared by every process in the Jarvis core.

This module is self-contained: it owns its own ``APIRouter`` (no prefix; full
``/api/...`` paths in the decorators) mounted by the server, and a module-level
``render(...)`` helper used by the ``canvas_render`` tool. The SSE handler mirrors
the style used elsewhere in ``jarvis/server.py`` (StreamingResponse + asyncio.sleep,
stopping when the client disconnects).
"""
from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse

from jarvis.config import HOME

# --------------------------------------------------------------------------- #
# Store                                                                         #
# --------------------------------------------------------------------------- #

_VALID_KINDS = ("empty", "html", "markdown", "image", "json")
_CANVAS_PATH = HOME / "canvas.json"

_EMPTY: dict[str, Any] = {"kind": "empty", "content": "", "title": "", "ts": 0.0}


class CanvasStore:
    """Single-document store for the live canvas, persisted to ``canvas.json``.

    The document shape is the API contract (do not change it without updating
    the frontend): ``{kind, content, title, ts}`` where ``kind`` is one of
    ``empty|html|markdown|image|json`` and ``ts`` is a float epoch.
    """

    def __init__(self, path: Path = _CANVAS_PATH) -> None:
        self.path = path

    def read(self) -> dict[str, Any]:
        """Return the current canvas state, degrading to the empty shape."""
        try:
            data = json.loads(self.path.read_text())
        except (OSError, ValueError):
            return dict(_EMPTY)
        if not isinstance(data, dict):
            return dict(_EMPTY)
        kind = data.get("kind", "empty")
        if kind not in _VALID_KINDS:
            kind = "empty"
        return {
            "kind": kind,
            "content": str(data.get("content", "") or ""),
            "title": str(data.get("title", "") or ""),
            "ts": float(data.get("ts", 0.0) or 0.0),
        }

    def write(self, kind: str, content: str, title: str = "") -> dict[str, Any]:
        """Persist a new canvas state and return it. Unknown kinds -> empty."""
        if kind not in _VALID_KINDS:
            kind = "empty"
        state = {
            "kind": kind,
            "content": "" if kind == "empty" else str(content or ""),
            "title": str(title or ""),
            "ts": time.time(),
        }
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(state, indent=2))
        except OSError:
            pass
        return state

    def clear(self) -> dict[str, Any]:
        """Reset the canvas to the empty state."""
        return self.write("empty", "", "")


_STORE = CanvasStore()


def render(content: str, kind: str = "html", title: str = "") -> dict[str, Any]:
    """Module-level helper: write ``content`` to the canvas store.

    Used by the ``canvas_render`` agent tool so the model can draw to the live
    canvas. Returns the persisted state.
    """
    return _STORE.write(kind, content, title)


# --------------------------------------------------------------------------- #
# Router                                                                        #
# --------------------------------------------------------------------------- #

router = APIRouter()


def _sse(payload: dict) -> str:
    """Encode one dict as a Server-Sent-Events ``data:`` frame."""
    return f"data: {json.dumps(payload)}\n\n"


@router.get("/api/canvas")
def canvas_get() -> dict:
    """Current canvas state ``{kind, content, title, ts}``."""
    return _STORE.read()


@router.post("/api/canvas")
def canvas_set(body: dict) -> dict:
    """Write the canvas. Body ``{kind, content, title?}`` -> ``{ok:true}``."""
    body = body or {}
    _STORE.write(
        body.get("kind", "html"),
        body.get("content", ""),
        body.get("title", ""),
    )
    return {"ok": True}


@router.post("/api/canvas/clear")
def canvas_clear() -> dict:
    """Reset the canvas to empty -> ``{ok:true}``."""
    _STORE.clear()
    return {"ok": True}


@router.get("/api/canvas/state")
async def canvas_state(request: Request) -> StreamingResponse:
    """SSE stream of the canvas state (~5/s); stops on client disconnect."""

    async def gen():
        while True:
            if await request.is_disconnected():
                break
            yield _sse(_STORE.read())
            await asyncio.sleep(0.2)

    return StreamingResponse(gen(), media_type="text/event-stream")
