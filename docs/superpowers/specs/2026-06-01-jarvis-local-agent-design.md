# Jarvis — Local Autonomous Mac Agent — Design

**Date:** 2026-06-01
**Status:** Approved (brainstorming) — north-star architecture
**Working name:** Jarvis (rename anytime)

---

## 1. One-line summary

An always-on macOS menubar daemon you control by voice or text. It reasons, picks tools, acts on your Mac, asks before risky things, remembers, learns from corrections, and can fan out parallel workers for big jobs. All data, tools, memory, and audio stay **local**; the only outbound traffic is LLM reasoning text — and only when a cloud model is actually needed.

## 2. Goals & non-goals

**Goals**
- Operate the Mac like a human: read/edit files, run code, control apps, email, messaging.
- Connect to *any* LLM (local Ollama + cloud) and route per task.
- Safe by default: ask before irreversible/outward actions; defend against poisoned input.
- Remember and self-improve: learn from corrections, build a reusable skill library.
- Parallelize big jobs via an orchestrator + isolated workers.
- Voice-first "Jarvis" UX, fully local audio.
- Best + cheapest + fastest at every decision (user's universal rule).

**Non-goals (honest limits)**
- **Not 100% accurate.** Irreducible LLM error rate. Target = high accuracy on repeated tasks + *safe failure* (ask when unsure), not perfection.
- **Not "everything on day one."** Capabilities ship in reliability tiers; fragile UI automation (computer-use) is supervised first.
- **Not multi-device** (phone/watch) in v1 — deferred.
- Privacy caveat: when a *cloud* model is used, the task context it reasons over does leave the Mac. "Local" = code/tools/memory/audio local; reasoning text is the only thing that can egress, and only to the LLM endpoint.

## 3. Decisions locked in brainstorming

| Area | Decision |
|---|---|
| Brain | Hybrid routed via LiteLLM — local Ollama for private/simple, cloud for hard reasoning. Cheapest capable model; escalate only when needed. |
| Scope | "Everything" via a pluggable **tool bus**, sorted by reliability tier. |
| Autonomy | Tiered + **learns approvals** for reversible/style decisions (graduated). **Spend / deploy / publish always ask** — permanent gate, never auto-graduates. Build + test locally is fully autonomous. |
| Voice | Two-way **fully local** — Whisper.cpp STT + local TTS. Push-to-talk first; wake-word later. |
| Parallelism | Orchestrator + isolated workers (hub-and-spoke), summaries-only returns, scope-fenced. |
| Foundation | Thin custom core we own + best-of-breed libraries. Python, Apple Silicon. |

## 4. Architecture — 12 components

### #1 Daemon + menubar app
Always-on process. Mic, hotkey, status light, audit view, and a **global kill switch** that instantly revokes tool permissions and halts all workers/queues.

### #2 Voice I/O (local) — listen + speak + on-screen waveform HUD
Two-way voice, fully local:
- **Listen:** Whisper.cpp STT. Push-to-talk hotkey in v1; "Hey Jarvis" wake-word later. No audio leaves the Mac.
- **Speak:** local TTS (macOS `say` or Piper for a nicer voice) reads replies back. Spoken read-back confirmation for high-stakes actions.
- **Voice HUD widget (the Jarvis look — compact, NOT a full window):** a small borderless, translucent, always-on-top **pill ~260×52** (matching the user's existing **Air Prompt** widget form factor), rounded-22, floating. Lives **menubar-resident** and/or as a small floating pill (top or screen-center, configurable). Holds a core dot + a reactive **bar-waveform** (7-bar silhouette in the menubar tray, ~17 bars in the pill) that reflects state — **idle** (faint, near-resting) → **listening** (bars driven by live mic amplitude, cyan glow) → **thinking** (violet pulse) → **speaking** (amber bars synced to TTS playback envelope). It **expands only when it has a reply to show** (caption row drops down); otherwise it stays a slim pill. Default look = **bars** (user-confirmed, matches Air Prompt). Default placement = **menubar-resident** (user-preferred), with small floating-center/top optional. Each bar driven by live mic frequency spectrum (listening) + TTS envelope (speaking). Reference mock: `docs/mockups/voice-hud-mock.html`.
- (Barge-in / acoustic echo cancellation / persona polish still deferred — the widget itself is in.)

### #3 Agent core (the loop)
The brain we own: `reason → plan → pick tool → act → observe → repeat`. Owns system prompt and tool-calling protocol. Supports **Plan Mode**: present the plan for approval before acting.
**Speed defaults:** plan-then-execute (one plan, batch actions) rather than step-by-step ReAct — planning calls are 75–94% of agent latency. Stable cached prompt prefix (system + tool defs) for prompt-cache hits. Speculative pre-run of *read-only* next actions; never speculate irreversible ones. Reflection fallback only when the plan hits a surprise.

**Autonomous build workflow (e.g. "make me a screenshot app"):** the loop runs the full cycle end-to-end — brainstorm (or skip questions it can answer from learned preferences #7) → plan → scaffold → write code (TDD) → run/test → verify working → present. Parallel workers (#8) split independent build work. Build/test is fully autonomous; deploy + spend pause for confirmation (#6). Over time, repeated build types become cached macros/skills (#7) so similar apps scaffold near-instantly.

### #4 Model router (LiteLLM)
One interface to *any* model — local Ollama + cloud Claude/GPT. Routing policy:
- Classify task → pick **cheapest model strong enough**; escalate on difficulty or failure.
- Sensitive/simple tasks pinned to the **local** model so data never leaves.
- **Failover:** provider 429/503/timeout → retry w/ backoff → fall back to backup provider/local. Circuit breaker on a failing provider.

### #5 Tool bus
The "does everything" engine. Each tool = `{name, description-for-LLM, input schema, risk level, run()}`. Capabilities double as a **speed/abstraction ladder** — fastest+most reliable at the top, slowest+most fragile at the bottom; the Fast-Path Engine (#12) always picks the highest tier that can do the job:
- **Tier 0 — API / MCP / deeplink (fastest):** real APIs, MCP connectors, and prefilled deeplinks (Gmail/Calendar API, flight MCP, Google Flights `tfs=`, Maps `saddr/daddr`, Calendar `action=TEMPLATE`). One structured round-trip, no render, no vision.
- **Tier 1 — local actions (rock solid):** files, shell, run/write/fix code, AppleScript apps (Mail, Notes, Calendar, Finder, Messages), App Intents where exposed.
- **Tier 2 — headless/DOM browser (Playwright):** drive the DOM without pixel rendering; reuse a **persistent authenticated context** so login is already done.
- **Tier 3 — computer-use, pixels (last resort, supervised):** screenshot + click — universal fallback for any no-API app (e.g. WhatsApp). Hard iteration cap.
- Extensible forever via **user-defined skills** (SKILL.md-style) and **MCP** plugin catalog.

### #6 Safety layer (hardened)
Every tool call passes a policy gate.
- **Risk tiers:** read-only/reversible → auto. Irreversible/outward (send, delete, push, post) → **ask**; the agent learns the user's always-approve patterns and stops asking those specific cases (graduated autonomy).
- **Permanent-gate tier (never graduates):** spending money, deploying, publishing, and paid-API/cloud-compute calls require a one-tap confirmation **every time**, regardless of learning (user's explicit choice). Building and testing locally stay fully autonomous — only the money/public step pauses.
- **Prompt-injection defense (top real-world risk):** content the agent *reads* (web pages, emails, files) is treated as **untrusted data, never instructions**. Injection classifier + structured-output extraction. Assume residual risk → defense-in-depth, not one fix.
- **Egress control:** default-deny network. Only the LLM API endpoint + an explicit allowlist may leave the Mac — this is what *operationally enforces* the local-first promise. Block secrets-in-URLs; recipient allowlist for sends.
- **Deterministic pre-filters:** hard-block catastrophic patterns (`rm -rf`, `DROP TABLE`, fork bombs) *before* the LLM, not after.
- **Secrets:** vault; keys never enter prompts or logs. Agent has its own identity, not a reused user token.
- **Limits:** rate limits, per-run cost/time caps, tool-chain depth + retry caps, circuit breakers (anti runaway-loop / "denial-of-wallet").
- **Reversibility:** dry-run / action preview (show exact params); file edits in isolated copies/worktrees; one-click rollback; quarantine-on-interrupt.
- Full immutable **audit log** (who/what/when/why), PII/secrets redacted.

### #7 Memory + self-learning (upgraded)
All local, private embeddings.
- **Working memory:** current conversation, tool outputs, active goals.
- **Long-term:** local vector store (semantic) + hybrid retrieval (semantic + keyword + rerank). Facts + preferences.
- **Preferences + self-decision (the "decides itself over time" engine):** a learned-preferences store (style, stack, conventions, defaults — e.g. "vanilla JS, mobile-first, no comments unless non-obvious, ships to Firebase") plus a **confidence gate**. When retrieved preferences answer a pending design/clarifying question with high confidence, the agent **decides silently**; when confidence is low or the question is novel, it **asks**, then stores the answer so it won't ask again. Questions shrink toward zero as it learns the user. Spend/deploy/publish are exempt — those always ask (#6).
- **Procedural / skill library:** learned skills stored as **tested code** (not just text), self-verified with unit tests before registration; reused on similar tasks. "Teach Mode" = demonstrate once → new skill. Skills also serve as **cached macros/trajectories** — a known task (e.g. "book flight") replays its routine and skips re-planning entirely (the dominant latency cost). Cached macros are invalidated when the target UI/API changes.
- **Reflection loop:** after each task, record what worked/failed and the user's correction → distill a playbook. **Reflection is always paired with verification** — self-correction only helps when the result is externally checked.
- **Staleness/conflict handling (the known-hard part):** on write, semantic-compare to existing memory and decide add/update/delete/no-op; timestamp facts; forgetting/decay for stale low-value items; dedup; strip secrets (memory-poisoning defense).
- Async writes (keep persistence off the response latency path).

### #8 Orchestrator (parallel agents)
For big jobs: planner decomposes into independent subtasks → launches N workers concurrently (each = core loop + tools + own scratch/worktree) → monitors → merges. Hub-and-spoke (no peer mesh). **Workers return summaries only**, not full transcripts (~50% faster, avoids context bloat). Orchestrator owns shared-file writes (scope-fencing). Per-run token/cost **budget cap** (multi-agent burns ~15× tokens). Watches for workers disagreeing on shared facts.

### #9 Dashboard (local web UI on localhost)
Glass cockpit: live action timeline (done/running/blocked/upcoming), inline approve/deny prompts, audit log, **live cost display + budget alerts**, trace replay. Interrupt/steer mid-task; resume-from-checkpoint.

### #10 Perception / Context *(new, speed-critical)*
Perception latency dominates computer-use, so this is engineered for "see instantly":
- **AX-tree first:** read macOS AXUIElement (~50 ms) as the primary channel — ~40–100× faster than the screenshot→vision pipeline (~2.5 s). Reduces a screen to compact structured tokens.
- **Vision only as fallback:** when the AX tree is empty/stale (canvas, custom-drawn, legacy UIs), use a **small on-device VLM** — Apple FastVLM (≈85× faster time-to-first-token), Ferret-UI Lite 3B, or Holo2-4B via MLX/CoreML. Sub-second, local, no cloud round-trip.
- **Cascade:** the small local model grounds elements/coords; the large planner model is invoked only to decide the next action.
- **Frame-diff + zoom:** capture at low FPS, diff frames, re-encode only changed regions; downscale full frames and zoom-in only around the predicted target (avoids encoding the whole screen each step).
- Active-app / front-window / selection awareness — "do this with what I'm looking at."
- Clipboard, calendar, location context. OCR/vision for PDFs, images, charts.
- Feeds context into the planner so commands can be terse.

### #11 Proactivity / Triggers *(new)*
- Schedule/cron jobs, event triggers, watch-folders, reminders/follow-ups.
- Notifications on completion/failure/needs-input; **quiet hours** to avoid nagging.
- Turns it from "answers when asked" into a real assistant.

### #12 Fast-Path Execution Engine *(new, cross-cutting)*
The component that makes tasks fast instead of plodding. It governs *how* every task is executed, not *what*.
- **Abstraction-ladder routing (biggest win):** always attempt the highest tool tier that can do the job — **Tier 0 API/MCP/deeplink → Tier 1 local actions → Tier 2 headless DOM → Tier 3 pixels** (see #5). "Tool over GUI": a flight task calls a flight MCP or builds a Google Flights deeplink instead of clicking a site.
- **Parallel option-gathering:** fan out independent lookups concurrently (compare N flights at once); wall-clock = slowest call, not the sum. Return one ranked table so the human decides once.
- **Persistent auth sessions:** reuse saved logged-in browser context (Playwright persistent context); never re-login per task.
- **Targeted human handoff:** pause only for the ~10-second sensitive step (login/payment); pre-fill everything up to that gate so the agent never stalls on 2FA/captcha.
- **Loop/waste guards:** detect repeated tool+args, cap iterations, prefer event-waits over polling, use memory-pointers instead of re-perceiving known state, verify-before-claiming-done.
- **Latency budget targets:** <100 ms = feels instant (UI feedback); <1 s = responsive; >10 s = user assumes it broke. Show progress/optimistic feedback to keep *perceived* latency low even when a round-trip is slower.
- Works with #3 (plan-then-execute, prompt caching, speculative read-only), #7 (macro replay), #8 (parallel workers), #10 (AX-first perception).

## 5. Data flow

```
voice/text in
  → Whisper STT (local)
  → planner (+ perception/context #10, + retrieved memory #7)
  → fast-path #12: known task? replay cached macro #7 : plan-then-execute #3
  → [simple: core loop #3] | [big: orchestrator #8 fans out workers]
  → each proposed action → safety gate #6 (auto | ask | block)
  → fast-path #12 routes to highest tool tier (T0 API/deeplink → T3 pixels) → tool #5 runs → observe → loop
  → reflection writes memory #7
  → TTS / text reply (+ dashboard #9 live trace)
```

## 6. Privacy boundary

Disk, tools, memory, audio = **100% local**, enforced by egress control (#6). The only permitted outbound is an LLM API call, and only when the router picks a cloud model. Local-routable tasks never leave the Mac. When a cloud model is used, the UI surfaces that the task text went to the provider — no silent leaks.

## 7. Error handling

Tool errors fed back to the agent to retry/adjust → repeated failure escalates the model or asks the user. Irreversible actions always gated. Provider outages → failover (#4). Offline → degraded mode on local model. Everything logged; kill switch halts all workers; file changes revertible via worktrees.

## 8. Testing strategy

TDD on the must-not-fail parts: core loop, tool registry, **risk classifier** (most safety-critical), egress gate, memory write/conflict logic. Computer-use is inherently fragile → supervised + record/replay first, never trusted unattended early. Memory eval against recall/staleness benchmarks.

## 9. Tech stack (proposed)

Python 3.12, macOS Apple Silicon. LiteLLM (model routing), Ollama (local models), Whisper.cpp / pywhispercpp (STT), Piper or `say` (TTS), Playwright + persistent context (headless DOM browser), `osascript` (AppleScript apps), MCP client (Tier-0 connectors), pyobjc AXUIElement + ScreenCaptureKit + Vision OCR (AX-first perception), on-device VLM via MLX/CoreML — FastVLM / Ferret-UI Lite 3B / Holo2-4B (vision fallback), pyautogui/cliclick (pixel computer-use, last resort), local vector store (Chroma or sqlite-vec) + local embeddings, FastAPI + small web UI (dashboard), `rumps` (menubar), compact borderless floating widget (~260×52 pill) for the voice HUD — either a small PyObjC/Cocoa NSWindow or a tiny SwiftUI widget reusing the Air Prompt approach, talking to the Python core over local IPC; waveform fed by mic RMS + TTS envelope, Google API client (Gmail/Calendar). Final library picks confirmed per-spec under the best+cheapest+fastest rule.

## 10. Build order — each its own spec → plan → build

1. **Spec 1 (first):** core loop (plan-then-execute + prompt caching) + tool bus + model router + Tier-0/1 tools (files, shell, code) + safety gate (risk tiers, deterministic pre-filters, egress default-deny, audit log) + minimal memory + text interface. → real, safe, useful agent, fast.
2. **Spec 2:** memory + self-learning (reflection, skill library, staleness handling).
3. **Spec 3:** voice (Whisper STT + TTS) + **voice HUD overlay** (reactive waveform/orb) + menubar daemon + kill switch.
4. **Spec 4:** orchestrator + parallel workers + budget caps.
5. **Spec 5:** Fast-Path Engine #12 + Perception #10 (AX-first + on-device VLM) + remaining tools (Tier-0 MCP/deeplinks, Mac apps, Gmail, headless browser, computer-use) + proactivity #11 + dashboard #9.

Everything requested lands by Spec 5; Spec 1 is usable much sooner.

## 11. Deferred (explicitly out of scope for now)

- Multi-device continuity (phone/watch/handoff).
- Voice barge-in, acoustic echo cancellation, persona/tone polish.
- Wake-word (push-to-talk first).
- Fine-tuning/LoRA personalization (in-context personalization first).
