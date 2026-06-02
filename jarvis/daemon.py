from __future__ import annotations

import json
import time
from pathlib import Path

from jarvis.config import HOME as _DEFAULT_HOME
from jarvis.config import Config
from jarvis.proactivity import Scheduler

_INTERVAL_ALIASES = {"minutely": 60, "hourly": 3600, "daily": 86400}


def _home(config: Config) -> Path:
    return Path(getattr(config, "HOME", _DEFAULT_HOME))


class ProactiveDaemon:
    """Runs the proactivity engine unattended: schedule.json -> agent runs."""

    def __init__(self, build_agent=None, config=None, schedule_path=None):
        self.config = config or Config()
        self._build_agent = build_agent
        self.schedule_path = Path(
            schedule_path or (_home(self.config) / "schedule.json")
        )
        self.log_path = _home(self.config) / "proactive.log"
        self.scheduler = Scheduler()

    def _agent(self):
        if self._build_agent is not None:
            return self._build_agent()
        from jarvis.app import build_agent  # lazy: avoid heavy import at module load

        return build_agent(self.config)

    def _append_log(self, line: str) -> None:
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        with self.log_path.open("a", encoding="utf-8") as fh:
            fh.write(line.rstrip("\n") + "\n")

    def _make_runner(self, name: str, prompt: str):
        def _run() -> None:
            try:
                result = self._agent().run(prompt)
                self._append_log(f"{name}: {result}")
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
        raise ValueError(f"job {job.get('name')!r} has no interval")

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

    def register_self_refine(self, consolidate_s: float = 3600,
                             curate_s: float = 86400, now: float | None = None) -> None:
        """Built-in Hermes-style self-refinement: distil sessions into durable
        memory (hourly) and age/curate skills (daily). First run is one interval
        out so it doesn't consolidate an empty memory at startup."""
        now = time.time() if now is None else now
        self.scheduler.add_job("self:consolidate", consolidate_s,
                               self._consolidate_job, first_run_ts=now + consolidate_s)
        self.scheduler.add_job("self:curate", curate_s,
                               self._curate_job, first_run_ts=now + curate_s)

    def load(self) -> int:
        self.register_self_refine()
        if not self.schedule_path.exists():
            return 0
        try:
            data = json.loads(self.schedule_path.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            return 0
        jobs = data.get("jobs", [])
        for job in jobs:
            name = job["name"]
            interval = self._interval_seconds(job)
            self.scheduler.add_job(
                name, interval, self._make_runner(name, job["prompt"]), first_run_ts=0.0
            )
        return len(jobs)

    def tick(self, now_ts: float) -> list[str]:
        return self.scheduler.tick(now_ts)

    def run_forever(self, poll_s: float = 5.0) -> None:
        while True:
            self.tick(time.time())
            time.sleep(poll_s)
