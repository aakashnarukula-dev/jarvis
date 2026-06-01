from __future__ import annotations

from jarvis.json_repair import safe_args

_SYSTEM = (
    "You consolidate a conversation into durable long-term memory between "
    "tasks. Read the recent messages and reply with ONLY a JSON object:\n"
    '{"facts": ["..."], "user_update": {...}}\n'
    "facts: durable, self-contained statements worth remembering for months "
    "(stable preferences, identity, projects, commitments) - omit transient "
    "chatter. user_update: optional key/value updates to the user model "
    "(role, location, tools, preferences). Use {} or [] when nothing applies."
)


class Consolidator:
    """Hermes-style nudge pass: distill recent sessions into durable memory.

    This is the write/consolidation loop (run between tasks), not retrieval:
    it asks the cheap model to extract long-term FACTS and optional user-model
    updates from recent history and persists them. It never raises.
    """

    def __init__(self, config, router, memory, usermodel=None) -> None:
        self.config = config
        self.router = router
        self.memory = memory
        self.usermodel = usermodel

    def run(self) -> dict:
        result = {"facts_added": 0, "user_updated": False}
        try:
            recent = self.memory.recent(n=40)
        except Exception:  # noqa: BLE001 - consolidation must never crash the agent
            return result
        if not recent:
            return result

        rendered = "\n".join(
            f"{m.get('role', '?')}: {m.get('content', '')}" for m in recent
        )
        try:
            resp = self.router.chat(
                [
                    {"role": "system", "content": _SYSTEM},
                    {"role": "user", "content": rendered},
                ],
                hard=False,  # background bookkeeping -> cheap/local model
            )
            content = (resp or {}).get("content") or ""
        except Exception:  # noqa: BLE001
            return result

        parsed = safe_args(content)
        if not isinstance(parsed, dict):
            return result

        for fact in parsed.get("facts") or []:
            if not isinstance(fact, str) or not fact.strip():
                continue
            try:
                self.memory.add_fact(fact.strip(), kind="consolidated")
                result["facts_added"] += 1
            except Exception:  # noqa: BLE001 - one bad fact must not abort the rest
                continue

        update = parsed.get("user_update")
        if self.usermodel is not None and isinstance(update, dict) and update:
            try:
                self.usermodel.update(update)
                result["user_updated"] = True
            except Exception:  # noqa: BLE001
                pass

        return result
