"""Honcho-style psychological USER-CARD the agent derives and injects each turn.

The card is a compact, evolving model of *who the user is* — preferences,
goals, working style, recurring patterns, open questions, contradictions, and
durable facts. It is derived from real usage by a cheap/local model and merged
additively into a JSON file under ``~/.jarvis``. A one-block ``summary`` is
injected into the system prompt so the agent "learns you" over time.
"""
from __future__ import annotations

import json
from pathlib import Path

from jarvis import config as _config
from jarvis.json_repair import safe_args

_LIST_FIELDS = (
    "preferences", "goals", "working_patterns", "open_questions",
    "contradictions", "facts",
)


def _empty_card() -> dict:
    return {
        "preferences": [],
        "goals": [],
        "style": "",
        "working_patterns": [],
        "open_questions": [],
        "contradictions": [],
        "facts": [],
    }


_PROMPT = (
    "You maintain a concise psychological USER-CARD that helps an assistant "
    "adapt to a specific person. Given the EXISTING CARD and RECENT MESSAGES, "
    "derive and MERGE an updated card. Return ONLY a JSON object with keys: "
    "preferences (list), goals (list), style (string), working_patterns (list), "
    "open_questions (list), contradictions (list), facts (list). Keep entries "
    "short. Only include things genuinely evidenced by usage; do not invent."
)


class UserModel:
    """Derives, merges, persists and summarizes the user's psychological card."""

    def __init__(self, config, router) -> None:
        self.config = config
        self.router = router

    @property
    def path(self) -> Path:
        home = getattr(self.config, "HOME", None) or _config.HOME
        return Path(home) / "user_card.json"

    def load(self) -> dict:
        """Read the card, tolerating a missing or corrupt file (-> empty template)."""
        card = _empty_card()
        try:
            raw = json.loads(self.path.read_text())
        except (OSError, ValueError, TypeError):
            return card
        if isinstance(raw, dict):
            card.update({k: raw[k] for k in card if k in raw})
        return _coerce(card)

    def update(self, messages: list[dict]) -> dict:
        """Derive/merge the user model from recent messages; persist; return it.

        Never raises. If the router yields nothing parseable, the existing card
        is left unchanged.
        """
        current = self.load()
        try:
            derived = self._derive(messages, current)
        except Exception:  # noqa: BLE001 - learning must never break the turn
            derived = None
        if not derived:
            return current
        merged = _merge(current, derived)
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(merged, indent=2))
        except OSError:
            return current
        return merged

    def summary(self) -> str:
        """Compact one-block string for system-prompt injection ("" if empty)."""
        card = self.load()
        if _is_empty(card):
            return ""
        parts: list[str] = []
        if card["preferences"]:
            parts.append("prefers: " + "; ".join(map(str, card["preferences"])))
        if card["goals"]:
            parts.append("goals: " + "; ".join(map(str, card["goals"])))
        if card["style"]:
            parts.append("style: " + str(card["style"]))
        if card["working_patterns"]:
            parts.append("patterns: " + "; ".join(map(str, card["working_patterns"])))
        if card["facts"]:
            parts.append("facts: " + "; ".join(map(str, card["facts"])))
        watch = list(card["contradictions"]) + list(card["open_questions"])
        if watch:
            parts.append("watch: " + "; ".join(map(str, watch)))
        return "User model — " + "; ".join(parts) + "."

    def _derive(self, messages: list[dict], current: dict) -> dict | None:
        prompt = [
            {"role": "system", "content": _PROMPT},
            {"role": "user", "content": (
                "EXISTING CARD:\n" + json.dumps(current)
                + "\n\nRECENT MESSAGES:\n" + json.dumps(messages or [])
            )},
        ]
        resp = self.router.chat(prompt, hard=False) or {}
        parsed = safe_args(resp.get("content"))
        return parsed or None


def _coerce(card: dict) -> dict:
    """Force the on-disk shape into our template's types."""
    for key in _LIST_FIELDS:
        val = card.get(key)
        card[key] = list(val) if isinstance(val, list) else []
    style = card.get("style")
    card["style"] = style if isinstance(style, str) else ""
    return card


def _merge(current: dict, derived: dict) -> dict:
    """Additive merge: union list fields (dedup, order-preserving); style overwrites."""
    out = _empty_card()
    derived = _coerce({**_empty_card(), **derived})
    current = _coerce({**_empty_card(), **current})
    for key in _LIST_FIELDS:
        out[key] = _dedupe(current[key] + derived[key])
    out["style"] = derived["style"] or current["style"]
    return out


def _dedupe(items: list) -> list:
    seen: set = set()
    result: list = []
    for item in items:
        marker = item if isinstance(item, str) else json.dumps(item, sort_keys=True)
        if marker in seen:
            continue
        seen.add(marker)
        result.append(item)
    return result


def _is_empty(card: dict) -> bool:
    return not card["style"] and not any(card[k] for k in _LIST_FIELDS)
