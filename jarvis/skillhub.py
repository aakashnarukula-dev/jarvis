"""Skills Marketplace / Skill Hub — browse and one-click-install skills.

An ``agentskills.io`` open-standard-style registry browser + installer, in the
spirit of Hermes/ClawHub. It exposes a small FastAPI ``router`` (mounted by
``server.py``) with two endpoints:

* ``GET /api/skillhub?q=`` — list ``HubSkill`` entries (optionally filtered).
* ``POST /api/skillhub/install`` — install a registry entry into the *local*
  skills library.

THE REGISTRY (:func:`_registry`)
    Tries to fetch a registry index over HTTPS with a short timeout (curated
    URL, ``urllib`` from the stdlib so there is no hard ``httpx`` dependency)
    and **always** falls back to a bundled, curated list of genuinely
    installable example skills. It never raises if offline; the source used is
    logged.

LOCAL SKILL FORMAT
    Jarvis stores skills in two places, both of which we populate on install so
    the result is visible everywhere it should be:

    1. ``~/.jarvis/skills/<id>/SKILL.md`` — the portable, agentskills.io-style
       skill pack (frontmatter ``name``/``description`` + a markdown body of
       steps) that :mod:`jarvis.skillpack` loads and the ``use_skill`` tool can
       run. This is the faithful home for a SKILL.md-shaped registry entry.
    2. The SQLite :class:`jarvis.learning.SkillLibrary` row (via
       :class:`jarvis.skills.SkillManager`) so the skill also surfaces in the
       desktop **Skills** panel (which reads ``SkillManager.all()``). The
       library compile-verifies its ``code`` field, so we render the skill's
       steps as a valid Python module docstring — compilable, and the
       instructions are preserved verbatim.

    Install is idempotent: re-installing an already-present skill is ``ok``.
"""

from __future__ import annotations

import json
import logging
import re
import urllib.request
from pathlib import Path
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel

from jarvis.config import Config
from jarvis.skillpack import SKILLS_DIR, load_skillpacks

logger = logging.getLogger("jarvis.skillhub")

router = APIRouter()

# A curated registry index in the agentskills.io open-standard shape. We try a
# few well-known candidate URLs (short timeout); any reachable one wins,
# otherwise we fall back to the bundled list below. Keep the timeout tiny so the
# UI never hangs when offline.
_REGISTRY_URLS = (
    "https://agentskills.io/registry/index.json",
    "https://raw.githubusercontent.com/agentskills/registry/main/index.json",
)
_FETCH_TIMEOUT_S = 2.5


# --------------------------------------------------------------------------- #
# Bundled curated registry                                                      #
# --------------------------------------------------------------------------- #
#
# Each entry is a real, installable skill: id/name/description/author/tags plus
# ``steps`` (a list of instructions the agent follows). On install the steps
# become the SKILL.md body. These are intentionally generic and useful.

_BUNDLED: list[dict[str, Any]] = [
    {
        "id": "summarize-url",
        "name": "Summarize URL",
        "description": "Fetch a web page and produce a tight 5-bullet summary "
        "with the key takeaways and any action items.",
        "author": "agentskills",
        "tags": ["web", "research", "summary"],
        "steps": [
            "Read the URL the user provided (use the web-fetch tool).",
            "Strip nav/boilerplate; keep the main article text.",
            "Write a 5-bullet summary: thesis first, then supporting points.",
            "Call out any dates, numbers, or named entities that matter.",
            "End with a one-line 'so what' takeaway and any action items.",
        ],
    },
    {
        "id": "morning-brief",
        "name": "Morning Brief",
        "description": "Assemble a concise daily brief: today's calendar, unread "
        "priorities, weather, and the top 3 things to focus on.",
        "author": "agentskills",
        "tags": ["daily", "calendar", "productivity"],
        "steps": [
            "Pull today's calendar events and flag conflicts.",
            "Scan unread messages/email for anything time-sensitive.",
            "Fetch the local weather for the day.",
            "Surface the top 3 priorities given deadlines and the calendar.",
            "Format as a short brief: Schedule, Priorities, Watch-outs.",
        ],
    },
    {
        "id": "translate-te",
        "name": "Telugu <-> English Translator",
        "description": "Translate between Telugu and English, preserving tone "
        "and giving a transliteration so it can be read aloud.",
        "author": "agentskills",
        "tags": ["language", "telugu", "translation"],
        "steps": [
            "Detect whether the input is Telugu or English.",
            "Translate to the other language, keeping register and tone.",
            "Provide a Roman transliteration of the Telugu text.",
            "Note idioms that don't map 1:1 and give the closest equivalent.",
            "Return: Translation, Transliteration, Notes.",
        ],
    },
    {
        "id": "pr-review",
        "name": "Pull Request Review",
        "description": "Review a code diff for correctness, edge cases, and "
        "style, then leave a structured, prioritized summary.",
        "author": "agentskills",
        "tags": ["code", "github", "review"],
        "steps": [
            "Read the diff and understand the intent of the change.",
            "Check correctness: logic, error handling, edge cases, off-by-ones.",
            "Check tests: are new paths covered? do existing tests still hold?",
            "Note style/readability nits separately from blocking issues.",
            "Summarize as Blocking / Should-fix / Nits, most important first.",
        ],
    },
    {
        "id": "calendar-triage",
        "name": "Calendar Triage",
        "description": "Review the upcoming week's calendar, find conflicts and "
        "over-booked days, and suggest what to move or decline.",
        "author": "agentskills",
        "tags": ["calendar", "productivity", "planning"],
        "steps": [
            "List the next 7 days of events with durations.",
            "Detect overlaps and back-to-back stretches with no breaks.",
            "Flag low-value or optional meetings.",
            "Suggest reschedules/declines and protected focus blocks.",
            "Output a per-day plan with the recommended changes.",
        ],
    },
    {
        "id": "expense-log",
        "name": "Expense Logger",
        "description": "Turn a receipt or a free-text note into a clean expense "
        "record: amount, currency, category, merchant, and date.",
        "author": "agentskills",
        "tags": ["finance", "logging", "ocr"],
        "steps": [
            "Extract amount and currency from the input (or receipt text).",
            "Identify the merchant and the transaction date.",
            "Classify into a category (food, travel, software, etc.).",
            "Normalize into a row: date, merchant, category, amount, currency.",
            "Confirm the parsed values back to the user before saving.",
        ],
    },
    {
        "id": "flashcards",
        "name": "Flashcard Maker",
        "description": "Turn notes or a topic into spaced-repetition flashcards "
        "as clean question/answer pairs.",
        "author": "agentskills",
        "tags": ["learning", "study", "memory"],
        "steps": [
            "Read the source notes or the requested topic.",
            "Identify the atomic facts worth memorizing.",
            "Write each as a single clear question with a short answer.",
            "Avoid compound cards; one idea per card.",
            "Output as Q/A pairs ready to import into Anki.",
        ],
    },
    {
        "id": "standup-notes",
        "name": "Standup Notes",
        "description": "Generate daily standup notes (Yesterday / Today / "
        "Blockers) from recent activity and commits.",
        "author": "agentskills",
        "tags": ["work", "standup", "summary"],
        "steps": [
            "Gather yesterday's commits, PRs, and closed tasks.",
            "Summarize what was completed as 'Yesterday'.",
            "List what's planned next as 'Today'.",
            "Call out anything blocked and who can unblock it.",
            "Keep it to a few bullets per section, no fluff.",
        ],
    },
    {
        "id": "email-draft",
        "name": "Email Draft",
        "description": "Draft a clear, on-tone email from a short brief, with a "
        "subject line and a one-line TL;DR.",
        "author": "agentskills",
        "tags": ["email", "writing", "communication"],
        "steps": [
            "Clarify the goal, audience, and desired tone from the brief.",
            "Write a specific, skimmable subject line.",
            "Open with a one-line TL;DR / ask.",
            "Body: context, the ask, and a clear next step.",
            "Keep it concise; offer a shorter and a warmer variant.",
        ],
    },
    {
        "id": "tweet-thread",
        "name": "Tweet Thread",
        "description": "Turn an idea or article into a punchy, well-structured "
        "tweet thread with a strong hook.",
        "author": "agentskills",
        "tags": ["social", "writing", "marketing"],
        "steps": [
            "Distill the core idea into one sentence.",
            "Write a scroll-stopping hook for tweet 1.",
            "Break the argument into 4-7 tweets, one beat each.",
            "Keep each tweet under 280 chars; use line breaks for rhythm.",
            "End with a takeaway and a soft call to action.",
        ],
    },
]


# --------------------------------------------------------------------------- #
# Registry                                                                      #
# --------------------------------------------------------------------------- #


def _normalize_entry(raw: dict[str, Any]) -> dict[str, Any] | None:
    """Coerce a registry record into our HubSkill-ish internal shape.

    Accepts both ``steps: [...]`` and a raw ``body``/``skill_md`` SKILL.md
    string. Returns ``None`` for records we can't make sense of.
    """
    name = str(raw.get("name") or raw.get("id") or "").strip()
    sid = str(raw.get("id") or raw.get("name") or "").strip()
    if not name and not sid:
        return None
    sid = sid or name
    name = name or sid

    steps = raw.get("steps")
    if isinstance(steps, str):
        steps = [s for s in (line.strip() for line in steps.splitlines()) if s]
    elif not isinstance(steps, list):
        steps = []
    steps = [str(s).strip() for s in steps if str(s).strip()]

    tags = raw.get("tags")
    if isinstance(tags, str):
        tags = [t.strip() for t in tags.split(",") if t.strip()]
    elif isinstance(tags, list):
        tags = [str(t).strip() for t in tags if str(t).strip()]
    else:
        tags = []

    return {
        "id": sid,
        "name": name,
        "description": str(raw.get("description") or "").strip(),
        "author": str(raw.get("author") or "agentskills").strip() or "agentskills",
        "tags": tags,
        "steps": steps,
        "body": str(raw.get("body") or raw.get("skill_md") or "").strip(),
        "url": (str(raw["url"]).strip() if raw.get("url") else None),
    }


def _fetch_remote() -> list[dict[str, Any]] | None:
    """Try the curated registry URLs with a short timeout. ``None`` on failure."""
    for url in _REGISTRY_URLS:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "jarvis-skillhub"})
            with urllib.request.urlopen(req, timeout=_FETCH_TIMEOUT_S) as resp:  # noqa: S310
                payload = json.loads(resp.read().decode("utf-8"))
        except Exception as exc:  # noqa: BLE001 - offline / 404 / bad JSON all fine
            logger.debug("skillhub: registry fetch failed for %s: %s", url, exc)
            continue
        records = payload.get("skills") if isinstance(payload, dict) else payload
        if not isinstance(records, list):
            continue
        normalized = [e for e in (_normalize_entry(r) for r in records if isinstance(r, dict)) if e]
        if normalized:
            logger.info("skillhub: loaded %d skills from remote registry %s",
                        len(normalized), url)
            return normalized
    return None


def _registry() -> list[dict[str, Any]]:
    """Return the registry: remote index if reachable, else the bundled list.

    Never raises. Always returns a non-empty list (the bundled fallback).
    """
    remote = _fetch_remote()
    if remote:
        return remote
    logger.info("skillhub: using bundled registry (%d skills)", len(_BUNDLED))
    bundled = [e for e in (_normalize_entry(r) for r in _BUNDLED) if e]
    return bundled


# --------------------------------------------------------------------------- #
# Local skills library                                                          #
# --------------------------------------------------------------------------- #


def _config() -> Config:
    return Config()


def _slug(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return s or "skill"


def _installed_names(config: Config | None = None) -> set[str]:
    """Names/ids already present in the local skills library.

    Unions the portable skill-pack directory and the SQLite SkillLibrary, so an
    entry counts as installed if it lives in either store. Compared on a
    slugified key so ``Summarize URL`` and ``summarize-url`` match.
    """
    names: set[str] = set()
    for pack in load_skillpacks():
        names.add(pack["name"])
        names.add(_slug(pack["name"]))
    try:
        from jarvis.skills import SkillManager

        for skill in SkillManager(config or _config()).all():
            n = skill.get("name", "")
            if n:
                names.add(n)
                names.add(_slug(n))
    except Exception as exc:  # noqa: BLE001 - never let lookup crash the listing
        logger.debug("skillhub: SkillLibrary lookup failed: %s", exc)
    return names


def _is_installed(entry: dict[str, Any], installed: set[str]) -> bool:
    return (
        entry["id"] in installed
        or entry["name"] in installed
        or _slug(entry["id"]) in installed
        or _slug(entry["name"]) in installed
    )


def _skill_md(entry: dict[str, Any]) -> str:
    """Render a registry entry as a SKILL.md document (frontmatter + body)."""
    if entry.get("body"):
        body = entry["body"]
    else:
        lines = [f"# {entry['name']}", ""]
        if entry.get("description"):
            lines += [entry["description"], ""]
        if entry.get("steps"):
            lines.append("## Steps")
            lines += [f"{i}. {step}" for i, step in enumerate(entry["steps"], 1)]
        body = "\n".join(lines).strip()
    desc = entry.get("description", "").replace("\n", " ")
    return f"---\nname: {entry['name']}\ndescription: {desc}\n---\n{body}\n"


def _library_code(entry: dict[str, Any]) -> str:
    """A compilable Python representation of the skill for SkillLibrary.

    ``SkillLibrary.add_skill`` compile-verifies its ``code`` field, so we encode
    the instructions as a module docstring (always valid Python). This makes the
    installed skill discoverable by the Skills panel and the agent's skill
    matcher while preserving the human-readable steps.
    """
    md = _skill_md(entry)
    return f'"""{entry["name"]} — installed from Skill Hub.\n\n{md}\n"""\n'


def _install(entry: dict[str, Any], config: Config | None = None) -> dict[str, Any]:
    """Install a registry entry into the local skills library (idempotent).

    Writes the portable ``SKILL.md`` pack and registers the SkillLibrary row.
    """
    cfg = config or _config()
    pack_id = _slug(entry["id"])
    try:
        pack_dir = SKILLS_DIR / pack_id
        pack_dir.mkdir(parents=True, exist_ok=True)
        (pack_dir / "SKILL.md").write_text(_skill_md(entry), encoding="utf-8")
    except Exception as exc:  # noqa: BLE001
        logger.warning("skillhub: failed to write skill pack %s: %s", pack_id, exc)
        return {"ok": False, "name": entry["name"], "installed": False,
                "error": f"could not write skill pack: {exc}"}

    # Best-effort: register in the SQLite library so it shows in the Skills panel.
    try:
        from jarvis.skills import SkillManager

        SkillManager(cfg).save(
            entry["name"], entry.get("description", ""), _library_code(entry)
        )
    except Exception as exc:  # noqa: BLE001 - pack already written; don't fail install
        logger.debug("skillhub: SkillLibrary save failed for %s: %s", entry["id"], exc)

    logger.info("skillhub: installed skill %r", entry["id"])
    return {"ok": True, "name": entry["name"], "installed": True}


# --------------------------------------------------------------------------- #
# API                                                                           #
# --------------------------------------------------------------------------- #


def _matches(entry: dict[str, Any], q: str) -> bool:
    if not q:
        return True
    hay = " ".join(
        [entry["name"], entry["description"], entry["id"], " ".join(entry["tags"])]
    ).lower()
    return all(term in hay for term in q.lower().split())


def _hub_skill(entry: dict[str, Any], installed: set[str]) -> dict[str, Any]:
    out = {
        "id": entry["id"],
        "name": entry["name"],
        "description": entry["description"],
        "author": entry["author"],
        "tags": entry["tags"],
        "installed": _is_installed(entry, installed),
    }
    if entry.get("url"):
        out["url"] = entry["url"]
    return out


@router.get("/api/skillhub")
def skillhub_list(q: str = "") -> list[dict[str, Any]]:
    """Browse the marketplace. ``q`` filters by name/description/tags/id."""
    installed = _installed_names()
    entries = _registry()
    return [
        _hub_skill(e, installed) for e in entries if _matches(e, q)
    ]


class InstallBody(BaseModel):
    id: str


@router.post("/api/skillhub/install")
def skillhub_install(body: InstallBody) -> dict[str, Any]:
    """Install a registry skill by id into the local skills library."""
    entries = _registry()
    entry = next(
        (e for e in entries if e["id"] == body.id or _slug(e["id"]) == _slug(body.id)),
        None,
    )
    if entry is None:
        return {"ok": False, "name": body.id, "installed": False,
                "error": f"unknown skill id: {body.id!r}"}
    return _install(entry)
