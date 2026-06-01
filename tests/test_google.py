from __future__ import annotations

import pytest

from jarvis.tools import google
from jarvis.tools.google import (
    NOT_CONFIGURED,
    CalendarCreateTool,
    CalendarListTool,
    GmailSearchTool,
    GmailSendTool,
)
from jarvis.types import Risk

_AUTO_TOOLS = [
    (GmailSearchTool, {"query": "x"}),
    (CalendarListTool, {}),
]
_ASK_TOOLS = [
    (GmailSendTool, {"to": "a@b.com", "subject": "s", "body": "b"}),
    (CalendarCreateTool, {"title": "t", "start": "2026-06-01T15:00:00-07:00"}),
]
_ALL_TOOLS = _AUTO_TOOLS + _ASK_TOOLS


@pytest.mark.parametrize("cls,args", _AUTO_TOOLS)
def test_read_tools_are_auto(cls, args):
    assert cls().risk(args) is Risk.AUTO


@pytest.mark.parametrize("cls,args", _ASK_TOOLS)
def test_outward_tools_are_ask(cls, args):
    assert cls().risk(args) is Risk.ASK


@pytest.mark.parametrize("cls,args", _ALL_TOOLS)
def test_degrades_gracefully_without_google_libs(monkeypatch, cls, args):
    """With the google libs absent, every tool returns a helpful error, not a raise."""

    def _missing(*_a, **_k):
        raise ImportError("No module named 'googleapiclient'")

    monkeypatch.setattr(google, "_service", _missing)

    res = cls().run(args)
    assert res.ok is False
    assert res.error == NOT_CONFIGURED


@pytest.mark.parametrize("cls,args", _ALL_TOOLS)
def test_degrades_gracefully_without_credentials(monkeypatch, cls, args):
    """With libs present but no creds file, tools still degrade cleanly."""

    def _no_creds(*_a, **_k):
        raise FileNotFoundError(NOT_CONFIGURED)

    monkeypatch.setattr(google, "_service", _no_creds)

    res = cls().run(args)
    assert res.ok is False
    assert res.error == NOT_CONFIGURED


def test_fast_path_rationale_documented():
    assert "Tier 0" in google.FAST_PATH_RATIONALE
    assert "browser" in google.FAST_PATH_RATIONALE.lower()
