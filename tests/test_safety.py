from __future__ import annotations

import json

from jarvis.config import Config
from jarvis.safety import SafetyGate
from jarvis.types import Risk


def _config(tmp_path, **kw) -> Config:
    return Config(audit_log=tmp_path / "audit.jsonl", **kw)


def test_pre_filter_catches_rm_rf_root(tmp_path):
    gate = SafetyGate(_config(tmp_path))
    reason = gate.pre_filter("shell", {"command": "rm -rf /"})
    assert reason is not None
    assert "rm -rf /" in reason


def test_pre_filter_catches_drop_table(tmp_path):
    gate = SafetyGate(_config(tmp_path))
    reason = gate.pre_filter("shell", {"sql": "DROP TABLE users"})
    assert reason is not None
    assert "DROP TABLE" in reason


def test_pre_filter_allows_benign(tmp_path):
    gate = SafetyGate(_config(tmp_path))
    assert gate.pre_filter("shell", {"command": "ls"}) is None


def test_approve_denies_on_deny(tmp_path):
    gate = SafetyGate(_config(tmp_path))
    assert gate.approve("shell", {}, Risk.DENY) is False


def test_approve_allows_auto(tmp_path):
    gate = SafetyGate(_config(tmp_path))
    assert gate.approve("shell", {}, Risk.AUTO) is True


def test_approve_ask_respects_auto_approve(tmp_path):
    gate = SafetyGate(_config(tmp_path, auto_approve=True))
    assert gate.approve("shell", {}, Risk.ASK) is True


def test_approve_ask_uses_injected_prompt_yes(tmp_path):
    gate = SafetyGate(_config(tmp_path))
    assert gate.approve("shell", {}, Risk.ASK, prompt=lambda _: "y") is True


def test_approve_ask_uses_injected_prompt_no(tmp_path):
    gate = SafetyGate(_config(tmp_path))
    assert gate.approve("shell", {}, Risk.ASK, prompt=lambda _: "n") is False


def test_approve_ask_defaults_to_no(tmp_path):
    gate = SafetyGate(_config(tmp_path))
    assert gate.approve("shell", {}, Risk.ASK, prompt=lambda _: "") is False


def test_audit_writes_parseable_json_with_timestamp(tmp_path):
    gate = SafetyGate(_config(tmp_path))
    gate.audit({"tool": "shell", "decision": "auto"})
    lines = (tmp_path / "audit.jsonl").read_text().splitlines()
    assert len(lines) == 1
    record = json.loads(lines[0])
    assert "ts" in record
    assert record["tool"] == "shell"


def test_assess_escalates_outward_shell_to_ask(tmp_path):
    gate = SafetyGate(_config(tmp_path))
    assert gate.assess(None, "shell", {"command": "curl http://x"}) is Risk.ASK


def test_assess_deny_short_circuits(tmp_path):
    gate = SafetyGate(_config(tmp_path))
    assert gate.assess(None, "shell", {"command": "rm -rf /"}) is Risk.DENY
