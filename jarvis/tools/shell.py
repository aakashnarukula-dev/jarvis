from __future__ import annotations

import os
import subprocess
from typing import Any

from jarvis.tools.base import Tool
from jarvis.types import Risk, ToolResult


class ShellTool(Tool):
    name = "shell"
    description = "Run a shell command and return its combined stdout and stderr."
    input_schema = {
        "type": "object",
        "properties": {
            "command": {"type": "string", "description": "Shell command to execute."},
        },
        "required": ["command"],
    }

    def __init__(self, cwd: str | None = None, timeout: int = 120) -> None:
        self.cwd = cwd or os.getcwd()
        self.timeout = timeout

    def risk(self, args: dict[str, Any]) -> Risk:
        return Risk.ASK

    def run(self, args: dict[str, Any]) -> ToolResult:
        command = args["command"]
        try:
            proc = subprocess.run(
                command,
                shell=True,
                capture_output=True,
                text=True,
                timeout=self.timeout,
                cwd=self.cwd,
            )
        except subprocess.TimeoutExpired:
            return ToolResult(ok=False, error=f"command timed out after {self.timeout}s")
        except Exception as e:
            return ToolResult(ok=False, error=str(e))

        output = (proc.stdout or "") + (proc.stderr or "")
        return ToolResult(
            ok=proc.returncode == 0,
            output=output,
            error=None if proc.returncode == 0 else f"exit code {proc.returncode}",
            meta={"returncode": proc.returncode},
        )
