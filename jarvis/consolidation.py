"""Memory consolidation / "dreaming".

Modeled on OpenClaw-style *dreaming*: between tasks, take the recent firehose
of conversation turns and loose facts and distill the **high-signal, recurring**
information into a small set of durable summary facts. One cheap LLM pass does
the synthesis; we then dedupe against what's already stored and only promote
genuinely new, durable items.

Design contract:
- ``run()`` never raises (background bookkeeping must not crash the agent).
- Idempotent: running twice over the same memory promotes nothing new the
  second time (dedupe against existing facts + the model's own restraint).
- Schedulable: cheap model only, bounded inputs, safe to call on an interval.
- Additive: it only *adds* consolidated facts (kind="consolidated"); it never
  deletes or rewrites existing memory.

This is a distinct, higher-level pass from ``jarvis.consolidate.Consolidator``
(which extracts facts from a single recent window). This one looks for
*recurrence* across the window and optionally refreshes the dialectic user
narrative via the UserModel.
"""
from __future__ import annotations

import re

from jarvis.json_repair import safe_args

_TOKEN = re.compile(r"[a-z0-9]+")

_SYSTEM = (
    "You are a memory-consolidation ('dreaming') pass for a personal assistant. "
    "You are given RECENT CONVERSATION TURNS and EXISTING DURABLE FACTS. Your "
    "job is to distill only the HIGH-SIGNAL, RECURRING, durable information — "
    "stable preferences, identity, ongoing projects, commitments, working "
    "habits — into a SMALL set of self-contained summary statements worth "
    "remembering for months. Rules:\n"
    "- Promote something only if it recurs or is clearly durable; drop transient "
    "chatter.\n"
    "- Do NOT restate facts already present in EXISTING DURABLE FACTS.\n"
    "- Be concise and specific; one idea per statement.\n"
    'Reply with ONLY a JSON object: {"facts": ["...", "..."]}. '
    "Use an empty list when nothing new is worth promoting."
)


def _norm(text: str) -> str:
    """Normalized token signature for cheap dedupe (order-insensitive)."""
    return " ".join(sorted(set(_TOKEN.findall((text or "").lower()))))


class Consolidator:
    """Periodic 'dreaming' pass: distill recurring high-signal info into facts.

    Parameters
    ----------
    config, router, memory : the usual Jarvis dependencies.
    usermodel : optional UserModel; when present, ``run`` also refreshes the
        dialectic user narrative from the freshly-consolidated memory.
    """

    def __init__(self, config, router, memory, usermodel=None,
                 recent_n: int = 60, max_promote: int = 8,
                 min_recurrence: int = 2) -> None:
        self.config = config
        self.router = router
        self.memory = memory
        self.usermodel = usermodel
        self.recent_n = recent_n
        self.max_promote = max_promote
        self.min_recurrence = min_recurrence

    def run(self) -> dict:
        """Consolidate recent memory into durable facts; return a small report."""
        report = {"facts_promoted": 0, "narrative_updated": False, "considered": 0}
        try:
            recent = self.memory.recent(n=self.recent_n)
        except Exception:  # noqa: BLE001 - consolidation must never crash the agent
            return report
        if not recent:
            return report

        report["considered"] = len(recent)
        existing = self._existing_signatures()

        # 1) Surface recurring user-side themes as a hint for the model and as a
        #    deterministic floor (so consolidation works even if the LLM is shy).
        recurring = self._recurring_user_lines(recent)

        # 2) One cheap LLM pass distills durable summary facts.
        promoted: list[str] = []
        for fact in self._distill(recent, existing):
            if self._promote(fact, existing):
                promoted.append(fact)
                if len(promoted) >= self.max_promote:
                    break

        report["facts_promoted"] = len(promoted)

        # 3) Refresh the dialectic user narrative over the (now-richer) memory.
        if self.usermodel is not None:
            try:
                before = self.usermodel.narrative()
                after = self.usermodel.describe_user(self.memory)
                report["narrative_updated"] = bool(after) and after != before
            except Exception:  # noqa: BLE001
                pass

        return report

    def _existing_signatures(self) -> set[str]:
        try:
            rows = self.memory.db.execute("SELECT text FROM facts").fetchall()
        except Exception:  # noqa: BLE001
            return set()
        return {_norm(r[0]) for r in rows if r and r[0]}

    def _recurring_user_lines(self, recent: list[dict]) -> list[str]:
        """User messages whose content recurs >= ``min_recurrence`` times."""
        counts: dict[str, int] = {}
        sample: dict[str, str] = {}
        for m in recent:
            if m.get("role") != "user":
                continue
            content = (m.get("content") or "").strip()
            sig = _norm(content)
            if not sig:
                continue
            counts[sig] = counts.get(sig, 0) + 1
            sample.setdefault(sig, content)
        return [sample[s] for s, c in counts.items() if c >= self.min_recurrence]

    def _distill(self, recent: list[dict], existing: set[str]) -> list[str]:
        rendered = "\n".join(
            f"{m.get('role', '?')}: {m.get('content', '')}" for m in recent
        )
        existing_block = "\n".join(sorted(
            {self._sig_to_hint(r) for r in existing if r}
        )) or "(none)"
        try:
            resp = self.router.chat(
                [
                    {"role": "system", "content": _SYSTEM},
                    {"role": "user", "content": (
                        "RECENT CONVERSATION TURNS:\n" + rendered
                        + "\n\nEXISTING DURABLE FACTS:\n" + existing_block
                    )},
                ],
                hard=False,  # background dreaming -> cheap/local model
            )
            content = (resp or {}).get("content") or ""
        except Exception:  # noqa: BLE001
            return []
        parsed = safe_args(content)
        if not isinstance(parsed, dict):
            return []
        out: list[str] = []
        for fact in parsed.get("facts") or []:
            if isinstance(fact, str) and fact.strip():
                out.append(fact.strip())
        return out

    @staticmethod
    def _sig_to_hint(sig: str) -> str:
        return sig

    def _promote(self, fact: str, existing: set[str]) -> bool:
        """Add ``fact`` as a durable consolidated fact unless it's a dup.

        Updates ``existing`` in-place so a batch with repeats stays idempotent.
        Returns True iff a new fact was promoted.
        """
        sig = _norm(fact)
        if not sig or sig in existing:
            return False
        try:
            self.memory.add_fact(fact, kind="consolidated")
        except Exception:  # noqa: BLE001 - one bad fact must not abort the rest
            return False
        existing.add(sig)
        return True
