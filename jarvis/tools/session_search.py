from __future__ import annotations

import re
import time
from typing import Any

from jarvis.tools.base import Tool
from jarvis.types import Risk, ToolResult

_TOKEN = re.compile(r"[a-z0-9]+")


class SessionSearchTool(Tool):
    """Recall past conversation turns ("what did we discuss about X last week").

    Full-session recall over the `messages` table: keyword/substring match on
    message content, newest first, returned as readable "role: content" lines.
    """

    name = "session_search"
    description = ("Search past conversation history for messages matching a query "
                   "(e.g. 'what did we discuss about fintech last week'). Returns the "
                   "most recent matching turns as 'role: content' lines.")
    input_schema = {
        "type": "object",
        "properties": {
            "query": {"type": "string", "description": "Keywords/phrase to search for."},
            "k": {"type": "integer", "description": "Max results to return (default 8)."},
        },
        "required": ["query"],
    }

    def __init__(self, memory) -> None:
        self.memory = memory

    def risk(self, args: dict[str, Any]) -> Risk:
        return Risk.AUTO

    def run(self, args: dict[str, Any]) -> ToolResult:
        try:
            query = (args.get("query") or "").strip()
            k = int(args.get("k") or 8)
            if not query:
                return ToolResult(ok=True, output="(no matches)")

            rows = self.memory.db.execute(
                "SELECT ts, role, content FROM messages ORDER BY id DESC"
            ).fetchall()

            tokens = set(_TOKEN.findall(query.lower()))
            lowered_query = query.lower()
            matches = []
            for ts, role, content in rows:
                low = (content or "").lower()
                if lowered_query in low or (tokens and any(tok in low for tok in tokens)):
                    matches.append((ts, role, content))
                if len(matches) >= k:
                    break

            if not matches:
                return ToolResult(ok=True, output="(no matches)")

            lines = [f"{_stamp(ts)} {role}: {content}" for ts, role, content in matches]
            return ToolResult(ok=True, output="\n".join(lines),
                              meta={"count": len(matches)})
        except Exception as e:
            return ToolResult(ok=False, error=str(e))


def _stamp(ts: float | None) -> str:
    try:
        return f"[{time.strftime('%Y-%m-%d %H:%M', time.localtime(ts))}]"
    except (TypeError, ValueError, OSError):
        return "[?]"
