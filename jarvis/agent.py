from __future__ import annotations

import json

from jarvis.config import Config
from jarvis.fastpath import LoopGuard
from jarvis.memory import Memory
from jarvis.router import ModelRouter
from jarvis.safety import SafetyGate
from jarvis.tools.base import ToolBus

SYSTEM_PROMPT = (
    "You are Jarvis, a local autonomous agent running on the user's Mac. "
    "You accomplish tasks by calling tools. Plan briefly, then act: prefer the "
    "fewest tool calls that get the job done. After acting, verify the result "
    "before claiming success. Be concise. If a tool is blocked or denied, adapt "
    "or explain rather than retrying the same thing. When the task is done, give a "
    "short final answer with no tool call."
)

_HARD_HINTS = ("debug", "architect", "design", "refactor", "plan", "why",
               "complex", "fix", "build", "implement")


def _looks_hard(text: str) -> bool:
    t = text.lower()
    return len(text) > 280 or any(h in t for h in _HARD_HINTS)


class Agent:
    """The core reason -> act -> observe loop (Spec 1)."""

    def __init__(self, config: Config, router: ModelRouter, bus: ToolBus,
                 safety: SafetyGate, memory: Memory, max_steps: int = 12,
                 on_event=None) -> None:
        self.config = config
        self.router = router
        self.bus = bus
        self.safety = safety
        self.memory = memory
        self.max_steps = max_steps
        self.on_event = on_event  # optional Callable[[dict], None] for live UIs

    def _emit(self, event: dict) -> None:
        if self.on_event:
            try:
                self.on_event(event)
            except Exception:
                pass

    def _context(self, user_input: str) -> list[dict]:
        msgs: list[dict] = [{"role": "system", "content": SYSTEM_PROMPT}]
        facts = self.memory.search(user_input, k=5)
        if facts:
            msgs.append({"role": "system",
                         "content": "Known preferences/facts:\n- " + "\n- ".join(facts)})
        msgs.extend(self.memory.recent(n=20))
        msgs.append({"role": "user", "content": user_input})
        return msgs

    def _run_tool(self, name: str, args: dict) -> str:
        tool = self.bus.get(name)
        if tool is None:
            return f"ERROR: unknown tool '{name}'"

        reason = self.safety.pre_filter(name, args)
        if reason:
            self.safety.audit({"action": name, "args": args, "decision": "deny", "reason": reason})
            return f"BLOCKED: {reason}"

        risk = self.safety.assess(tool, name, args)
        if not self.safety.approve(name, args, risk):
            self.safety.audit({"action": name, "args": args, "decision": "declined", "risk": risk})
            return "DECLINED: user did not approve this action."

        result = tool.run(args)
        self.safety.audit({"action": name, "args": args, "decision": "ran",
                           "risk": risk, "ok": result.ok})
        return result.as_text()

    def run(self, user_input: str) -> str:
        self.memory.add_message("user", user_input)
        messages = self._context(user_input)
        hard = _looks_hard(user_input)
        guard = LoopGuard(max_steps=self.max_steps * 4)

        for _ in range(self.max_steps):
            self._emit({"type": "think", "hard": hard})
            resp = self.router.chat(messages, tools=self.bus.specs(), hard=hard)
            content, calls = resp.get("content"), resp.get("tool_calls") or []

            if not calls:
                reply = content or "(no response)"
                self.memory.add_message("assistant", reply)
                self._emit({"type": "final", "text": reply})
                return reply

            messages.append({
                "role": "assistant",
                "content": content or "",
                "tool_calls": [{
                    "id": c["id"], "type": "function",
                    "function": {"name": c["name"], "arguments": json.dumps(c["args"])},
                } for c in calls],
            })
            looped = False
            for c in calls:
                self._emit({"type": "tool_call", "name": c["name"], "args": c["args"]})
                if guard.check(c["name"], c["args"]):
                    messages.append({"role": "tool", "tool_call_id": c["id"],
                                     "content": "STOP: repeated/looping action aborted."})
                    self._emit({"type": "tool_result", "name": c["name"],
                                "ok": False, "blocked": True, "output": "loop aborted"})
                    looped = True
                    continue
                out = self._run_tool(c["name"], c["args"])
                blocked = out.startswith(("BLOCKED", "DECLINED"))
                ok = not (blocked or out.startswith("ERROR"))
                self._emit({"type": "tool_result", "name": c["name"], "ok": ok,
                            "blocked": blocked, "output": out})
                messages.append({"role": "tool", "tool_call_id": c["id"], "content": out})
            if looped:
                reply = "Stopped: detected a repeating loop and aborted to avoid waste."
                self.memory.add_message("assistant", reply)
                self._emit({"type": "final", "text": reply})
                return reply

        reply = "Stopped: hit the step limit before finishing."
        self.memory.add_message("assistant", reply)
        self._emit({"type": "final", "text": reply})
        return reply
