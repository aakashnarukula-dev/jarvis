import { useEffect, useMemo, useRef, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { ArrowUp, Mic, Square, Wrench } from "lucide-react";
import { getSkills, streamChat, voiceListen } from "../lib/api";
import type { ChatEvent, Skill, VoiceStateName } from "../lib/types";
import { useStore } from "../lib/store";
import { Button } from "../components/ui";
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
    if (!raw || streaming) return;
    const { agent, body } = parseAgent(raw);

    setInput("");
    setShowSlash(false);
    setMsgs((l) => [
      ...l,
      { role: "user", parts: [{ kind: "text", text: raw }], agent },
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
        <div className="flex items-center gap-1.5 text-[11px] text-muted">
          <span className={`h-2 w-2 rounded-full ${voiceDot[voice.state]}`} />
          {voice.state}
        </div>
      }
    >
      <div className="mx-auto flex h-full max-w-3xl flex-col">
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

          <div className="flex items-end gap-2">
            <Button
              size="icon"
              variant={voice.state === "listening" ? "primary" : "ghost"}
              title="Voice listen"
              onClick={() => void voiceListen()}
            >
              <Mic size={15} />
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
                disabled={!input.trim()}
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
