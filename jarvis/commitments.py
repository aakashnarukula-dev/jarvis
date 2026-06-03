from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

from jarvis.config import HOME as _DEFAULT_HOME
from jarvis.daemon import parse_when
from jarvis.json_repair import repair_json

_DETECT_SYSTEM = (
    "You are Jarvis's follow-up detector. Given the user's last message and the "
    "assistant's reply, decide whether the agent should PROACTIVELY do something "
    "at a LATER, TIME-BOUND moment (e.g. 'remind me tomorrow', 'I have an "
    "interview tomorrow' -> check in after, 'follow up next week'). Only fire for "
    "genuine future commitments — NOT for trivial chat, questions already "
    "answered, or anything that should happen right now.\n\n"
    "Reply with STRICT JSON and nothing else:\n"
    '{"followup": true|false, "when": "<natural language time e.g. tomorrow 9am>", '
    '"action": "<short imperative prompt for the agent to run later>"}\n'
    "If there is no future follow-up, reply {\"followup\": false}."
)


def _home(config) -> Path:
    if config is None:
        return _DEFAULT_HOME
    return Path(getattr(config, "HOME", _DEFAULT_HOME))


class Commitments:
    """Detects time-bound follow-ups from a finished turn and persists them as
    scheduled one-shot jobs the ProactiveDaemon will pick up.

    Design goals (modeled on OpenClaw commitments / standing-orders):
      * **Cheap**: one LLM pass on the *cheap* model (``hard=False``).
      * **Fail-soft**: any error -> no commitment, never raises into the chat path.
      * **Idempotent + deduped**: a stable hash of (action, when-day) guards
        against re-adding the same follow-up if the user repeats themselves.
      * **Injectable**: ``router``, ``schedule_path`` and a ``clock`` are all
        injected so tests stay hermetic (no ~/.jarvis, no real model, no wall clock).

    Persisted jobs live in the SAME schedule.json the daemon reads, tagged with
    ``"source": "commitment"`` so the GUI can distinguish auto-detected ones.
    """

    def __init__(self, router, config=None, schedule_path=None, clock=None):
        self.router = router
        self.config = config
        self.schedule_path = Path(
            schedule_path or (_home(config) / "schedule.json")
        )
        self._clock = clock or time.time

    # ---- public API ------------------------------------------------------ #

    def observe(self, user_input: str, reply: str) -> dict | None:
        """Inspect a finished turn; persist & return a follow-up job, else None.

        Safe to call unconditionally from agent ``_finish()``.
        """
        try:
            spec = self._detect(user_input, reply)
        except Exception:  # noqa: BLE001 - detection must never break the agent
            return None
        if not spec:
            return None
        try:
            return self._persist(spec)
        except Exception:  # noqa: BLE001 - persistence is best-effort
            return None

    # ---- detection ------------------------------------------------------- #

    def _detect(self, user_input: str, reply: str) -> dict | None:
        if not (user_input or "").strip():
            return None
        messages = [
            {"role": "system", "content": _DETECT_SYSTEM},
            {"role": "user",
             "content": f"USER: {user_input}\nASSISTANT: {reply}"},
        ]
        resp = self.router.chat(messages, hard=False)
        parsed = repair_json(resp.get("content") or "")
        if not parsed or not parsed.get("followup"):
            return None
        when = (parsed.get("when") or "").strip()
        action = (parsed.get("action") or "").strip()
        if not when or not action:
            return None
        now = self._clock()
        run_ts = parse_when(when, now)
        if run_ts is None or run_ts <= now:
            return None
        return {"when": when, "action": action, "run_ts": run_ts}

    # ---- persistence ----------------------------------------------------- #

    @staticmethod
    def _dedupe_key(action: str, run_ts: float) -> str:
        # bucket by calendar day so "remind me tomorrow" twice == one job
        day = int(run_ts // 86400)
        raw = f"{action.strip().lower()}|{day}"
        return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]

    def _load(self) -> dict:
        try:
            data = json.loads(self.schedule_path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("jobs"), list):
                return data
        except (OSError, ValueError):
            pass
        return {"jobs": []}

    def _persist(self, spec: dict) -> dict | None:
        data = self._load()
        jobs = data["jobs"]
        key = self._dedupe_key(spec["action"], spec["run_ts"])
        for j in jobs:
            if j.get("commitment_key") == key:
                return None  # already scheduled — idempotent no-op
        job = {
            "id": f"commit-{key}",
            "name": f"follow-up: {spec['action'][:48]}",
            "prompt": spec["action"],
            "when": spec["when"],
            "every_seconds": 0,            # one-shot
            "deliver": "notify",
            "enabled": True,
            "source": "commitment",
            "commitment_key": key,
            "created_ts": self._clock(),
            "next_run": spec["run_ts"],
        }
        jobs.append(job)
        self.schedule_path.parent.mkdir(parents=True, exist_ok=True)
        self.schedule_path.write_text(
            json.dumps(data, indent=2, sort_keys=True), encoding="utf-8"
        )
        return job
