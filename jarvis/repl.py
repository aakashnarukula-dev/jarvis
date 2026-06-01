from __future__ import annotations

import sys

from jarvis.app import build_agent
from jarvis.config import Config

BANNER = "Jarvis — type a task. /auto toggles approvals, /exit quits."


def main(argv: list[str] | None = None) -> None:
    argv = sys.argv[1:] if argv is None else argv
    auto = "--auto" in argv
    learn = "--learn" in argv
    config = Config()
    agent = build_agent(config, auto_approve=auto)

    reflection = None
    if learn:
        from jarvis.learning import Reflection
        reflection = Reflection(config, agent.router)

    print(BANNER)
    print(f"models: cheap={config.cheap_model}  strong={config.strong_model}  "
          f"auto_approve={agent.config.auto_approve}  learn={learn}  "
          f"tools={len(agent.bus.all())}")

    while True:
        try:
            line = input("\nyou> ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nbye")
            return
        if not line:
            continue
        if line in ("/exit", "/quit"):
            print("bye")
            return
        if line == "/auto":
            agent.config.auto_approve = not agent.config.auto_approve
            print(f"auto_approve = {agent.config.auto_approve}")
            continue

        reply = agent.run(line)
        print(f"\njarvis> {reply}")
        if reflection is not None:
            try:
                reflection.reflect(line, agent.memory.recent(10), reply)
            except Exception:
                pass
