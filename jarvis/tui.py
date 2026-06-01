from __future__ import annotations

import datetime
from functools import partial

from rich.console import Group
from rich.markdown import Markdown
from rich.text import Text
from textual.app import App, ComposeResult
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, Footer, Input, RichLog, Static

from jarvis.app import build_agent

BANNER = (
    " ╦╔═╗╦═╗╦  ╦╦╔═╗\n"
    " ║╠═╣╠╦╝╚╗╔╝║╚═╗\n"
    "═╩╝╩ ╩╩╚═ ╚╝ ╩╚═╝  local coder agent"
)

# coder palette
C_ACCENT = "#6cdcff"
C_OK = "#7fdc6c"
C_BAD = "#ff6b6b"
C_DIM = "#5c6773"
C_TXT = "#c0caf5"


def _args_preview(args: dict) -> str:
    parts = []
    for k, v in args.items():
        s = str(v)
        if k in ("content", "code", "text", "body") and len(s) > 24:
            s = f"<{len(s)} chars>"
        elif len(s) > 40:
            s = s[:37] + "…"
        parts.append(f"{k}={s}")
    return ", ".join(parts)


def _diff_renderable(name: str, args: dict) -> Text | None:
    rows: list[tuple[str, str]] = []
    if name == "write_file":
        for ln in str(args.get("content", "")).splitlines()[:8]:
            rows.append(("   + " + ln, C_OK))
    elif name == "edit_file":
        for ln in str(args.get("old", "")).splitlines()[:4]:
            rows.append(("   - " + ln, C_BAD))
        for ln in str(args.get("new", "")).splitlines()[:4]:
            rows.append(("   + " + ln, C_OK))
    if not rows:
        return None
    txt = Text()
    for s, style in rows:
        txt.append(s + "\n", style=style)
    return txt


def _truncate(text: str, max_lines: int) -> str:
    lines = text.splitlines()
    if len(lines) <= max_lines:
        return text
    return "\n".join(lines[:max_lines]) + f"\n   … (+{len(lines) - max_lines} lines)"


def format_event(event: dict):
    """Pure: turn an agent event into a Rich renderable for the transcript."""
    t = event.get("type")
    if t == "tool_call":
        name, args = event["name"], event.get("args", {})
        head = Text.assemble(
            ("● ", f"bold {C_ACCENT}"), (name, f"bold {C_ACCENT}"),
            ("(", C_DIM), (_args_preview(args), C_TXT), (")", C_DIM),
        )
        diff = _diff_renderable(name, args)
        return Group(head, diff) if diff else head
    if t == "tool_result":
        bad = event.get("blocked") or not event.get("ok")
        mark, style = ("✗", C_BAD) if bad else ("✓", C_OK)
        out = _truncate((event.get("output") or "").strip(), 6)
        return Text.assemble(("   " + mark + " ", style), (out, C_DIM))
    if t == "final":
        return Markdown("**jarvis ▸** " + (event.get("text") or ""))
    return Text(str(event), style=C_DIM)


class JarvisTUI(App):
    CSS = """
    Screen { background: #0b0e14; }
    #banner { color: #6cdcff; height: auto; padding: 0 1; }
    #status { color: #7fdc6c; height: 1; padding: 0 1; }
    #body { height: 1fr; }
    #log { width: 3fr; border: round #232a38; padding: 0 1; background: #0b0e14; }
    #side { width: 1fr; border: round #232a38; }
    .side-title { color: #7fdc6c; text-style: bold; padding: 0 1; }
    #tools { color: #5c6773; padding: 0 1; height: auto; }
    #audit { height: 1fr; background: #0b0e14; padding: 0 1; }
    #prompt { border: tall #232a38; background: #0b0e14; color: #c0caf5; }
    #prompt:focus { border: tall #7fdc6c; }
    """
    BINDINGS = [("ctrl+c", "quit", "quit"), ("ctrl+l", "clear", "clear")]

    def __init__(self, agent=None) -> None:
        super().__init__()
        self._agent = agent

    def compose(self) -> ComposeResult:
        yield Static(BANNER, id="banner")
        yield Static("● idle", id="status")
        with Horizontal(id="body"):
            yield RichLog(id="log", wrap=True, markup=True, highlight=True)
            with Vertical(id="side"):
                yield Static("TOOLS", classes="side-title")
                yield Static("", id="tools")
                yield Static("AUDIT", classes="side-title")
                yield RichLog(id="audit", wrap=True, markup=True)
        yield Input(placeholder="task ❯", id="prompt")
        yield Footer()

    def on_mount(self) -> None:
        self.agent = self._agent or build_agent(auto_approve=False)
        self.agent.on_event = self._emit_safe
        self.agent.approver = self._approve  # ASK-tier actions pop a modal
        cfg = self.agent.config
        names = ", ".join(t.name for t in self.agent.bus.all())
        self.query_one("#tools", Static).update(names)
        log = self.query_one("#log", RichLog)
        log.write(Text(f"model {cfg.cheap_model} → {cfg.strong_model}", style=C_DIM))
        log.write(Text("risky actions prompt for approval · /auto to toggle", style=C_DIM))
        log.write(Text("/secret set NAME · /model · /auto · type a task · /exit\n", style=C_DIM))
        self.query_one("#prompt", Input).focus()

    def _approve(self, message: str) -> str:
        """Called from the worker thread when an ASK action needs sign-off.
        Pushes a modal and blocks until the user decides. Returns 'y' or 'n'."""
        import threading
        ev = threading.Event()
        result = {"v": "n"}

        def show():
            def done(approved):
                result["v"] = "y" if approved else "n"
                ev.set()
            self.push_screen(ApproveModal(message), done)

        self.call_from_thread(show)
        ev.wait(timeout=120)
        return result["v"]

    def _handle_secret(self, text: str) -> None:
        """/secret list | /secret set [NAME] | /secret rm NAME — store credentials
        in the macOS Keychain via a masked modal (value never hits the transcript)."""
        from jarvis.secrets import SecretStore
        log = self.query_one("#log", RichLog)
        store = SecretStore()
        parts = text.split()
        sub = parts[1] if len(parts) > 1 else "list"
        if sub in ("set", "add"):
            name = parts[2] if len(parts) > 2 else ""

            def done(result):
                if not result:
                    return
                n, v = result
                try:
                    store.set(n, v)
                    log.write(Text(f"🔐 stored {n} in the macOS Keychain", style=C_DIM))
                except Exception as e:
                    log.write(Text(f"✗ {e}", style=C_BAD))

            self.push_screen(SecretModal(name), done)
        elif sub in ("rm", "remove", "delete") and len(parts) > 2:
            store.delete(parts[2])
            log.write(Text(f"removed {parts[2]}", style=C_DIM))
        else:
            names = store.list_names()
            log.write(Text("credentials: " + (", ".join(names) if names else "(none)"),
                           style=C_DIM))

    def action_clear(self) -> None:
        self.query_one("#log", RichLog).clear()

    def _emit_safe(self, event: dict) -> None:
        self.call_from_thread(self._on_event, event)

    def _on_event(self, event: dict) -> None:
        t = event.get("type")
        status = self.query_one("#status", Static)
        if t == "think":
            status.update("● thinking…")
            return
        if t == "tool_call":
            status.update(f"● {event['name']}")
            self.query_one("#log", RichLog).write(format_event(event))
            stamp = datetime.datetime.now().strftime("%H:%M:%S")
            self.query_one("#audit", RichLog).write(
                Text(f"{stamp} {event['name']}", style=C_DIM))
            return
        if t == "tool_result":
            self.query_one("#log", RichLog).write(format_event(event))
            return
        if t == "final":
            status.update("● idle")
            self.query_one("#log", RichLog).write(format_event(event))

    def on_input_submitted(self, event: Input.Submitted) -> None:
        text = event.value.strip()
        event.input.value = ""
        if not text:
            return
        if text in ("/exit", "/quit"):
            self.exit()
            return
        if text == "/auto":
            self.agent.config.auto_approve = not self.agent.config.auto_approve
            self.query_one("#log", RichLog).write(
                Text(f"auto_approve = {self.agent.config.auto_approve}", style=C_DIM))
            return
        if text.startswith("/secret"):
            self._handle_secret(text)
            return
        if text.startswith("/model"):
            from jarvis.repl import _handle_model
            self.query_one("#log", RichLog).write(Text(_handle_model(self.agent, text), style=C_DIM))
            return
        self.query_one("#log", RichLog).write(Text(f"you ❯ {text}", style=f"bold {C_TXT}"))
        self.run_worker(partial(self._run_task, text), thread=True)

    def _run_task(self, text: str) -> None:
        try:
            self.agent.run(text)
        except Exception as e:  # surface failures in the transcript, never crash UI
            self.call_from_thread(
                self.query_one("#log", RichLog).write,
                Text(f"   ✗ {e}", style=C_BAD),
            )


class SecretModal(ModalScreen):
    """Add a credential to the macOS Keychain. The value field is masked, so the
    secret never appears on screen or in the transcript."""

    CSS = """
    SecretModal { align: center middle; }
    #dialog { width: 72; height: auto; padding: 1 2; background: #11161f; border: round #7fdc6c; }
    #m-title { color: #7fdc6c; text-style: bold; }
    #s-name, #s-val { margin: 1 0; }
    #m-btns { height: auto; align: center middle; }
    Button { margin: 0 1; }
    """

    def __init__(self, name: str = "") -> None:
        super().__init__()
        self.name_val = name

    def compose(self) -> ComposeResult:
        with Vertical(id="dialog"):
            yield Static("🔐 add credential — stored encrypted in the macOS Keychain", id="m-title")
            yield Input(value=self.name_val, placeholder="NAME (e.g. ANTHROPIC_API_KEY)", id="s-name")
            yield Input(placeholder="value (hidden)", password=True, id="s-val")
            with Horizontal(id="m-btns"):
                yield Button("Save", variant="success", id="ok")
                yield Button("Cancel", variant="error", id="no")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "ok":
            name = self.query_one("#s-name", Input).value.strip()
            value = self.query_one("#s-val", Input).value
            self.dismiss((name, value) if name and value else None)
        else:
            self.dismiss(None)

    def on_key(self, event) -> None:
        if event.key == "escape":
            self.dismiss(None)


class ApproveModal(ModalScreen):
    CSS = """
    ApproveModal { align: center middle; }
    #dialog { width: 72; height: auto; padding: 1 2; background: #11161f; border: round #ffb454; }
    #m-title { color: #ffb454; text-style: bold; }
    #m-body { color: #c0caf5; padding: 1 0; }
    #m-btns { height: auto; align: center middle; }
    Button { margin: 0 1; }
    """

    def __init__(self, message: str) -> None:
        super().__init__()
        self.message = message

    def compose(self) -> ComposeResult:
        with Vertical(id="dialog"):
            yield Static("⚠ approve this action?", id="m-title")
            yield Static(self.message, id="m-body")
            with Horizontal(id="m-btns"):
                yield Button("Approve", variant="success", id="ok")
                yield Button("Deny", variant="error", id="no")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        self.dismiss(event.button.id == "ok")

    def on_key(self, event) -> None:
        if event.key == "escape":
            self.dismiss(False)


def run() -> None:
    JarvisTUI().run()
