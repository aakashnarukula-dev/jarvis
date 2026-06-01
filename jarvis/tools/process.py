from __future__ import annotations

import itertools
import subprocess
import threading
from collections import deque
from typing import Any

from jarvis.tools.base import Tool
from jarvis.types import Risk, ToolResult

_MAX_LINES = 10_000


class _Proc:
    """A launched process plus its captured output."""

    def __init__(self, pid: str, name: str, command: str, popen: subprocess.Popen) -> None:
        self.id = pid
        self.name = name
        self.command = command
        self.popen = popen
        self._lines: deque[str] = deque(maxlen=_MAX_LINES)
        self._lock = threading.Lock()
        self._reader = threading.Thread(target=self._pump, daemon=True)
        self._reader.start()

    def _pump(self) -> None:
        stream = self.popen.stdout
        if stream is None:
            return
        for line in stream:
            with self._lock:
                self._lines.append(line.rstrip("\n"))
        stream.close()

    def tail(self, n: int) -> list[str]:
        with self._lock:
            lines = list(self._lines)
        return lines[-n:] if n > 0 else lines

    def running(self) -> bool:
        return self.popen.poll() is None

    def exit_code(self) -> int | None:
        return self.popen.poll()

    def stop(self) -> int | None:
        if self.running():
            self.popen.terminate()
            try:
                self.popen.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.popen.kill()
                self.popen.wait(timeout=3)
        self._reader.join(timeout=1)
        return self.popen.poll()


_registry: dict[str, _Proc] = {}
_ids = itertools.count(1)
_reg_lock = threading.Lock()


def reset_registry() -> None:
    """Stop all tracked processes and clear the registry (for tests)."""
    global _ids
    with _reg_lock:
        procs = list(_registry.values())
        _registry.clear()
        _ids = itertools.count(1)
    for p in procs:
        try:
            p.stop()
        except Exception:
            pass


def _status(p: _Proc) -> dict[str, Any]:
    return {
        "id": p.id,
        "name": p.name,
        "command": p.command,
        "status": "running" if p.running() else "exited",
        "exit_code": p.exit_code(),
    }


class ProcessStartTool(Tool):
    name = "process_start"
    description = "Launch a long-running command (server, build, watcher) in the background, capturing its output. Returns an id for later inspection."
    input_schema = {
        "type": "object",
        "properties": {
            "command": {"type": "string", "description": "Shell command to launch."},
            "name": {"type": "string", "description": "Optional human-friendly label."},
        },
        "required": ["command"],
    }

    def risk(self, args: dict[str, Any]) -> Risk:
        return Risk.ASK

    def run(self, args: dict[str, Any]) -> ToolResult:
        command = args["command"]
        try:
            popen = subprocess.Popen(
                command,
                shell=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
            )
        except Exception as e:
            return ToolResult(ok=False, error=str(e))

        with _reg_lock:
            pid = str(next(_ids))
            name = args.get("name") or f"proc-{pid}"
            _registry[pid] = _Proc(pid, name, command, popen)
        return ToolResult(
            ok=True,
            output=f"started {name} (id={pid})",
            meta={"id": pid, "name": name},
        )


class ProcessListTool(Tool):
    name = "process_list"
    description = "List background processes with their id, name, running/exited status and exit code."
    input_schema = {"type": "object", "properties": {}}

    def run(self, args: dict[str, Any]) -> ToolResult:
        with _reg_lock:
            procs = list(_registry.values())
        items = [_status(p) for p in procs]
        if not items:
            return ToolResult(ok=True, output="no background processes", meta={"processes": []})
        lines = [
            f"{it['id']}\t{it['name']}\t{it['status']}\texit={it['exit_code']}"
            for it in items
        ]
        return ToolResult(ok=True, output="\n".join(lines), meta={"processes": items})


class ProcessLogsTool(Tool):
    name = "process_logs"
    description = "Return the last N lines (default 50) of a background process's captured output."
    input_schema = {
        "type": "object",
        "properties": {
            "id": {"type": "string", "description": "Process id from process_start."},
            "tail": {"type": "integer", "description": "Number of trailing lines (default 50)."},
        },
        "required": ["id"],
    }

    def run(self, args: dict[str, Any]) -> ToolResult:
        pid = str(args["id"])
        with _reg_lock:
            p = _registry.get(pid)
        if p is None:
            return ToolResult(ok=False, error=f"unknown process id: {pid}")
        tail = int(args.get("tail", 50))
        return ToolResult(
            ok=True,
            output="\n".join(p.tail(tail)),
            meta={"id": pid, "status": "running" if p.running() else "exited"},
        )


class ProcessStopTool(Tool):
    name = "process_stop"
    description = "Terminate a background process (force-kill if it ignores terminate). Returns final status."
    input_schema = {
        "type": "object",
        "properties": {
            "id": {"type": "string", "description": "Process id from process_start."},
        },
        "required": ["id"],
    }

    def risk(self, args: dict[str, Any]) -> Risk:
        return Risk.ASK

    def run(self, args: dict[str, Any]) -> ToolResult:
        pid = str(args["id"])
        with _reg_lock:
            p = _registry.get(pid)
        if p is None:
            return ToolResult(ok=False, error=f"unknown process id: {pid}")
        code = p.stop()
        return ToolResult(
            ok=True,
            output=f"stopped {p.name} (id={pid}), exit={code}",
            meta={"id": pid, "status": "exited", "exit_code": code},
        )
