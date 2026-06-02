import { useEffect, useMemo, useRef, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import {
  ArrowUp,
  Check,
  ChevronDown,
  Cpu,
  File as FileIcon,
  FileText,
  KeyRound,
  Mic,
  Paperclip,
  Save,
  Square,
  Wrench,
  X,
} from "lucide-react";
import {
  ApiError,
  dictate,
  fileSrc,
  getModels,
  getSkills,
  setSecret,
  streamChat,
  updateModels,
} from "../lib/api";
import type {
  CatalogModel,
  ChatEvent,
  ModelsConfig,
  ModelsUpdateResult,
  Skill,
  VoiceStateName,
} from "../lib/types";
import { useStore } from "../lib/store";
import { Button, Input } from "../components/ui";
import { PanelShell } from "./PanelShell";
import { Markdown } from "./chat/Markdown";
import { SkillDocPopover } from "./chat/SkillPopover";

// ── message model ──────────────────────────────────────────────────────────
// Assistant turns interleave streamed text with `tool` events. We keep an
// ordered list of parts so "↳ used <tool>" chips render where they happened.
type Part =
  | { kind: "text"; text: string }
  | { kind: "tool"; name: string };

interface Msg {
  role: "user" | "assistant";
  parts: Part[];
  agent?: string; // routing target (@agent) for this turn
}

const voiceDot: Record<VoiceStateName, string> = {
  idle: "bg-muted",
  listening: "bg-accent animate-pulse",
  thinking: "bg-amber-400 animate-pulse",
  speaking: "bg-emerald-400 animate-pulse",
};

/** True only inside the Tauri webview — drag-drop file paths are unavailable in a plain browser. */
function isTauri(): boolean {
  return typeof window !== "undefined" && "__TAURI_INTERNALS__" in window;
}

/** Last path segment, for displaying a dropped file's name on its chip. */
function basename(path: string): string {
  const parts = path.split(/[/\\]/);
  return parts[parts.length - 1] || path;
}

/** Lower-cased file extension (no dot), or "" if none. */
function extOf(path: string): string {
  const name = basename(path);
  const dot = name.lastIndexOf(".");
  return dot > 0 ? name.slice(dot + 1).toLowerCase() : "";
}

const IMAGE_EXTS = new Set([
  "png",
  "jpg",
  "jpeg",
  "gif",
  "webp",
  "bmp",
  "heic",
]);

/** True if the path looks like an image we can preview with an <img> thumbnail. */
function isImagePath(path: string): boolean {
  return IMAGE_EXTS.has(extOf(path));
}

/** Parse a leading `@agent` token out of the message. */
function parseAgent(text: string): { agent?: string; body: string } {
  const m = text.match(/^@([a-zA-Z][\w-]*)\s+([\s\S]+)$/);
  if (m) return { agent: m[1], body: m[2] };
  return { body: text };
}

/** Tokenize plain text into segments, marking `/skill` references as chips. */
function withSkillChips(
  text: string,
  known: Set<string>,
): Array<{ skill?: string; text: string }> {
  const out: Array<{ skill?: string; text: string }> = [];
  const re = /(^|\s)\/([a-zA-Z][\w-]*)/g;
  let last = 0;
  let m: RegExpExecArray | null;
  while ((m = re.exec(text)) !== null) {
    const name = m[2];
    if (!known.has(name)) continue;
    const start = m.index + m[1].length; // skip the leading space
    if (start > last) out.push({ text: text.slice(last, start) });
    out.push({ skill: name, text: `/${name}` });
    last = re.lastIndex;
  }
  if (last < text.length) out.push({ text: text.slice(last) });
  return out;
}

export default function Chat() {
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [input, setInput] = useState("");
  const [streaming, setStreaming] = useState(false);
  const [openDoc, setOpenDoc] = useState<string | null>(null);
  const [showSlash, setShowSlash] = useState(false);
  const [slashIdx, setSlashIdx] = useState(0);

  // Drag-dropped / picked local files (absolute paths) the agent can read on the next send.
  const [attachments, setAttachments] = useState<string[]>([]);
  const [dragOver, setDragOver] = useState(false);
  // Mic dictation in flight: blocks the mic button + shows a "listening…" state.
  const [dictating, setDictating] = useState(false);

  const abortRef = useRef<(() => void) | null>(null);
  const scrollRef = useRef<HTMLDivElement | null>(null);
  const taRef = useRef<HTMLTextAreaElement | null>(null);

  const voice = useStore((s) => s.voiceState);

  // Fetch skills once for the `/` autocomplete + chip recognition.
  const [skills, setSkills] = useState<Skill[]>([]);
  useEffect(() => {
    let alive = true;
    getSkills()
      .then((s) => alive && setSkills(s))
      .catch(() => {});
    return () => {
      alive = false;
    };
  }, []);
  const skillNames = useMemo(() => new Set(skills.map((s) => s.name)), [skills]);

  // Auto-scroll the transcript on new content.
  useEffect(() => {
    const el = scrollRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [msgs]);

  // Cancel any in-flight stream on unmount.
  useEffect(() => () => abortRef.current?.(), []);

  // ── Tauri webview drag-drop → real absolute file paths ─────────────────────
  // Browser HTML drag-drop can't read absolute paths; Tauri's native event can.
  // File CONTENT is never read here — only the paths are captured and later
  // handed to the Python backend, which opens them with the agent's tools.
  // Guarded so a plain browser (dev) silently skips it instead of crashing.
  useEffect(() => {
    if (!isTauri()) return;
    let unlisten: (() => void) | null = null;
    let cancelled = false;
    (async () => {
      try {
        const { getCurrentWebview } = await import("@tauri-apps/api/webview");
        const un = await getCurrentWebview().onDragDropEvent((e) => {
          if (e.payload.type === "over" || e.payload.type === "enter") {
            setDragOver(true);
          } else if (e.payload.type === "drop") {
            const dropped = e.payload.paths;
            setDragOver(false);
            setAttachments((prev) => {
              const merged = [...prev];
              for (const p of dropped) {
                if (!merged.includes(p)) merged.push(p);
              }
              return merged;
            });
          } else {
            // leave / cancel
            setDragOver(false);
          }
        });
        if (cancelled) un();
        else unlisten = un;
      } catch {
        // Not in a Tauri webview, or the API is unavailable — skip silently.
      }
    })();
    return () => {
      cancelled = true;
      unlisten?.();
    };
  }, []);

  /** Merge new absolute paths into `attachments`, de-duped, preserving order. */
  function addAttachments(paths: string[]) {
    setAttachments((prev) => {
      const merged = [...prev];
      for (const p of paths) if (p && !merged.includes(p)) merged.push(p);
      return merged;
    });
  }

  function removeAttachment(path: string) {
    setAttachments((prev) => prev.filter((p) => p !== path));
  }

  // ── attach button → native file picker (Tauri dialog plugin) ───────────────
  // Dynamic-imported so a plain browser never tries to load the Tauri module.
  // Returns real absolute paths the Python backend can open with the agent.
  async function pickFiles() {
    if (!isTauri()) return; // no native picker outside the Tauri webview
    try {
      const { open } = await import("@tauri-apps/plugin-dialog");
      const picked = await open({ multiple: true });
      if (picked == null) return; // cancelled
      const paths = Array.isArray(picked) ? picked : [picked];
      addAttachments(paths);
    } catch {
      // dialog plugin unavailable — skip silently.
    }
  }

  // ── mic button → dictate one utterance into the composer ───────────────────
  // POST /api/voice/dictate blocks up to ~25s while the always-on voice agent
  // records + transcribes; the returned text is APPENDED (not auto-sent) so the
  // user can review/edit before sending. Works in plain browser too (it's HTTP).
  async function runDictate() {
    if (dictating) return;
    setDictating(true);
    try {
      const { text } = await dictate();
      const t = text.trim();
      if (t) {
        setInput((prev) => (prev ? `${prev}${/\s$/.test(prev) ? "" : " "}${t}` : t));
        taRef.current?.focus();
      }
    } catch {
      // transcription failed / timed out — leave the composer untouched.
    } finally {
      setDictating(false);
    }
  }

  // ── slash autocomplete: active when the current "word" begins with "/" ─────
  const slashQuery = useMemo(() => {
    const m = input.match(/(?:^|\s)\/([a-zA-Z][\w-]*)?$/);
    return m ? (m[1] ?? "") : null;
  }, [input]);
  const slashMatches = useMemo(() => {
    if (slashQuery === null) return [];
    const q = slashQuery.toLowerCase();
    return skills.filter((s) => s.name.toLowerCase().startsWith(q)).slice(0, 6);
  }, [slashQuery, skills]);

  useEffect(() => {
    setShowSlash(slashQuery !== null && slashMatches.length > 0);
    setSlashIdx(0);
  }, [slashQuery, slashMatches.length]);

  function insertSkill(name: string) {
    setInput((prev) => prev.replace(/(?:^|\s)\/([a-zA-Z][\w-]*)?$/, (full) => {
      const lead = full.startsWith("/") ? "" : full[0];
      return `${lead}/${name} `;
    }));
    setShowSlash(false);
    taRef.current?.focus();
  }

  function appendText(chunk: string) {
    setMsgs((l) => {
      const next = [...l];
      const last = next[next.length - 1];
      if (last?.role !== "assistant") return next;
      const parts = [...last.parts];
      const tail = parts[parts.length - 1];
      if (tail?.kind === "text") {
        parts[parts.length - 1] = { kind: "text", text: tail.text + chunk };
      } else {
        parts.push({ kind: "text", text: chunk });
      }
      next[next.length - 1] = { ...last, parts };
      return next;
    });
  }

  function appendTool(name: string) {
    setMsgs((l) => {
      const next = [...l];
      const last = next[next.length - 1];
      if (last?.role !== "assistant") return next;
      next[next.length - 1] = {
        ...last,
        parts: [...last.parts, { kind: "tool", name }],
      };
      return next;
    });
  }

  function send() {
    const raw = input.trim();
    const sending = attachments;
    if ((!raw && sending.length === 0) || streaming) return;
    const { agent, body } = parseAgent(raw);

    // Show the dropped files inline with the user's turn so the transcript is honest.
    const userText =
      sending.length > 0
        ? `${raw}${raw ? "\n\n" : ""}📎 ${sending.map(basename).join(", ")}`
        : raw;

    setInput("");
    setShowSlash(false);
    setAttachments([]);
    setMsgs((l) => [
      ...l,
      { role: "user", parts: [{ kind: "text", text: userText }], agent },
      { role: "assistant", parts: [], agent },
    ]);
    setStreaming(true);

    abortRef.current = streamChat(
      body,
      (ev: ChatEvent) => {
        if (ev.type === "token") appendText(ev.text);
        else if (ev.type === "tool") appendTool(ev.name);
        else if (ev.type === "done") {
          // Replace any streamed text with the canonical reply, keep tool chips.
          setMsgs((l) => {
            const next = [...l];
            const last = next[next.length - 1];
            if (last?.role !== "assistant") return next;
            const tools = last.parts.filter((p) => p.kind === "tool");
            next[next.length - 1] = {
              ...last,
              parts: [...tools, { kind: "text", text: ev.reply }],
            };
            return next;
          });
        }
      },
      {
        agent,
        attachments: sending.length > 0 ? sending : undefined,
        onClose: () => {
          setStreaming(false);
          abortRef.current = null;
        },
        onError: (e) => {
          appendText(`\n\n_error: ${e instanceof Error ? e.message : String(e)}_`);
          setStreaming(false);
          abortRef.current = null;
        },
      },
    );
  }

  function stop() {
    abortRef.current?.();
    abortRef.current = null;
    setStreaming(false);
  }

  function onKeyDown(e: React.KeyboardEvent<HTMLTextAreaElement>) {
    if (showSlash) {
      if (e.key === "ArrowDown") {
        e.preventDefault();
        setSlashIdx((i) => (i + 1) % slashMatches.length);
        return;
      }
      if (e.key === "ArrowUp") {
        e.preventDefault();
        setSlashIdx((i) => (i - 1 + slashMatches.length) % slashMatches.length);
        return;
      }
      if (e.key === "Tab" || (e.key === "Enter" && !e.shiftKey)) {
        e.preventDefault();
        insertSkill(slashMatches[slashIdx].name);
        return;
      }
      if (e.key === "Escape") {
        e.preventDefault();
        setShowSlash(false);
        return;
      }
    }
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      send();
    }
  }

  const empty = msgs.length === 0;

  return (
    <PanelShell
      title="Chat"
      subtitle="Streaming agent conversation — POST /api/chat"
      actions={
        <div className="flex items-center gap-3">
          <ModelQuickSwitch />
          <div className="flex items-center gap-1.5 text-[11px] text-muted">
            <span className={`h-2 w-2 rounded-full ${voiceDot[voice.state]}`} />
            {voice.state}
          </div>
        </div>
      }
    >
      <div className="relative mx-auto flex h-full max-w-3xl flex-col">
        {/* drag-over highlight (Tauri native file drop) */}
        <AnimatePresence>
          {dragOver ? (
            <motion.div
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              transition={{ duration: 0.12 }}
              className="pointer-events-none absolute inset-0 z-30 flex items-center justify-center rounded-lg border-2 border-dashed border-accent/70 bg-accent/[0.06]"
            >
              <div className="flex items-center gap-2 rounded-md border border-accent/50 bg-panel px-3 py-2 text-[13px] text-accent">
                <FileText size={14} />
                Drop files to attach
              </div>
            </motion.div>
          ) : null}
        </AnimatePresence>

        {/* transcript */}
        <div ref={scrollRef} className="flex-1 space-y-3 overflow-auto pb-4">
          {empty ? (
            <EmptyState />
          ) : (
            msgs.map((m, i) => (
              <MessageBubble
                key={i}
                msg={m}
                skillNames={skillNames}
                openDoc={openDoc}
                setOpenDoc={setOpenDoc}
                streaming={streaming && i === msgs.length - 1 && m.role === "assistant"}
              />
            ))
          )}
        </div>

        {/* composer */}
        <div className="relative border-t border-border pt-3">
          <AnimatePresence>
            {showSlash ? (
              <motion.div
                initial={{ opacity: 0, y: 4 }}
                animate={{ opacity: 1, y: 0 }}
                exit={{ opacity: 0, y: 4 }}
                transition={{ duration: 0.1 }}
                className="absolute bottom-full left-10 z-20 mb-1 w-64 overflow-hidden rounded-md border border-border bg-panel shadow-xl"
              >
                <div className="border-b border-border px-2 py-1 text-[10px] uppercase tracking-wide text-muted">
                  skills
                </div>
                {slashMatches.map((s, idx) => (
                  <button
                    key={s.name}
                    onMouseEnter={() => setSlashIdx(idx)}
                    onClick={() => insertSkill(s.name)}
                    className={`flex w-full flex-col items-start px-2 py-1.5 text-left ${
                      idx === slashIdx ? "bg-accent/10" : "hover:bg-bg/60"
                    }`}
                  >
                    <span className="text-[12px] text-accent">/{s.name}</span>
                    <span className="line-clamp-1 text-[11px] text-muted">
                      {s.description}
                    </span>
                  </button>
                ))}
              </motion.div>
            ) : null}
          </AnimatePresence>

          {attachments.length > 0 ? (
            <div className="mb-2 flex flex-wrap gap-1.5">
              {attachments.map((path) => (
                <AttachmentPreview
                  key={path}
                  path={path}
                  onRemove={() => removeAttachment(path)}
                />
              ))}
            </div>
          ) : null}

          <div className="flex items-end gap-2">
            <Button
              size="icon"
              variant={
                dictating || voice.state === "listening" ? "primary" : "ghost"
              }
              title={dictating ? "Listening…" : "Dictate (mic → text)"}
              disabled={dictating}
              onClick={() => void runDictate()}
            >
              <Mic size={15} className={dictating ? "animate-pulse" : ""} />
            </Button>

            <Button
              size="icon"
              variant="ghost"
              title={isTauri() ? "Attach files" : "Attach (desktop app only)"}
              disabled={!isTauri()}
              onClick={() => void pickFiles()}
            >
              <Paperclip size={15} />
            </Button>

            <div className="flex-1">
              <textarea
                ref={taRef}
                value={input}
                rows={1}
                placeholder="Message Jarvis…  (@agent to route, / for skills, ⇧⏎ newline)"
                onChange={(e) => setInput(e.target.value)}
                onKeyDown={onKeyDown}
                className="max-h-40 min-h-[2rem] w-full resize-none rounded-md border border-border bg-bg px-3 py-1.5 text-[13px] leading-relaxed text-fg placeholder:text-muted focus:border-accent/70 focus:outline-none"
              />
            </div>

            {streaming ? (
              <Button size="icon" variant="danger" title="Stop" onClick={stop}>
                <Square size={13} />
              </Button>
            ) : (
              <Button
                size="icon"
                variant="primary"
                title="Send (⏎)"
                onClick={send}
                disabled={!input.trim() && attachments.length === 0}
              >
                <ArrowUp size={15} />
              </Button>
            )}
          </div>
        </div>
      </div>
    </PanelShell>
  );
}

// ── composer attachment previews ─────────────────────────────────────────────
// Image files (png/jpg/jpeg/gif/webp/bmp/heic) render as a small thumbnail via
// GET /api/file?path=…; everything else renders as a file chip with an icon.
// Both show the filename and a ✕ remove button. The actual file is opened only
// later by the Python agent when the attachment list is sent with the message.

function AttachmentPreview({
  path,
  onRemove,
}: {
  path: string;
  onRemove: () => void;
}) {
  const name = basename(path);
  const ext = extOf(path);
  const [broken, setBroken] = useState(false);

  if (isImagePath(path) && !broken) {
    return (
      <div
        title={path}
        className="group relative h-12 w-12 overflow-hidden rounded-md border border-border bg-bg/60"
      >
        <img
          src={fileSrc(path)}
          alt={name}
          onError={() => setBroken(true)}
          className="h-full w-full object-cover"
        />
        <button
          onClick={onRemove}
          title="Remove"
          className="absolute right-0.5 top-0.5 flex h-4 w-4 items-center justify-center rounded-full bg-bg/80 text-muted opacity-0 transition-opacity group-hover:opacity-100 hover:text-fg"
        >
          <X size={10} />
        </button>
      </div>
    );
  }

  return (
    <span
      title={path}
      className="inline-flex max-w-[14rem] items-center gap-1 rounded border border-border bg-bg/60 px-1.5 py-0.5 text-[11px] text-fg"
    >
      <FileIcon size={11} className="shrink-0 text-accent" />
      <span className="truncate">{name}</span>
      {ext ? (
        <span className="shrink-0 uppercase text-muted">{ext}</span>
      ) : null}
      <button
        onClick={onRemove}
        title="Remove"
        className="shrink-0 text-muted hover:text-fg"
      >
        <X size={11} />
      </button>
    </span>
  );
}

// ── transcript pieces ──────────────────────────────────────────────────────

function EmptyState() {
  return (
    <div className="flex h-full flex-col items-center justify-center gap-2 text-center text-muted">
      <p className="text-sm text-fg">Talk to Jarvis</p>
      <p className="max-w-sm text-xs leading-relaxed">
        Streams over SSE. Start a message with{" "}
        <code className="text-accent">@orchestrator</code> to route to an agent,
        or type <code className="text-accent">/</code> to reference a skill.
      </p>
    </div>
  );
}

function ToolChip({ name }: { name: string }) {
  return (
    <span className="my-0.5 inline-flex items-center gap-1 rounded border border-border bg-bg/60 px-1.5 py-0.5 text-[11px] text-muted">
      <Wrench size={10} className="text-accent" />
      <span className="text-muted">↳ used</span>
      <span className="text-fg">{name}</span>
    </span>
  );
}

function RoutingChip({ agent }: { agent: string }) {
  return (
    <span className="mb-1 inline-flex items-center gap-1 rounded border border-accent/50 bg-accent/10 px-1.5 py-0.5 text-[10px] font-medium uppercase tracking-wide text-accent">
      → {agent}
    </span>
  );
}

function MessageBubble({
  msg,
  skillNames,
  openDoc,
  setOpenDoc,
  streaming,
}: {
  msg: Msg;
  skillNames: Set<string>;
  openDoc: string | null;
  setOpenDoc: (n: string | null) => void;
  streaming: boolean;
}) {
  const isUser = msg.role === "user";
  const textParts = msg.parts.filter((p) => p.kind === "text") as Array<{
    kind: "text";
    text: string;
  }>;
  const hasContent = msg.parts.length > 0;

  return (
    <motion.div
      initial={{ opacity: 0, y: 4 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.14 }}
      className={
        isUser
          ? "ml-auto max-w-[82%] rounded-lg border border-border bg-panel px-3 py-2"
          : "mr-auto max-w-[88%] rounded-lg border border-accent/25 bg-accent/[0.04] px-3 py-2"
      }
    >
      <div className="mb-0.5 flex items-center gap-2 text-[10px] uppercase tracking-wide text-muted">
        <span>{isUser ? "you" : "jarvis"}</span>
        {msg.agent ? <RoutingChip agent={msg.agent} /> : null}
      </div>

      {isUser ? (
        <UserText
          parts={textParts}
          skillNames={skillNames}
          openDoc={openDoc}
          setOpenDoc={setOpenDoc}
        />
      ) : (
        <div className="space-y-1">
          {msg.parts.map((p, i) =>
            p.kind === "tool" ? (
              <div key={i}>
                <ToolChip name={p.name} />
              </div>
            ) : (
              <Markdown key={i} text={p.text} />
            ),
          )}
          {streaming && !hasContent ? (
            <span className="text-[13px] text-muted">▍</span>
          ) : null}
        </div>
      )}
    </motion.div>
  );
}

/** User text with `/skill` chips that open a doc popover on click. */
function UserText({
  parts,
  skillNames,
  openDoc,
  setOpenDoc,
}: {
  parts: Array<{ kind: "text"; text: string }>;
  skillNames: Set<string>;
  openDoc: string | null;
  setOpenDoc: (n: string | null) => void;
}) {
  const text = parts.map((p) => p.text).join("");
  const segs = withSkillChips(text, skillNames);
  return (
    <div className="whitespace-pre-wrap break-words text-[13px] leading-relaxed text-fg">
      {segs.map((seg, i) =>
        seg.skill ? (
          <span key={i} className="relative inline-block">
            <button
              onClick={() =>
                setOpenDoc(openDoc === seg.skill ? null : seg.skill!)
              }
              className="rounded border border-accent/40 bg-accent/10 px-1 py-px text-[12px] text-accent hover:bg-accent/20"
            >
              {seg.text}
            </button>
            {openDoc === seg.skill ? (
              <SkillDocPopover
                name={seg.skill}
                onClose={() => setOpenDoc(null)}
              />
            ) : null}
          </span>
        ) : (
          <span key={i}>{seg.text}</span>
        ),
      )}
    </div>
  );
}

// ── in-chat model quick-switch ──────────────────────────────────────────────
// A compact picker for the STRONG model, living in the Chat header. The full
// Models panel still owns fast/cheap, routing and provider-key management; this
// is just a fast switch for the model you're actively reasoning with.

/** Group catalog entries by provider, preserving catalog order. */
function groupByProvider(
  catalog: CatalogModel[],
): { provider: string; models: CatalogModel[] }[] {
  const order: string[] = [];
  for (const m of catalog) if (!order.includes(m.provider)) order.push(m.provider);
  return order.map((provider) => ({
    provider,
    models: catalog.filter((m) => m.provider === provider),
  }));
}

function ModelQuickSwitch() {
  const [cfg, setCfg] = useState<ModelsConfig | null>(null);
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // When a switch returns needs_key, hold the prompt + the pending model id.
  const [keyPrompt, setKeyPrompt] = useState<ModelsUpdateResult | null>(null);
  const [pendingId, setPendingId] = useState<string | null>(null);
  const [keyValue, setKeyValue] = useState("");

  const rootRef = useRef<HTMLDivElement | null>(null);

  function refresh() {
    getModels()
      .then(setCfg)
      .catch(() => {});
  }
  useEffect(() => {
    refresh();
  }, []);

  // Close on outside click / Escape.
  useEffect(() => {
    if (!open) return;
    function onDown(e: MouseEvent) {
      if (rootRef.current && !rootRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    }
    function onKey(e: KeyboardEvent) {
      if (e.key === "Escape") setOpen(false);
    }
    window.addEventListener("mousedown", onDown);
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("mousedown", onDown);
      window.removeEventListener("keydown", onKey);
    };
  }, [open]);

  const catalog = cfg?.catalog ?? [];
  const groups = useMemo(() => groupByProvider(catalog), [catalog]);
  const strong = cfg?.strong ?? "";
  const current = catalog.find((m) => m.id === strong);
  const label = current?.label ?? (strong || "model");

  async function applyStrong(id: string): Promise<ModelsUpdateResult | null> {
    return updateModels({ strong: id });
  }

  async function pick(id: string) {
    if (id === strong) {
      setOpen(false);
      return;
    }
    setBusy(true);
    setError(null);
    setKeyPrompt(null);
    setPendingId(id);
    try {
      const res = await applyStrong(id);
      if (res && res.ok === false && res.needs_key) {
        setKeyPrompt(res); // keep the dropdown open for the inline key input
      } else {
        setOpen(false);
        setPendingId(null);
        refresh();
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to switch model.");
    } finally {
      setBusy(false);
    }
  }

  async function submitKey() {
    if (!keyPrompt?.needs_key || !pendingId || !keyValue.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const stored = await setSecret(keyPrompt.needs_key, keyValue.trim());
      if (!stored.ok) {
        setError(`Could not save ${keyPrompt.needs_key} to the Keychain.`);
        return;
      }
      setKeyValue("");
      const res = await applyStrong(pendingId);
      if (res && res.ok === false && res.needs_key) {
        setError("Key saved but the model still reports it as missing.");
      } else {
        setKeyPrompt(null);
        setPendingId(null);
        setOpen(false);
        refresh();
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to save key.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div ref={rootRef} className="relative">
      <button
        onClick={() => setOpen((o) => !o)}
        title="Switch model (strong)"
        className="flex items-center gap-1.5 rounded-md border border-border bg-panel px-2 py-1 text-[11px] text-fg hover:border-muted"
      >
        <Cpu size={12} className="text-accent" />
        <span className="max-w-[12rem] truncate font-mono">{label}</span>
        <ChevronDown size={12} className="text-muted" />
      </button>

      <AnimatePresence>
        {open ? (
          <motion.div
            initial={{ opacity: 0, y: -4 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -4 }}
            transition={{ duration: 0.1 }}
            className="absolute right-0 top-full z-40 mt-1 w-72 overflow-hidden rounded-md border border-border bg-panel shadow-xl"
          >
            <div className="flex items-center justify-between border-b border-border px-2 py-1 text-[10px] uppercase tracking-wide text-muted">
              <span>strong model</span>
              <span className="normal-case text-muted/80">✓ key set · 🔑 needs key</span>
            </div>

            {keyPrompt?.needs_key ? (
              <div className="border-b border-amber-500/30 bg-amber-500/5 p-2.5">
                <div className="mb-1.5 flex items-center gap-1.5 text-[12px] text-amber-300">
                  <KeyRound size={12} />
                  {catalog.find((m) => m.id === pendingId)?.label ??
                    keyPrompt.model}{" "}
                  needs <code className="text-amber-200">{keyPrompt.needs_key}</code>
                </div>
                <div className="flex gap-2">
                  <Input
                    type="password"
                    autoFocus
                    placeholder={`Paste ${keyPrompt.needs_key}…`}
                    value={keyValue}
                    onChange={(e) => setKeyValue(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter") void submitKey();
                    }}
                  />
                  <Button
                    variant="primary"
                    size="sm"
                    disabled={busy || !keyValue.trim()}
                    onClick={() => void submitKey()}
                  >
                    <Save size={12} />
                    {busy ? "…" : "Save"}
                  </Button>
                </div>
                <p className="mt-1 text-[10px] text-muted">
                  Stored in the macOS Keychain. The key value is never shown.
                </p>
              </div>
            ) : null}

            {error ? (
              <div className="border-b border-red-500/30 bg-red-500/10 px-2.5 py-1.5 text-[11px] text-red-400">
                {error}
              </div>
            ) : null}

            <div className="max-h-72 overflow-auto">
              {groups.length === 0 ? (
                <div className="px-2.5 py-2 text-[11px] text-muted">
                  No models in the catalog.
                </div>
              ) : (
                groups.map((g) => (
                  <div key={g.provider}>
                    <div className="bg-bg/40 px-2 py-1 text-[10px] uppercase tracking-wide text-muted">
                      {g.provider}
                    </div>
                    {g.models.map((m) => {
                      const active = m.id === strong;
                      return (
                        <button
                          key={m.id}
                          disabled={busy}
                          onClick={() => void pick(m.id)}
                          className={`flex w-full items-center gap-2 px-2 py-1.5 text-left text-[12px] disabled:opacity-50 ${
                            active ? "bg-accent/10" : "hover:bg-bg/60"
                          }`}
                        >
                          {active ? (
                            <Check size={12} className="shrink-0 text-accent" />
                          ) : (
                            <span className="w-3 shrink-0" />
                          )}
                          <span className="min-w-0 flex-1 truncate text-fg">
                            {m.label}
                          </span>
                          <span className="shrink-0 text-[10px] text-muted">
                            {m.local ? "local" : m.key_present ? "✓" : "🔑"}
                          </span>
                        </button>
                      );
                    })}
                  </div>
                ))
              )}
            </div>
          </motion.div>
        ) : null}
      </AnimatePresence>
    </div>
  );
}
