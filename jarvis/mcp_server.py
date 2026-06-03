"""Expose Jarvis to other tools as an MCP **server** (the reverse of mcp.py).

``jarvis/mcp.py`` is the MCP *client*: it pulls remote MCP tools INTO Jarvis.
This module is the MCP *server*: it pushes Jarvis OUT over stdio so a host like
Claude Code, Cursor or Codex can drive Jarvis's agent and tool surface.

Design goals (mirrors Hermes ``mcp_serve.py`` / OpenClaw ``mcp serve``):

* The ``mcp`` Python SDK is an OPTIONAL dependency, imported lazily inside
  :func:`serve` only. Everything else in this module imports with the SDK
  absent, so the handlers stay unit-testable with a fake agent + fake bus and
  no network/LLM.
* All real work lives in small, side-effect-light *handler functions*
  (:func:`tools_list_payload`, :func:`tool_call`, :func:`conversations_read`,
  :func:`run_task`) that take their dependencies as plain arguments. The
  SDK wiring in :func:`serve` is a thin adapter over them.
* The agent and tool bus are built LAZILY and injectably via :class:`JarvisMCP`
  so a test can pass fakes and never touch the real model or ``~/.jarvis``.

Exposed MCP tools:

* ``jarvis_run`` — run a natural-language task through Jarvis's agent, return
  the final reply.
* ``jarvis_tools_list`` — list Jarvis's registered tools (name, description,
  risk tier, JSON-Schema).
* ``jarvis_tool_call`` — invoke a single registered Jarvis tool by name.
* ``conversations_read`` — read recent conversation turns from the memory DB.
"""
from __future__ import annotations

import json
import logging
import sqlite3
from pathlib import Path
from typing import Any, Callable

log = logging.getLogger("jarvis.mcp_server")

SERVER_NAME = "jarvis"

# Clear, friendly guidance shown when the optional SDK is missing.
_MISSING_MCP_HINT = (
    "The 'mcp' Python SDK is required to run the Jarvis MCP server but is not "
    "installed. Install it into the Jarvis venv, e.g.:\n"
    "    .venv/bin/pip install mcp\n"
    "then re-run `jarvis mcp-serve`."
)


class MCPNotInstalled(RuntimeError):
    """Raised by :func:`serve` when the optional ``mcp`` SDK can't be imported."""


# --------------------------------------------------------------------------- #
# Tool-surface definitions (SDK-independent JSON-Schema)                       #
# --------------------------------------------------------------------------- #

# The schemas for the MCP tools WE expose. Kept as plain dicts so they can be
# asserted in tests and reused whether or not the SDK is present.
TOOL_SCHEMAS: dict[str, dict[str, Any]] = {
    "jarvis_run": {
        "description": "Run a natural-language task through Jarvis's autonomous "
        "agent (plans, calls tools, verifies) and return the final reply.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "task": {
                    "type": "string",
                    "description": "The instruction / question for Jarvis to act on.",
                }
            },
            "required": ["task"],
        },
    },
    "jarvis_tools_list": {
        "description": "List every tool registered in Jarvis's tool bus, with "
        "name, description, risk tier and JSON-Schema for its arguments.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    "jarvis_tool_call": {
        "description": "Invoke a single Jarvis tool directly by name, bypassing "
        "the agent loop. Use jarvis_tools_list first to discover names/schemas.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "Registered tool name."},
                "arguments": {
                    "type": "object",
                    "description": "Arguments object matching the tool's schema.",
                },
            },
            "required": ["name"],
        },
    },
    "conversations_read": {
        "description": "Read recent Jarvis conversation turns (user + assistant, "
        "including voice) from the local memory database.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "limit": {
                    "type": "integer",
                    "description": "Max turns to return (newest last). Default 50.",
                }
            },
        },
    },
}


def tool_definitions() -> list[dict[str, Any]]:
    """Return the exposed MCP tools as ``{name, description, inputSchema}`` dicts.

    SDK-independent so a host (or a test) can introspect the surface without the
    ``mcp`` package installed.
    """
    return [
        {"name": name, "description": d["description"], "inputSchema": d["inputSchema"]}
        for name, d in TOOL_SCHEMAS.items()
    ]


# --------------------------------------------------------------------------- #
# Handler functions — pure, dependency-injected, SDK-free                      #
# --------------------------------------------------------------------------- #


def tools_list_payload(bus: Any) -> dict[str, Any]:
    """Describe every tool registered on ``bus``.

    ``bus`` only needs an ``.all()`` returning objects with ``name`` /
    ``description`` / ``input_schema`` and an optional ``risk(args)`` method
    (the real :class:`jarvis.tools.base.ToolBus` satisfies this).
    """
    tools: list[dict[str, Any]] = []
    for t in bus.all():
        name = getattr(t, "name", "") or ""
        if not name:
            continue
        try:
            risk = t.risk({})
            risk_val = getattr(risk, "value", str(risk))
        except Exception:  # noqa: BLE001 - never let one tool break the listing
            risk_val = "auto"
        from jarvis.mcp import empty_object_schema

        tools.append(
            {
                "name": name,
                "description": getattr(t, "description", "") or "",
                "risk": risk_val,
                "input_schema": getattr(t, "input_schema", None)
                or empty_object_schema(),
            }
        )
    tools.sort(key=lambda r: r["name"])
    return {"tools": tools}


def tool_call(bus: Any, name: str, arguments: dict[str, Any] | None) -> dict[str, Any]:
    """Run one tool on ``bus`` and return a JSON-able result envelope.

    Returns ``{"ok": bool, "output": str, "error": str|None}``. Unknown tools
    and tools that raise are reported as ``ok=False`` rather than propagating,
    so the MCP host always gets a clean structured answer.
    """
    if not name:
        return {"ok": False, "output": "", "error": "missing tool name"}
    tool = bus.get(name)
    if tool is None:
        return {"ok": False, "output": "", "error": f"unknown tool '{name}'"}
    try:
        result = tool.run(arguments or {})
    except Exception as e:  # noqa: BLE001 - surface any tool failure as data
        return {"ok": False, "output": "", "error": str(e)}
    ok = bool(getattr(result, "ok", False))
    return {
        "ok": ok,
        "output": getattr(result, "output", "") or "",
        "error": getattr(result, "error", None),
    }


def conversations_read(db_path: str | Path, limit: int = 50) -> dict[str, Any]:
    """Read the last ``limit`` user/assistant turns from the memory DB.

    Mirrors the read in ``server.py``'s ``/api/messages`` (same table/columns):
    a light read-only SQLite query, oldest -> newest, that degrades to an empty
    list if the DB is missing or unreadable.
    """
    try:
        limit = max(1, min(int(limit or 50), 1000))
    except (TypeError, ValueError):
        limit = 50
    try:
        db = sqlite3.connect(str(db_path))
        try:
            rows = db.execute(
                "SELECT role, content, ts FROM messages "
                "WHERE role IN ('user','assistant') ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        finally:
            db.close()
    except Exception as e:  # noqa: BLE001 - missing/locked DB -> empty, not error
        log.info("conversations_read: %s", e)
        return {"messages": []}
    messages = [
        {"role": r, "content": c, "ts": t} for r, c, t in reversed(rows)
    ]
    return {"messages": messages}


def run_task(agent: Any, task: str) -> dict[str, Any]:
    """Run ``task`` through ``agent.run`` and return ``{"reply": str}``.

    Any failure inside the agent is captured into the reply text so the MCP
    host never sees a transport-level crash.
    """
    task = (task or "").strip()
    if not task:
        return {"reply": "", "error": "empty task"}
    try:
        reply = agent.run(task)
    except Exception as e:  # noqa: BLE001 - return errors as data, not a crash
        log.exception("jarvis_run failed")
        return {"reply": f"[error] {e}", "error": str(e)}
    return {"reply": reply or ""}


def _as_text(payload: Any) -> str:
    """Serialize a handler result for an MCP text content block."""
    if isinstance(payload, str):
        return payload
    return json.dumps(payload, ensure_ascii=False, indent=2, default=str)


# --------------------------------------------------------------------------- #
# JarvisMCP — holds injectable deps + lazy real builders                       #
# --------------------------------------------------------------------------- #


class JarvisMCP:
    """Bundle of the dependencies the MCP tools need, all injectable.

    By default everything is lazy and real (built via ``jarvis.app.build_agent``
    and ``jarvis.config.Config``), so ``serve()`` "just works". Tests pass an
    ``agent_factory`` / ``bus`` / ``db_path`` to stay hermetic.

    Parameters
    ----------
    agent_factory:
        Zero-arg callable returning an agent with a ``.run(str) -> str`` method.
        Built lazily and cached on first ``jarvis_run``. Defaults to a real
        auto-approving agent.
    bus:
        A ToolBus-like object (``.all()`` / ``.get(name)``). Defaults to the
        agent's bus (so the listed/called tools match what the agent uses).
    db_path:
        Path to the conversation/memory SQLite DB. Defaults to the live
        ``Config().memory_db``.
    """

    def __init__(
        self,
        *,
        agent_factory: Callable[[], Any] | None = None,
        bus: Any = None,
        db_path: str | Path | None = None,
    ) -> None:
        self._agent_factory = agent_factory
        self._bus = bus
        self._db_path = db_path
        self._agent: Any = None

    # -- lazy accessors ----------------------------------------------------- #

    def agent(self) -> Any:
        if self._agent is None:
            if self._agent_factory is not None:
                self._agent = self._agent_factory()
            else:
                from jarvis.app import build_agent

                # auto_approve so a non-interactive MCP host doesn't hang on an
                # input() approval prompt for ASK-tier tools.
                self._agent = build_agent(self._config(), auto_approve=True)
        return self._agent

    def bus(self) -> Any:
        if self._bus is not None:
            return self._bus
        # Reuse the agent's bus so jarvis_tool_call hits exactly the tools the
        # agent itself would (including MCP-proxied + optional tiers).
        return self.agent().bus

    def db_path(self) -> str:
        if self._db_path is not None:
            return str(self._db_path)
        return str(self._config().memory_db)

    @staticmethod
    def _config() -> Any:
        from jarvis.config import Config

        return Config()

    # -- handler dispatch (used by serve()'s SDK adapter and by tests) ------ #

    def dispatch(self, name: str, arguments: dict[str, Any] | None) -> Any:
        """Route an MCP tool call by name to the matching handler.

        Returns a JSON-able payload (dict). Unknown names yield an error dict
        rather than raising, matching the other handlers' "errors as data" rule.
        """
        args = arguments or {}
        if name == "jarvis_run":
            return run_task(self.agent(), args.get("task", ""))
        if name == "jarvis_tools_list":
            return tools_list_payload(self.bus())
        if name == "jarvis_tool_call":
            return tool_call(self.bus(), args.get("name", ""), args.get("arguments"))
        if name == "conversations_read":
            return conversations_read(self.db_path(), args.get("limit", 50))
        return {"ok": False, "error": f"unknown MCP tool '{name}'"}


# --------------------------------------------------------------------------- #
# serve() — the entrypoint an orchestrator wires to `jarvis mcp-serve`         #
# --------------------------------------------------------------------------- #


def _import_sdk():
    """Import the bits of the ``mcp`` SDK we need, or raise a friendly error.

    Isolated so tests can monkeypatch it to simulate the SDK being absent.
    """
    try:
        from mcp.server.lowlevel import Server  # noqa: F401
        from mcp.server.stdio import stdio_server  # noqa: F401
        import mcp.types as mcp_types  # noqa: F401
    except ImportError as e:  # pragma: no cover - exercised via monkeypatch in tests
        raise MCPNotInstalled(_MISSING_MCP_HINT) from e
    return Server, stdio_server, mcp_types


def build_server(jarvis: JarvisMCP):
    """Construct (but don't run) a configured low-level MCP ``Server``.

    Registers ``list_tools`` / ``call_tool`` handlers that delegate to the
    SDK-free :class:`JarvisMCP` handlers. Returns ``(server, stdio_server)`` so
    the caller can run it over whatever transport it likes. Raises
    :class:`MCPNotInstalled` if the SDK isn't importable.
    """
    Server, stdio_server, mcp_types = _import_sdk()

    server = Server(SERVER_NAME)

    @server.list_tools()
    async def _list_tools():  # noqa: ANN202 - SDK callback
        return [
            mcp_types.Tool(
                name=d["name"],
                description=d["description"],
                inputSchema=d["inputSchema"],
            )
            for d in tool_definitions()
        ]

    @server.call_tool()
    async def _call_tool(name: str, arguments: dict[str, Any] | None):  # noqa: ANN202
        payload = jarvis.dispatch(name, arguments)
        return [mcp_types.TextContent(type="text", text=_as_text(payload))]

    return server, stdio_server


async def _run_stdio(jarvis: JarvisMCP) -> None:
    """Async: open stdio transport and run the MCP server until the host closes."""
    server, stdio_server = build_server(jarvis)
    async with stdio_server() as (read, write):
        await server.run(read, write, server.create_initialization_options())


def serve(
    *,
    agent_factory: Callable[[], Any] | None = None,
    bus: Any = None,
    db_path: str | Path | None = None,
    jarvis: JarvisMCP | None = None,
) -> None:
    """Blocking entrypoint: run the Jarvis MCP server over stdio.

    Wire this to a ``jarvis mcp-serve`` CLI command. Raises
    :class:`MCPNotInstalled` (a clear, friendly error) if the optional ``mcp``
    SDK is not installed — call this BEFORE building the agent so a missing dep
    fails fast and cheap.

    Dependencies are injectable (``agent_factory`` / ``bus`` / ``db_path`` or a
    fully-formed ``jarvis``) purely for testing; production callers pass none
    and get the real, lazily-built agent + memory DB.
    """
    # Fail fast on the missing SDK before doing any heavy agent construction.
    _import_sdk()

    jarvis = jarvis or JarvisMCP(
        agent_factory=agent_factory, bus=bus, db_path=db_path
    )

    import anyio  # part of the mcp SDK's dependency set

    anyio.run(_run_stdio, jarvis)
