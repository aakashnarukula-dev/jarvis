from __future__ import annotations

import pytest

from jarvis.json_repair import repair_json, safe_args


def test_valid_json_returns_dict():
    assert repair_json('{"a": 1, "b": "x"}') == {"a": 1, "b": "x"}


def test_fenced_json_block():
    text = 'sure!\n```json\n{"city": "Paris"}\n```\n'
    assert repair_json(text) == {"city": "Paris"}


def test_bare_fenced_block():
    text = '```\n{"k": true}\n```'
    assert repair_json(text) == {"k": True}


def test_single_quoted_python_dict():
    assert repair_json("{'name': 'bob', 'ok': True}") == {"name": "bob", "ok": True}


def test_trailing_comma():
    assert repair_json('{"a": 1, "b": [2, 3,],}') == {"a": 1, "b": [2, 3]}


def test_prose_around_object():
    text = "Here are the args: {\"q\": \"weather\"} -- hope that helps."
    assert repair_json(text) == {"q": "weather"}


def test_total_garbage_returns_none():
    assert repair_json("no json here at all") is None


def test_non_dict_json_returns_none():
    assert repair_json("[1, 2, 3]") is None


@pytest.mark.parametrize(
    "arg,expected",
    [
        ({"x": 1}, {"x": 1}),
        ('{"x": 1}', {"x": 1}),
        ("{'x': 1}", {"x": 1}),
        ('{"x": 1,}', {"x": 1}),
        (None, {}),
        ("", {}),
        ("garbage", {}),
    ],
)
def test_safe_args(arg, expected):
    assert safe_args(arg) == expected


def test_safe_args_dict_passthrough_identity():
    d = {"already": "dict"}
    assert safe_args(d) is d
