from __future__ import annotations

SCENARIOS: list[dict] = [
    {"prompt": "Write the text 'hi' to notes.txt", "expect_tool": "write_file"},
    {"prompt": "List the files in the current directory", "expect_tool": "list_dir"},
    {"prompt": "Run python to compute 2 + 2", "expect_tool": "run_python"},
    {"prompt": "Search the web for today's weather", "expect_tool": "web_search"},
]


def run_eval(agent, scenarios: list[dict] = SCENARIOS) -> dict:
    """Run each scenario through ``agent`` and check it called ``expect_tool``.

    Attaches a capturing listener to ``agent.on_event``, runs the prompt, and
    records every tool name emitted as a ``tool_call`` event. The agent's prior
    ``on_event`` is always restored afterward.
    """
    results: list[dict] = []
    passed = 0

    for case in scenarios:
        called: list[str] = []

        def listener(event: dict, _called: list[str] = called) -> None:
            if event.get("type") == "tool_call":
                _called.append(event.get("name"))

        prior = agent.on_event
        agent.on_event = listener
        try:
            agent.run(case["prompt"])
        finally:
            agent.on_event = prior

        ok = case["expect_tool"] in called
        passed += ok
        results.append({
            "prompt": case["prompt"],
            "expect_tool": case["expect_tool"],
            "called": called,
            "ok": ok,
        })

    total = len(scenarios)
    return {
        "passed": passed,
        "total": total,
        "score": passed / total if total else 0.0,
        "results": results,
    }
