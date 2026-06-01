from __future__ import annotations

import os
import subprocess
import tempfile
from typing import Any

from jarvis.tools.base import Tool
from jarvis.types import Risk, ToolResult


class PythonTool(Tool):
    name = "run_python"
    description = "Execute Python source code with python3 and return its stdout and stderr."
    input_schema = {
        "type": "object",
        "properties": {
            "code": {"type": "string", "description": "Python source code to run."},
        },
        "required": ["code"],
    }

    def __init__(self, timeout: int = 120) -> None:
        self.timeout = timeout

    def risk(self, args: dict[str, Any]) -> Risk:
        return Risk.ASK

    def run(self, args: dict[str, Any]) -> ToolResult:
        code = args["code"]
        path = None
        try:
            with tempfile.NamedTemporaryFile(
                "w", suffix=".py", delete=False, encoding="utf-8"
            ) as f:
                f.write(code)
                path = f.name
            try:
                proc = subprocess.run(
                    ["python3", path],
                    capture_output=True,
                    text=True,
                    timeout=self.timeout,
                )
            except subprocess.TimeoutExpired:
                return ToolResult(ok=False, error=f"execution timed out after {self.timeout}s")

            output = (proc.stdout or "") + (proc.stderr or "")
            return ToolResult(
                ok=proc.returncode == 0,
                output=output,
                error=None if proc.returncode == 0 else f"exit code {proc.returncode}",
                meta={"returncode": proc.returncode},
            )
        except Exception as e:
            return ToolResult(ok=False, error=str(e))
        finally:
            if path and os.path.exists(path):
                os.unlink(path)
