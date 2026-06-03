from __future__ import annotations

import asyncio
import json
import logging
from pathlib import Path
from typing import Any

from jarvis import config
from jarvis.tools.base import Tool
from jarvis.types import Risk, ToolResult

log = logging.getLogger("jarvis.mcp")


def empty_object_schema() -> dict[str, Any]:
    """The canonical empty JSON-Schema object (``{type: object, properties: {}}``).

    Shared by both MCP directions (this client and ``mcp_server.py``) so the
    "no-args / unknown-schema" default is written in exactly one place.
    """
    return {"type": "object", "properties": {}}


def _default_config_path() -> Path:
    return config.HOME / "mcp.json"


def _load_config(config_path: Path | None) -> dict[str, dict[str, Any]]:
    """Return the ``servers`` mapping, or {} if the file is missing/empty/bad."""
    path = config_path or _default_config_path()
    try:
        raw = Path(path).read_text()
    except (FileNotFoundError, NotADirectoryError, OSError):
        return {}
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        log.warning("mcp config at %s is not valid JSON", path)
        return {}
    servers = data.get("servers")
    if not isinstance(servers, dict):
        return {}
    return servers


def _stdio_params(spec: dict[str, Any]):
    """Build the mcp StdioServerParameters from a server config entry."""
    from mcp import StdioServerParameters  # lazy: optional dep

    return StdioServerParameters(
        command=spec["command"],
        args=list(spec.get("args") or []),
        env=spec.get("env") or None,
    )


async def _with_session(spec: dict[str, Any], fn):
    """Open a stdio MCP session for ``spec`` and run ``await fn(session)``.

    Centralizes the async client-session lifecycle so callers stay sync via
    ``asyncio.run``. Imports of the mcp SDK are deferred to call time.
    """
    from mcp import ClientSession  # lazy: optional dep
    from mcp.client.stdio import stdio_client  # lazy: optional dep

    params = _stdio_params(spec)
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            return await fn(session)


def _run_sync(coro):
    """Run an async coroutine to completion from synchronous code."""
    return asyncio.run(coro)


class MCPToolProxy(Tool):
    """Wraps a single remote MCP tool as a local jarvis ``Tool``.

    Each ``run`` opens a fresh stdio session to the backing server, invokes the
    remote tool and returns its text content. Marked ASK because remote tools
    have external / unknown side effects.
    """

    def __init__(
        self,
        server: str,
        tool_name: str,
        description: str,
        input_schema: dict[str, Any],
        server_spec: dict[str, Any],
        *,
        session_caller=None,
    ) -> None:
        self.server = server
        self.tool_name = tool_name
        self.name = f"mcp_{server}_{tool_name}"
        self.description = description or f"MCP tool '{tool_name}' on server '{server}'."
        self.input_schema = input_schema or empty_object_schema()
        self._server_spec = server_spec
        # Injectable for testing; defaults to a real stdio call_tool round-trip.
        self._session_caller = session_caller or self._default_call

    def risk(self, args: dict[str, Any]) -> Risk:
        return Risk.ASK

    def _default_call(self, args: dict[str, Any]) -> str:
        async def _call(session):
            result = await session.call_tool(self.tool_name, args)
            return _result_text(result)

        return _run_sync(_with_session(self._server_spec, _call))

    def run(self, args: dict[str, Any]) -> ToolResult:
        try:
            text = self._session_caller(args)
        except Exception as e:  # noqa: BLE001 - surface any server/SDK failure
            return ToolResult(ok=False, error=str(e))
        return ToolResult(ok=True, output=text)


def _result_text(result: Any) -> str:
    """Flatten an MCP CallToolResult's content blocks to plain text."""
    content = getattr(result, "content", result)
    if isinstance(content, str):
        return content
    parts: list[str] = []
    for block in content or []:
        text = getattr(block, "text", None)
        parts.append(text if text is not None else str(block))
    return "\n".join(parts)


def _list_tools(spec: dict[str, Any]) -> list[Any]:
    async def _list(session):
        result = await session.list_tools()
        return list(getattr(result, "tools", result) or [])

    return _run_sync(_with_session(spec, _list))


def load_mcp_tools(config_path: str | Path | None = None) -> list[Tool]:
    """Discover every tool across configured MCP servers as ``Tool`` proxies.

    Returns ``[]`` if the mcp SDK is not installed or no config exists. Errors
    from any single server are logged and skipped rather than raised.
    """
    cfg_path = Path(config_path) if config_path is not None else None
    servers = _load_config(cfg_path)
    if not servers:
        return []

    try:
        import mcp  # noqa: F401 - presence check only
    except ImportError:
        log.info("mcp SDK not installed; skipping MCP tool loading")
        return []

    tools: list[Tool] = []
    for server, spec in servers.items():
        if not isinstance(spec, dict) or not spec.get("command"):
            log.warning("mcp server %r has no command; skipping", server)
            continue
        try:
            remote_tools = _list_tools(spec)
        except Exception as e:  # noqa: BLE001 - one bad server shouldn't kill the rest
            log.warning("failed to connect to MCP server %r: %s", server, e)
            continue
        for rt in remote_tools:
            tools.append(
                MCPToolProxy(
                    server=server,
                    tool_name=getattr(rt, "name", ""),
                    description=getattr(rt, "description", "") or "",
                    input_schema=getattr(rt, "inputSchema", None)
                    or getattr(rt, "input_schema", None)
                    or empty_object_schema(),
                    server_spec=spec,
                )
            )
    return tools
