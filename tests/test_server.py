"""Hermetic API-shape tests for the Jarvis Desktop FastAPI backend.

Every ``/api/*`` endpoint from docs/desktop-spec.md is hit and its JSON shape
asserted. Heavy/external bits (agent.run, the model router, mic/TTS, Keychain
writes, Google OAuth, network) are monkeypatched so the suite stays fast and
never touches the real machine state.
"""
from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

import jarvis.server as server


# --------------------------------------------------------------------------- #
# Fixtures                                                                      #
# --------------------------------------------------------------------------- #


class _FakeAgent:
    """Stand-in for jarvis.app.build_agent()'s Agent: just a run() + router."""

    def __init__(self) -> None:
        self.on_event = None
        self.router = object()

    def run(self, text: str) -> str:
        # emit a tool event so the chat stream's tool path is exercised
        if self.on_event:
            self.on_event({"type": "tool_call", "name": "shell", "args": {"cmd": "ls"}})
        return f"reply to: {text}"


@pytest.fixture
def client(tmp_path, monkeypatch):
    # redirect all on-disk state into tmp so tests never touch ~/.jarvis
    monkeypatch.setattr(server, "HOME", tmp_path, raising=True)
    monkeypatch.setattr(server, "_TOOL_STATE_PATH", tmp_path / "tool_state.json")
    monkeypatch.setattr(server, "_MCP_STATE_PATH", tmp_path / "mcp_state.json")
    monkeypatch.setattr(server, "_MODEL_OVERRIDE_PATH", tmp_path / "models.json")
    monkeypatch.setattr(server, "_SCHEDULE_PATH", tmp_path / "schedule.json")

    # never build the real heavy agent
    monkeypatch.setattr(server, "_agent", lambda: _FakeAgent())
    monkeypatch.setattr(server, "_AGENT", None)
    monkeypatch.setattr(server, "_CONFIG", None)

    return TestClient(server.app)


# --------------------------------------------------------------------------- #
# Health / status                                                              #
# --------------------------------------------------------------------------- #


def test_health_shape(client):
    body = client.get("/api/health").json()
    assert body["ok"] is True
    assert {"version", "model_cheap", "model_strong"} <= set(body)


def test_status_shape(client):
    body = client.get("/api/status").json()
    for key in ("uptime_s", "cost_usd", "tokens_in", "tokens_out",
                "tool_calls", "model", "session_id"):
        assert key in body
    assert isinstance(body["tokens_in"], int)
    assert isinstance(body["uptime_s"], (int, float))


# --------------------------------------------------------------------------- #
# Chat (SSE)                                                                    #
# --------------------------------------------------------------------------- #


def _parse_sse(text: str) -> list[dict]:
    events = []
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("data:"):
            events.append(json.loads(line[len("data:"):].strip()))
    return events


def test_chat_streams_token_and_done(client):
    resp = client.post("/api/chat", json={"text": "hello"})
    assert resp.status_code == 200
    assert "text/event-stream" in resp.headers["content-type"]
    events = _parse_sse(resp.text)
    kinds = [e["type"] for e in events]
    assert "token" in kinds
    assert kinds[-1] == "done"
    done = events[-1]
    assert done["reply"] == "reply to: hello"
    # the tool event emitted by the fake agent surfaces in the stream
    tool_events = [e for e in events if e["type"] == "tool"]
    assert tool_events and tool_events[0]["name"] == "shell"


def test_chat_empty_text_still_done(client):
    resp = client.post("/api/chat", json={"text": ""})
    events = _parse_sse(resp.text)
    assert events[-1] == {"type": "done", "reply": ""}


# --------------------------------------------------------------------------- #
# Skills                                                                        #
# --------------------------------------------------------------------------- #


def test_skills_list_shape(client, monkeypatch):
    class _SM:
        def __init__(self, cfg):
            pass

        def all(self):
            return [{"name": "deploy", "description": "ship it", "code": "x=1"}]

    monkeypatch.setattr("jarvis.skills.SkillManager", _SM)
    rows = client.get("/api/skills").json()
    assert isinstance(rows, list)
    r = rows[0]
    for key in ("name", "description", "uses", "successes", "failures",
                "success_rate", "created_at", "last_used_at", "improved_count"):
        assert key in r
    assert r["name"] == "deploy"


def test_skills_list_empty_ok(client, monkeypatch):
    class _SM:
        def __init__(self, cfg):
            pass

        def all(self):
            return []

    monkeypatch.setattr("jarvis.skills.SkillManager", _SM)
    assert client.get("/api/skills").json() == []


def test_skill_detail_shape(client, monkeypatch):
    class _SM:
        def __init__(self, cfg):
            pass

        def all(self):
            return [{"name": "deploy", "description": "ship it", "code": "x=1"}]

    class _Lib:
        def __init__(self, cfg):
            pass

        def get(self, name):
            return {"name": name, "description": "ship it", "code": "step1\nstep2"}

    monkeypatch.setattr("jarvis.skills.SkillManager", _SM)
    monkeypatch.setattr("jarvis.learning.SkillLibrary", _Lib)
    body = client.get("/api/skills/deploy").json()
    assert body["name"] == "deploy"
    assert body["steps"] == "step1\nstep2"
    assert isinstance(body["timeline"], list)


def test_skill_detail_missing_ok(client, monkeypatch):
    class _SM:
        def __init__(self, cfg):
            pass

        def all(self):
            return []

    monkeypatch.setattr("jarvis.skills.SkillManager", _SM)
    body = client.get("/api/skills/nope").json()
    assert body["name"] == "nope"
    assert "timeline" in body and "steps" in body


# --------------------------------------------------------------------------- #
# Memory                                                                        #
# --------------------------------------------------------------------------- #


def test_memory_shape(client):
    body = client.get("/api/memory").json()
    assert set(body) == {"facts", "sessions", "user_card"}
    assert isinstance(body["facts"], list)
    assert isinstance(body["sessions"], list)
    assert isinstance(body["user_card"], dict)


def test_memory_query_param_ok(client):
    body = client.get("/api/memory", params={"q": "x", "kind": "fact"}).json()
    assert isinstance(body["facts"], list)


# --------------------------------------------------------------------------- #
# Tools                                                                         #
# --------------------------------------------------------------------------- #


class _FakeTool:
    def __init__(self, name, desc=""):
        self.name = name
        self.description = desc

    def risk(self, args):
        from jarvis.types import Risk

        return Risk.AUTO


class _FakeBus:
    def all(self):
        return [_FakeTool("shell", "run a command"),
                _FakeTool("gmail_search", "search gmail")]


@pytest.fixture
def tools_client(client, monkeypatch):
    monkeypatch.setattr("jarvis.app.default_bus", lambda cfg: _FakeBus())
    return client


def test_tools_list_shape(tools_client):
    rows = tools_client.get("/api/tools").json()
    assert isinstance(rows, list) and rows
    r = rows[0]
    for key in ("name", "category", "risk", "enabled", "description"):
        assert key in r
    assert all(isinstance(x["enabled"], bool) for x in rows)


def test_tool_toggle_persists(tools_client):
    first = tools_client.post("/api/tools/shell/toggle").json()
    assert first == {"name": "shell", "enabled": False}
    second = tools_client.post("/api/tools/shell/toggle").json()
    assert second == {"name": "shell", "enabled": True}
    # toggled state reflected in the list
    rows = tools_client.get("/api/tools").json()
    shell = next(r for r in rows if r["name"] == "shell")
    assert shell["enabled"] is True


def test_tools_empty_bus_ok(client, monkeypatch):
    class _Empty:
        def all(self):
            return []

    monkeypatch.setattr("jarvis.app.default_bus", lambda cfg: _Empty())
    assert client.get("/api/tools").json() == []


# --------------------------------------------------------------------------- #
# MCP                                                                           #
# --------------------------------------------------------------------------- #


def test_mcp_empty_ok(client, monkeypatch):
    monkeypatch.setattr("jarvis.mcp._load_config", lambda p: {})
    body = client.get("/api/mcp").json()
    assert body == {"servers": []}


def test_mcp_lists_servers(client, monkeypatch):
    monkeypatch.setattr("jarvis.mcp._load_config",
                        lambda p: {"fs": {"command": "x"}})
    monkeypatch.setattr("jarvis.mcp._list_tools",
                        lambda spec: [type("T", (), {"name": "read"})()])
    body = client.get("/api/mcp").json()
    assert body["servers"][0]["name"] == "fs"
    assert body["servers"][0]["tools"] == ["read"]


def test_mcp_toggle(client):
    out = client.post("/api/mcp/fs/toggle").json()
    assert out == {"name": "fs", "enabled": False}


# --------------------------------------------------------------------------- #
# Messaging                                                                     #
# --------------------------------------------------------------------------- #


def test_messaging_channels_shape(client):
    rows = client.get("/api/messaging/channels").json()
    ids = {r["id"] for r in rows}
    assert ids == {"whatsapp", "telegram"}
    for r in rows:
        assert set(r) == {"id", "connected", "label"}
        assert isinstance(r["connected"], bool)


def test_messaging_threads_empty_ok(client, monkeypatch):
    class _Store:
        def allowed(self):
            return []

    monkeypatch.setattr("jarvis.contacts.ContactStore", _Store)
    assert client.get("/api/messaging/threads",
                      params={"channel": "telegram"}).json() == []


def test_messaging_send_and_read_roundtrip(client):
    send = client.post("/api/messaging/send",
                       json={"channel": "whatsapp", "thread": "Bob", "text": "hi"})
    assert send.json() == {"ok": True}
    msgs = client.get("/api/messaging/messages",
                      params={"channel": "whatsapp", "thread": "Bob"}).json()
    assert msgs and msgs[0]["text"] == "hi"
    assert msgs[0]["mine"] is True
    for key in ("from", "text", "ts", "mine"):
        assert key in msgs[0]


def test_messaging_messages_unknown_thread_ok(client):
    assert client.get("/api/messaging/messages",
                      params={"channel": "x", "thread": "y"}).json() == []


# --------------------------------------------------------------------------- #
# Contacts                                                                      #
# --------------------------------------------------------------------------- #


def test_contacts_shape(client, monkeypatch):
    monkeypatch.setattr("jarvis.contacts.google_contacts",
                        lambda q=None: [{"name": "Ada", "phone": "+1", "email": "a@x"}])

    class _Store:
        def allowed(self):
            return [{"name": "Bob", "phone": "+2"}]

    monkeypatch.setattr("jarvis.contacts.ContactStore", _Store)
    rows = client.get("/api/contacts").json()
    names = {r["name"] for r in rows}
    assert "Ada" in names and "Bob" in names
    ada = next(r for r in rows if r["name"] == "Ada")
    assert ada["phones"] == ["+1"] and ada["emails"] == ["a@x"]


def test_contacts_empty_ok(client, monkeypatch):
    monkeypatch.setattr("jarvis.contacts.google_contacts", lambda q=None: [])

    class _Store:
        def allowed(self):
            return []

    monkeypatch.setattr("jarvis.contacts.ContactStore", _Store)
    assert client.get("/api/contacts").json() == []


# --------------------------------------------------------------------------- #
# Schedule                                                                      #
# --------------------------------------------------------------------------- #


def test_schedule_crud(client):
    assert client.get("/api/schedule").json() == []

    created = client.post("/api/schedule",
                          json={"name": "morning", "cron": "daily",
                                "prompt": "summarize inbox"}).json()
    for key in ("id", "name", "cron", "next_run", "enabled"):
        assert key in created
    assert created["enabled"] is True
    job_id = created["id"]

    listed = client.get("/api/schedule").json()
    assert any(j["id"] == job_id for j in listed)

    toggled = client.post(f"/api/schedule/{job_id}/toggle").json()
    assert toggled == {"id": job_id, "enabled": False}

    deleted = client.delete(f"/api/schedule/{job_id}").json()
    assert deleted == {"ok": True}
    assert client.get("/api/schedule").json() == []


# --------------------------------------------------------------------------- #
# Models                                                                        #
# --------------------------------------------------------------------------- #


def test_models_get_shape(client):
    body = client.get("/api/models").json()
    for key in ("cheap", "strong", "providers", "routing"):
        assert key in body
    assert isinstance(body["providers"], list)
    assert all({"name", "models"} <= set(p) for p in body["providers"])
    assert isinstance(body["routing"], dict)


def test_models_set_persists(client):
    out = client.post("/api/models", json={"cheap": "m-cheap", "strong": "m-strong"})
    assert out.json() == {"ok": True}
    body = client.get("/api/models").json()
    assert body["cheap"] == "m-cheap"
    assert body["strong"] == "m-strong"


@pytest.fixture
def no_keys(monkeypatch, tmp_path):
    """Isolate the catalog key-presence resolution: no proprietary keys in env,
    and an empty Keychain names index so nothing leaks from the real machine."""
    import jarvis.secrets as secrets_mod

    for env in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GEMINI_API_KEY",
                "XAI_API_KEY", "DEEPSEEK_API_KEY", "MISTRAL_API_KEY",
                "OLLAMA_API_KEY"):
        monkeypatch.delenv(env, raising=False)
    monkeypatch.setattr(secrets_mod.config, "HOME", tmp_path, raising=True)


def test_models_get_includes_catalog_with_key_status(client, no_keys):
    body = client.get("/api/models").json()
    assert "catalog" in body and isinstance(body["catalog"], list)
    assert "keys" in body and isinstance(body["keys"], dict)
    cat = body["catalog"]
    # every entry carries the picker fields + a live key_present flag
    fields = {"id", "label", "provider", "key_env", "local", "note", "key_present"}
    assert all(fields <= set(e) for e in cat)
    by_id = {e["id"]: e for e in cat}
    # local Ollama needs no key -> always present; proprietary w/o key -> absent
    assert by_id["ollama_chat/llama3.2"]["key_present"] is True
    assert by_id["gemini/gemini-2.5-flash"]["key_present"] is False
    assert body["keys"]["GEMINI_API_KEY"] is False


def test_models_set_keyless_proprietary_returns_needs_key(client, no_keys):
    out = client.post("/api/models", json={"strong": "gemini/gemini-2.5-flash"})
    assert out.status_code == 200
    assert out.json() == {
        "ok": False,
        "needs_key": "GEMINI_API_KEY",
        "provider": "Google Gemini",
        "model": "gemini/gemini-2.5-flash",
    }
    # the gated model must NOT have been applied
    assert client.get("/api/models").json()["strong"] != "gemini/gemini-2.5-flash"


def test_models_set_ollama_local_switches_without_key(client, no_keys):
    out = client.post("/api/models", json={"cheap": "ollama_chat/qwen2.5"})
    assert out.json() == {"ok": True}
    assert client.get("/api/models").json()["cheap"] == "ollama_chat/qwen2.5"


def test_models_set_applies_after_key_present(client, no_keys, monkeypatch):
    # with the key present in env, the proprietary model switches cleanly
    monkeypatch.setenv("GEMINI_API_KEY", "sk-test")
    out = client.post("/api/models", json={"strong": "gemini/gemini-2.5-flash"})
    assert out.json() == {"ok": True}
    assert client.get("/api/models").json()["strong"] == "gemini/gemini-2.5-flash"


# --------------------------------------------------------------------------- #
# Cost                                                                          #
# --------------------------------------------------------------------------- #


def test_cost_shape(client):
    body = client.get("/api/cost").json()
    assert set(body) == {"today_usd", "total_usd", "by_model"}
    assert isinstance(body["by_model"], dict)


# --------------------------------------------------------------------------- #
# Secrets — names only, values NEVER returned                                  #
# --------------------------------------------------------------------------- #


class _FakeStore:
    _data: dict[str, str] = {}

    def list_names(self):
        return sorted(self._data)

    def set(self, name, value):
        self._data[name] = value

    def delete(self, name):
        self._data.pop(name, None)


@pytest.fixture
def secrets_client(client, monkeypatch):
    _FakeStore._data = {}
    monkeypatch.setattr("jarvis.secrets.SecretStore", _FakeStore)
    return client


def test_secrets_list_names_only(secrets_client):
    _FakeStore._data = {"ANTHROPIC_API_KEY": "sk-super-secret"}
    resp = secrets_client.get("/api/secrets")
    assert resp.json() == {"names": ["ANTHROPIC_API_KEY"]}
    assert "sk-super-secret" not in resp.text


def test_secrets_set_never_echoes_value(secrets_client):
    resp = secrets_client.post("/api/secrets",
                               json={"name": "TOKEN", "value": "top-secret"})
    assert resp.json() == {"ok": True}
    assert "top-secret" not in resp.text
    # value is stored but only the name is ever listed
    assert secrets_client.get("/api/secrets").json() == {"names": ["TOKEN"]}


def test_secrets_delete(secrets_client):
    _FakeStore._data = {"TOKEN": "x"}
    assert secrets_client.delete("/api/secrets/TOKEN").json() == {"ok": True}
    assert secrets_client.get("/api/secrets").json() == {"names": []}


def test_secrets_set_missing_name(secrets_client):
    assert secrets_client.post("/api/secrets", json={"value": "x"}).json() == {"ok": False}


# --------------------------------------------------------------------------- #
# Google                                                                        #
# --------------------------------------------------------------------------- #


def test_google_status_shape(client, monkeypatch):
    monkeypatch.setattr("jarvis.tools.google.status", lambda: "signed in")
    body = client.get("/api/google/status").json()
    assert body["logged_in"] is True
    assert isinstance(body["scopes"], list) and body["scopes"]


def test_google_status_not_configured(client, monkeypatch):
    monkeypatch.setattr("jarvis.tools.google.status",
                        lambda: "not configured (no OAuth client credentials)")
    body = client.get("/api/google/status").json()
    assert body["logged_in"] is False
    assert body["scopes"] == []


def test_google_login_starts_in_background(client, monkeypatch):
    called = {"n": 0}

    def _login():
        called["n"] += 1
        return "ok"

    monkeypatch.setattr("jarvis.tools.google.login", _login)
    body = client.post("/api/google/login").json()
    assert body["started"] is True


# --------------------------------------------------------------------------- #
# Voice                                                                         #
# --------------------------------------------------------------------------- #


def test_voice_snapshot_reads_state_file(monkeypatch, tmp_path):
    """Each SSE frame is built from this snapshot helper (tested directly to
    avoid hanging on the infinite stream under the sync TestClient)."""
    state_file = tmp_path / "hud.json"
    state_file.write_text(json.dumps({"state": "listening", "amplitude": 0.5}))
    monkeypatch.setattr("jarvis.voice.hud.state_path", lambda: state_file)
    snap = server._voice_snapshot()
    assert snap == {"state": "listening", "amplitude": 0.5}


def test_voice_snapshot_missing_file_idle(monkeypatch, tmp_path):
    monkeypatch.setattr("jarvis.voice.hud.state_path", lambda: tmp_path / "nope.json")
    assert server._voice_snapshot() == {"state": "idle", "amplitude": 0.0}


def test_voice_state_route_registered_as_sse():
    """The /api/voice/state route exists and serves an infinite SSE stream; its
    per-frame content is asserted via _voice_snapshot above. We don't consume the
    body here because an unbounded stream would block the sync TestClient."""
    paths = {getattr(r, "path", "") for r in server.app.routes}
    assert "/api/voice/state" in paths


def test_voice_listen(client, monkeypatch):
    # the backend must NOT open the mic itself (that segfaults PortAudio when the
    # always-on voice agent owns it) — it only bumps the trigger the agent watches
    from jarvis.voice import trigger

    before = trigger.read_marker()
    resp = client.post("/api/voice/listen").json()
    assert resp["ok"] is True and resp["delegated"] is True
    assert trigger.read_marker() > before  # trigger file was bumped


def test_voice_say(client, monkeypatch):
    spoken = {}

    class _TTS:
        def speak(self, text):
            spoken["text"] = text
            return True

    monkeypatch.setattr("jarvis.voice.tts.TTS", _TTS)
    assert client.post("/api/voice/say", json={"text": "hi"}).json() == {"ok": True}
    assert spoken["text"] == "hi"
