"""FastAPI backend for Jarvis GUI (Tauri + React).

A localhost-only HTTP/SSE surface over the existing Jarvis Python core. Every
``/api/*`` endpoint in docs/desktop-spec.md is wired to a real core module; this
file reimplements no agent logic. Where a core module exposes no direct accessor
for a shape the UI needs (messaging threads, schedule jobs with cron/next_run),
a small adapter lives here rather than mutating the core module.

Hard rules honored: secret VALUES are never returned (names only); CORS is
limited to the Tauri dev/runtime origins; the server binds localhost only and no
endpoint raises on empty/missing data — every handler degrades to an empty shape.
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, Optional

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse

import jarvis
from jarvis.config import HOME, Config
from jarvis.cost import CostMeter
from jarvis.fastpath import tier_for

# --------------------------------------------------------------------------- #
# App + CORS                                                                    #
# --------------------------------------------------------------------------- #

app = FastAPI(title="Jarvis GUI API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:1420", "tauri://localhost"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Feature routers built as separate modules (Live Canvas, Skill Hub).
try:
    from jarvis import canvas as _canvas
    app.include_router(_canvas.router)
except Exception:
    pass
try:
    from jarvis import skillhub as _skillhub
    app.include_router(_skillhub.router)
except Exception:
    pass
try:
    from jarvis import screenshots as _screenshots
    app.include_router(_screenshots.router)
except Exception:
    pass

_START_TS = time.time()

# Lazily-built singletons (heavy: model detection, tool registry, DBs).
_CONFIG: Config | None = None
_AGENT: Any = None
_SESSION_ID = f"jarvis-{int(_START_TS)}"


def _config() -> Config:
    global _CONFIG
    if _CONFIG is None:
        _CONFIG = Config()
        free_cheap, free_strong = _CONFIG.cheap_model, _CONFIG.strong_model  # free defaults
        # restore the last-picked models (persisted by POST /api/models), BUT if a
        # picked model's API key is missing, fall back to the free default so the
        # agent keeps working and the Models page shows the fallback (not a dead model).
        try:
            from jarvis import models_catalog
            saved = _read_state(_MODEL_OVERRIDE_PATH)

            def effective(picked: str, fallback: str) -> str:
                if not picked:
                    return fallback
                kev = models_catalog.requires_key(picked)
                if kev and not models_catalog.key_present(kev):
                    return fallback  # selected model's key is gone
                return picked

            _CONFIG.cheap_model = effective(saved.get("cheap"), free_cheap)
            _CONFIG.strong_model = effective(saved.get("strong"), free_strong)
        except Exception:
            pass
    return _CONFIG


def _agent() -> Any:
    """Build the real agent once via jarvis.app.build_agent(). Heavy → lazy."""
    global _AGENT
    if _AGENT is None:
        from jarvis.app import build_agent

        _AGENT = build_agent(_config(), auto_approve=True)
    return _AGENT


def _sse(payload: dict) -> str:
    """Encode one dict as a Server-Sent-Events ``data:`` frame."""
    return f"data: {json.dumps(payload)}\n\n"


# --------------------------------------------------------------------------- #
# Health / status                                                              #
# --------------------------------------------------------------------------- #


@app.get("/api/health")
def health() -> dict:
    cfg = _config()
    return {
        "ok": True,
        "version": getattr(jarvis, "__version__", "0"),
        "model_cheap": cfg.cheap_model,
        "model_strong": cfg.strong_model,
    }


@app.get("/api/status")
def status() -> dict:
    cfg = _config()
    # The status bar shows TODAY's usage (rolls over at local midnight), not the
    # lifetime total — so a big all-time number doesn't look alarming.
    try:
        today = CostMeter().today()
    except Exception:
        today = {"usd": 0.0, "prompt_tokens": 0, "completion_tokens": 0, "calls": 0}
    return {
        "uptime_s": time.time() - _START_TS,
        "cost_usd": float(today.get("usd", 0.0) or 0.0),
        "tokens_in": int(today.get("prompt_tokens", 0) or 0),
        "tokens_out": int(today.get("completion_tokens", 0) or 0),
        "tool_calls": int(today.get("calls", 0) or 0),
        "model": cfg.strong_model,
        "session_id": _SESSION_ID,
    }


# --------------------------------------------------------------------------- #
# Chat (SSE stream)                                                            #
# --------------------------------------------------------------------------- #


@app.post("/api/chat")
async def chat(body: dict) -> StreamingResponse:
    """Stream the agent's reply as SSE.

    The Agent does not expose token-level streaming, so we run ``agent.run`` in a
    threadpool and emit the full reply as one ``token`` event followed by a
    ``done`` event. Tool calls observed via the agent's ``on_event`` hook are
    surfaced as ``tool`` events. The SSE envelope is the real contract the
    frontend codes against, independent of whether streaming is token-granular.
    """
    text = (body or {}).get("text") or ""
    agent_name = (body or {}).get("agent")
    attachments = (body or {}).get("attachments") or []

    # Drag-dropped local files arrive as absolute paths. Prepend a note so the
    # agent knows to open them with its file/pdf/vision tools. The paths reach
    # the agent purely as text — file reading happens through the agent's own
    # tools, never in the webview.
    if isinstance(attachments, list):
        paths = [str(p) for p in attachments if str(p).strip()]
        if paths:
            import os
            lines = [f"- {p}  ({'folder' if os.path.isdir(p) else 'file'})"
                     for p in paths]
            text = (
                "[The user attached these local paths. Inspect them with your "
                "tools if relevant: read a FILE with your file/pdf/image tools; "
                "for a FOLDER, list it with list_dir and read the files inside.\n"
                + "\n".join(lines)
                + "\n]\n\n"
                + text
            )

    import asyncio
    import queue as _queue

    events: "_queue.Queue[dict]" = _queue.Queue()

    def _on_event(ev: dict) -> None:
        if ev.get("type") == "tool_call":
            events.put({"type": "tool", "name": ev.get("name"),
                        "args": ev.get("args") or {}})

    async def gen():
        if not text.strip():
            yield _sse({"type": "done", "reply": ""})
            return

        loop = asyncio.get_event_loop()

        def _run() -> str:
            try:
                agent = _agent()
                prev = getattr(agent, "on_event", None)
                agent.on_event = _on_event
                try:
                    if agent_name == "orchestrator":
                        from jarvis.app import build_agent
                        from jarvis.orchestrator import Orchestrator
                        orch = Orchestrator(
                            _config(), agent.router,
                            lambda: build_agent(_config(), auto_approve=True),
                        )
                        return orch.run(text).get("merged", "")
                    return agent.run(text)
                finally:
                    agent.on_event = prev
            except Exception as e:  # never break the stream
                return f"[error] {e}"

        fut = loop.run_in_executor(None, _run)

        # drain tool events while the agent runs, then emit the final reply
        while not fut.done():
            try:
                ev = events.get_nowait()
                yield _sse(ev)
            except _queue.Empty:
                await asyncio.sleep(0.03)
        while True:
            try:
                yield _sse(events.get_nowait())
            except _queue.Empty:
                break

        reply = await fut
        if reply:
            yield _sse({"type": "token", "text": reply})
            # Speak the answer out loud too (works even with the mic unplugged —
            # TTS doesn't need the mic). Non-blocking so the stream finishes now.
            if reply.strip() and _speak_chat_enabled():
                import threading

                from jarvis.voice.tts import TTS
                threading.Thread(
                    target=lambda r=reply: TTS().speak(r), daemon=True).start()
        yield _sse({"type": "done", "reply": reply or ""})

    return StreamingResponse(gen(), media_type="text/event-stream")


# --------------------------------------------------------------------------- #
# Skills                                                                        #
# --------------------------------------------------------------------------- #


def _skill_usage_for(name: str) -> dict:
    try:
        from jarvis.curator import SkillUsage

        return SkillUsage().get(name)
    except Exception:
        return {"use_count": 0, "view_count": 0, "patch_count": 0,
                "last_used_ts": 0.0}


def _skill_row(skill: dict) -> dict:
    name = skill.get("name", "")
    usage = _skill_usage_for(name)
    uses = int(usage.get("use_count", 0))
    # success/failure telemetry isn't tracked separately by the core; derive a
    # best-effort rate from uses vs patches (a patch implies a prior shortfall).
    failures = int(usage.get("patch_count", 0))
    successes = max(0, uses - failures)
    total = successes + failures
    rate = (successes / total) if total else (1.0 if uses else 0.0)
    last = float(usage.get("last_used_ts", 0.0) or 0.0)
    return {
        "name": name,
        "description": skill.get("description", ""),
        "uses": uses,
        "successes": successes,
        "failures": failures,
        "success_rate": round(rate, 3),
        "created_at": None,
        "last_used_at": last or None,
        "improved_count": int(usage.get("patch_count", 0)),
    }


@app.get("/api/skills")
def skills_list() -> list[dict]:
    try:
        from jarvis.skills import SkillManager

        rows = SkillManager(_config()).all()
    except Exception:
        rows = []
    return [_skill_row(s) for s in rows]


@app.get("/api/skills/{name}")
def skill_detail(name: str) -> dict:
    detail: dict = {}
    steps = ""
    try:
        from jarvis.learning import SkillLibrary

        got = SkillLibrary(_config()).get(name)
        if got:
            steps = got.get("code", "")
    except Exception:
        pass

    try:
        from jarvis.skills import SkillManager

        match = next((s for s in SkillManager(_config()).all()
                      if s.get("name") == name), None)
    except Exception:
        match = None
    detail = _skill_row(match) if match else _skill_row({"name": name})

    usage = _skill_usage_for(name)
    timeline: list[dict] = []
    created = detail.get("created_at")
    if created:
        timeline.append({"ts": created, "kind": "created", "note": "skill saved"})
    last = float(usage.get("last_used_ts", 0.0) or 0.0)
    if int(usage.get("use_count", 0)):
        timeline.append({"ts": last or None, "kind": "used",
                         "note": f"used {usage.get('use_count', 0)}x"})
    if int(usage.get("patch_count", 0)):
        timeline.append({"ts": last or None, "kind": "improved",
                         "note": f"improved {usage.get('patch_count', 0)}x"})
    # retired skills surface in the curator archive
    try:
        archive_path = HOME / "skills_archive.json"
        archived = json.loads(archive_path.read_text()) if archive_path.exists() else []
        if name in archived:
            timeline.append({"ts": None, "kind": "retired", "note": "archived by curator"})
    except Exception:
        pass

    detail = dict(detail)
    detail["steps"] = steps
    detail["timeline"] = timeline
    return detail


# --------------------------------------------------------------------------- #
# Memory                                                                        #
# --------------------------------------------------------------------------- #


@app.get("/api/memory")
def memory(q: str = "", kind: str = "") -> dict:
    cfg = _config()
    facts: list[dict] = []
    sessions: list[dict] = []
    user_card: dict = {}

    try:
        from jarvis.embeddings import Embedder
        from jarvis.memory import Memory

        mem = Memory(cfg, embedder=Embedder())
        rows = mem.db.execute(
            "SELECT id, text, kind FROM facts ORDER BY id DESC"
        ).fetchall()
        qlow = (q or "").lower()
        klow = (kind or "").lower()
        for fid, text, fkind in rows:
            if klow and (fkind or "").lower() != klow:
                continue
            if qlow and qlow not in (text or "").lower():
                continue
            facts.append({"id": fid, "text": text, "kind": fkind, "score": None})
        # sessions: derive lightweight summaries from user-message turns
        srows = mem.db.execute(
            "SELECT id, ts, content FROM messages WHERE role='user' "
            "ORDER BY id DESC LIMIT 30"
        ).fetchall()
        for sid, ts, content in srows:
            summary = (content or "").strip().replace("\n", " ")
            if qlow and qlow not in summary.lower():
                continue
            sessions.append({"id": sid, "ts": ts,
                             "summary": summary[:140]})
    except Exception:
        pass

    try:
        from jarvis.router import ModelRouter
        from jarvis.usermodel import UserModel

        user_card = UserModel(cfg, ModelRouter(cfg)).load()
    except Exception:
        user_card = {}

    return {"facts": facts, "sessions": sessions, "user_card": user_card}


@app.get("/api/messages")
def messages(limit: int = 200) -> list:
    """Full conversation history (user + assistant turns) for the Chat panel —
    includes VOICE interactions, since the voice agent writes to the same DB.
    Light SQLite read so the panel can poll it cheaply."""
    import sqlite3
    try:
        db = sqlite3.connect(str(_config().memory_db))
        rows = db.execute(
            "SELECT role, content, ts FROM messages "
            "WHERE role IN ('user','assistant') ORDER BY id DESC LIMIT ?",
            (limit,)).fetchall()
        db.close()
        return [{"role": r, "content": c, "ts": t} for r, c, t in reversed(rows)]
    except Exception:
        return []


# --------------------------------------------------------------------------- #
# Tools                                                                         #
# --------------------------------------------------------------------------- #

_TOOL_STATE_PATH = HOME / "desktop_tool_state.json"
_MCP_STATE_PATH = HOME / "desktop_mcp_state.json"


def _read_state(path: Path) -> dict:
    try:
        data = json.loads(path.read_text())
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_state(path: Path, data: dict) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, indent=2, sort_keys=True))
    except OSError:
        pass


def _tool_category(name: str, module: str) -> str:
    n = (name or "").lower()
    mod = (module or "").lower()
    if n.startswith("mcp_"):
        return "mcp"
    for key in ("google", "gmail", "calendar"):
        if key in n:
            return "google"
    if "whatsapp" in n or "imessage" in n or "telegram" in n:
        return "messaging"
    if "browser" in n or "chrome" in n:
        return "browser"
    if any(k in n for k in ("screen", "click", "type", "screenshot", "key_press", "see")):
        return "screen"
    if any(k in n for k in ("file", "read_dir", "list_dir", "patch", "pdf", "note")):
        return "files"
    if n in ("shell", "run_python") or "process" in n:
        return "system"
    if any(k in n for k in ("web", "fetch", "search", "deeplink", "image")):
        return "web"
    if mod:
        return mod.rsplit(".", 1)[-1]
    return "core"


def _tool_rows() -> list[dict]:
    rows: list[dict] = []
    state = _read_state(_TOOL_STATE_PATH)
    try:
        from jarvis.app import default_bus

        bus = default_bus(_config())
        tools = bus.all()
    except Exception:
        tools = []
    for t in tools:
        name = getattr(t, "name", "") or ""
        if not name:
            continue
        try:
            risk = t.risk({})
            risk_val = getattr(risk, "value", str(risk))
        except Exception:
            risk_val = "auto"
        module = type(t).__module__
        rows.append({
            "name": name,
            "category": _tool_category(name, module),
            "risk": risk_val,
            "enabled": bool(state.get(name, True)),
            "description": getattr(t, "description", "") or "",
        })
    rows.sort(key=lambda r: (r["category"], r["name"]))
    return rows


@app.get("/api/tools")
def tools_list() -> list[dict]:
    return _tool_rows()


@app.post("/api/tools/{name}/toggle")
def tool_toggle(name: str) -> dict:
    state = _read_state(_TOOL_STATE_PATH)
    new_val = not bool(state.get(name, True))
    state[name] = new_val
    _write_state(_TOOL_STATE_PATH, state)
    return {"name": name, "enabled": new_val}


# --------------------------------------------------------------------------- #
# MCP                                                                           #
# --------------------------------------------------------------------------- #


@app.get("/api/mcp")
def mcp_servers() -> dict:
    from jarvis import mcp as mcp_mod

    state = _read_state(_MCP_STATE_PATH)
    servers: list[dict] = []
    try:
        config_servers = mcp_mod._load_config(None)
    except Exception:
        config_servers = {}

    for name, spec in (config_servers or {}).items():
        enabled = bool(state.get(name, True))
        tool_names: list[str] = []
        status = "configured"
        if enabled:
            try:
                remote = mcp_mod._list_tools(spec)
                tool_names = [getattr(rt, "name", "") for rt in remote]
                status = "connected"
            except Exception:
                status = "error"
        else:
            status = "disabled"
        servers.append({"name": name, "status": status, "tools": tool_names})
    return {"servers": servers}


@app.post("/api/mcp/{name}/toggle")
def mcp_toggle(name: str) -> dict:
    state = _read_state(_MCP_STATE_PATH)
    new_val = not bool(state.get(name, True))
    state[name] = new_val
    _write_state(_MCP_STATE_PATH, state)
    return {"name": name, "enabled": new_val}


# --------------------------------------------------------------------------- #
# Messaging                                                                     #
# --------------------------------------------------------------------------- #


def _channel_connected(channel: str) -> bool:
    try:
        if channel == "telegram":
            from jarvis.channels.telegram import TelegramChannel

            return bool(TelegramChannel().token)
        if channel == "whatsapp":
            profile = Path.home() / ".jarvis" / "whatsapp"
            return profile.exists() and any(profile.iterdir())
    except Exception:
        return False
    return False


@app.get("/api/messaging/channels")
def messaging_channels() -> list[dict]:
    return [
        {"id": "whatsapp", "connected": _channel_connected("whatsapp"),
         "label": "WhatsApp"},
        {"id": "telegram", "connected": _channel_connected("telegram"),
         "label": "Telegram"},
    ]


def _messaging_store() -> Path:
    return HOME / "desktop_messaging.json"


def _load_messaging() -> dict:
    return _read_state(_messaging_store())


@app.get("/api/messaging/threads")
def messaging_threads(channel: str = "") -> list[dict]:
    """Thread list for a channel.

    The channel transports (channels/) are send/receive loops without a stored
    inbox, so threads are read from a local cache the daemon/UI populates. When
    no cache exists we fall back to the contacts allowlist so the inbox isn't
    empty on first run. Always returns a list (never raises)."""
    data = _load_messaging().get(channel, {})
    threads = data.get("threads") if isinstance(data, dict) else None
    if threads:
        return threads
    out: list[dict] = []
    try:
        from jarvis.contacts import ContactStore

        for c in ContactStore().allowed():
            out.append({"id": c.get("name", ""), "name": c.get("name", ""),
                        "last": "", "unread": 0})
    except Exception:
        pass
    return out


@app.get("/api/messaging/messages")
def messaging_messages(channel: str = "", thread: str = "") -> list[dict]:
    data = _load_messaging().get(channel, {})
    msgs = data.get("messages", {}) if isinstance(data, dict) else {}
    got = msgs.get(thread) if isinstance(msgs, dict) else None
    return got if isinstance(got, list) else []


@app.post("/api/messaging/send")
def messaging_send(body: dict) -> dict:
    """Record an outbound message into the local cache and best-effort dispatch.

    Real delivery happens through the channel transports which require a live
    browser (WhatsApp) or polling loop (Telegram); from a request handler we
    persist the message so the UI reflects it and attempt a Telegram REST send
    when configured. Never raises."""
    channel = (body or {}).get("channel", "")
    thread = (body or {}).get("thread", "")
    text = (body or {}).get("text", "")
    try:
        store = _messaging_store()
        data = _read_state(store)
        chan = data.setdefault(channel, {})
        msgs = chan.setdefault("messages", {})
        msgs.setdefault(thread, []).append(
            {"from": "me", "text": text, "ts": time.time(), "mine": True}
        )
        _write_state(store, data)
    except Exception:
        pass
    try:
        if channel == "telegram" and thread:
            from jarvis.channels.telegram import TelegramChannel

            ch = TelegramChannel()
            if ch.token:
                ch._send(int(thread), text)
    except Exception:
        pass
    return {"ok": True}


# --------------------------------------------------------------------------- #
# Contacts                                                                      #
# --------------------------------------------------------------------------- #


@app.get("/api/contacts")
def contacts(q: str = "") -> list[dict]:
    out: list[dict] = []
    seen: set[str] = set()
    try:
        from jarvis.contacts import google_contacts

        for c in google_contacts(q or None):
            name = c.get("name") or ""
            phones = [c["phone"]] if c.get("phone") else []
            emails = [c["email"]] if c.get("email") else []
            out.append({"name": name, "phones": phones, "emails": emails})
            seen.add(name.casefold())
    except Exception:
        pass
    try:
        from jarvis.contacts import ContactStore

        for c in ContactStore().allowed():
            name = c.get("name") or ""
            if name.casefold() in seen:
                continue
            if q and q.lower() not in name.lower():
                continue
            phones = [c["phone"]] if c.get("phone") else []
            out.append({"name": name, "phones": phones, "emails": []})
    except Exception:
        pass
    return out


# --------------------------------------------------------------------------- #
# Schedule                                                                      #
# --------------------------------------------------------------------------- #

_SCHEDULE_PATH = HOME / "schedule.json"

_CRON_TO_SECONDS = {"minutely": 60, "hourly": 3600, "daily": 86400}


def _load_schedule() -> dict:
    data = _read_state(_SCHEDULE_PATH)
    if "jobs" not in data or not isinstance(data.get("jobs"), list):
        data["jobs"] = []
    return data


def _job_view(job: dict) -> dict:
    cron = job.get("cron")
    if not cron:
        # derive a cron-ish label from the daemon interval
        secs = job.get("every_seconds")
        for label, s in _CRON_TO_SECONDS.items():
            if secs == s:
                cron = label
                break
        cron = cron or (f"every {secs}s" if secs else "")
    return {
        "id": job.get("id", job.get("name", "")),
        "name": job.get("name", ""),
        "cron": cron,
        "next_run": job.get("next_run"),
        "enabled": bool(job.get("enabled", True)),
    }


@app.get("/api/schedule")
def schedule_list() -> list[dict]:
    return [_job_view(j) for j in _load_schedule().get("jobs", [])]


@app.post("/api/schedule")
def schedule_create(body: dict) -> dict:
    name = (body or {}).get("name", "")
    cron = (body or {}).get("cron", "")
    prompt = (body or {}).get("prompt", "")
    data = _load_schedule()
    job = {
        "id": f"job-{int(time.time() * 1000)}",
        "name": name,
        "cron": cron,
        "prompt": prompt,
        "enabled": True,
        "next_run": None,
    }
    # keep the daemon-readable interval key in sync where the cron is an alias
    if cron in _CRON_TO_SECONDS:
        job["every_seconds"] = _CRON_TO_SECONDS[cron]
    data["jobs"].append(job)
    _write_state(_SCHEDULE_PATH, data)
    return _job_view(job)


@app.delete("/api/schedule/{job_id}")
def schedule_delete(job_id: str) -> dict:
    data = _load_schedule()
    data["jobs"] = [
        j for j in data["jobs"]
        if j.get("id") != job_id and j.get("name") != job_id
    ]
    _write_state(_SCHEDULE_PATH, data)
    return {"ok": True}


@app.post("/api/schedule/{job_id}/toggle")
def schedule_toggle(job_id: str) -> dict:
    data = _load_schedule()
    enabled = True
    for j in data["jobs"]:
        if j.get("id") == job_id or j.get("name") == job_id:
            enabled = not bool(j.get("enabled", True))
            j["enabled"] = enabled
            break
    _write_state(_SCHEDULE_PATH, data)
    return {"id": job_id, "enabled": enabled}


# --------------------------------------------------------------------------- #
# Models                                                                        #
# --------------------------------------------------------------------------- #

_MODEL_OVERRIDE_PATH = HOME / "desktop_models.json"


def _providers() -> list[dict]:
    cfg = _config()
    import os

    providers: list[dict] = []
    if os.environ.get("ANTHROPIC_API_KEY"):
        providers.append({"name": "anthropic",
                          "models": ["anthropic/claude-haiku-4-5",
                                     "anthropic/claude-opus-4-8"]})
    if os.environ.get("OPENAI_API_KEY"):
        providers.append({"name": "openai", "models": ["gpt-4o-mini", "gpt-4o"]})
    providers.append({"name": "ollama",
                      "models": ["ollama_chat/llama3.2",
                                 "ollama_chat/gpt-oss:120b-cloud"]})
    # ensure the active models always appear under some provider
    active = {cfg.cheap_model, cfg.strong_model}
    listed = {m for p in providers for m in p["models"]}
    extra = [m for m in active if m and m not in listed]
    if extra:
        providers.append({"name": "active", "models": extra})
    return providers


@app.get("/api/models")
def models_get() -> dict:
    cfg = _config()
    routing = _read_state(_MODEL_OVERRIDE_PATH).get("routing", {})
    if not isinstance(routing, dict):
        routing = {}
    routing.setdefault("hard_keywords",
                       ["debug", "architect", "plan", "refactor", "design",
                        "complex", "why"])
    routing.setdefault("long_input_threshold", 800)
    from jarvis import models_catalog
    return {
        "cheap": cfg.cheap_model,
        "strong": cfg.strong_model,
        "providers": _providers(),
        "routing": routing,
        # Full curated picker catalog (flat; the frontend groups by provider),
        # each entry carrying a live key_present flag.
        "catalog": models_catalog.entries_with_status(),
        # Quick {KEY_ENV: present} map for provider key-status badges.
        "keys": models_catalog.keys_status(),
    }


@app.post("/api/models")
def models_set(body: dict) -> dict:
    """Override cheap/strong model + routing for the running server.

    Persists to a desktop override file and updates the live Config so the next
    chat uses the new models without a restart. Does not edit core config.py.

    Before applying, each chosen model is checked for a required API key. If a
    model needs a key that isn't present, NO model is switched and the handler
    returns {"ok": false, "needs_key, provider, model"} (HTTP 200) so the UI can
    prompt for the key inline. Local Ollama models need no key and switch freely."""
    from jarvis import models_catalog

    cfg = _config()
    body = body or {}

    # Gate: any chosen model whose key is missing blocks the whole update.
    for chosen in (body.get("cheap"), body.get("strong")):
        if not chosen:
            continue
        key_env = models_catalog.requires_key(chosen)
        if key_env and not models_catalog.key_present(key_env):
            provider = next((e["provider"] for e in models_catalog.CATALOG
                             if e["id"] == chosen), "")
            return {"ok": False, "needs_key": key_env,
                    "provider": provider, "model": chosen}

    state = _read_state(_MODEL_OVERRIDE_PATH)
    if body.get("cheap"):
        cfg.cheap_model = body["cheap"]
        state["cheap"] = body["cheap"]
    if body.get("strong"):
        cfg.strong_model = body["strong"]
        state["strong"] = body["strong"]
    if isinstance(body.get("routing"), dict):
        state["routing"] = body["routing"]
    _write_state(_MODEL_OVERRIDE_PATH, state)
    # rebuild the agent so it picks up the new router/config next turn
    global _AGENT
    _AGENT = None
    return {"ok": True}


# --------------------------------------------------------------------------- #
# Cost                                                                          #
# --------------------------------------------------------------------------- #


@app.get("/api/cost")
def cost() -> dict:
    try:
        meter = CostMeter()
        totals = meter.total()
        today = meter.today()
    except Exception:
        totals = {"total_usd": 0.0, "by_model": {}}
        today = {"usd": 0.0}
    by_model = {}
    for model, entry in (totals.get("by_model") or {}).items():
        by_model[model] = float(entry.get("usd", 0.0) or 0.0)
    return {
        "today_usd": float(today.get("usd", 0.0) or 0.0),
        "total_usd": float(totals.get("total_usd", 0.0) or 0.0),
        "by_model": by_model,
    }


@app.post("/api/cost/reset")
def cost_reset() -> dict:
    CostMeter().reset()
    return {"ok": True}


# --------------------------------------------------------------------------- #
# Secrets (names only — values NEVER returned)                                 #
# --------------------------------------------------------------------------- #


@app.get("/api/secrets")
def secrets_list() -> dict:
    from jarvis.secrets import SecretStore

    try:
        return {"names": SecretStore().list_names()}
    except Exception:
        return {"names": []}


@app.post("/api/secrets")
def secrets_set(body: dict) -> dict:
    from jarvis.secrets import SecretStore

    import os
    name = (body or {}).get("name", "")
    value = (body or {}).get("value", "")
    if not name:
        return {"ok": False}
    try:
        SecretStore().set(name, value)
        os.environ[name] = value  # live now -> Models 'key set' reflects immediately
        global _AGENT, _CONFIG
        _AGENT = None  # rebuild agent so it can use the new key
        _CONFIG = None  # re-resolve model selection (key now present)
        return {"ok": True}
    except Exception:
        return {"ok": False}


@app.delete("/api/secrets/{name}")
def secrets_delete(name: str) -> dict:
    import os
    from jarvis.secrets import SecretStore

    os.environ.pop(name, None)  # stop using the key NOW; Models reflects immediately
    global _AGENT, _CONFIG
    _AGENT = None
    _CONFIG = None  # re-resolve model selection -> fall back off the keyless model
    try:
        SecretStore().delete(name)
    except Exception:
        pass
    return {"ok": True}


# --------------------------------------------------------------------------- #
# Google                                                                        #
# --------------------------------------------------------------------------- #


@app.get("/api/google/status")
def google_status() -> dict:
    try:
        from jarvis.tools import google

        line = google.status()
        logged_in = line == "signed in"
        scopes = list(getattr(google, "_SCOPES", [])) if logged_in else []
        return {"logged_in": logged_in, "email": None, "scopes": scopes}
    except Exception:
        return {"logged_in": False, "email": None, "scopes": []}


@app.post("/api/google/login")
def google_login() -> dict:
    """Kick off Google OAuth. The flow opens a local browser consent window
    (blocking), so we run it in a background thread and report that it started
    rather than blocking the request. Returns {started, url?}."""
    import threading

    try:
        from jarvis.tools import google

        threading.Thread(target=google.login, daemon=True).start()
        return {"started": True, "url": None}
    except Exception:
        return {"started": False, "url": None}


# --------------------------------------------------------------------------- #
# Voice                                                                         #
# --------------------------------------------------------------------------- #


def _voice_snapshot() -> dict:
    """Read the daemon's HUD snapshot file; degrade to idle if absent/bad."""
    from jarvis.voice.hud import state_path

    snap = {"state": "idle", "amplitude": 0.0}
    try:
        p = state_path()
        if p.exists():
            raw = json.loads(p.read_text())
            snap = {
                "state": raw.get("state", "idle"),
                "amplitude": float(raw.get("amplitude", 0.0) or 0.0),
            }
    except Exception:
        pass
    return snap


@app.get("/api/voice/state")
async def voice_state(request: Request) -> StreamingResponse:
    """SSE stream of the HUD snapshot (~10/s) read from the daemon's state file."""
    import asyncio

    async def gen():
        while True:
            if await request.is_disconnected():
                break
            yield _sse(_voice_snapshot())
            await asyncio.sleep(0.1)

    return StreamingResponse(gen(), media_type="text/event-stream")


@app.post("/api/voice/listen")
def voice_listen() -> dict:
    """Ask the always-on voice agent (the sole mic owner) to do one listen.

    The backend MUST NOT open the mic itself — a second mic stream from this
    separate process segfaults PortAudio. We only bump the trigger file the
    voice agent watches."""
    from jarvis.voice import trigger

    trigger.request_listen()
    return {"ok": True, "delegated": True}


@app.post("/api/voice/dictate")
def voice_dictate() -> dict:
    """Dictation for the GUI chat mic: ask the voice agent (sole mic owner) to
    record+transcribe one utterance, and long-poll for the text. The backend
    never opens the mic itself."""
    import time as _t

    from jarvis.voice import trigger

    ts = trigger.request_dictate()
    deadline = _t.time() + 25.0
    while _t.time() < deadline:
        rts, text = trigger.read_dictation()
        if rts >= ts:
            return {"text": text}
        _t.sleep(0.2)
    return {"text": ""}  # nothing transcribed / no voice agent running


@app.get("/api/path/info")
def path_info(path: str) -> dict:
    """Whether a chat attachment path is a folder or a file (the webview can't
    stat the filesystem). Used to show a folder icon for folder attachments."""
    import os
    p = os.path.expanduser(path or "")
    try:
        return {"exists": os.path.exists(p), "is_dir": os.path.isdir(p),
                "name": os.path.basename(p.rstrip("/")) or p}
    except Exception:
        return {"exists": False, "is_dir": False, "name": os.path.basename(p)}


@app.get("/api/file")
def get_file(path: str):
    """Serve a local file (for chat attachment image previews). Localhost only."""
    from fastapi import HTTPException
    from fastapi.responses import FileResponse as _FR
    p = Path(path).expanduser()
    try:
        if not p.is_file():
            raise HTTPException(status_code=404, detail="not found")
    except PermissionError:
        raise HTTPException(status_code=403, detail="permission denied")
    return _FR(str(p))


@app.post("/api/voice/say")
def voice_say(body: dict) -> dict:
    text = (body or {}).get("text", "")
    try:
        from jarvis.voice.tts import TTS

        TTS().speak(text)
    except Exception:
        pass
    return {"ok": True}


def _speak_chat_path():
    from jarvis.config import HOME
    return HOME / "speak_chat.json"


def _speak_chat_enabled() -> bool:
    """Whether typed chat replies are also spoken aloud (default: on)."""
    import json
    try:
        return bool(json.loads(_speak_chat_path().read_text()).get("enabled", True))
    except Exception:
        return True  # default ON — the user asked for it to talk back


@app.get("/api/voice/speak-chat")
def voice_speak_chat_get() -> dict:
    return {"enabled": _speak_chat_enabled()}


@app.post("/api/voice/speak-chat")
def voice_speak_chat_set(body: dict) -> dict:
    import json
    enabled = bool((body or {}).get("enabled", True))
    try:
        p = _speak_chat_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps({"enabled": enabled}))
    except Exception:
        pass
    return {"enabled": enabled}
