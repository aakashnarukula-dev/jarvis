from __future__ import annotations

from jarvis.proactivity import QuietHours, Reminders, Scheduler, WatchFolder


# --- QuietHours ---------------------------------------------------------------

def test_quiet_hours_same_day_window():
    qh = QuietHours(9, 17)
    assert qh.active(8) is False
    assert qh.active(9) is True
    assert qh.active(16) is True
    assert qh.active(17) is False


def test_quiet_hours_midnight_wrap():
    qh = QuietHours(22, 7)
    for h in (22, 23, 0, 3, 6):
        assert qh.active(h) is True, h
    for h in (7, 8, 12, 21):
        assert qh.active(h) is False, h


def test_quiet_hours_disabled_when_unset():
    assert QuietHours().active(3) is False
    assert QuietHours(22, None).active(23) is False
    assert QuietHours(None, 7).active(3) is False


# --- WatchFolder --------------------------------------------------------------

def test_watch_folder_scan_lifecycle(tmp_path):
    wf = WatchFolder(tmp_path)

    a = tmp_path / "a.txt"
    b = tmp_path / "b.txt"
    a.write_text("one")
    b.write_text("two")

    first = wf.scan()
    assert set(first) == {str(a), str(b)}

    # unchanged -> nothing new
    assert wf.scan() == []

    # modify one file -> only it reappears (force distinct mtime/size)
    a.write_text("one-modified")
    import os
    os.utime(a, (a.stat().st_atime, a.stat().st_mtime + 5))
    assert wf.scan() == [str(a)]

    # stable again
    assert wf.scan() == []


def test_watch_folder_missing_dir_is_empty(tmp_path):
    wf = WatchFolder(tmp_path / "nope")
    assert wf.scan() == []


# --- Reminders ----------------------------------------------------------------

def test_reminders_returns_and_removes_only_due():
    r = Reminders()
    i1 = r.add("now", 100.0)
    i2 = r.add("later", 200.0)
    assert i1 != i2

    due = r.due(150.0)
    assert [x.message for x in due] == ["now"]
    assert due[0].id == i1

    # the due one is gone; the later one stays
    assert r.due(150.0) == []
    remaining = r.due(250.0)
    assert [x.message for x in remaining] == ["later"]


def test_reminders_due_sorted_by_time():
    r = Reminders()
    r.add("b", 20.0)
    r.add("a", 10.0)
    due = r.due(30.0)
    assert [x.message for x in due] == ["a", "b"]


# --- Scheduler ----------------------------------------------------------------

def test_scheduler_fires_at_first_run_then_after_interval():
    calls: list[float] = []
    s = Scheduler()
    s.add_job("job", interval_s=10.0, fn=lambda: calls.append(1), first_run_ts=100.0)

    assert s.tick(50.0) == []          # before first run
    assert s.tick(100.0) == ["job"]    # at first run
    assert s.tick(105.0) == []         # within interval
    assert s.tick(110.0) == ["job"]    # after interval
    assert len(calls) == 2


def test_scheduler_returns_all_fired_names():
    s = Scheduler()
    s.add_job("a", interval_s=5.0, fn=lambda: None, first_run_ts=0.0)
    s.add_job("b", interval_s=5.0, fn=lambda: None, first_run_ts=0.0)
    assert set(s.tick(0.0)) == {"a", "b"}


def test_scheduler_skips_missed_intervals_without_repeating():
    s = Scheduler()
    s.add_job("j", interval_s=10.0, fn=lambda: None, first_run_ts=0.0)
    # jump far past several intervals -> fires once this tick
    assert s.tick(35.0) == ["j"]
    assert s.tick(36.0) == []
    assert s.tick(40.0) == ["j"]
