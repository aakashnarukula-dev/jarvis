from __future__ import annotations

from jarvis.eval import run_eval

SCENARIOS = [
    {"prompt": "write a file", "expect_tool": "write_file"},
    {"prompt": "list a directory", "expect_tool": "list_dir"},
    {"prompt": "run python", "expect_tool": "run_python"},
]


class FakeAgent:
    """Controllable stub: emits a tool_call for the tool implied by the prompt,
    then a final. No real router/LLM involved."""

    def __init__(self, route: dict[str, str]) -> None:
        self.on_event = None
        self.route = route  # prompt -> tool name to emit

    def _emit(self, event: dict) -> None:
        if self.on_event:
            self.on_event(event)

    def run(self, prompt: str) -> str:
        tool = self.route.get(prompt)
        if tool:
            self._emit({"type": "tool_call", "name": tool, "args": {}})
        self._emit({"type": "final", "text": "done"})
        return "done"


def test_perfect_score_when_tools_match():
    route = {c["prompt"]: c["expect_tool"] for c in SCENARIOS}
    agent = FakeAgent(route)

    report = run_eval(agent, SCENARIOS)

    assert report["score"] == 1.0
    assert report["passed"] == report["total"] == len(SCENARIOS)
    assert all(r["ok"] for r in report["results"])


def test_score_below_one_when_a_tool_is_wrong():
    route = {c["prompt"]: c["expect_tool"] for c in SCENARIOS}
    route["run python"] = "web_search"  # wrong tool for one scenario
    agent = FakeAgent(route)

    report = run_eval(agent, SCENARIOS)

    assert report["score"] < 1.0
    assert report["passed"] == len(SCENARIOS) - 1
    bad = next(r for r in report["results"] if r["prompt"] == "run python")
    assert bad["ok"] is False
    assert bad["called"] == ["web_search"]


def test_restores_prior_on_event():
    sentinel = object()
    agent = FakeAgent({c["prompt"]: c["expect_tool"] for c in SCENARIOS})
    agent.on_event = sentinel

    run_eval(agent, SCENARIOS)

    assert agent.on_event is sentinel
