from __future__ import annotations

import pytest

from jarvis.config import Config
from jarvis.preferences import Preferences
from jarvis.tools.clarify import ClarifyTool
from jarvis.types import Risk


@pytest.fixture
def prefs(tmp_path):
    config = Config(cheap_model="fake", strong_model="fake",
                    memory_db=tmp_path / "mem.db")
    return Preferences(config)


def _boom(_question: str) -> str:
    raise AssertionError("prompt should not be called when a preference is learned")


def test_learned_pref_answers_silently_without_prompting(prefs):
    prefs.learn("which language should I use for the frontend", "vanilla js")
    tool = ClarifyTool(prefs, prompt=_boom)

    result = tool.run({"question": "what language should we use for the frontend"})

    assert result.ok
    assert result.output == "vanilla js"
    assert result.meta["source"] == "learned"
    assert result.meta["confidence"] >= 0.6


def test_no_pref_asks_via_prompt_and_learns(prefs):
    tool = ClarifyTool(prefs, prompt=lambda q: "  vanilla js  ")

    result = tool.run({"question": "what language should we use for the frontend"})

    assert result.ok
    assert result.output == "vanilla js"
    assert result.meta == {"source": "asked"}

    answer, score = prefs.decide("what language should we use for the frontend")
    assert answer == "vanilla js"
    assert score >= 0.6


def test_no_pref_headless_returns_default_signal(prefs):
    tool = ClarifyTool(prefs, prompt=None)

    result = tool.run({"question": "where should I save the output file"})

    assert result.ok
    assert result.output.startswith("NO_PREFERENCE:")
    assert result.meta == {"source": "default"}


def test_risk_is_auto(prefs):
    tool = ClarifyTool(prefs)
    assert tool.name == "clarify"
    assert tool.risk({"question": "anything"}) is Risk.AUTO
