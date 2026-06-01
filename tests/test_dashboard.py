from __future__ import annotations

import json
import sys
import types

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from jarvis.config import Config
from jarvis.dashboard import create_app


def _client(tmp_path) -> TestClient:
    log = tmp_path / "audit.jsonl"
    log.write_text(
        json.dumps({"ts": "2026-06-01T10:00:00", "tool": "shell",
                    "decision": "auto", "risk": "AUTO"}) + "\n"
        + json.dumps({"ts": "2026-06-01T10:00:01", "tool": "write_file",
                      "decision": "approved", "risk": "ASK"}) + "\n",
        encoding="utf-8",
    )
    config = Config(
        cheap_model="cheap-x", strong_model="strong-y",
        audit_log=log, workspace=tmp_path, auto_approve=True,
    )
    return TestClient(create_app(config))


def test_create_app_returns_fastapi(tmp_path):
    config = Config(audit_log=tmp_path / "audit.jsonl")
    assert isinstance(create_app(config), FastAPI)


def test_status_returns_model_names(tmp_path):
    resp = _client(tmp_path).get("/api/status")
    assert resp.status_code == 200
    body = resp.json()
    assert body["cheap_model"] == "cheap-x"
    assert body["strong_model"] == "strong-y"
    assert body["auto_approve"] is True
    assert body["workspace"] == str(tmp_path)
    assert body["audit_log"].endswith("audit.jsonl")


def test_audit_returns_records_newest_first(tmp_path):
    resp = _client(tmp_path).get("/api/audit")
    assert resp.status_code == 200
    records = resp.json()
    assert len(records) == 2
    assert records[0]["tool"] == "write_file"
    assert records[1]["tool"] == "shell"


def test_audit_empty_when_missing(tmp_path):
    config = Config(audit_log=tmp_path / "nope.jsonl")
    resp = TestClient(create_app(config)).get("/api/audit")
    assert resp.status_code == 200
    assert resp.json() == []


def test_cost_placeholder(tmp_path):
    config = Config(audit_log=tmp_path / "audit.jsonl")
    resp = TestClient(create_app(config)).get("/api/cost")
    assert resp.status_code == 200
    body = resp.json()
    assert body["total_usd"] == 0.0
    assert "router meter" in body["note"]


def test_index_serves_html_page(tmp_path):
    resp = _client(tmp_path).get("/")
    assert resp.status_code == 200
    assert "text/html" in resp.headers["content-type"]
    assert "Jarvis Glass Cockpit" in resp.text


# --- contacts -------------------------------------------------------------

_STORE: list[dict] = []


class _FakeStore:
    def __init__(self, path=None):
        pass

    def allowed(self):
        return list(_STORE)

    def add(self, name, phone=None):
        if not any(c["name"] == name for c in _STORE):
            _STORE.append({"name": name, "phone": phone})

    def remove(self, name):
        _STORE[:] = [c for c in _STORE if c["name"] != name]

    def is_allowed(self, name):
        return any(c["name"] == name for c in _STORE)


def _fake_google(query=None, limit=200):
    return [{"name": "Ada", "phone": "+1999", "email": "ada@x.com"}]


@pytest.fixture
def contacts_env(tmp_path, monkeypatch):
    _STORE.clear()
    module = types.ModuleType("jarvis.contacts")
    module.ContactStore = _FakeStore
    module.google_contacts = _fake_google
    monkeypatch.setitem(sys.modules, "jarvis.contacts", module)
    return _client(tmp_path)


def test_contacts_page_serves_html(contacts_env):
    resp = contacts_env.get("/contacts")
    assert resp.status_code == 200
    assert "text/html" in resp.headers["content-type"]
    assert "Contacts" in resp.text
    assert "WhatsApp" in resp.text


def test_api_contacts_returns_allow_and_google(contacts_env):
    resp = contacts_env.get("/api/contacts")
    assert resp.status_code == 200
    body = resp.json()
    assert body["allow"] == []
    assert body["google"] == [{"name": "Ada", "phone": "+1999", "email": "ada@x.com"}]


def test_api_contacts_add_then_remove(contacts_env):
    add = contacts_env.post("/api/contacts/add", json={"name": "Bob", "phone": "+1222"})
    assert add.status_code == 200
    assert add.json()["ok"] is True
    assert {"name": "Bob", "phone": "+1222"} in add.json()["allow"]

    listed = contacts_env.get("/api/contacts").json()
    assert any(c["name"] == "Bob" for c in listed["allow"])

    rm = contacts_env.post("/api/contacts/remove", json={"name": "Bob"})
    assert rm.status_code == 200
    assert rm.json()["ok"] is True
    assert all(c["name"] != "Bob" for c in rm.json()["allow"])


def test_api_contacts_google_failure_is_swallowed(tmp_path, monkeypatch):
    _STORE.clear()
    module = types.ModuleType("jarvis.contacts")
    module.ContactStore = _FakeStore

    def _boom(query=None, limit=200):
        raise RuntimeError("google down")

    module.google_contacts = _boom
    monkeypatch.setitem(sys.modules, "jarvis.contacts", module)

    resp = _client(tmp_path).get("/api/contacts")
    assert resp.status_code == 200
    assert resp.json()["google"] == []
