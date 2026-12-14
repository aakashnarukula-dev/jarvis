# Jarvis

Local autonomous Mac agent — always-local, hybrid-brain, voice-capable. Full
north-star design in
[`docs/superpowers/specs/2026-06-01-jarvis-local-agent-design.md`](docs/superpowers/specs/2026-06-01-jarvis-local-agent-design.md).

All 5 specs are built, wired into the live loop, and tested (**464 passing tests**), with a coder-style Textual TUI as the default interface. The
software-complete subsystems run for real; the hardware/credential-bound ones
have working interfaces and need a dep, key, or GUI to actually fire (see
**Status** below).

## What it does

- **Agent loop** (`jarvis/agent.py`) — reason → tool-call → safety gate → observe,
  with loop-detection so it never spins.
- **61 tools** (+ any MCP servers) across the speed/abstraction ladder:
  - *WhatsApp (Mac app, local via AX):* `whatsapp_read` `whatsapp_send` (Telugu/Tenglish/emoji)
  - *self/agent:* `remember` `save_skill` `delegate` (parallel sub-agents) `use_skill` `session_search`
  - *fast screen (AX, local ~40ms):* `read_screen` `click_element` `type_into` — see + act on
    native UI by label via the Accessibility tree, no screenshots/pixels
  - *perception/media:* `see` (cloud vision describe — slower fallback) `speak` `generate_image`
  - *deeplinks (Tier-0):* `flights_url` `maps_url` `calendar_event_url`
  - *Mac control:* `applescript` (run any AppleScript) · Chrome `chrome_tabs`/`chrome_open`/`chrome_active_tab`/`chrome_run_js` · Apple Notes `notes_list`/`notes_read`/`notes_search`/`notes_append`/`create_note`
  - *PDF:* `pdf_read` `pdf_merge` `pdf_split` `pdf_extract`
  - *decide:* `clarify` (auto-answers from learned preferences, else asks)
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
- **Memory + self-learning** (Hermes-style closed loop: *solve → document → retrieve → improve*)
  — SQLite history/facts/prefs with **semantic fact recall**; **reflect-retry** (on failure it
  self-critiques and retries with the lesson on the strong model); reflection→playbooks
  *recalled into context*; macro replay; compile-verified skill library; a **user-card**
  (`usermodel.py`, Honcho-style — derives your prefs/goals/style from usage); a **consolidation
  pass** (`consolidate.py` — distils sessions into durable memory); a **curator**
  (`curator.py` — usage-tracks skills, ages/archives, never deletes).
- **Orchestrator** (`orchestrator.py`) — decompose → parallel workers → summaries-only merge.
- **Fast-path** (`fastpath.py`) — tool-tier ladder, loop guard, macro cache.
- **Proactivity** (`proactivity.py`) — scheduler, watch-folders, reminders, quiet hours.
- **Voice** (`voice/`) — macOS `say` TTS, pluggable Whisper STT, HUD state machine
  driving the bars widget (`docs/mockups/voice-hud-mock.html`), menubar daemon.
- **Perception** (`perception.py`) — AX-tree-first (fast), screenshot/OCR fallback.
- **Dashboard** (`dashboard.py`) — local web cockpit: live audit timeline + status + cost,
  a **Contacts manager** (`/contacts`) to pick WhatsApp friends from Google Contacts, and a
  **Secrets manager** (`/secrets`) to store credentials in the macOS Keychain (write-only).
- **Secrets** (`secrets.py`) — credentials live in the **macOS Keychain** (encrypted at rest),
  never a plaintext file; loaded into the env at startup so the agent can log in when asked.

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
python -m jarvis dashboard    # http://127.0.0.1:8787 (cockpit + /contacts WhatsApp friend picker)
python -m jarvis schedule     # run scheduled jobs unattended (~/.jarvis/schedule.json)
python -m jarvis consolidate  # distil recent sessions into durable memory + user-card
python -m jarvis curate       # age/archive unused skills (usage-weighted, never deletes)
python -m jarvis telegram     # text Jarvis from your phone (set TELEGRAM_BOT_TOKEN)
python -m jarvis whatsapp      # WhatsApp Web: reply to allowlisted friends (scan QR once)
python -m jarvis voice        # "Hey Jarvis" wake-word + menubar push-to-talk -> speak -> it acts
python -m jarvis install-agent    # ALWAYS-ON at login: voice ("Hey Jarvis") + self-refine loop
python -m jarvis uninstall-agent  # stop running at login
python -m jarvis secret set ANTHROPIC_API_KEY   # store a credential in the macOS Keychain (hidden input)
python -m jarvis secret list                    # list credential NAMES (never values)
```

### Credentials (secure, local)
Store API keys / tokens / logins in the **macOS Keychain** — encrypted at rest, tied to your
login, never a plaintext file. Add them via the dashboard **`/secrets`** page or the CLI above;
they're loaded into the environment at startup so the agent uses them when you ask. Names are
listable; **values are write-only and never displayed**. Honest boundary: anything running as
you (including the agent) can read them — Keychain protects against disk theft, backups, and
other users, not against your own code, so keep the approval gate on for outward actions.

**Coder font:** the TUI inherits your terminal's font — set it to **JetBrains Mono**
or **Fira Code** for the intended look. The web dashboard loads JetBrains Mono itself.

## Test

For the desktop client, run `npm ci && npm run build` from `desktop/` to verify the locked build tooling.

```bash
python -m pip install -e '.[dev]'
python -m pytest
```

The development dependencies include NumPy for the speech recognition test
fixtures. The full voice runtime is only required to use the voice features.

## Vs OpenClaw / Hermes

Benchmarked against OpenClaw and NousResearch Hermes. Jarvis already **matches or
exceeds** them on safety tiers + audit, sqlite self-learning (playbooks + skill
library), the fast-path tool-tier ladder, AX-tree-first perception, and LiteLLM
routing. Gaps **closed** in this round: first-class `web_search`/`web_fetch`,
`apply_patch` multi-hunk diffs, a background `process` manager, and **MCP client
support** (use the whole MCP tool ecosystem).

**Backlog (deferred):** Slack/Discord/WhatsApp/Signal/iMessage/Email channels (Telegram is
live), grammar-constrained decoding for local-model tool calls, true blind macro replay,
live waveform HUD synced to the mic, a TUI per-action approval modal, Google OAuth wiring.
*(Done this round: vision `see` tool, image-gen, TTS tool, deeplinks, Telegram, prompt-injection
defense, egress allowlist, tool-use eval harness, skill packs, wake-word scaffold, smarter
routing, memory staleness/dedup, `/model` live-switch. Declined: Docker sandbox; out of scope:
cross-platform, RL-training.)*

## Status — what's live vs needs setup

| Subsystem | State |
|---|---|
| Agent loop, router, safety, memory, tools(local), self-learning, orchestrator, fast-path, proactivity, dashboard | **Working + tested.** Needs only a brain (Ollama/key) to act. |
| Mac-app + clipboard + context tools | **Real** (osascript). Run on your Mac; tests mock them. |
| Voice TTS (`say`) | **Live** on a Mac. |
| Voice STT (whisper-small, mlx) | **Live + verified** — on-device, free; transcribes mic → agent acts. Needs `.[voice]`. |
| Voice menubar push-to-talk | **Live** — `python -m jarvis voice`, click Listen, speak. Needs `.[voice]` + mic/GUI permission. |
| "Hey Jarvis" wake-word | **Live** — openWakeWord `hey_jarvis` model; say it hands-free to trigger listening. Needs `.[voice]` + mic. |
| Animated waveform HUD overlay | Partial — reference mock exists; not yet live-synced to the mic. |
| Browser tools | Installed; one-time `playwright install chromium` to go live. |
| Fast AX screen perception + action (`read_screen`/`click_element`/`type_into`) | **Live + verified** — ~40 ms local AX read, 220 clickable elements with coords; clicks by label, no pixels/cloud. |
| Computer-use pixel fallback (pyautogui) | Installed; for apps with no Accessibility tree. |
| Telegram chat | **Live** — `python -m jarvis telegram` + `TELEGRAM_BOT_TOKEN`. |
| Multilingual (English / Telugu / Tenglish) | **Live** — whisper-small STT is multilingual; brain instructed to understand + reply in the sender's language/script. |
| WhatsApp (reply to allowlisted friends) | **Built, best-effort** — WhatsApp Web (Playwright); unofficial/fragile, needs QR login + `WHATSAPP_ALLOWED_CONTACTS`; DOM selectors may need live tuning. |
| Mac control / Chrome / Apple Notes / PDF tools | **Live** (Claude-desktop parity) — `applescript`, `chrome_*`, `notes_*`, `pdf_*`. |
| Safety: prompt-injection defense + egress allowlist | **Live** — fetched content wrapped/flagged; outbound blocked off-allowlist. |
| Gmail/Calendar API | Interface ready; needs `.[google]` + OAuth creds. |
| Multi-device, Slack/Discord/Signal channels, grammar-constrained decoding | Deferred (Spec backlog). |
