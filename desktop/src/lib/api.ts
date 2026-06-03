// The ONLY module that knows URLs. One typed async function per endpoint.
// Everything goes through the Vite /api proxy -> http://127.0.0.1:8765.
import type {
  CanvasState,
  Channel,
  ChatEvent,
  ConversationMessage,
  Contact,
  Cost,
  GoogleLoginResult,
  GoogleStatus,
  Health,
  HubInstallResult,
  HubSkill,
  McpResult,
  McpToggleResult,
  MemoryResult,
  Message,
  MessageThread,
  ModelsConfig,
  ModelsUpdateResult,
  Ok,
  ScheduleJob,
  ScheduleToggleResult,
  ScreenshotsResult,
  SecretsList,
  SetCanvasRequest,
  Skill,
  SkillDetail,
  Status,
  Tool,
  ToolToggleResult,
  UpdateModelsRequest,
  VoiceState,
} from "./types";

// Dev (vite) proxies /api -> 127.0.0.1:8765. The PACKAGED app has no proxy and
// is served from tauri://localhost, so it must hit the backend directly. The
// backend's CORS allows the tauri://localhost origin.
const BASE =
  typeof window !== "undefined" && "__TAURI_INTERNALS__" in window
    ? "http://127.0.0.1:8765/api"
    : "/api";

class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

async function request<T>(
  path: string,
  init?: RequestInit & { json?: unknown },
): Promise<T> {
  const { json, headers, ...rest } = init ?? {};
  const res = await fetch(`${BASE}${path}`, {
    ...rest,
    headers: {
      ...(json !== undefined ? { "Content-Type": "application/json" } : {}),
      ...headers,
    },
    body: json !== undefined ? JSON.stringify(json) : rest.body,
  });
  if (!res.ok) {
    const body = await res.text().catch(() => "");
    throw new ApiError(res.status, body || res.statusText);
  }
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

function qs(params: Record<string, string | undefined>): string {
  const entries = Object.entries(params).filter(
    ([, v]) => v !== undefined && v !== "",
  ) as [string, string][];
  if (entries.length === 0) return "";
  return "?" + new URLSearchParams(entries).toString();
}

// ── Health / Status / Cost ────────────────────────────────────────────────
export const getHealth = () => request<Health>("/health");
export const getStatus = () => request<Status>("/status");
export const getCost = () => request<Cost>("/cost");

// ── Skills ────────────────────────────────────────────────────────────────
export const getSkills = () => request<Skill[]>("/skills");
export const getSkill = (name: string) =>
  request<SkillDetail>(`/skills/${encodeURIComponent(name)}`);

// ── Memory ────────────────────────────────────────────────────────────────
export const getMemory = (q?: string, kind?: string) =>
  request<MemoryResult>(`/memory${qs({ q, kind })}`);

// ── Conversation history (voice + chat) ─────────────────────────────────────
export const getConversation = () =>
  request<ConversationMessage[]>("/messages");

// ── Tools / MCP ───────────────────────────────────────────────────────────
export const getTools = () => request<Tool[]>("/tools");
export const toggleTool = (name: string) =>
  request<ToolToggleResult>(`/tools/${encodeURIComponent(name)}/toggle`, {
    method: "POST",
  });
export const getMcp = () => request<McpResult>("/mcp");
export const toggleMcp = (name: string) =>
  request<McpToggleResult>(`/mcp/${encodeURIComponent(name)}/toggle`, {
    method: "POST",
  });

// ── Messaging ─────────────────────────────────────────────────────────────
export const getChannels = () => request<Channel[]>("/messaging/channels");
export const getThreads = (channel: string) =>
  request<MessageThread[]>(`/messaging/threads${qs({ channel })}`);
export const getMessages = (channel: string, thread: string) =>
  request<Message[]>(`/messaging/messages${qs({ channel, thread })}`);
export const sendMessage = (channel: string, thread: string, text: string) =>
  request<Ok>("/messaging/send", {
    method: "POST",
    json: { channel, thread, text },
  });

// ── Contacts ──────────────────────────────────────────────────────────────
export const getContacts = (q?: string) =>
  request<Contact[]>(`/contacts${qs({ q })}`);

// ── Schedule ──────────────────────────────────────────────────────────────
export const getSchedule = () => request<ScheduleJob[]>("/schedule");
export const createScheduleJob = (
  name: string,
  cron: string,
  prompt: string,
) =>
  request<ScheduleJob>("/schedule", {
    method: "POST",
    json: { name, cron, prompt },
  });
export const deleteScheduleJob = (id: string) =>
  request<Ok>(`/schedule/${encodeURIComponent(id)}`, { method: "DELETE" });
export const toggleScheduleJob = (id: string) =>
  request<ScheduleToggleResult>(
    `/schedule/${encodeURIComponent(id)}/toggle`,
    { method: "POST" },
  );

// ── Models ────────────────────────────────────────────────────────────────
export const getModels = () => request<ModelsConfig>("/models");
export const updateModels = (body: UpdateModelsRequest) =>
  request<ModelsUpdateResult>("/models", { method: "POST", json: body });

// ── Secrets ───────────────────────────────────────────────────────────────
export const getSecrets = () => request<SecretsList>("/secrets");
export const setSecret = (name: string, value: string) =>
  request<Ok>("/secrets", { method: "POST", json: { name, value } });
export const deleteSecret = (name: string) =>
  request<Ok>(`/secrets/${encodeURIComponent(name)}`, { method: "DELETE" });

// ── Google ────────────────────────────────────────────────────────────────
export const getGoogleStatus = () => request<GoogleStatus>("/google/status");
export const googleLogin = () =>
  request<GoogleLoginResult>("/google/login", { method: "POST" });

// ── Voice ─────────────────────────────────────────────────────────────────
export const voiceListen = () =>
  request<Ok>("/voice/listen", { method: "POST" });
export const voiceSay = (text: string) =>
  request<Ok>("/voice/say", { method: "POST", json: { text } });
/**
 * Dictate one utterance. Blocks up to ~25s while the always-on voice agent
 * records + transcribes via the mic, then returns the text ("" on timeout).
 * The backend never opens the mic itself, so there's no device conflict.
 */
export const dictate = () =>
  request<{ text: string }>("/voice/dictate", { method: "POST" });

// ── Files ─────────────────────────────────────────────────────────────────
/** Absolute URL for an <img src> of a local file — works in dev (proxy) and packaged (direct). */
export const fileSrc = (path: string) =>
  `${BASE}/file?path=${encodeURIComponent(path)}`;

/** Is an attachment path a folder or a file? (the webview can't stat paths). */
export const pathInfo = (path: string) =>
  request<{ exists: boolean; is_dir: boolean; name: string }>(
    `/path/info${qs({ path })}`,
  );

// ── Live Canvas / A2UI ────────────────────────────────────────────────────
export const getCanvas = () => request<CanvasState>("/canvas");
export const setCanvas = (body: SetCanvasRequest) =>
  request<Ok>("/canvas", { method: "POST", json: body });
export const clearCanvas = () =>
  request<Ok>("/canvas/clear", { method: "POST" });

// ── Skills marketplace ─────────────────────────────────────────────────────
export const getSkillHub = (q?: string) =>
  request<HubSkill[]>(`/skillhub${qs({ q })}`);
export const installSkill = (id: string) =>
  request<HubInstallResult>("/skillhub/install", {
    method: "POST",
    json: { id },
  });

// ── Screenshots (ScreenshotX) ───────────────────────────────────────────────
export const getScreenshots = () => request<ScreenshotsResult>("/screenshots");
export const captureScreenshot = (region = false) =>
  request<{ ok: boolean; name: string | null }>(
    `/screenshots/capture${region ? "?region=true" : ""}`,
    { method: "POST" },
  );
export const openScreenshotX = () =>
  request<{ ok: boolean; installed: boolean }>("/screenshots/open", {
    method: "POST",
  });
/** Absolute URL for an <img src> — works in dev (proxy) and packaged (direct). */
export const screenshotFileUrl = (name: string) =>
  `${BASE}/screenshots/file?name=${encodeURIComponent(name)}`;

// ── SSE helpers ───────────────────────────────────────────────────────────

/** Subscribe to the live Canvas state SSE at GET /api/canvas/state. */
export function subscribeCanvas(
  onState: (state: CanvasState) => void,
  opts?: { onError?: (err: unknown) => void },
): () => void {
  const es = new EventSource(`${BASE}/canvas/state`);
  es.onmessage = (ev) => {
    try {
      onState(JSON.parse(ev.data) as CanvasState);
    } catch {
      // ignore
    }
  };
  es.onerror = (ev) => opts?.onError?.(ev);
  return () => es.close();
}

/**
 * Stream a chat completion. POST /api/chat returns text/event-stream.
 * We use fetch + a manual SSE parser because EventSource can't POST a body.
 * Returns an abort function to cancel the stream.
 */
export function streamChat(
  text: string,
  onEvent: (event: ChatEvent) => void,
  opts?: {
    agent?: string;
    attachments?: string[];
    onError?: (err: unknown) => void;
    onClose?: () => void;
  },
): () => void {
  const controller = new AbortController();

  (async () => {
    try {
      const res = await fetch(`${BASE}/chat`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Accept: "text/event-stream",
        },
        body: JSON.stringify({
          text,
          agent: opts?.agent,
          attachments: opts?.attachments,
        }),
        signal: controller.signal,
      });
      if (!res.ok || !res.body) {
        throw new ApiError(res.status, res.statusText);
      }
      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";

      for (;;) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });

        // SSE frames are separated by a blank line.
        let sep: number;
        while ((sep = buffer.indexOf("\n\n")) !== -1) {
          const frame = buffer.slice(0, sep);
          buffer = buffer.slice(sep + 2);
          const data = parseSseData(frame);
          if (data === null) continue;
          if (data === "[DONE]") {
            opts?.onClose?.();
            return;
          }
          try {
            onEvent(JSON.parse(data) as ChatEvent);
          } catch {
            // ignore malformed frame
          }
        }
      }
      opts?.onClose?.();
    } catch (err) {
      if ((err as { name?: string })?.name === "AbortError") return;
      opts?.onError?.(err);
    }
  })();

  return () => controller.abort();
}

/** Extract the concatenated `data:` payload from a single SSE frame. */
function parseSseData(frame: string): string | null {
  const lines = frame.split("\n");
  const data: string[] = [];
  for (const line of lines) {
    if (line.startsWith("data:")) {
      data.push(line.slice(5).replace(/^ /, ""));
    }
  }
  return data.length ? data.join("\n") : null;
}

/**
 * Subscribe to the live voice state SSE at GET /api/voice/state.
 * Uses EventSource. Returns an unsubscribe function.
 */
export function subscribeVoice(
  onState: (state: VoiceState) => void,
  opts?: { onError?: (err: unknown) => void },
): () => void {
  const es = new EventSource(`${BASE}/voice/state`);
  es.onmessage = (ev) => {
    try {
      onState(JSON.parse(ev.data) as VoiceState);
    } catch {
      // ignore
    }
  };
  es.onerror = (ev) => opts?.onError?.(ev);
  return () => es.close();
}

export { ApiError };
