# Jarvis

Local autonomous Mac agent — always-local, hybrid-brain, voice-capable. Full
north-star design in
[`docs/superpowers/specs/2026-06-01-jarvis-local-agent-design.md`](docs/superpowers/specs/2026-06-01-jarvis-local-agent-design.md).

All 5 specs are built, wired into the live loop, and tested (**239 passing tests**), with a coder-style Textual TUI as the default interface. The
software-complete subsystems run for real; the hardware/credential-bound ones
have working interfaces and need a dep, key, or GUI to actually fire (see
**Status** below).

## What it does

- **Agent loop** (`jarvis/agent.py`) — reason → tool-call → safety gate → observe,
  with loop-detection so it never spins.
- **34 tools** (+ any MCP servers) across the speed/abstraction ladder:
  - *self/agent:* `remember` `save_skill` `delegate` (fan out parallel sub-agents)
  - *local:* `read_file` `write_file` `edit_file` `apply_patch` `list_dir` `shell` `run_python`
  - *jobs:* `process_start` `process_list` `process_logs` `process_stop` (background, non-blocking)
  - *web:* `web_search` `web_fetch`
  - *Mac apps:* `open_app` `notify` `create_note` `calendar_event` `send_imessage`
  - *context:* `clipboard_read` `clipboard_write` `active_app`
  - *browser (DOM):* `browser_open` `browser_do`
  - *computer-use (pixels):* `screenshot` `click` `type_text` `key_press`
  - *Google API (Tier-0 fast path):* `gmail_search` `gmail_send` `calendar_list` `calendar_create`
  - *MCP:* any tool from servers listed in `~/.jarvis/mcp.json` (the whole MCP ecosystem)
- **Model router** (`router.py`) — any LLM via LiteLLM (local Ollama / cloud),
  cheap→strong escalation.
- **Safety** (`safety.py`) — catastrophic pre-filter (`rm -rf /`, `DROP TABLE`…),
  ASK/AUTO tiers, JSONL audit at `~/.jarvis/audit.jsonl`.
- **Memory + self-learning** (`memory.py` `embeddings.py` `learning.py`) — SQLite
  history/facts/prefs with **semantic (embeddings) fact recall** — meaning-based, so
  "what industry am I in" finds "I work in fintech" — and keyword fallback;
  reflection→playbooks; compile-verified skill library.
- **Orchestrator** (`orchestrator.py`) — decompose → parallel workers → summaries-only merge.
- **Fast-path** (`fastpath.py`) — tool-tier ladder, loop guard, macro cache.
- **Proactivity** (`proactivity.py`) — scheduler, watch-folders, reminders, quiet hours.
- **Voice** (`voice/`) — macOS `say` TTS, pluggable Whisper STT, HUD state machine
  driving the bars widget (`docs/mockups/voice-hud-mock.html`), menubar daemon.
- **Perception** (`perception.py`) — AX-tree-first (fast), screenshot/OCR fallback.
- **Dashboard** (`dashboard.py`) — local web cockpit: live audit timeline + status.

## Setup

```bash
cd ~/Developer/jarvis
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
```

### Pick a brain
Default is **hybrid**: cheap tier = local `llama3.2` (free, private — handles the easy
90%, incl. background reflection), strong tier = **Ollama Cloud `gpt-oss:120b-cloud`**
(free tier, tool-capable) for hard tasks only.
- **Enable the cloud strong tier:** `ollama signin` (free account; heavy use is paid).
  Free alternative: `qwen3-coder-next:cloud`. (`deepseek-v4-flash` is paid-only.)
- **All-local instead:** `JARVIS_MODEL_STRONG=ollama_chat/llama3.2 python -m jarvis`
- **Cloud APIs** (Claude/GPT) take precedence if a key is set: `export ANTHROPIC_API_KEY=...`
- **Override any tier:** `JARVIS_MODEL_CHEAP=...` / `JARVIS_MODEL_STRONG=...` (any LiteLLM slug)
- **Semantic memory (optional, local):** `ollama pull nomic-embed-text` — meaning-based
  fact recall; without it, memory falls back to keyword search.

### Optional capability extras
```bash
pip install -e ".[voice]"      # whisper-small (mlx), mic capture, rumps menubar
pip install -e ".[browser]"    # Playwright (then: playwright install chromium)
pip install -e ".[vision]"     # pyautogui + pyobjc (computer-use, AX tree)
pip install -e ".[google]"     # Gmail/Calendar API  (creds -> ~/.jarvis/google_credentials.json)
```

## Run

```bash
python -m jarvis              # coder TUI (default) — multi-pane, live tool traces + diffs
python -m jarvis repl         # plain text REPL
python -m jarvis repl --auto --learn   # REPL: auto-approve + reflect into playbooks
python -m jarvis dashboard    # http://127.0.0.1:8787 (cockpit: live audit + cost meter)
python -m jarvis schedule     # run scheduled jobs unattended (~/.jarvis/schedule.json)
python -m jarvis voice        # menubar push-to-talk: click Listen -> speak -> it acts + replies
```

**Coder font:** the TUI inherits your terminal's font — set it to **JetBrains Mono**
or **Fira Code** for the intended look. The web dashboard loads JetBrains Mono itself.

## Test

```bash
pytest          # 237 tests
```

## Vs OpenClaw / Hermes

Benchmarked against OpenClaw and NousResearch Hermes. Jarvis already **matches or
exceeds** them on safety tiers + audit, sqlite self-learning (playbooks + skill
library), the fast-path tool-tier ladder, AX-tree-first perception, and LiteLLM
routing. Gaps **closed** in this round: first-class `web_search`/`web_fetch`,
`apply_patch` multi-hunk diffs, a background `process` manager, and **MCP client
support** (use the whole MCP tool ecosystem).

**Backlog (deferred, prioritized):** inbound multi-channel chat (WhatsApp/Telegram/
Slack), grammar-constrained decoding + JSON-repair loop for rock-solid tool calls on
small local models, a tool-use eval harness, and a plugin/skills marketplace.
*(Done: semantic/vector memory — see Memory above. Declined: Docker sandbox — personal use.)*

## Status — what's live vs needs setup

| Subsystem | State |
|---|---|
| Agent loop, router, safety, memory, tools(local), self-learning, orchestrator, fast-path, proactivity, dashboard | **Working + tested.** Needs only a brain (Ollama/key) to act. |
| Mac-app + clipboard + context tools | **Real** (osascript). Run on your Mac; tests mock them. |
| Voice TTS (`say`) | **Live** on a Mac. |
| Voice STT (whisper-small, mlx) | **Live + verified** — on-device, free; transcribes mic → agent acts. Needs `.[voice]`. |
| Voice menubar push-to-talk | **Live** — `python -m jarvis voice`, click Listen, speak. Needs `.[voice]` + mic/GUI permission. |
| Animated waveform HUD overlay | Partial — reference mock exists; not yet live-synced to the mic. |
| Browser tools | Interface ready; needs `.[browser]` + `playwright install`. |
| Computer-use (click/type) + AX perception | Interface ready; needs `.[vision]` + macOS accessibility permission. |
| Gmail/Calendar API | Interface ready; needs `.[google]` + OAuth creds. |
| Vector memory, wake-word, multi-device | Deferred (Spec backlog). |
