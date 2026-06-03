from __future__ import annotations

import json
import re
import subprocess
import time
from datetime import datetime, timedelta
from pathlib import Path

from jarvis.config import HOME as _DEFAULT_HOME
from jarvis.config import Config
from jarvis.proactivity import Scheduler

_INTERVAL_ALIASES = {"minutely": 60, "hourly": 3600, "daily": 86400}

# --------------------------------------------------------------------------- #
# Natural-language schedule parsing                                            #
# --------------------------------------------------------------------------- #

_WEEKDAYS = {
    "monday": 0, "mon": 0,
    "tuesday": 1, "tue": 1, "tues": 1,
    "wednesday": 2, "wed": 2,
    "thursday": 3, "thu": 3, "thur": 3, "thurs": 3,
    "friday": 4, "fri": 4,
    "saturday": 5, "sat": 5,
    "sunday": 6, "sun": 6,
}

_UNIT_SECONDS = {
    "s": 1, "sec": 1, "secs": 1, "second": 1, "seconds": 1,
    "m": 60, "min": 60, "mins": 60, "minute": 60, "minutes": 60,
    "h": 3600, "hr": 3600, "hrs": 3600, "hour": 3600, "hours": 3600,
    "d": 86400, "day": 86400, "days": 86400,
    "w": 604800, "week": 604800, "weeks": 604800,
}

_REL_RE = re.compile(r"\bin\s+(\d+)\s*([a-z]+)\b")
_AT_RE = re.compile(r"\bat\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\b")
_CLOCK_RE = re.compile(r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b")


def _parse_clock(text: str) -> tuple[int, int] | None:
    """Extract an hour/minute from phrases like '9am', 'at 14:30', '8 pm'."""
    m = _AT_RE.search(text) or _CLOCK_RE.search(text)
    if not m:
        return None
    hour = int(m.group(1))
    minute = int(m.group(2) or 0)
    ap = (m.group(3) or "").lower()
    if ap == "pm" and hour != 12:
        hour += 12
    elif ap == "am" and hour == 12:
        hour = 0
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return None
    return hour, minute


def parse_when(text: str, now_ts: float) -> float | None:
    """Map a natural-language schedule phrase to an absolute next-run unix ts.

    Recognised forms (case-insensitive):
      * relative:  "in 30m", "in 2 hours", "in 3 days"
      * weekly:    "every monday 9am", "monday at 14:00", "fridays"
      * tomorrow:  "tomorrow 8am", "tomorrow" (defaults 9am)
      * today:     "today 5pm", "at 5pm"   (rolls to tomorrow if past)
    Returns the absolute timestamp of the next occurrence, or ``None`` if the
    phrase isn't understood (caller should fall back to interval keys).
    """
    if not text or not isinstance(text, str):
        return None
    s = text.strip().lower()
    now = datetime.fromtimestamp(now_ts)

    # 1) relative offsets: "in 30m", "in 2 hours"
    m = _REL_RE.search(s)
    if m:
        qty = int(m.group(1))
        unit = m.group(2)
        secs = _UNIT_SECONDS.get(unit)
        if secs:
            return now_ts + qty * secs

    clock = _parse_clock(s)
    hour, minute = clock if clock else (9, 0)  # sensible default

    # 2) weekly: "every monday", "mondays", "monday 9am"
    for word, wd in _WEEKDAYS.items():
        if re.search(rf"\b{word}s?\b", s):
            days_ahead = (wd - now.weekday()) % 7
            target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
            target += timedelta(days=days_ahead)
            if target.timestamp() <= now_ts:
                target += timedelta(days=7)
            return target.timestamp()

    # 3) tomorrow
    if "tomorrow" in s:
        target = (now + timedelta(days=1)).replace(
            hour=hour, minute=minute, second=0, microsecond=0
        )
        return target.timestamp()

    # 4) bare clock / "today 5pm" / "at 5pm" -> next occurrence of that clock
    if clock is not None or "today" in s:
        target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if target.timestamp() <= now_ts:
            target += timedelta(days=1)
        return target.timestamp()

    return None


def _home(config: Config) -> Path:
    return Path(getattr(config, "HOME", _DEFAULT_HOME))


# --------------------------------------------------------------------------- #
# Delivery hook                                                                #
# --------------------------------------------------------------------------- #


def _default_deliver(channel: str, name: str, result: str) -> None:
    """Default delivery: best-effort macOS notification, never raises.

    Injectable via ProactiveDaemon(deliver=...). The default keeps the daemon
    self-contained (a job's result also always lands in proactive.log).
    """
    try:
        title = f"Jarvis · {name}"
        body = (result or "").replace('"', "'")[:240]
        subprocess.run(
            ["osascript", "-e",
             f'display notification "{body}" with title "{title}"'],
            check=False, capture_output=True, timeout=5,
        )
    except Exception:
        pass


class ProactiveDaemon:
    """Runs the proactivity engine unattended: schedule.json -> agent runs.

    Job format (schedule.json ``jobs`` list). All fields beyond ``name`` +
    ``prompt`` are optional and additive; legacy interval jobs keep working::

        {
          "name": "morning-brief",
          "prompt": "Summarise today's calendar and weather.",
          "when": "every monday 9am",   # NL schedule (alt to interval keys)
          "interval": "daily",          # legacy alias OR
          "every_seconds": 3600,        # legacy explicit seconds
          "model": "gpt-4o",            # per-job model override
          "skills": ["calendar"],       # per-job skill hints (passed to agent)
          "script": "/usr/bin/cal",     # pre-run: stdout injected into prompt
          "context_from": "weather",    # chain: feed that job's last output in
          "deliver": "notify",          # delivery channel for the result
          "enabled": true
        }
    """

    def __init__(self, build_agent=None, config=None, schedule_path=None,
                 deliver=None):
        self.config = config or Config()
        self._build_agent = build_agent
        self.schedule_path = Path(
            schedule_path or (_home(self.config) / "schedule.json")
        )
        self.log_path = _home(self.config) / "proactive.log"
        self.scheduler = Scheduler()
        self._deliver = deliver or _default_deliver
        # last successful output per job name -> consumed by context_from chains
        self._last_output: dict[str, str] = {}

    def _agent(self, model: str | None = None, skills=None):
        if self._build_agent is not None:
            try:
                return self._build_agent(model=model, skills=skills)
            except TypeError:
                # legacy build_agent that takes no kwargs
                return self._build_agent()
        from jarvis.app import build_agent  # lazy: avoid heavy import at load

        try:
            return build_agent(self.config, model=model, skills=skills)
        except TypeError:
            return build_agent(self.config)

    def _append_log(self, line: str) -> None:
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        with self.log_path.open("a", encoding="utf-8") as fh:
            fh.write(line.rstrip("\n") + "\n")

    @staticmethod
    def _run_script(script: str) -> str:
        """Run a pre-run shell command; return its stdout (stderr on failure).

        Best-effort: a broken script must not abort the job, just inject a note.
        """
        try:
            proc = subprocess.run(
                script, shell=True, capture_output=True, text=True, timeout=30,
            )
            out = (proc.stdout or "").strip()
            if proc.returncode != 0 and not out:
                return f"[script exit {proc.returncode}: {(proc.stderr or '').strip()[:200]}]"
            return out
        except Exception as exc:  # noqa: BLE001
            return f"[script error: {exc!r}]"

    def _build_prompt(self, job: dict) -> str:
        """Assemble the effective prompt: base + pre-run script stdout + chain."""
        parts = [job.get("prompt", "")]
        script = job.get("script")
        if script:
            out = self._run_script(script)
            if out:
                parts.append(f"\n[Context from `{script}`]\n{out}")
        upstream = job.get("context_from")
        if upstream:
            prior = self._last_output.get(upstream)
            if prior:
                parts.append(
                    f"\n[Context from job '{upstream}']\n{prior}"
                )
        return "".join(parts)

    def _make_runner(self, job: dict):
        name = job["name"]
        model = job.get("model")
        skills = job.get("skills")
        deliver_channel = job.get("deliver")

        def _run() -> None:
            try:
                prompt = self._build_prompt(job)
                result = self._agent(model=model, skills=skills).run(prompt)
                self._last_output[name] = result  # feed downstream chains
                self._append_log(f"{name}: {result}")
                if deliver_channel:
                    try:
                        self._deliver(deliver_channel, name, result)
                    except Exception as dexc:  # delivery must not crash the job
                        self._append_log(f"{name}: DELIVER-ERROR {dexc!r}")
            except Exception as exc:  # a failing job must not crash the daemon
                self._append_log(f"{name}: ERROR {exc!r}")

        return _run

    @staticmethod
    def _interval_seconds(job: dict) -> float:
        if "every_seconds" in job:
            return float(job["every_seconds"])
        alias = job.get("interval")
        if alias in _INTERVAL_ALIASES:
            return float(_INTERVAL_ALIASES[alias])
        # NL "when" without an explicit interval -> one-shot (no re-run)
        if job.get("when"):
            return 0.0
        raise ValueError(f"job {job.get('name')!r} has no interval")

    def _first_run_ts(self, job: dict, now_ts: float) -> float:
        """Resolve the initial next-run time, honouring a NL ``when`` phrase."""
        when = job.get("when")
        if when:
            ts = parse_when(when, now_ts)
            if ts is not None:
                return ts
        return 0.0

    def _consolidate_job(self) -> None:
        try:
            from jarvis.consolidate import Consolidator
            from jarvis.memory import Memory
            from jarvis.router import ModelRouter
            from jarvis.usermodel import UserModel
            router = ModelRouter(self.config)
            rep = Consolidator(self.config, router, Memory(self.config),
                               usermodel=UserModel(self.config, router)).run()
            self._append_log(f"self:consolidate: {rep}")
        except Exception as exc:
            self._append_log(f"self:consolidate: ERROR {exc!r}")

    def _curate_job(self) -> None:
        try:
            from jarvis.curator import Curator, SkillUsage
            rep = Curator(self.config, SkillUsage()).run(now_ts=time.time())
            self._append_log(f"self:curate: {rep}")
        except Exception as exc:
            self._append_log(f"self:curate: ERROR {exc!r}")

    def _dream_job(self) -> None:
        """Deeper 'dreaming': distil recent sessions/facts into durable summary
        facts + refresh the dialectic user model (jarvis.consolidation)."""
        try:
            from jarvis.consolidation import Consolidator
            from jarvis.memory import Memory
            from jarvis.router import ModelRouter
            from jarvis.usermodel import UserModel
            router = ModelRouter(self.config)
            rep = Consolidator(self.config, router, Memory(self.config),
                               usermodel=UserModel(self.config, router)).run()
            self._append_log(f"self:dream: {rep}")
        except Exception as exc:
            self._append_log(f"self:dream: ERROR {exc!r}")

    def _skill_gc_job(self) -> None:
        """Curator GC: archive (never delete) stale agent-created skills."""
        try:
            from jarvis.curator import SkillUsage
            from jarvis.curator_gc import Curator as SkillGC
            from jarvis.skills import SkillManager
            rep = SkillGC(SkillManager(self.config), SkillUsage()).run(now_ts=time.time())
            self._append_log(f"self:skill_gc: {rep}")
        except Exception as exc:
            self._append_log(f"self:skill_gc: ERROR {exc!r}")

    def register_self_refine(self, consolidate_s: float = 3600,
                             curate_s: float = 86400, now: float | None = None) -> None:
        """Built-in Hermes-style self-refinement: distil sessions into durable
        memory (hourly), deeper 'dreaming' consolidation + dialectic user model
        (every 6h), and age/curate/GC skills (daily). First run is one interval
        out so it doesn't consolidate an empty memory at startup."""
        now = time.time() if now is None else now
        self.scheduler.add_job("self:consolidate", consolidate_s,
                               self._consolidate_job, first_run_ts=now + consolidate_s)
        self.scheduler.add_job("self:dream", consolidate_s * 6,
                               self._dream_job, first_run_ts=now + consolidate_s * 6)
        self.scheduler.add_job("self:curate", curate_s,
                               self._curate_job, first_run_ts=now + curate_s)
        self.scheduler.add_job("self:skill_gc", curate_s,
                               self._skill_gc_job, first_run_ts=now + curate_s)

    def load(self, now_ts: float | None = None) -> int:
        self.register_self_refine()
        if not self.schedule_path.exists():
            return 0
        try:
            data = json.loads(self.schedule_path.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            return 0
        jobs = data.get("jobs", [])
        loaded = 0
        ref = time.time() if now_ts is None else now_ts
        # order chained jobs after their upstreams so a same-tick producer can
        # publish output before its consumer reads it
        for job in self._ordered(jobs):
            if not bool(job.get("enabled", True)):
                continue
            name = job["name"]
            try:
                interval = self._interval_seconds(job)
            except ValueError:
                self._append_log(f"{name}: ERROR no interval/when, skipped")
                continue
            first = self._first_run_ts(job, ref)
            self.scheduler.add_job(
                name, interval, self._make_runner(job), first_run_ts=first
            )
            loaded += 1
        return loaded

    @staticmethod
    def _ordered(jobs: list[dict]) -> list[dict]:
        """Topologically order jobs so ``context_from`` upstreams load first.

        Falls back to input order on cycles / unknown refs (loop-safe).
        """
        by_name = {j.get("name"): j for j in jobs}
        ordered: list[dict] = []
        seen: set = set()

        def visit(job, stack):
            n = job.get("name")
            if n in seen or n in stack:
                return
            stack.add(n)
            up = job.get("context_from")
            if up and up in by_name and up != n:
                visit(by_name[up], stack)
            stack.discard(n)
            if n not in seen:
                seen.add(n)
                ordered.append(job)

        for j in jobs:
            visit(j, set())
        return ordered

    def tick(self, now_ts: float) -> list[str]:
        return self.scheduler.tick(now_ts)

    def run_forever(self, poll_s: float = 5.0) -> None:
        while True:
            self.tick(time.time())
            time.sleep(poll_s)
