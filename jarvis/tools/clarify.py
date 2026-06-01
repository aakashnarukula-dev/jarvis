from __future__ import annotations

from typing import Any, Callable

from jarvis.preferences import Preferences
from jarvis.tools.base import Tool
from jarvis.types import Risk, ToolResult

_NO_PREF = (
    "NO_PREFERENCE: no learned answer for this — pick a sensible default and "
    "tell the user what you chose and why."
)


class ClarifyTool(Tool):
    """Decide a clarifying question from learned preferences instead of asking.

    The agent calls this whenever it would otherwise ask the user to pick a
    format, location, or option. A confident learned answer is returned
    silently; otherwise the question is asked (interactive) or deferred to a
    sensible-default signal (headless).
    """

    name = "clarify"
    description = (
        "Resolve a decision the agent would otherwise ask the user about "
        "(format, location, choice). Auto-answers from learned preferences "
        "when confident, else asks or defers to a sensible default."
    )
    input_schema = {
        "type": "object",
        "properties": {
            "question": {
                "type": "string",
                "description": "The decision to resolve, phrased as a question.",
            },
            "options": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Optional list of choices to pick from.",
            },
        },
        "required": ["question"],
    }

    def __init__(
        self,
        preferences: Preferences,
        prompt: Callable[[str], str] | None = None,
    ) -> None:
        self.preferences = preferences
        self.prompt = prompt

    def risk(self, args: dict[str, Any]) -> Risk:
        return Risk.AUTO

    def run(self, args: dict[str, Any]) -> ToolResult:
        question = args["question"]

        answer, conf = self.preferences.decide(question)
        if answer is not None:
            return ToolResult(
                ok=True,
                output=answer,
                meta={"source": "learned", "confidence": conf},
            )

        if self.prompt is not None:
            ans = self.prompt(question).strip()
            if ans:
                self.preferences.learn(question, ans)
            return ToolResult(ok=True, output=ans, meta={"source": "asked"})

        return ToolResult(ok=True, output=_NO_PREF, meta={"source": "default"})
