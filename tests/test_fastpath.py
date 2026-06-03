from __future__ import annotations

from jarvis.fastpath import (
    LoopGuard,
    MacroCache,
    ToolTier,
    choose_tier,
    match_command,
    tier_for,
)


def test_fastpath_open_and_close_apps_skip_the_llm():
    assert match_command("open Photoshop") == ("tool", ("open_app", {"app": "Photoshop"}))
    assert match_command("close Photoshop") == ("tool", ("close_app", {"app": "Photoshop"}))
    assert match_command("quit Safari") == ("tool", ("close_app", {"app": "Safari"}))
    # a non-trivial / compound request falls through to the LLM (returns None)
    assert match_command("close Photoshop and email me the file") is None


def test_tier_for_local():
    for n in ("read_file", "write_file", "edit_file", "list_dir",
              "shell", "run_python"):
        assert tier_for(n) == ToolTier.LOCAL


def test_tier_for_api():
    assert tier_for("gmail") == ToolTier.API
    assert tier_for("calendar") == ToolTier.API
    assert tier_for("weather_api") == ToolTier.API
    assert tier_for("deeplink") == ToolTier.API
    assert tier_for("open_url") == ToolTier.API


def test_tier_for_dom():
    assert tier_for("browser") == ToolTier.DOM
    assert tier_for("playwright") == ToolTier.DOM


def test_tier_for_pixel():
    assert tier_for("computer_use") == ToolTier.PIXEL
    assert tier_for("click") == ToolTier.PIXEL
    assert tier_for("screenshot") == ToolTier.PIXEL


def test_tier_for_default_local():
    assert tier_for("something_unknown") == ToolTier.LOCAL


def test_tier_ordering():
    assert ToolTier.API < ToolTier.LOCAL < ToolTier.DOM < ToolTier.PIXEL


def test_loop_guard_repeat():
    g = LoopGuard(max_repeats=2, max_steps=25)
    assert g.check("read_file", {"path": "/a"}) is False  # 1st
    assert g.check("read_file", {"path": "/a"}) is False  # 2nd
    assert g.check("read_file", {"path": "/a"}) is True   # 3rd > max_repeats


def test_loop_guard_args_order_independent():
    g = LoopGuard(max_repeats=2)
    assert g.check("t", {"a": 1, "b": 2}) is False
    assert g.check("t", {"b": 2, "a": 1}) is False
    assert g.check("t", {"a": 1, "b": 2}) is True


def test_loop_guard_distinct_actions_ok():
    g = LoopGuard(max_repeats=2)
    assert g.check("read_file", {"path": "/a"}) is False
    assert g.check("read_file", {"path": "/b"}) is False
    assert g.check("read_file", {"path": "/c"}) is False


def test_loop_guard_step_overflow():
    g = LoopGuard(max_repeats=99, max_steps=3)
    assert g.check("t", {"i": 1}) is False
    assert g.check("t", {"i": 2}) is False
    assert g.check("t", {"i": 3}) is False
    assert g.check("t", {"i": 4}) is True  # steps > max_steps


def test_loop_guard_reset():
    g = LoopGuard(max_repeats=2, max_steps=3)
    g.check("t", {"i": 1})
    g.check("t", {"i": 2})
    g.check("t", {"i": 3})
    g.reset()
    assert g.check("t", {"i": 1}) is False
    assert g.check("t", {"i": 1}) is False


def test_macro_cache_round_trip_in_memory():
    c = MacroCache()
    steps = [{"name": "open_url", "args": {"url": "x"}}]
    c.put("Book a flight", steps)
    assert c.get("Book a flight") == steps


def test_macro_cache_normalize_equivalence():
    c = MacroCache()
    assert c.normalize("Book a flight!") == c.normalize("book a flight")
    c.put("Book a flight!", [{"step": 1}])
    assert c.get("book a flight") == [{"step": 1}]
    assert c.get("  BOOK   a flight ... ") == [{"step": 1}]


def test_macro_cache_miss():
    c = MacroCache()
    assert c.get("never stored") is None


def test_macro_cache_persists(tmp_path):
    p = tmp_path / "macros.json"
    c1 = MacroCache(path=p)
    c1.put("Do the thing", [{"name": "shell", "args": {"command": "ls"}}])
    assert p.exists()
    c2 = MacroCache(path=p)
    assert c2.get("do the thing") == [{"name": "shell", "args": {"command": "ls"}}]


def test_choose_tier_prefers_api_over_pixel():
    assert choose_tier(["screenshot", "gmail"]) == "gmail"
    assert choose_tier(["click", "open_url"]) == "open_url"


def test_choose_tier_full_ordering():
    assert choose_tier(["computer_use", "browser", "shell", "calendar"]) == "calendar"
    assert choose_tier(["screenshot", "browser", "read_file"]) == "read_file"


def test_choose_tier_single():
    assert choose_tier(["read_file"]) == "read_file"
