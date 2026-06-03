"""Self-improving learning loop (Hermes `background_review` analogue).

After every finished task the :class:`BackgroundReview` runs ONE cheap LLM pass
that decides whether the exchange taught Jarvis something durable:

  (a) a reusable *skill* — a small, general procedure worth replaying; and/or
  (b) a durable *memory fact* — a stated user preference or standing instruction.

Policy (lifted from Hermes Agent's background_review):
  - Be ACTIVE: capture genuinely reusable knowledge rather than waiting.
  - PREFER PATCHING an existing skill over minting a near-duplicate new one.
  - User corrections / frustration are FIRST-CLASS signals: "stop doing X",
    "remember this", "too verbose", "don't ever ...", "always ..." should
    create or patch a skill / fact, not be ignored.
  - DON'T capture environment-specific failures (missing API key, file not
    found, network down) or negative tool claims ("tool X doesn't work") —
    those are noise, not durable knowledge.

Hard requirements:
  - Fail-soft: never raises into the caller (the agent's ``_finish``).
  - Cheap: at most ONE ``router.chat`` call, and only when a fast local
    pre-filter says the exchange might carry a lesson.
  - Idempotent: writes go through ``Memory.add_fact`` (dedupes) and
    ``SkillManager.save`` (upsert by name), so repeat reviews don't pile up.
  - Testable: router / memory / skills are injected via the constructor.
"""

from __future__ import annotations

import json
import re

# Signals that the user is correcting / instructing us — first-class triggers.
_CORRECTION_MARKERS = (
    "stop doing", "stop ", "don't ", "do not ", "never ", "always ",
    "remember", "from now on", "too verbose", "too long", "too short",
    "i told you", "i said", "not what i", "that's wrong", "thats wrong",
    "no, ", "no. ", "instead", "please don't", "please stop", "quit ",
    "i prefer", "i'd prefer", "i would prefer", "i like", "i want you to",
    "keep it ", "make it ", "shorter", "briefer", "concise",
)

# Words that mark an *environment* failure we must NOT memorialize as a lesson.
_ENV_NOISE_MARKERS = (
    "api key", "api_key", "not found", "no such file", "permission denied",
    "timed out", "timeout", "connection refused", "network", "offline",
    "rate limit", "quota", "unauthorized", "401", "403", "500",
    "doesn't work", "does not work", "is broken", "failed to connect",
    "unavailable", "could not reach", "couldn't reach",
)

_SYSTEM = (
    "You are Jarvis's background reviewer. You read ONE finished task and decide "
    "what, if anything, is worth durably learning. Be ACTIVE but precise.\n\n"
    "Return ONLY a JSON object, no prose, with this shape:\n"
    "{\n"
    '  "skill": null | {"name": "snake_case_id", "description": "one line", '
    '"code": "valid python def ..."},\n'
    '  "patch_skill": null | {"name": "existing_name", "description": "...", '
    '"code": "..."},\n'
    '  "fact": null | "a single durable user preference or standing instruction"\n'
    "}\n\n"
    "Rules:\n"
    "- PREFER patch_skill (reusing an existing skill name from CANDIDATES) over a "
    "new skill when the procedure overlaps one that already exists.\n"
    "- Treat user corrections/frustration ('stop doing X', 'remember this', "
    "'too verbose', 'always Y') as first-class: encode them as a skill or fact.\n"
    "- A skill must be a GENERAL, reusable procedure with real python code "
    "(a def). Do NOT invent a skill for trivial chit-chat.\n"
    "- A fact is a durable PREFERENCE or standing instruction about how the user "
    "wants Jarvis to behave — not a one-off task detail.\n"
    "- DO NOT capture environment-specific failures (missing key, file not found, "
    "network/timeout) or claims that a tool 'doesn't work'. Those are noise.\n"
    "- If nothing durable was learned, return all three fields null."
)

_MAX_TRANSCRIPT_CHARS = 4000
_SKILL_NAME_RE = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]*$")


def _looks_like_env_noise(text: str) -> bool:
    low = text.lower()
    return any(m in low for m in _ENV_NOISE_MARKERS)


def _has_correction_signal(text: str) -> bool:
    low = text.lower()
    return any(m in low for m in _CORRECTION_MARKERS)


def _render_transcript(transcript: list[dict]) -> str:
    parts = []
    for m in transcript or []:
        role = (m.get("role") or "?") if isinstance(m, dict) else "?"
        content = (m.get("content") or "") if isinstance(m, dict) else str(m)
        parts.append(f"{role}: {content}")
    rendered = "\n".join(parts)
    if len(rendered) > _MAX_TRANSCRIPT_CHARS:
        rendered = rendered[-_MAX_TRANSCRIPT_CHARS:]
    return rendered


class BackgroundReview:
    """One cheap post-task pass that may save/patch a skill and/or a fact.

    Dependencies are injected so the loop is unit-testable with fakes:
      - ``router``  : object with ``.chat(messages, hard=False) -> {"content": ...}``
      - ``memory``  : object with ``.add_fact(text)`` (and optional ``.set_pref``)
      - ``skills``  : object with ``.relevant(query, k)``, ``.all()``, ``.save(name, desc, code)``
    """

    def __init__(self, router, memory, skills, *, min_chars: int = 8) -> None:
        self.router = router
        self.memory = memory
        self.skills = skills
        self.min_chars = min_chars

    # -- public API ---------------------------------------------------------

    def review(self, user_input: str, transcript: list[dict], reply: str) -> dict:
        """Inspect a finished exchange; persist any durable lesson.

        Returns a small report dict ``{"skill": name|None, "patched": name|None,
        "fact": text|None, "skipped": reason|None}``. Never raises.
        """
        try:
            return self._review(user_input or "", transcript or [], reply or "")
        except Exception:  # noqa: BLE001 - background bookkeeping must never crash _finish
            return {"skill": None, "patched": None, "fact": None,
                    "skipped": "exception"}

    # -- internals ----------------------------------------------------------

    def _review(self, user_input: str, transcript: list[dict], reply: str) -> dict:
        report = {"skill": None, "patched": None, "fact": None, "skipped": None}

        # Cheap pre-filter: skip trivial chit-chat to avoid a wasted LLM call.
        if not self._worth_reviewing(user_input, transcript, reply):
            report["skipped"] = "trivial"
            return report

        candidates = self._candidate_skills(user_input)
        prompt = self._build_prompt(user_input, transcript, reply, candidates)

        resp = self.router.chat(
            [
                {"role": "system", "content": _SYSTEM},
                {"role": "user", "content": prompt},
            ],
            hard=False,  # single cheap pass — this is background bookkeeping
        )
        decision = self._parse(resp)
        if decision is None:
            report["skipped"] = "unparseable"
            return report

        # (a) patch an existing skill (preferred) or create a new one.
        patched = self._apply_skill(decision.get("patch_skill"), known=candidates)
        if patched:
            report["patched"] = patched
        else:
            created = self._apply_skill(decision.get("skill"), known=None)
            if created:
                report["skill"] = created

        # (b) durable fact / preference.
        saved_fact = self._apply_fact(decision.get("fact"))
        if saved_fact:
            report["fact"] = saved_fact

        if not (report["skill"] or report["patched"] or report["fact"]):
            report["skipped"] = "nothing-learned"
        return report

    def _worth_reviewing(
        self, user_input: str, transcript: list[dict], reply: str
    ) -> bool:
        """Fast local gate before spending an LLM call.

        Worth reviewing when EITHER the user is clearly correcting/instructing
        us, OR the exchange is substantive (a multi-turn transcript with real
        content). Pure greetings / one-liners with no correction signal are
        skipped to keep the loop cheap.
        """
        blob = f"{user_input}\n{reply}"
        if len(user_input.strip()) < self.min_chars and not _has_correction_signal(blob):
            return False
        if _has_correction_signal(blob):
            return True
        # Substantive only if there's a real transcript with assistant work.
        meaningful = [
            m for m in transcript
            if isinstance(m, dict) and (m.get("content") or "").strip()
        ]
        return len(meaningful) >= 3 and len(user_input.strip()) >= 15

    def _candidate_skills(self, user_input: str) -> list[dict]:
        try:
            rel = self.skills.relevant(user_input, k=5) or []
        except Exception:  # noqa: BLE001
            rel = []
        names = {s.get("name") for s in rel}
        # Include a few more by name so patch decisions can land on anything stored.
        try:
            for s in (self.skills.all() or [])[:10]:
                if s.get("name") not in names:
                    rel.append(s)
                    names.add(s.get("name"))
        except Exception:  # noqa: BLE001
            pass
        return rel

    def _build_prompt(
        self, user_input: str, transcript: list[dict], reply: str,
        candidates: list[dict],
    ) -> str:
        cand_lines = "\n".join(
            f"- {c.get('name')}: {c.get('description', '')}" for c in candidates
        ) or "(none stored yet)"
        return (
            f"USER REQUEST:\n{user_input}\n\n"
            f"TRANSCRIPT (truncated to recent):\n{_render_transcript(transcript)}\n\n"
            f"FINAL REPLY:\n{reply[:1500]}\n\n"
            f"CANDIDATE EXISTING SKILLS (prefer patching one of these):\n"
            f"{cand_lines}\n\n"
            "Return the JSON decision now."
        )

    def _parse(self, resp) -> dict | None:
        content = ""
        if isinstance(resp, dict):
            content = resp.get("content") or ""
        if not content or not content.strip():
            return None
        obj = self._extract_json(content)
        if not isinstance(obj, dict):
            return None
        # Normalize keys we care about.
        return {
            "skill": obj.get("skill") if isinstance(obj.get("skill"), dict) else None,
            "patch_skill": obj.get("patch_skill")
            if isinstance(obj.get("patch_skill"), dict) else None,
            "fact": obj.get("fact") if isinstance(obj.get("fact"), str) else None,
        }

    @staticmethod
    def _extract_json(text: str) -> object:
        text = text.strip()
        # Tolerate ```json fences and surrounding prose.
        if "```" in text:
            fenced = re.findall(r"```(?:json)?\s*(.*?)```", text, re.DOTALL)
            if fenced:
                text = fenced[0].strip()
        try:
            return json.loads(text)
        except (ValueError, TypeError):
            pass
        start, end = text.find("{"), text.rfind("}")
        if 0 <= start < end:
            try:
                return json.loads(text[start:end + 1])
            except (ValueError, TypeError):
                return None
        return None

    def _apply_skill(self, spec, known: list[dict] | None) -> str | None:
        """Validate and persist a skill spec; return the saved name or None.

        ``known`` (when given) restricts to patching an EXISTING skill name —
        a hard guard so a hallucinated "patch" can't silently create a new one.
        """
        if not isinstance(spec, dict):
            return None
        name = (spec.get("name") or "").strip()
        description = (spec.get("description") or "").strip()
        code = spec.get("code") or ""
        if not name or not _SKILL_NAME_RE.match(name) or not code.strip():
            return None
        # Never memorialize an environment-specific failure as a skill.
        if _looks_like_env_noise(f"{description}\n{code}"):
            return None
        if known is not None:
            known_names = {c.get("name") for c in known}
            if name not in known_names:
                return None  # "patch" must target something real
        try:
            ok = self.skills.save(name, description or name, code)
        except Exception:  # noqa: BLE001
            return None
        return name if ok else None

    def _apply_fact(self, fact) -> str | None:
        if not isinstance(fact, str):
            return None
        text = fact.strip()
        if len(text) < self.min_chars:
            return None
        if _looks_like_env_noise(text):
            return None
        try:
            self.memory.add_fact(text)
        except Exception:  # noqa: BLE001
            return None
        return text
