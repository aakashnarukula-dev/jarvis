from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable


class QuietHours:
    """Inclusive-start/exclusive-end quiet window over a 24h clock.

    A window like start=22, end=7 wraps past midnight (22,23,0..6 are quiet).
    If either bound is None, no hour is ever quiet.
    """

    def __init__(self, start_hour: int | None = None, end_hour: int | None = None):
        self.start_hour = start_hour
        self.end_hour = end_hour

    def active(self, now_hour: int) -> bool:
        if self.start_hour is None or self.end_hour is None:
            return False
        h = now_hour % 24
        if self.start_hour == self.end_hour:
            return False
        if self.start_hour < self.end_hour:
            return self.start_hour <= h < self.end_hour
        # wraps midnight
        return h >= self.start_hour or h < self.end_hour


class WatchFolder:
    """Detect new-or-modified files via (mtime, size) snapshots. Pure, no threads."""

    def __init__(self, path):
        self.path = Path(path)
        self._snapshot: dict[str, tuple[float, int]] = {}

    def scan(self) -> list[str]:
        """Return paths added or changed since the previous scan."""
        current: dict[str, tuple[float, int]] = {}
        changed: list[str] = []
        if self.path.exists():
            for p in sorted(self.path.rglob("*")):
                if not p.is_file():
                    continue
                st = p.stat()
                key = str(p)
                sig = (st.st_mtime, st.st_size)
                current[key] = sig
                if self._snapshot.get(key) != sig:
                    changed.append(key)
        self._snapshot = current
        return changed


@dataclass(frozen=True)
class Reminder:
    id: int
    due_ts: float
    message: str


class Reminders:
    """In-memory reminders; ``due`` pops everything that has come due."""

    def __init__(self):
        self._items: list[Reminder] = []
        self._next_id = 1

    def add(self, message: str, due_ts: float) -> int:
        rid = self._next_id
        self._next_id += 1
        self._items.append(Reminder(id=rid, due_ts=due_ts, message=message))
        return rid

    def due(self, now_ts: float) -> list[Reminder]:
        """Return and remove reminders with ``due_ts <= now_ts`` (earliest first)."""
        ready = [r for r in self._items if r.due_ts <= now_ts]
        if ready:
            self._items = [r for r in self._items if r.due_ts > now_ts]
            ready.sort(key=lambda r: (r.due_ts, r.id))
        return ready


@dataclass
class _Job:
    name: str
    interval_s: float
    fn: Callable[[], object]
    next_run_ts: float


class Scheduler:
    """Interval jobs driven by a manual ``tick`` (testable) or a background loop."""

    def __init__(self):
        self._jobs: dict[str, _Job] = {}
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()

    def add_job(
        self, name: str, interval_s: float, fn, first_run_ts: float = 0.0
    ) -> None:
        self._jobs[name] = _Job(
            name=name, interval_s=interval_s, fn=fn, next_run_ts=first_run_ts
        )

    def tick(self, now_ts: float) -> list[str]:
        """Run every job whose ``next_run_ts <= now_ts``; return fired names."""
        fired: list[str] = []
        for job in self._jobs.values():
            if now_ts >= job.next_run_ts:
                job.fn()
                fired.append(job.name)
                # advance to the next future boundary (skips missed intervals)
                if job.interval_s > 0:
                    elapsed = now_ts - job.next_run_ts
                    steps = int(elapsed // job.interval_s) + 1
                    job.next_run_ts += steps * job.interval_s
                else:
                    job.next_run_ts = now_ts
        return fired

    def start(self, poll_s: float = 1.0) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()

        def _loop() -> None:
            while not self._stop.is_set():
                self.tick(time.time())
                time.sleep(poll_s)

        self._thread = threading.Thread(target=_loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2.0)
            self._thread = None
