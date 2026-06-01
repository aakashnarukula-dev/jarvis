from __future__ import annotations

import json

import pytest

from jarvis import config as config_mod
from jarvis.config import Config
from jarvis.curator import Curator, SkillUsage

_DAY = 86400.0
NOW = 1_700_000_000.0


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(config_mod, "HOME", tmp_path)
    return tmp_path


@pytest.fixture
def usage(home):
    return SkillUsage()


@pytest.fixture
def curator(home, usage):
    return Curator(Config(memory_db=home / "memory.db"), usage)


def test_record_use_increments_and_sets_ts(usage):
    usage.record_use("alpha", NOW)
    usage.record_use("alpha", NOW + 5)
    entry = usage.get("alpha")
    assert entry["use_count"] == 2
    assert entry["last_used_ts"] == NOW + 5


def test_record_view_and_patch_counters_independent(usage):
    usage.record_view("beta", NOW)
    usage.record_patch("beta", NOW)
    usage.record_patch("beta", NOW)
    entry = usage.get("beta")
    assert entry["view_count"] == 1
    assert entry["patch_count"] == 2
    assert entry["use_count"] == 0


def test_get_unknown_skill_returns_zeroed_entry(usage):
    assert usage.get("nope") == {
        "use_count": 0,
        "view_count": 0,
        "patch_count": 0,
        "last_used_ts": 0.0,
    }


def test_all_returns_every_tracked_skill(usage):
    usage.record_use("a", NOW)
    usage.record_view("b", NOW)
    assert set(usage.all()) == {"a", "b"}


def test_tolerates_missing_and_corrupt_file(home, usage):
    assert usage.all() == {}  # missing file
    usage._path.write_text("{ not json")
    assert usage.all() == {}  # corrupt file
    assert usage.get("x")["use_count"] == 0


def test_run_classifies_active_stale_archive(usage, curator):
    usage.record_use("fresh", NOW)
    usage.record_use("aging", NOW - 40 * _DAY)
    usage.record_use("ancient", NOW - 100 * _DAY)

    report = curator.run(NOW)
    assert report["active"] == ["fresh"]
    assert report["stale"] == ["aging"]
    assert report["archived"] == ["ancient"]


def test_boundaries_are_inclusive_on_lower_bound(usage, curator):
    usage.record_use("at_stale", NOW - 30 * _DAY)
    usage.record_use("at_archive", NOW - 90 * _DAY)
    report = curator.run(NOW)
    assert report["stale"] == ["at_stale"]
    assert report["archived"] == ["at_archive"]


def test_archived_names_written_to_archive_file(usage, curator):
    usage.record_use("ancient", NOW - 100 * _DAY)
    curator.run(NOW)
    archived = json.loads(curator.archive_path.read_text())
    assert archived == ["ancient"]


def test_archived_skill_not_removed_from_usage_store(usage, curator):
    usage.record_use("ancient", NOW - 100 * _DAY)
    curator.run(NOW)
    # recoverable: still present in the usage store, never deleted
    assert "ancient" in usage.all()
    assert usage.get("ancient")["use_count"] == 1


def test_backup_file_written_before_mutation(usage, curator):
    usage.record_use("fresh", NOW)
    usage.record_use("ancient", NOW - 100 * _DAY)
    curator.run(NOW)
    backup = curator._backup_path
    assert backup.exists()
    restored = json.loads(backup.read_text())
    assert set(restored) == {"fresh", "ancient"}


def test_archive_accumulates_across_runs(usage, curator):
    usage.record_use("first", NOW - 100 * _DAY)
    curator.run(NOW)
    usage.record_use("second", NOW - 100 * _DAY)
    curator.run(NOW)
    archived = json.loads(curator.archive_path.read_text())
    assert archived == ["first", "second"]


def test_no_archive_file_when_nothing_archived(usage, curator):
    usage.record_use("fresh", NOW)
    report = curator.run(NOW)
    assert report["archived"] == []
    assert not curator.archive_path.exists()
