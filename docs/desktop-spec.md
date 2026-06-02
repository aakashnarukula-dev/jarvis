# Jarvis Desktop — build contract (Tauri + React)

Native desktop GUI modeled on Hermes Desktop + OpenClaw/ClawX: thin Tauri shell,
React sidebar app, talking to the **existing Jarvis Python core** over a local
FastAPI on `http://127.0.0.1:8765`. "A GUI on top of the same agent core."

This file is the single source of truth shared by every build agent. Do not
change the API shapes or the dir layout without updating here first.

## Project layout

```
jarvis/server.py            # FastAPI app exposing /api/* (NEW; grows out of dashboard.py)
jarvis/__main__.py          # add `serve` subcommand -> uvicorn jarvis.server:app on 127.0.0.1:8765
desktop/                    # Tauri + React app
  package.json vite.config.ts tsconfig.json tailwind.config.js postcss.config.js index.html
  src/
    main.tsx App.tsx index.css
    lib/api.ts              # typed fetch client (the ONLY place that knows URLs)
    lib/types.ts            # shared TS types mirroring the API
    lib/store.ts            # zustand global store (active panel, status, voice state)
    components/Sidebar.tsx CommandPalette.tsx StatusBar.tsx ui/*   # shadcn ui kit
    panels/Chat.tsx Skills.tsx Memory.tsx Tools.tsx Messaging.tsx
           Contacts.tsx Schedule.tsx Models.tsx Settings.tsx
  src-tauri/
    Cargo.toml tauri.conf.json build.rs src/main.rs icons/ capabilities/
```

Dev: vite on :1420 proxies `/api` -> :8765. Tauri `devUrl=http://localhost:1420`,
`build.frontendDist=../dist`. Tauri spawns the backend as a child:
`~/Developer/jarvis/.venv/bin/python -m jarvis serve` (host-only personal use;
no PyInstaller sidecar needed). Kill the child on window close. System tray +
global shortcut ⌘⇧J to show/hide.

## Design tokens (match the existing Glass Cockpit)

```
--bg #0a0e14  --panel #111722  --border #1d2735
--fg #c5d1e0  --muted #5b6b80  --accent #22d3ee
font: "JetBrains Mono", "SF Mono", Menlo, monospace
```
Dark only. Keyboard-first. ⌘K command palette (jump to panel, run action).
Sidebar order: Chat · Skills · Memory · Tools · Messaging · Contacts · Schedule ·
Models · Settings. Framer Motion for panel transitions + the skills timeline.

## API contract — `http://127.0.0.1:8765`

All JSON unless noted. SSE = `text/event-stream`. Wire each endpoint to the named
existing module; do NOT reimplement logic.

| Method · Path | Returns | Backed by |
|---|---|---|
| GET `/api/health` | `{ok, version, model_cheap, model_strong}` | config/router |
| GET `/api/status` | `{uptime_s, cost_usd, tokens_in, tokens_out, tool_calls, model, session_id}` | cost.py, agent |
| POST `/api/chat` (SSE) | events `{type:"token",text}` / `{type:"tool",name,args}` / `{type:"done",reply}`; body `{text, agent?}` | agent.py, orchestrator.py |
| GET `/api/skills` | `[{name, description, uses, successes, failures, success_rate, created_at, last_used_at, improved_count}]` | skills.py, curator.py |
| GET `/api/skills/{name}` | `{...detail, steps, timeline:[{ts, kind:"created"|"used"|"improved"|"retired", note}]}` | skills.py, curator.py, learning.py |
| GET `/api/memory?q=&kind=` | `{facts:[{id,text,kind,score?}], sessions:[{id,ts,summary}], user_card:{...}}` | memory.py, usermodel.py, session_search |
| GET `/api/tools` | `[{name, category, risk, enabled, description}]` | tools/ registry |
| POST `/api/tools/{name}/toggle` | `{name, enabled}` | tools/ |
| GET `/api/mcp` | `{servers:[{name, status, tools:[...]}]}` | mcp.py |
| POST `/api/mcp/{name}/toggle` | `{name, enabled}` | mcp.py |
| GET `/api/messaging/channels` | `[{id:"whatsapp"|"telegram", connected, label}]` | channels/ |
| GET `/api/messaging/threads?channel=` | `[{id, name, last, unread}]` | channels/ |
| GET `/api/messaging/messages?channel=&thread=` | `[{from, text, ts, mine}]` | channels/ |
| POST `/api/messaging/send` | `{ok}`; body `{channel, thread, text}` | channels/ |
| GET `/api/contacts?q=` | `[{name, phones:[], emails:[]}]` | contacts.py |
| GET `/api/schedule` | `[{id, name, cron, next_run, enabled}]` | proactivity.py, launchagent.py |
| POST `/api/schedule` | created job; body `{name, cron, prompt}` | proactivity.py |
| DELETE `/api/schedule/{id}` | `{ok}` | proactivity.py |
| POST `/api/schedule/{id}/toggle` | `{id, enabled}` | proactivity.py |
| GET `/api/models` | `{cheap, strong, providers:[{name, models:[]}], routing:{...}}` | router.py, config.py |
| POST `/api/models` | `{ok}`; body `{cheap?, strong?, routing?}` | config.py |
| GET `/api/cost` | `{today_usd, total_usd, by_model:{}}` | cost.py |
| GET `/api/secrets` | `{names:[...]}` — **names only, never values** | secrets.py |
| POST `/api/secrets` | `{ok}`; body `{name, value}` -> Keychain | secrets.py |
| DELETE `/api/secrets/{name}` | `{ok}` | secrets.py |
| GET `/api/google/status` | `{logged_in, email?, scopes:[]}` | tools/google.py |
| POST `/api/google/login` | `{started, url?}` | tools/google.py |
| GET `/api/voice/state` (SSE) | `{state:"idle"|"listening"|"thinking"|"speaking", amplitude}` | voice/hud.py |
| POST `/api/voice/listen` | `{ok}` triggers daemon.listen | voice/daemon.py |
| POST `/api/voice/say` | `{ok}`; body `{text}` | voice/tts.py |

CORS: allow `http://localhost:1420` and `tauri://localhost`. Never expose secret
values. All endpoints localhost-bound only.

## Panels (each = one file in src/panels/)

- **Chat** — streaming markdown+code, composer with `@agent` routing and `/skill`
  chips (click chip -> doc popover), mic button -> POST /api/voice/listen, live
  voice state from the SSE.
- **Skills** — table + a Framer-Motion **timeline** of created/used/improved/retired
  (Hermes "self-improving loop made visible"). Click a skill -> detail drawer.
- **Memory** — search box, facts list, sessions list, user-card panel.
- **Tools** — 61 tools grouped by category with risk badges + enable toggles; an
  **MCP Server Manager** sub-tab (browse/toggle, no JSON).
- **Messaging** — unified inbox: channel switch (WhatsApp/Telegram), thread list,
  message view, reply composer (contact autocomplete from /api/contacts).
- **Contacts** — searchable Google contacts; "Message" action -> Messaging.
- **Schedule** — cron/proactive jobs list, add/edit, enable toggles, next-run.
- **Models** — hybrid brain: cheap vs strong selector, provider list, routing,
  live cost meter.
- **Settings** — Secrets (Keychain: add/list-names/delete, values write-only),
  Google login status+button, Voice (mic device, wake-word toggle), theme.
```
