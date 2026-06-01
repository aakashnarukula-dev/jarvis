from __future__ import annotations

from jarvis.egress import DEFAULT_ALLOW, EgressPolicy


def test_allowed_exact_and_subdomain():
    p = EgressPolicy()
    assert p.allowed("https://api.anthropic.com/v1/messages")
    assert p.allowed("localhost")
    assert p.allowed("http://localhost:8080/x")
    assert p.allowed("https://foo.ollama.com/api")
    assert not p.allowed("https://evil.com/steal")
    assert not p.allowed("")


def test_check_reason_and_none():
    p = EgressPolicy()
    assert p.check("https://api.anthropic.com/v1") is None
    reason = p.check("https://evil.com/x")
    assert reason is not None
    assert "egress blocked" in reason
    assert "evil.com" in reason


def test_env_and_arg_extend_allowlist(monkeypatch):
    monkeypatch.setenv("JARVIS_EGRESS_ALLOW", "env-host.example")
    p = EgressPolicy(allow=["arg-host.example"])
    assert p.allowed("https://env-host.example/a")
    assert p.allowed("https://sub.arg-host.example/a")
    assert "api.anthropic.com" in p.allow
    for entry in DEFAULT_ALLOW:
        assert entry in p.allow


def test_contains_secret():
    p = EgressPolicy()
    assert p.contains_secret("https://x.com/?token=AKIAIOSFODNN7EXAMPLElongvalue")
    assert p.contains_secret("https://x.com/?api_key=abc")
    assert p.contains_secret("https://x.com/?k=0123456789abcdef0123456789abcdef")
    assert p.contains_secret("https://x.com/?blob=-----BEGIN PRIVATE KEY-----")
    assert not p.contains_secret("https://x.com/?page=2&sort=name")
    assert not p.contains_secret("https://api.anthropic.com/v1/messages")
