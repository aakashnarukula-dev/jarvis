from __future__ import annotations

import json
import os
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import uuid
from pathlib import Path
from typing import Any, Callable

from jarvis.tools.base import Tool, ToolBus
from jarvis.types import Risk, ToolResult

# Real tools the in-script `jarvis_tools` stub is allowed to RPC back to. The
# subprocess can ONLY reach the network/filesystem through these — there is no
# other egress (env scrubbed, no creds). Keep this list tight.
DEFAULT_WHITELIST = frozenset({
    "web_search", "web_fetch", "read_file", "write_file", "list_dir", "shell",
})

# Env var names whose values must never leak into the subprocess. Anything that
# looks like a credential is dropped; the rest of a minimal env is passed.
_SECRET_HINTS = ("KEY", "TOKEN", "SECRET", "PASSWORD", "PASSWD", "CREDENTIAL",
                 "AUTH", "API", "COOKIE", "SESSION", "PRIVATE")
# Always-safe env to keep so Python can actually start.
_KEEP_ENV = ("PATH", "HOME", "LANG", "LC_ALL", "LC_CTYPE", "TMPDIR", "TERM",
             "PYTHONUNBUFFERED")

_DEFAULT_TIMEOUT = 60


def _scrub_env() -> dict[str, str]:
    """A minimal, secret-free environment for the script subprocess."""
    out: dict[str, str] = {}
    for k in _KEEP_ENV:
        v = os.environ.get(k)
        if v is not None:
            out[k] = v
    # Drop any straggler that looks credential-ish (none of _KEEP_ENV do).
    upper = {k: out[k] for k in out if not any(h in k.upper() for h in _SECRET_HINTS)}
    upper["PYTHONUNBUFFERED"] = "1"
    upper.setdefault("PATH", os.environ.get("PATH", "/usr/bin:/bin"))
    return upper


# --- wire protocol: 4-byte big-endian length prefix + JSON body ------------

def _send_msg(conn: socket.socket, obj: dict[str, Any]) -> None:
    body = json.dumps(obj).encode("utf-8")
    conn.sendall(struct.pack(">I", len(body)) + body)


def _recv_exact(conn: socket.socket, n: int) -> bytes | None:
    buf = bytearray()
    while len(buf) < n:
        chunk = conn.recv(n - len(buf))
        if not chunk:
            return None
        buf.extend(chunk)
    return bytes(buf)


def _recv_msg(conn: socket.socket) -> dict[str, Any] | None:
    header = _recv_exact(conn, 4)
    if header is None:
        return None
    (length,) = struct.unpack(">I", header)
    body = _recv_exact(conn, length)
    if body is None:
        return None
    return json.loads(body.decode("utf-8"))


class _RpcListener:
    """Parent-side RPC server. Accepts connections from the script subprocess
    and dispatches whitelisted tool calls back into the real ToolBus.

    Prefers a Unix domain socket (no network surface at all); falls back to a
    loopback TCP socket on platforms without AF_UNIX.
    """

    def __init__(
        self,
        dispatch: Callable[[str, dict[str, Any]], str],
        whitelist: frozenset[str],
        token: str,
    ) -> None:
        self._dispatch = dispatch
        self._whitelist = whitelist
        self._token = token
        self._sock: socket.socket | None = None
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self.kind = ""        # "unix" or "tcp"
        self.address = ""     # path (unix) or "host:port" (tcp)
        self._tmpdir: tempfile.TemporaryDirectory | None = None

    def start(self) -> None:
        if hasattr(socket, "AF_UNIX"):
            self._tmpdir = tempfile.TemporaryDirectory(prefix="jarvis_rpc_")
            path = os.path.join(self._tmpdir.name, "rpc.sock")
            self._sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            self._sock.bind(path)
            self.kind, self.address = "unix", path
        else:  # pragma: no cover - exercised only on non-AF_UNIX platforms
            self._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self._sock.bind(("127.0.0.1", 0))
            host, port = self._sock.getsockname()
            self.kind, self.address = "tcp", f"{host}:{port}"
        self._sock.listen(8)
        self._sock.settimeout(0.5)
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()

    def _serve(self) -> None:
        assert self._sock is not None
        while not self._stop.is_set():
            try:
                conn, _ = self._sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            threading.Thread(target=self._handle, args=(conn,), daemon=True).start()

    def _handle(self, conn: socket.socket) -> None:
        with conn:
            while not self._stop.is_set():
                try:
                    msg = _recv_msg(conn)
                except Exception:
                    return
                if msg is None:
                    return
                resp = self._dispatch_one(msg)
                try:
                    _send_msg(conn, resp)
                except Exception:
                    return

    def _dispatch_one(self, msg: dict[str, Any]) -> dict[str, Any]:
        if msg.get("token") != self._token:
            return {"ok": False, "error": "unauthorized RPC (bad token)"}
        name = msg.get("tool")
        args = msg.get("args") or {}
        if name not in self._whitelist:
            return {"ok": False, "error": f"tool '{name}' is not whitelisted for scripts"}
        if not isinstance(args, dict):
            return {"ok": False, "error": "args must be an object"}
        try:
            out = self._dispatch(name, args)
            return {"ok": True, "output": str(out)}
        except Exception as e:  # noqa: BLE001 - never crash the listener
            return {"ok": False, "error": str(e)}

    def stop(self) -> None:
        self._stop.set()
        if self._sock is not None:
            try:
                self._sock.close()
            except Exception:
                pass
        if self._thread is not None:
            self._thread.join(timeout=2.0)
        if self._tmpdir is not None:
            try:
                self._tmpdir.cleanup()
            except Exception:
                pass


def bus_dispatcher(bus: ToolBus) -> Callable[[str, dict[str, Any]], str]:
    """Adapt a live ToolBus into the (name, args) -> text dispatch function the
    listener expects. Raises if the tool is unknown so the script sees an error.
    """

    def _dispatch(name: str, args: dict[str, Any]) -> str:
        tool = bus.get(name)
        if tool is None:
            raise RuntimeError(f"unknown tool '{name}'")
        return tool.run(args).as_text()

    return _dispatch


# The client stub injected onto the subprocess's path as ``jarvis_tools``. It
# opens a single connection to the parent and exposes one Python function per
# whitelisted tool. Reads JARVIS_RPC_* from the (scrubbed) env.
_STUB_TEMPLATE = '''\
"""Auto-generated RPC stub. Calls real Jarvis tools in the parent process so
intermediate results never leave this subprocess (they never hit the LLM)."""
import json, os, socket, struct, sys

_KIND = os.environ["JARVIS_RPC_KIND"]
_ADDR = os.environ["JARVIS_RPC_ADDR"]
_TOKEN = os.environ["JARVIS_RPC_TOKEN"]
_WHITELIST = {whitelist!r}


def _connect():
    if _KIND == "unix":
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.connect(_ADDR)
    else:
        host, port = _ADDR.split(":")
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.connect((host, int(port)))
    return s


_CONN = None


def _sock():
    global _CONN
    if _CONN is None:
        _CONN = _connect()
    return _CONN


def _send(obj):
    body = json.dumps(obj).encode("utf-8")
    _sock().sendall(struct.pack(">I", len(body)) + body)


def _recv_exact(n):
    buf = bytearray()
    while len(buf) < n:
        chunk = _sock().recv(n - len(buf))
        if not chunk:
            raise RuntimeError("RPC connection closed by parent")
        buf.extend(chunk)
    return bytes(buf)


def _recv():
    (length,) = struct.unpack(">I", _recv_exact(4))
    return json.loads(_recv_exact(length).decode("utf-8"))


def call(tool, **args):
    """Call a whitelisted parent tool by name; returns its text output."""
    if tool not in _WHITELIST:
        raise RuntimeError("tool %r is not available to scripts" % tool)
    _send({{"token": _TOKEN, "tool": tool, "args": args}})
    resp = _recv()
    if not resp.get("ok"):
        raise RuntimeError(resp.get("error") or "tool call failed")
    return resp.get("output", "")


def __getattr__(name):
    if name in _WHITELIST:
        def _fn(**args):
            return call(name, **args)
        _fn.__name__ = name
        return _fn
    raise AttributeError(name)
'''


def _write_stub(dir_path: str, whitelist: frozenset[str]) -> None:
    stub = _STUB_TEMPLATE.format(whitelist=sorted(whitelist))
    Path(dir_path, "jarvis_tools.py").write_text(stub, encoding="utf-8")


class CodeRpcTool(Tool):
    """Programmatic Tool Calling: run a model-written Python script that drives
    real tools over RPC, returning ONLY the script's stdout (gap B / PTC).

    The model passes a Python script. We run it in a subprocess (venv python)
    with a generated ``jarvis_tools`` module on its path. That stub RPCs back to
    THIS process to invoke a whitelisted set of real tools (web_search,
    web_fetch, read_file, write_file, list_dir, shell). Crucially, every
    intermediate tool result is consumed inside the subprocess — only what the
    script prints to stdout is returned to the caller, so large intermediate
    payloads never re-enter the LLM context.

    The dispatch function is injectable (``dispatch``) so tests pass a fake and
    the orchestrator wires the live ToolBus via ``bus_dispatcher(bus)``.
    """

    name = "run_script"
    description = (
        "Run a Python script that calls real tools programmatically. Import "
        "`jarvis_tools` and call e.g. jarvis_tools.web_search(query=...), "
        ".web_fetch(url=...), .read_file(path=...), .write_file(path=..., "
        "content=...), .list_dir(path=...), .shell(command=...). Only what the "
        "script PRINTS to stdout is returned, so loop/aggregate/filter large "
        "intermediate results inside the script instead of returning them. Use "
        "this to chain many tool calls without flooding the context."
    )
    input_schema: dict[str, Any] = {
        "type": "object",
        "properties": {
            "script": {"type": "string", "description": "Python source to execute."},
            "timeout": {
                "type": "integer",
                "description": f"Wall-clock seconds before the script is killed "
                               f"(default {_DEFAULT_TIMEOUT}).",
            },
        },
        "required": ["script"],
    }

    def __init__(
        self,
        dispatch: Callable[[str, dict[str, Any]], str] | None = None,
        *,
        whitelist: frozenset[str] = DEFAULT_WHITELIST,
        python: str | None = None,
        timeout: int = _DEFAULT_TIMEOUT,
    ) -> None:
        # dispatch: (tool_name, args) -> text. None => bound later via bus.
        self._dispatch = dispatch
        self._whitelist = whitelist
        self._python = python or sys.executable
        self._timeout = timeout

    def bind_bus(self, bus: ToolBus) -> "CodeRpcTool":
        """Wire a live ToolBus as the dispatch backend (orchestrator helper)."""
        self._dispatch = bus_dispatcher(bus)
        return self

    def risk(self, args: dict[str, Any]) -> Risk:
        # Arbitrary code execution + tool access -> always require approval.
        return Risk.ASK

    def run(self, args: dict[str, Any]) -> ToolResult:
        script = args.get("script")
        if not script or not str(script).strip():
            return ToolResult(ok=False, error="no script given")
        if self._dispatch is None:
            return ToolResult(ok=False, error="run_script has no tool dispatcher bound")

        timeout = int(args.get("timeout") or self._timeout)
        token = uuid.uuid4().hex
        listener = _RpcListener(self._dispatch, self._whitelist, token)

        try:
            listener.start()
        except Exception as e:  # noqa: BLE001
            return ToolResult(ok=False, error=f"failed to start RPC listener: {e}")

        tmpdir = tempfile.TemporaryDirectory(prefix="jarvis_ptc_")
        try:
            _write_stub(tmpdir.name, self._whitelist)
            script_path = os.path.join(tmpdir.name, "_script.py")
            Path(script_path).write_text(str(script), encoding="utf-8")

            env = _scrub_env()
            env["JARVIS_RPC_KIND"] = listener.kind
            env["JARVIS_RPC_ADDR"] = listener.address
            env["JARVIS_RPC_TOKEN"] = token
            # `import jarvis_tools` must resolve to the generated stub, so the
            # stub dir is the ONLY thing on PYTHONPATH. `-S` skips site-packages
            # (no installed `jarvis`, sandbox-ish) while still honoring
            # PYTHONPATH (unlike `-I`, which would ignore it). `-E` is omitted
            # for the same reason: it would discard our PYTHONPATH/RPC env.
            env["PYTHONPATH"] = tmpdir.name
            env["PYTHONDONTWRITEBYTECODE"] = "1"

            try:
                proc = subprocess.run(
                    [self._python, "-S", script_path],
                    capture_output=True,
                    text=True,
                    timeout=timeout,
                    cwd=tmpdir.name,
                    env=env,
                )
            except subprocess.TimeoutExpired:
                return ToolResult(ok=False, error=f"script timed out after {timeout}s")
            except Exception as e:  # noqa: BLE001
                return ToolResult(ok=False, error=str(e))

            stdout = proc.stdout or ""
            if proc.returncode != 0:
                # Surface the traceback (stderr) cleanly; stdout is still useful.
                err = (proc.stderr or "").strip() or f"exit code {proc.returncode}"
                return ToolResult(
                    ok=False,
                    output=stdout,
                    error=_trim(err),
                    meta={"returncode": proc.returncode},
                )
            return ToolResult(ok=True, output=stdout, meta={"returncode": 0})
        finally:
            listener.stop()
            try:
                tmpdir.cleanup()
            except Exception:
                pass


def _trim(text: str, limit: int = 4000) -> str:
    return text if len(text) <= limit else text[-limit:]
