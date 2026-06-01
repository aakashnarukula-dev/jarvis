from __future__ import annotations

import pytest

from jarvis.config import Config
from jarvis.memory import Memory
from jarvis.tools.session_search import SessionSearchTool
from jarvis.types import Risk


@pytest.fixture
def tool(tmp_path):
    mem = Memory(Config(memory_db=tmp_path / "memory.db"))
    mem.add_message("user", "lets talk about the fintech startup idea")
    mem.add_message("assistant", "the fintech payments market is crowded")
    mem.add_message("user", "i need a strong coffee this morning")
    mem.add_message("assistant", "coffee beans from ethiopia are great")
    mem.add_message("user", "back to fintech: what about compliance costs")
    return SessionSearchTool(mem)


def test_returns_fintech_and_excludes_coffee(tool):
    res = tool.run({"query": "fintech"})
    assert res.ok is True
    assert "fintech" in res.output.lower()
    assert "coffee" not in res.output.lower()
    # all three fintech turns present, newest first
    assert res.output.index("compliance costs") < res.output.index("payments market")


def test_output_is_role_content_lines(tool):
    res = tool.run({"query": "compliance costs"})
    assert res.ok is True
    assert "user: back to fintech: what about compliance costs" in res.output


def test_respects_k(tool):
    res = tool.run({"query": "fintech", "k": 1})
    assert res.ok is True
    assert len(res.output.splitlines()) == 1
    assert "compliance costs" in res.output  # newest match


def test_empty_query_returns_ok_no_matches(tool):
    res = tool.run({"query": "   "})
    assert res.ok is True
    assert res.output == "(no matches)"


def test_no_matches_returns_ok_no_matches(tool):
    res = tool.run({"query": "spaceflight"})
    assert res.ok is True
    assert res.output == "(no matches)"


def test_risk_is_auto(tool):
    assert tool.risk({"query": "fintech"}) == Risk.AUTO


def test_run_tolerates_errors(tmp_path):
    mem = Memory(Config(memory_db=tmp_path / "memory.db"))
    mem.db.close()  # force a failure on query
    tool = SessionSearchTool(mem)
    res = tool.run({"query": "fintech"})
    assert res.ok is False
    assert res.error
