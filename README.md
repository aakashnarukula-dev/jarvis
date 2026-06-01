# Jarvis

Local autonomous Mac agent. This repo currently implements **Spec 1** — the core
agent loop with a tool bus, model router, safety gate, and minimal memory. See the
full north-star design in [`docs/superpowers/specs/2026-06-01-jarvis-local-agent-design.md`](docs/superpowers/specs/2026-06-01-jarvis-local-agent-design.md).

## What Spec 1 does

A text REPL where you give a task and the agent reasons, calls tools, and acts:

- **Tools:** `read_file`, `write_file`, `edit_file`, `list_dir`, `shell`, `run_python`
- **Model router:** any LLM via [LiteLLM] — local Ollama or cloud (Claude/GPT). Uses
  the cheap model by default, the strong model for hard tasks.
- **Safety gate:** read-only/reversible actions run automatically; `shell` / `run_python`
  and outward file writes ask first; catastrophic commands (`rm -rf /`, `DROP TABLE`, …)
  are hard-blocked before the model is even consulted. Every action is logged to
  `~/.jarvis/audit.jsonl`.
- **Memory:** SQLite-backed conversation history, facts, and preferences.

## Setup

```bash
cd ~/Developer/jarvis
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
```

### Pick a brain

- **Fully local (default, free, private):** install [Ollama], then
  `ollama pull llama3.2`. Nothing leaves your Mac.
- **Cloud:** export `ANTHROPIC_API_KEY` or `OPENAI_API_KEY` — the router auto-detects it
  and uses it for the strong model.

Override models with `JARVIS_MODEL_CHEAP` / `JARVIS_MODEL_STRONG`.

## Run

```bash
python -m jarvis          # approvals on (safe)
python -m jarvis --auto   # auto-approve ASK-tier actions (faster, less safe)
```

Type a task. `/auto` toggles approvals, `/exit` quits.

## Test

```bash
pytest
```

## Roadmap (next specs)

2. Memory + self-learning (reflection, skill library, staleness handling)
3. Voice (Whisper STT + TTS) + menubar waveform widget
4. Orchestrator + parallel workers
5. Fast-path engine + perception + browser/Mac-app/computer-use tools + proactivity + dashboard

[LiteLLM]: https://github.com/BerriAI/litellm
[Ollama]: https://ollama.com
