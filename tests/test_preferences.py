from __future__ import annotations

import pytest

from jarvis.config import Config
from jarvis.preferences import Preferences


@pytest.fixture
def prefs(tmp_path):
    config = Config(cheap_model="fake", strong_model="fake",
                    memory_db=tmp_path / "mem.db")
    return Preferences(config)


def test_learn_then_decide_hit_above_threshold(prefs):
    prefs.learn("which test framework should I use", "pytest")

    answer, score = prefs.decide("what test framework should we use", threshold=0.5)
    assert answer == "pytest"
    assert score >= 0.5


def test_decide_miss_below_threshold_returns_none(prefs):
    prefs.learn("which test framework should I use", "pytest")

    answer, score = prefs.decide("what database engine do you prefer")
    assert answer is None
    assert score < 0.6


def test_decide_picks_best_of_several(prefs):
    prefs.learn("preferred python formatter", "black")
    prefs.learn("preferred python test framework", "pytest")

    answer, score = prefs.decide("preferred python test framework please",
                                 threshold=0.5)
    assert answer == "pytest"
    assert score >= 0.5


def test_learn_overwrites_existing_answer(prefs):
    prefs.learn("default branch name", "master")
    prefs.learn("default branch name", "main")

    answer, _ = prefs.decide("default branch name", threshold=0.6)
    assert answer == "main"


def test_decide_empty_question_returns_none(prefs):
    prefs.learn("anything", "value")
    answer, score = prefs.decide("   ")
    assert answer is None
    assert score == 0.0


def test_decide_with_no_learned_prefs(prefs):
    answer, score = prefs.decide("any question at all")
    assert answer is None
    assert score == 0.0


def test_threshold_boundary_inclusive(prefs):
    # identical question -> Jaccard 1.0, always a hit
    prefs.learn("exact match question", "yes")
    answer, score = prefs.decide("exact match question", threshold=1.0)
    assert answer == "yes"
    assert score == 1.0
