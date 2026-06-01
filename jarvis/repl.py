from __future__ import annotations

import sys

from jarvis.app import build_agent
from jarvis.config import Config

BANNER = "Jarvis — type a task. /auto approvals, /model switch brain, /exit quits."


def _handle_secret(line: str) -> str:
    """/secret list | set [NAME] | rm NAME — store credentials in the macOS Keychain."""
    import getpass

    from jarvis.secrets import SecretStore
    store = SecretStore()
    parts = line.split()
    sub = parts[1] if len(parts) > 1 else "list"
    if sub in ("set", "add"):
        name = parts[2] if len(parts) > 2 else input("name: ").strip()
        value = getpass.getpass(f"value for {name} (hidden, stored in Keychain): ")
        if name and value:
            store.set(name, value)
            return f"🔐 stored {name} in the macOS Keychain"
        return "cancelled"
    if sub in ("rm", "remove", "delete") and len(parts) > 2:
        store.delete(parts[2])
        return f"removed {parts[2]}"
    names = store.list_names()
    return "credentials: " + (", ".join(names) if names else "(none)")


def _handle_model(agent, line: str) -> str:
    """`/model` shows tiers; `/model <slug>` sets both; `/model strong <slug>` sets one."""
    parts = line.split()
    if len(parts) == 1 or parts[1] in ("list", "show"):
        return f"cheap = {agent.config.cheap_model}\nstrong = {agent.config.strong_model}"
    if len(parts) >= 3 and parts[1] in ("cheap", "strong"):
        setattr(agent.config, f"{parts[1]}_model", parts[2])
        return f"{parts[1]} -> {parts[2]}"
    agent.config.cheap_model = agent.config.strong_model = parts[1]
    return f"both tiers -> {parts[1]}"


def main(argv: list[str] | None = None) -> None:
    argv = sys.argv[1:] if argv is None else argv
    auto = "--auto" in argv
    learn = "--learn" in argv
    config = Config()
    agent = build_agent(config, auto_approve=auto)
    clarify = agent.bus.get("clarify")
    if clarify is not None:
        clarify.prompt = input  # REPL can ask + learn preferences interactively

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
        if line.startswith("/secret"):
            print(_handle_secret(line))
            continue
        if line.startswith("/model"):
            print(_handle_model(agent, line))
            continue

        reply = agent.run(line)
        print(f"\njarvis> {reply}")
        if reflection is not None:
            try:
                reflection.reflect(line, agent.memory.recent(10), reply)
            except Exception:
                pass
