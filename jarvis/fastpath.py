from __future__ import annotations

import json
import re
from enum import IntEnum
from pathlib import Path
from typing import Any


class ToolTier(IntEnum):
    """Execution tier of a tool; lower = faster / preferred."""

    API = 0    # api / mcp / deeplink
    LOCAL = 1  # local actions (files, shell, applescript apps)
    DOM = 2    # headless browser
    PIXEL = 3  # computer-use screenshot+click


_LOCAL_TOOLS = {
    "read_file", "write_file", "edit_file", "list_dir",
    "shell", "run_python", "applescript",
    # AX-tree screen perception/action is local + fast (preferred over pixels)
    "read_screen", "click_element", "type_into",
}
_API_HINTS = ("gmail", "calendar", "deeplink", "open_url")
_DOM_HINTS = ("browser", "playwright")
_PIXEL_HINTS = ("computer_use", "computer-use", "click", "screenshot")


def tier_for(tool_name: str) -> ToolTier:
    """Map a tool name to its execution tier; default LOCAL."""
    n = tool_name.lower()
    if n in _LOCAL_TOOLS:
        return ToolTier.LOCAL
    if any(h in n for h in _PIXEL_HINTS):
        return ToolTier.PIXEL
    if any(h in n for h in _DOM_HINTS):
        return ToolTier.DOM
    if n.endswith("_api") or any(h in n for h in _API_HINTS):
        return ToolTier.API
    return ToolTier.LOCAL


def _norm_args(args: dict[str, Any]) -> str:
    """Stable, order-independent string key for an args dict."""
    try:
        return json.dumps(args, sort_keys=True, default=str)
    except TypeError:
        return repr(sorted((str(k), str(v)) for k, v in args.items()))


class LoopGuard:
    """Detects when the agent is stuck: repeating an action or running too long."""

    def __init__(self, max_repeats: int = 2, max_steps: int = 25) -> None:
        self.max_repeats = max_repeats
        self.max_steps = max_steps
        self._counts: dict[tuple[str, str], int] = {}
        self._steps = 0

    def check(self, name: str, args: dict[str, Any]) -> bool:
        """Record an action. Return True if it has repeated past ``max_repeats``
        or the total step budget is exceeded (i.e. "stop, you're looping")."""
        self._steps += 1
        key = (name, _norm_args(args))
        self._counts[key] = self._counts.get(key, 0) + 1
        if self._counts[key] > self.max_repeats:
            return True
        if self._steps > self.max_steps:
            return True
        return False

    def reset(self) -> None:
        self._counts.clear()
        self._steps = 0


class MacroCache:
    """Remembers a successful action sequence per normalized task for replay."""

    _PUNCT = re.compile(r"[^\w\s]")
    _WS = re.compile(r"\s+")

    def __init__(self, path: str | Path | None = None) -> None:
        self.path = Path(path) if path else None
        self._data: dict[str, list[dict]] = {}
        if self.path and self.path.exists():
            try:
                self._data = json.loads(self.path.read_text())
            except (ValueError, OSError):
                self._data = {}

    def normalize(self, task: str) -> str:
        """Lowercase, strip punctuation, collapse whitespace."""
        t = self._PUNCT.sub(" ", task.lower())
        return self._WS.sub(" ", t).strip()

    def get(self, task: str) -> list[dict] | None:
        return self._data.get(self.normalize(task))

    def put(self, task: str, steps: list[dict]) -> None:
        self._data[self.normalize(task)] = steps
        self._flush()

    def _flush(self) -> None:
        if not self.path:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self._data, sort_keys=True))


def choose_tier(candidate_tools: list[str]) -> str:
    """Return the candidate tool with the lowest (fastest) tier."""
    if not candidate_tools:
        raise ValueError("no candidate tools")
    return min(candidate_tools, key=lambda t: (tier_for(t), candidate_tools.index(t)))


# ── deterministic fast-path: trivial commands skip the LLM (instant + free) ──
import datetime as _dt  # noqa: E402

# A connective clause means the request isn't trivial -> let the LLM handle it
# (e.g. "open WhatsApp WITH Aakash's chat", "open Notes AND write ...").
_CONNECTIVES = (" with ", " and ", " then ", " after ", " before ", " also ",
                " using ", " send ", " message ")


def match_command(text: str):
    """Return ``(kind, payload)`` for a trivial deterministic command, else None.
    kind ``"tool"`` -> payload ``(tool_name, args)``; kind ``"reply"`` -> str.
    The agent runs these directly, no model round-trip."""
    raw = (text or "").strip().rstrip(" .!?")
    low = raw.lower()
    if not low or any(c in f" {low} " for c in _CONNECTIVES):
        return None
    m = re.match(r"^(?:open|launch|start)\s+(?:the\s+)?(.+?)(?:\s+app)?$", raw, re.I)
    if m:
        app = m.group(1).strip()
        if 1 <= len(app) <= 40:
            return ("tool", ("open_app", {"app": app}))
    m = re.match(r"^(?:close|quit|exit)\s+(?:the\s+)?(.+?)(?:\s+app)?$", raw, re.I)
    if m:
        app = m.group(1).strip()
        if 1 <= len(app) <= 40:
            return ("tool", ("close_app", {"app": app}))
    if re.match(r"^(?:take\s+(?:a\s+)?)?screenshot$", low):
        return ("tool", ("take_screenshot", {}))
    if re.match(r"^(?:what(?:'s| is)\s+the\s+time|what\s+time\s+is\s+it)$", low):
        return ("reply", "It's " + _dt.datetime.now().strftime("%-I:%M %p") + ".")
    if re.match(r"^what(?:'s| is)\s+(?:the\s+)?date$", low):
        return ("reply", "Today is " + _dt.datetime.now().strftime("%A, %B %-d, %Y") + ".")
    return None
