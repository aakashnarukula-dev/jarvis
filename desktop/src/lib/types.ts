// Shared TS types mirroring the Jarvis API contract (docs/desktop-spec.md).
// Keep these in lockstep with jarvis/server.py response shapes.

// GET /api/health
export interface Health {
  ok: boolean;
  version: string;
  model_cheap: string;
  model_strong: string;
}

// GET /api/status
export interface Status {
  uptime_s: number;
  cost_usd: number;
  tokens_in: number;
  tokens_out: number;
  tool_calls: number;
  model: string;
  session_id: string;
}

// POST /api/chat (SSE)
export interface ChatTokenEvent {
  type: "token";
  text: string;
}
export interface ChatToolEvent {
  type: "tool";
  name: string;
  args: Record<string, unknown>;
}
export interface ChatDoneEvent {
  type: "done";
  reply: string;
}
export type ChatEvent = ChatTokenEvent | ChatToolEvent | ChatDoneEvent;

export interface ChatRequest {
  text: string;
  agent?: string;
  attachments?: string[]; // absolute local file paths the agent may read
}

// GET /api/messages — full conversation history (voice + chat turns)
export interface ConversationMessage {
  role: "user" | "assistant";
  content: string;
  ts: number;
}

// GET /api/skills
export interface Skill {
  name: string;
  description: string;
  uses: number;
  successes: number;
  failures: number;
  success_rate: number;
  created_at: string;
  last_used_at: string | null;
  improved_count: number;
}

// GET /api/skills/{name}
export type SkillTimelineKind = "created" | "used" | "improved" | "retired";
export interface SkillTimelineEntry {
  ts: string;
  kind: SkillTimelineKind;
  note: string;
}
export interface SkillDetail extends Skill {
  steps: string[];
  timeline: SkillTimelineEntry[];
}

// GET /api/memory
export type MemoryKind = string;
export interface MemoryFact {
  id: string;
  text: string;
  kind: MemoryKind;
  score?: number;
}
export interface MemorySession {
  id: string;
  ts: string;
  summary: string;
}
export interface UserCard {
  [key: string]: unknown;
}
export interface MemoryResult {
  facts: MemoryFact[];
  sessions: MemorySession[];
  user_card: UserCard;
}

// GET /api/tools
export type ToolRisk = "low" | "medium" | "high" | string;
export interface Tool {
  name: string;
  category: string;
  risk: ToolRisk;
  enabled: boolean;
  description: string;
}
export interface ToolToggleResult {
  name: string;
  enabled: boolean;
}

// GET /api/mcp
export interface McpServer {
  name: string;
  status: string;
  tools: string[];
}
export interface McpResult {
  servers: McpServer[];
}
export interface McpToggleResult {
  name: string;
  enabled: boolean;
}

// GET /api/messaging/channels
export type ChannelId = "whatsapp" | "telegram" | string;
export interface Channel {
  id: ChannelId;
  connected: boolean;
  label: string;
}

// GET /api/messaging/threads
export interface MessageThread {
  id: string;
  name: string;
  last: string;
  unread: number;
}

// GET /api/messaging/messages
export interface Message {
  from: string;
  text: string;
  ts: string;
  mine: boolean;
}

// POST /api/messaging/send
export interface SendMessageRequest {
  channel: string;
  thread: string;
  text: string;
}

// GET /api/contacts
export interface Contact {
  name: string;
  phones: string[];
  emails: string[];
}

// GET /api/schedule
export interface ScheduleJob {
  id: string;
  name: string;
  cron: string;
  next_run: string | null;
  enabled: boolean;
}
export interface CreateScheduleRequest {
  name: string;
  cron: string;
  prompt: string;
}
export interface ScheduleToggleResult {
  id: string;
  enabled: boolean;
}

// GET /api/models
export interface ModelProvider {
  name: string;
  models: string[];
}
export interface ModelRouting {
  [key: string]: unknown;
}
// One curated picker entry from jarvis/models_catalog.py.
export interface CatalogModel {
  id: string;
  label: string;
  provider: string;
  key_env: string | null; // null = local, no key needed
  local: boolean;
  note: string;
  key_present: boolean;
}
export interface ModelsConfig {
  cheap: string;
  strong: string;
  providers: ModelProvider[];
  routing: ModelRouting;
  catalog: CatalogModel[];
  keys: Record<string, boolean>; // { KEY_ENV: present }
}
export interface UpdateModelsRequest {
  cheap?: string;
  strong?: string;
  routing?: ModelRouting;
}
// POST /api/models result: success, or a needs_key prompt for an inline API key.
export interface ModelsUpdateResult {
  ok: boolean;
  needs_key?: string;
  provider?: string;
  model?: string;
}

// GET /api/cost
export interface Cost {
  today_usd: number;
  total_usd: number;
  by_model: Record<string, number>;
}

// GET /api/secrets
export interface SecretsList {
  names: string[];
}
export interface SetSecretRequest {
  name: string;
  value: string;
}

// GET /api/google/status
export interface GoogleStatus {
  logged_in: boolean;
  email?: string;
  scopes: string[];
}
export interface GoogleLoginResult {
  started: boolean;
  url?: string;
}

// GET /api/voice/state (SSE)
export type VoiceStateName = "idle" | "listening" | "thinking" | "speaking";
export interface VoiceState {
  state: VoiceStateName;
  amplitude: number;
}
export interface SayRequest {
  text: string;
}

// Generic ok envelope
export interface Ok {
  ok: boolean;
}

// ── Live Canvas / A2UI ──────────────────────────────────────────────────────
// GET /api/canvas (one-shot) + GET /api/canvas/state (SSE)
export type CanvasKind = "empty" | "html" | "markdown" | "image" | "json";
export interface CanvasState {
  kind: CanvasKind;
  content: string; // html string, markdown, image data-uri/url, or JSON text
  title: string;
  ts: number;
}
export interface SetCanvasRequest {
  kind: CanvasKind;
  content: string;
  title?: string;
}

// ── Skills marketplace (agentskills.io-style) ───────────────────────────────
// GET /api/skillhub
export interface HubSkill {
  id: string;
  name: string;
  description: string;
  author: string;
  tags: string[];
  installed: boolean;
  url?: string;
}
// POST /api/skillhub/install
export interface HubInstallResult {
  ok: boolean;
  name: string;
  installed: boolean;
  error?: string;
}

// ── Screenshots (ScreenshotX integration) ───────────────────────────────────
export interface Screenshot {
  name: string;
  ts: number;
  size: number;
}
export interface ScreenshotsResult {
  dir: string;
  installed: boolean;
  items: Screenshot[];
  permission_denied?: boolean; // macOS blocked reading the Desktop folder
}
