from __future__ import annotations

import json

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
