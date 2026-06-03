from __future__ import annotations

import json
from datetime import datetime

from jarvis.commitments import Commitments
from jarvis.config import Config
from jarvis.daemon import ProactiveDaemon, parse_when


# --------------------------------------------------------------------------- #
# Fakes                                                                         #
# --------------------------------------------------------------------------- #


class FakeRouter:
    """Returns a fixed chat reply; records the hard flag and call count."""

    def __init__(self, content: str) -> None:
        self.content = content
        self.calls = 0
        self.last_hard = None

    def chat(self, messages, tools=None, hard=False):
        self.calls += 1
        self.last_hard = hard
        return {"content": self.content, "tool_calls": [], "model": "fake"}


class RecorderAgent:
    """Captures the exact prompt it was run with and echoes a canned reply."""

    def __init__(self, prompts, reply_for=None):
        self._prompts = prompts
        self._reply_for = reply_for or {}

    def run(self, prompt: str) -> str:
        self._prompts.append(prompt)
        for needle, reply in self._reply_for.items():
            if needle in prompt:
                return reply
        return f"ran: {prompt}"


def _config(tmp_path) -> Config:
    cfg = Config()
    cfg.HOME = tmp_path
    return cfg


def _write_schedule(tmp_path, jobs) -> str:
    path = tmp_path / "schedule.json"
    path.write_text(json.dumps({"jobs": jobs}), encoding="utf-8")
    return str(path)


# A fixed reference instant: Monday 2026-06-01 12:00:00 local.
_REF = datetime(2026, 6, 1, 12, 0, 0).timestamp()


# --------------------------------------------------------------------------- #
# Natural-language schedule parser                                             #
# --------------------------------------------------------------------------- #


def test_parse_relative_minutes():
    assert parse_when("in 30m", _REF) == _REF + 30 * 60


def test_parse_relative_hours_and_days():
    assert parse_when("in 2 hours", _REF) == _REF + 2 * 3600
    assert parse_when("in 3 days", _REF) == _REF + 3 * 86400


def test_parse_tomorrow_with_clock():
    got = datetime.fromtimestamp(parse_when("tomorrow 8am", _REF))
    assert (got.year, got.month, got.day) == (2026, 6, 2)
    assert (got.hour, got.minute) == (8, 0)


def test_parse_tomorrow_defaults_to_9am():
    got = datetime.fromtimestamp(parse_when("remind me tomorrow", _REF))
    assert (got.month, got.day, got.hour, got.minute) == (6, 2, 9, 0)


def test_parse_every_monday_9am_rolls_to_next_week():
    # _REF is itself a Monday at noon, so "monday 9am" must skip to next Monday.
    got = datetime.fromtimestamp(parse_when("every monday 9am", _REF))
    assert got.weekday() == 0
    assert (got.hour, got.minute) == (9, 0)
    assert got.timestamp() > _REF
    assert (got.month, got.day) == (6, 8)  # the following Monday


def test_parse_weekday_24h_clock():
    got = datetime.fromtimestamp(parse_when("friday at 14:30", _REF))
    assert got.weekday() == 4
    assert (got.hour, got.minute) == (14, 30)


def test_parse_bare_clock_rolls_past_to_tomorrow():
    # 9am is already past at the noon reference -> next day.
    got = datetime.fromtimestamp(parse_when("at 9am", _REF))
    assert (got.month, got.day, got.hour) == (6, 2, 9)


def test_parse_unknown_phrase_returns_none():
    assert parse_when("whenever you feel like it", _REF) is None
    assert parse_when("", _REF) is None


# --------------------------------------------------------------------------- #
# Daemon: NL `when` drives first-run, legacy interval still works              #
# --------------------------------------------------------------------------- #


def test_when_phrase_sets_first_run(tmp_path):
    prompts: list[str] = []
    schedule = _write_schedule(
        tmp_path, [{"name": "brief", "prompt": "go", "when": "in 30m"}]
    )
    daemon = ProactiveDaemon(
        build_agent=lambda **_: RecorderAgent(prompts),
        config=_config(tmp_path), schedule_path=schedule,
    )
    assert daemon.load(now_ts=_REF) == 1
    # not due before the 30-minute mark, due at/after it
    assert daemon.tick(_REF + 29 * 60) == []
    assert daemon.tick(_REF + 30 * 60) == ["brief"]
    assert prompts == ["go"]


def test_legacy_interval_jobs_still_load_and_fire(tmp_path):
    prompts: list[str] = []
    schedule = _write_schedule(
        tmp_path,
        [
            {"name": "secs", "every_seconds": 10, "prompt": "do A"},
            {"name": "day", "interval": "daily", "prompt": "do B"},
        ],
    )
    daemon = ProactiveDaemon(
        build_agent=lambda **_: RecorderAgent(prompts),
        config=_config(tmp_path), schedule_path=schedule,
    )
    assert daemon.load(now_ts=0.0) == 2
    assert set(daemon.tick(0.0)) == {"secs", "day"}
    assert set(prompts) == {"do A", "do B"}


def test_disabled_job_is_skipped(tmp_path):
    schedule = _write_schedule(
        tmp_path,
        [{"name": "off", "every_seconds": 5, "prompt": "x", "enabled": False}],
    )
    daemon = ProactiveDaemon(
        build_agent=lambda **_: RecorderAgent([]),
        config=_config(tmp_path), schedule_path=schedule,
    )
    assert daemon.load(now_ts=0.0) == 0
    assert daemon.tick(0.0) == []


# --------------------------------------------------------------------------- #
# Daemon: per-job overrides (model / skills passed to build_agent)            #
# --------------------------------------------------------------------------- #


def test_model_and_skills_overrides_passed_to_build_agent(tmp_path):
    captured = {}

    def build(model=None, skills=None):
        captured["model"] = model
        captured["skills"] = skills
        return RecorderAgent([])

    schedule = _write_schedule(
        tmp_path,
        [{"name": "j", "every_seconds": 5, "prompt": "p",
          "model": "gpt-4o", "skills": ["calendar", "weather"]}],
    )
    daemon = ProactiveDaemon(
        build_agent=build, config=_config(tmp_path), schedule_path=schedule
    )
    daemon.load(now_ts=0.0)
    daemon.tick(0.0)
    assert captured == {"model": "gpt-4o", "skills": ["calendar", "weather"]}


# --------------------------------------------------------------------------- #
# Daemon: pre-run script stdout injected into the prompt                      #
# --------------------------------------------------------------------------- #


def test_prerun_script_stdout_injected(tmp_path):
    prompts: list[str] = []
    schedule = _write_schedule(
        tmp_path,
        [{"name": "withscript", "every_seconds": 5, "prompt": "Use this:",
          "script": "echo HELLO_FROM_SCRIPT"}],
    )
    daemon = ProactiveDaemon(
        build_agent=lambda **_: RecorderAgent(prompts),
        config=_config(tmp_path), schedule_path=schedule,
    )
    daemon.load(now_ts=0.0)
    daemon.tick(0.0)
    assert len(prompts) == 1
    assert "Use this:" in prompts[0]
    assert "HELLO_FROM_SCRIPT" in prompts[0]


def test_broken_prerun_script_does_not_crash_job(tmp_path):
    prompts: list[str] = []
    schedule = _write_schedule(
        tmp_path,
        [{"name": "badscript", "every_seconds": 5, "prompt": "base",
          "script": "exit 7"}],
    )
    daemon = ProactiveDaemon(
        build_agent=lambda **_: RecorderAgent(prompts),
        config=_config(tmp_path), schedule_path=schedule,
    )
    daemon.load(now_ts=0.0)
    assert daemon.tick(0.0) == ["badscript"]  # still fires, job ran
    assert prompts and "base" in prompts[0]


# --------------------------------------------------------------------------- #
# Daemon: job chaining (context_from feeds prior output downstream)           #
# --------------------------------------------------------------------------- #


def test_chained_job_receives_prior_output(tmp_path):
    prompts: list[str] = []
    agent = RecorderAgent(prompts, reply_for={"weather please": "SUNNY 25C"})
    schedule = _write_schedule(
        tmp_path,
        [
            # consumer is listed FIRST to prove load() reorders by dependency
            {"name": "advise", "every_seconds": 5,
             "prompt": "What to wear?", "context_from": "weather"},
            {"name": "weather", "every_seconds": 5, "prompt": "weather please"},
        ],
    )
    daemon = ProactiveDaemon(
        build_agent=lambda **_: agent,
        config=_config(tmp_path), schedule_path=schedule,
    )
    daemon.load(now_ts=0.0)
    daemon.tick(0.0)

    advise_prompt = next(p for p in prompts if "What to wear?" in p)
    assert "SUNNY 25C" in advise_prompt
    assert "weather" in advise_prompt  # references upstream job by name


# --------------------------------------------------------------------------- #
# Daemon: delivery hook is invoked with the job's result                      #
# --------------------------------------------------------------------------- #


def test_delivery_hook_receives_result(tmp_path):
    delivered: list[tuple] = []
    schedule = _write_schedule(
        tmp_path,
        [{"name": "ping", "every_seconds": 5, "prompt": "hi",
          "deliver": "telegram"}],
    )
    daemon = ProactiveDaemon(
        build_agent=lambda **_: RecorderAgent([]),
        config=_config(tmp_path), schedule_path=schedule,
        deliver=lambda channel, name, result: delivered.append(
            (channel, name, result)
        ),
    )
    daemon.load(now_ts=0.0)
    daemon.tick(0.0)
    assert delivered == [("telegram", "ping", "ran: hi")]


def test_delivery_failure_does_not_crash_job(tmp_path):
    def boom(channel, name, result):
        raise RuntimeError("channel down")

    schedule = _write_schedule(
        tmp_path,
        [{"name": "ping", "every_seconds": 5, "prompt": "hi", "deliver": "x"}],
    )
    daemon = ProactiveDaemon(
        build_agent=lambda **_: RecorderAgent([]),
        config=_config(tmp_path), schedule_path=schedule, deliver=boom,
    )
    daemon.load(now_ts=0.0)
    assert daemon.tick(0.0) == ["ping"]
    log = (tmp_path / "proactive.log").read_text(encoding="utf-8")
    assert "DELIVER-ERROR" in log


def test_no_deliver_channel_means_no_delivery(tmp_path):
    delivered: list = []
    schedule = _write_schedule(
        tmp_path, [{"name": "j", "every_seconds": 5, "prompt": "hi"}]
    )
    daemon = ProactiveDaemon(
        build_agent=lambda **_: RecorderAgent([]),
        config=_config(tmp_path), schedule_path=schedule,
        deliver=lambda *a: delivered.append(a),
    )
    daemon.load(now_ts=0.0)
    daemon.tick(0.0)
    assert delivered == []


# --------------------------------------------------------------------------- #
# Commitments detector                                                         #
# --------------------------------------------------------------------------- #


def test_commitment_created_for_remind_me_tomorrow(tmp_path):
    path = tmp_path / "schedule.json"
    router = FakeRouter(json.dumps({
        "followup": True,
        "when": "tomorrow 9am",
        "action": "Check in about the interview",
    }))
    c = Commitments(router, schedule_path=str(path), clock=lambda: _REF)
    job = c.observe("I have an interview tomorrow, remind me to prep",
                    "Good luck! I'll remind you.")

    assert job is not None
    assert job["source"] == "commitment"
    assert job["prompt"] == "Check in about the interview"
    assert router.last_hard is False  # cheap pass

    data = json.loads(path.read_text(encoding="utf-8"))
    assert len(data["jobs"]) == 1
    assert data["jobs"][0]["commitment_key"] == job["commitment_key"]
    # the persisted job is daemon-loadable as a one-shot with a NL `when`
    assert data["jobs"][0]["when"] == "tomorrow 9am"
    assert data["jobs"][0]["every_seconds"] == 0


def test_no_commitment_for_trivial_chat(tmp_path):
    path = tmp_path / "schedule.json"
    router = FakeRouter(json.dumps({"followup": False}))
    c = Commitments(router, schedule_path=str(path), clock=lambda: _REF)
    job = c.observe("what's 2+2?", "4")
    assert job is None
    assert not path.exists()  # nothing written


def test_commitment_is_deduped(tmp_path):
    path = tmp_path / "schedule.json"
    router = FakeRouter(json.dumps({
        "followup": True, "when": "tomorrow 9am",
        "action": "Check in about the interview",
    }))
    c = Commitments(router, schedule_path=str(path), clock=lambda: _REF)

    first = c.observe("remind me about the interview tomorrow", "ok")
    second = c.observe("remind me about the interview tomorrow", "ok")  # repeat

    assert first is not None
    assert second is None  # idempotent: same action+day -> not re-added
    data = json.loads(path.read_text(encoding="utf-8"))
    assert len(data["jobs"]) == 1


def test_commitment_fails_soft_on_bad_json(tmp_path):
    path = tmp_path / "schedule.json"
    router = FakeRouter("not json at all, sorry")
    c = Commitments(router, schedule_path=str(path), clock=lambda: _REF)
    assert c.observe("remind me tomorrow", "ok") is None
    assert not path.exists()


def test_commitment_rejects_unparseable_when(tmp_path):
    path = tmp_path / "schedule.json"
    router = FakeRouter(json.dumps({
        "followup": True, "when": "someday maybe", "action": "do the thing",
    }))
    c = Commitments(router, schedule_path=str(path), clock=lambda: _REF)
    assert c.observe("do it someday", "sure") is None
    assert not path.exists()


def test_commitment_appends_to_existing_schedule(tmp_path):
    path = tmp_path / "schedule.json"
    path.write_text(json.dumps({"jobs": [
        {"name": "existing", "every_seconds": 60, "prompt": "x"}
    ]}), encoding="utf-8")
    router = FakeRouter(json.dumps({
        "followup": True, "when": "in 2 hours", "action": "ping me",
    }))
    c = Commitments(router, schedule_path=str(path), clock=lambda: _REF)
    job = c.observe("ping me in 2 hours", "will do")
    assert job is not None
    data = json.loads(path.read_text(encoding="utf-8"))
    names = {j["name"] for j in data["jobs"]}
    assert "existing" in names
    assert len(data["jobs"]) == 2


def test_persisted_commitment_is_loadable_by_daemon(tmp_path):
    """End-to-end: a detected commitment lands in schedule.json and the daemon
    loads + fires it as a one-shot at the right time."""
    path = tmp_path / "schedule.json"
    router = FakeRouter(json.dumps({
        "followup": True, "when": "in 30m", "action": "Follow up on the email",
    }))
    Commitments(router, schedule_path=str(path), clock=lambda: _REF).observe(
        "follow up on that email in 30 minutes", "ok"
    )

    prompts: list[str] = []
    daemon = ProactiveDaemon(
        build_agent=lambda **_: RecorderAgent(prompts),
        config=_config(tmp_path), schedule_path=str(path),
    )
    assert daemon.load(now_ts=_REF) == 1
    assert daemon.tick(_REF + 29 * 60) == []
    assert daemon.tick(_REF + 30 * 60)  # fires
    assert prompts == ["Follow up on the email"]
