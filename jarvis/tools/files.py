from __future__ import annotations

import os
from typing import Any

from jarvis.tools.base import Tool
from jarvis.types import Risk, ToolResult


class ReadFileTool(Tool):
    name = "read_file"
    description = "Read and return the full text contents of a file."
    input_schema = {
        "type": "object",
        "properties": {
            "path": {"type": "string", "description": "Path to the file to read."},
        },
        "required": ["path"],
    }

    def risk(self, args: dict[str, Any]) -> Risk:
        return Risk.AUTO

    def run(self, args: dict[str, Any]) -> ToolResult:
        path = args["path"]
        try:
            with open(path, encoding="utf-8") as f:
                return ToolResult(ok=True, output=f.read())
        except Exception as e:
            return ToolResult(ok=False, error=str(e))


class WriteFileTool(Tool):
    name = "write_file"
    description = "Write text to a file, creating parent directories as needed."
    input_schema = {
        "type": "object",
        "properties": {
            "path": {"type": "string", "description": "Path to the file to write."},
            "content": {"type": "string", "description": "Text content to write."},
        },
        "required": ["path", "content"],
    }

    def risk(self, args: dict[str, Any]) -> Risk:
        return Risk.AUTO

    def run(self, args: dict[str, Any]) -> ToolResult:
        path = args["path"]
        content = args["content"]
        try:
            parent = os.path.dirname(path)
            if parent:
                os.makedirs(parent, exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                f.write(content)
            return ToolResult(ok=True, output=f"Wrote {len(content)} bytes to {path}")
        except Exception as e:
            return ToolResult(ok=False, error=str(e))


class EditFileTool(Tool):
    name = "edit_file"
    description = "Replace an exact, unique string in a file with new text."
    input_schema = {
        "type": "object",
        "properties": {
            "path": {"type": "string", "description": "Path to the file to edit."},
            "old": {"type": "string", "description": "Exact string to replace; must be unique."},
            "new": {"type": "string", "description": "Replacement string."},
        },
        "required": ["path", "old", "new"],
    }

    def risk(self, args: dict[str, Any]) -> Risk:
        return Risk.AUTO

    def run(self, args: dict[str, Any]) -> ToolResult:
        path = args["path"]
        old = args["old"]
        new = args["new"]
        try:
            with open(path, encoding="utf-8") as f:
                text = f.read()
            count = text.count(old)
            if count == 0:
                return ToolResult(ok=False, error=f"old string not found in {path}")
            if count > 1:
                return ToolResult(
                    ok=False, error=f"old string is not unique in {path} ({count} matches)"
                )
            with open(path, "w", encoding="utf-8") as f:
                f.write(text.replace(old, new, 1))
            return ToolResult(ok=True, output=f"Edited {path}")
        except Exception as e:
            return ToolResult(ok=False, error=str(e))


class ListDirTool(Tool):
    name = "list_dir"
    description = "List the entries of a directory; directories are suffixed with '/'."
    input_schema = {
        "type": "object",
        "properties": {
            "path": {"type": "string", "description": "Path to the directory to list."},
        },
        "required": ["path"],
    }

    def risk(self, args: dict[str, Any]) -> Risk:
        return Risk.AUTO

    def run(self, args: dict[str, Any]) -> ToolResult:
        path = args["path"]
        try:
            entries = []
            for name in sorted(os.listdir(path)):
                full = os.path.join(path, name)
                entries.append(name + "/" if os.path.isdir(full) else name)
            return ToolResult(ok=True, output="\n".join(entries))
        except Exception as e:
            return ToolResult(ok=False, error=str(e))
