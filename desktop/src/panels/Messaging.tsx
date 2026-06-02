import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import {
  MessageSquarePlus,
  Search,
  Send,
  WifiOff,
} from "lucide-react";
import {
  getChannels,
  getContacts,
  getMessages,
  getThreads,
  sendMessage,
} from "../lib/api";
import type { Channel, Contact, Message, MessageThread } from "../lib/types";
import { useAsync } from "../lib/useAsync";
import {
  Badge,
  Button,
  Card,
  CenteredSpinner,
  Input,
  Spinner,
} from "../components/ui";
import { cn } from "../lib/cn";
import { ErrorNote, PanelShell } from "./PanelShell";

const MESSAGE_TARGET_KEY = "jarvis.messaging.target";
const POLL_MS = 4000;

interface MessageTarget {
  name: string;
  phones: string[];
  emails: string[];
}

export default function Messaging() {
  const channels = useAsync(getChannels);
  const [channel, setChannel] = useState<string | null>(null);
  const [thread, setThread] = useState<string | null>(null);
  const [composing, setComposing] = useState(false);
  const [handoff, setHandoff] = useState<MessageTarget | null>(null);

  const activeChannel = channel ?? channels.data?.[0]?.id ?? null;

  // Pick up a "Message X" handoff stashed by the Contacts panel.
  useEffect(() => {
    try {
      const raw = sessionStorage.getItem(MESSAGE_TARGET_KEY);
      if (raw) {
        sessionStorage.removeItem(MESSAGE_TARGET_KEY);
        setHandoff(JSON.parse(raw) as MessageTarget);
        setComposing(true);
      }
    } catch {
      // ignore malformed/unavailable storage
    }
  }, []);

  const channelList = channels.data ?? [];
  const activeMeta = channelList.find((c) => c.id === activeChannel) ?? null;

  return (
    <PanelShell
      title="Messaging"
      subtitle="Unified inbox — WhatsApp / Telegram"
      onReload={channels.reload}
      actions={
        <Button
          size="sm"
          variant="primary"
          onClick={() => {
            setComposing(true);
            setHandoff(null);
          }}
        >
          <MessageSquarePlus size={13} /> New
        </Button>
      }
    >
      {channels.error ? <ErrorNote error={channels.error} /> : null}

      <div className="flex h-full min-h-0 gap-3">
        {/* Channel rail */}
        <div className="flex w-44 shrink-0 flex-col gap-1">
          {channels.loading && channelList.length === 0 ? (
            <CenteredSpinner />
          ) : (
            channelList.map((c) => (
              <ChannelPill
                key={c.id}
                channel={c}
                active={activeChannel === c.id}
                onClick={() => {
                  setChannel(c.id);
                  setThread(null);
                  setComposing(false);
                }}
              />
            ))
          )}
        </div>

        {/* Thread list */}
        {activeChannel ? (
          <ThreadList
            channel={activeChannel}
            thread={thread}
            onSelect={(id) => {
              setThread(id);
              setComposing(false);
            }}
          />
        ) : (
          <Card className="w-64 shrink-0" />
        )}

        {/* Right pane: composer (new) or message view or empty */}
        {composing && activeChannel && activeMeta ? (
          <NewMessage
            channel={activeMeta}
            initialTarget={handoff}
            onSent={(threadId) => {
              setComposing(false);
              setHandoff(null);
              setThread(threadId);
            }}
            onCancel={() => {
              setComposing(false);
              setHandoff(null);
            }}
          />
        ) : activeChannel && activeMeta && thread ? (
          <MessageView channel={activeChannel} thread={thread} connected={activeMeta.connected} />
        ) : activeMeta && !activeMeta.connected ? (
          <DisconnectedPane label={activeMeta.label} />
        ) : (
          <Card className="flex flex-1 items-center justify-center text-xs text-muted">
            Select a thread or start a new message.
          </Card>
        )}
      </div>
    </PanelShell>
  );
}

// ── Channel pill ────────────────────────────────────────────────────────────

function ChannelPill({
  channel,
  active,
  onClick,
}: {
  channel: Channel;
  active: boolean;
  onClick: () => void;
}) {
  return (
    <button
      onClick={onClick}
      className={cn(
        "flex items-center justify-between gap-2 rounded-md border px-2.5 py-1.5 text-left text-[13px] transition-colors",
        active
          ? "border-accent/50 bg-accent/10 text-accent"
          : "border-border text-fg hover:bg-bg/60",
      )}
    >
      <span className="flex items-center gap-2 truncate">
        <span
          className={cn(
            "h-2 w-2 shrink-0 rounded-full",
            channel.connected ? "bg-emerald-400" : "bg-muted",
          )}
          title={channel.connected ? "connected" : "disconnected"}
        />
        <span className="truncate">{channel.label}</span>
      </span>
    </button>
  );
}

// ── Thread list ─────────────────────────────────────────────────────────────

function ThreadList({
  channel,
  thread,
  onSelect,
}: {
  channel: string;
  thread: string | null;
  onSelect: (id: string) => void;
}) {
  const { data, error, loading, reload } = useAsync(
    () => getThreads(channel),
    [channel],
  );
  const [filter, setFilter] = useState("");

  // Refresh thread list periodically so unread counts stay live.
  useEffect(() => {
    const id = setInterval(reload, POLL_MS);
    return () => clearInterval(id);
  }, [reload]);

  const threads: MessageThread[] = useMemo(() => {
    const q = filter.trim().toLowerCase();
    const list = data ?? [];
    if (!q) return list;
    return list.filter(
      (t) =>
        t.name.toLowerCase().includes(q) || t.last.toLowerCase().includes(q),
    );
  }, [data, filter]);

  return (
    <Card className="flex w-64 shrink-0 flex-col overflow-hidden">
      <div className="border-b border-border p-2">
        <div className="relative">
          <Search
            size={13}
            className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-muted"
          />
          <Input
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
            placeholder="Search threads…"
            className="h-7 pl-7 text-xs"
          />
        </div>
      </div>
      <div className="min-h-0 flex-1 overflow-auto">
        {error ? (
          <div className="p-3">
            <ErrorNote error={error} />
          </div>
        ) : loading && !data ? (
          <CenteredSpinner />
        ) : threads.length === 0 ? (
          <div className="px-3 py-6 text-center text-xs text-muted">
            {filter ? "No matching threads." : "No conversations yet."}
          </div>
        ) : (
          threads.map((t) => (
            <button
              key={t.id}
              onClick={() => onSelect(t.id)}
              className={cn(
                "w-full border-b border-border/60 px-3 py-2 text-left transition-colors last:border-0",
                thread === t.id ? "bg-bg/60" : "hover:bg-bg/40",
              )}
            >
              <div className="flex items-center justify-between gap-2">
                <span className="truncate text-[13px] text-fg">{t.name}</span>
                {t.unread > 0 ? (
                  <Badge tone="accent">{t.unread}</Badge>
                ) : null}
              </div>
              <div className="truncate text-xs text-muted">{t.last}</div>
            </button>
          ))
        )}
      </div>
    </Card>
  );
}

// ── Message view + composer ─────────────────────────────────────────────────

interface PendingMessage extends Message {
  _key: string;
  _failed?: boolean;
}

function MessageView({
  channel,
  thread,
  connected,
}: {
  channel: string;
  thread: string;
  connected: boolean;
}) {
  const { data, error, loading, reload } = useAsync(
    () => getMessages(channel, thread),
    [channel, thread],
  );
  const [text, setText] = useState("");
  const [sending, setSending] = useState(false);
  const [pending, setPending] = useState<PendingMessage[]>([]);
  const scrollRef = useRef<HTMLDivElement>(null);

  // Reset optimistic queue when switching thread.
  useEffect(() => {
    setPending([]);
  }, [channel, thread]);

  // Poll the open thread every ~4s.
  useEffect(() => {
    const id = setInterval(reload, POLL_MS);
    return () => clearInterval(id);
  }, [reload]);

  const messages = data ?? [];

  // Drop optimistic entries once the server echoes a matching message back.
  useEffect(() => {
    if (pending.length === 0) return;
    setPending((prev) =>
      prev.filter(
        (p) =>
          p._failed ||
          !messages.some((m) => m.mine && m.text === p.text),
      ),
    );
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [data]);

  const all = useMemo(() => [...messages, ...pending], [messages, pending]);

  // Auto-scroll to bottom on new content.
  useEffect(() => {
    const el = scrollRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [all.length, loading]);

  const send = useCallback(async () => {
    const body = text.trim();
    if (!body || sending) return;
    const key = `pending-${Date.now()}`;
    const optimistic: PendingMessage = {
      _key: key,
      from: "me",
      text: body,
      ts: "sending…",
      mine: true,
    };
    setPending((p) => [...p, optimistic]);
    setText("");
    setSending(true);
    try {
      await sendMessage(channel, thread, body);
      reload();
    } catch {
      setPending((p) =>
        p.map((m) =>
          m._key === key ? { ...m, ts: "failed to send", _failed: true } : m,
        ),
      );
    } finally {
      setSending(false);
    }
  }, [text, sending, channel, thread, reload]);

  return (
    <Card className="flex min-w-0 flex-1 flex-col">
      <div ref={scrollRef} className="min-h-0 flex-1 space-y-2 overflow-auto p-3">
        {error ? (
          <ErrorNote error={error} />
        ) : loading && messages.length === 0 ? (
          <CenteredSpinner />
        ) : all.length === 0 ? (
          <div className="flex h-full items-center justify-center text-xs text-muted">
            No messages yet. Say hello.
          </div>
        ) : (
          all.map((m, i) => (
            <Bubble key={(m as PendingMessage)._key ?? `${m.ts}-${i}`} msg={m} />
          ))
        )}
      </div>

      {!connected ? (
        <div className="flex items-center gap-2 border-t border-border bg-bg/40 px-3 py-2 text-xs text-amber-400">
          <WifiOff size={13} /> This channel is disconnected — messages can’t be
          sent.
        </div>
      ) : null}

      <div className="flex items-end gap-2 border-t border-border p-2.5">
        <textarea
          value={text}
          disabled={!connected}
          placeholder={connected ? "Type a message…  (Enter to send)" : "Disconnected"}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              void send();
            }
          }}
          rows={1}
          className={cn(
            "max-h-28 min-h-[32px] flex-1 resize-none rounded-md border border-border bg-bg px-3 py-1.5 text-[13px] text-fg",
            "placeholder:text-muted focus:border-accent/70 focus:outline-none disabled:opacity-40",
          )}
        />
        <Button
          variant="primary"
          disabled={!connected || !text.trim() || sending}
          onClick={() => void send()}
          title="Send (Enter)"
        >
          {sending ? <Spinner size={13} /> : <Send size={13} />} Send
        </Button>
      </div>
    </Card>
  );
}

function Bubble({ msg }: { msg: Message | PendingMessage }) {
  const failed = (msg as PendingMessage)._failed;
  return (
    <div
      className={cn(
        "max-w-[75%] rounded-lg border px-2.5 py-1.5",
        msg.mine
          ? "ml-auto border-accent/40 bg-accent/10"
          : "mr-auto border-border bg-panel",
        failed && "border-red-500/50 bg-red-500/10",
      )}
    >
      {!msg.mine ? (
        <div className="mb-0.5 text-[10px] font-semibold uppercase tracking-wide text-muted">
          {msg.from}
        </div>
      ) : null}
      <div className={cn("whitespace-pre-wrap break-words text-[13px]", msg.mine ? "text-accent" : "text-fg")}>
        {msg.text}
      </div>
      <div
        className={cn(
          "mt-0.5 text-[10px]",
          failed ? "text-red-400" : "text-muted",
        )}
      >
        {msg.ts}
      </div>
    </div>
  );
}

// ── New message flow (contact autocomplete) ─────────────────────────────────

function NewMessage({
  channel,
  initialTarget,
  onSent,
  onCancel,
}: {
  channel: Channel;
  initialTarget: MessageTarget | null;
  onSent: (threadId: string) => void;
  onCancel: () => void;
}) {
  const [to, setTo] = useState(
    initialTarget?.phones[0] ?? initialTarget?.name ?? "",
  );
  const [picked, setPicked] = useState<MessageTarget | null>(initialTarget);
  const [search, setSearch] = useState("");
  const [debounced, setDebounced] = useState("");
  const [text, setText] = useState("");
  const [sending, setSending] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    const id = setTimeout(() => setDebounced(search.trim()), 250);
    return () => clearTimeout(id);
  }, [search]);

  const results = useAsync<Contact[]>(
    () => (debounced ? getContacts(debounced) : Promise.resolve([])),
    [debounced],
  );

  function choose(c: Contact) {
    const target: MessageTarget = {
      name: c.name,
      phones: c.phones,
      emails: c.emails,
    };
    setPicked(target);
    setTo(c.phones[0] ?? c.emails[0] ?? c.name);
    setSearch("");
    setDebounced("");
  }

  async function send() {
    const dest = to.trim();
    const body = text.trim();
    if (!dest || !body || sending) return;
    setSending(true);
    setErr(null);
    try {
      // Use the recipient handle as the thread id for a brand-new conversation.
      await sendMessage(channel.id, dest, body);
      onSent(dest);
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    } finally {
      setSending(false);
    }
  }

  return (
    <Card className="flex min-w-0 flex-1 flex-col">
      <div className="flex items-center justify-between border-b border-border px-3 py-2">
        <span className="text-[13px] font-semibold text-fg">
          New message · {channel.label}
        </span>
        <Button size="sm" variant="ghost" onClick={onCancel}>
          Cancel
        </Button>
      </div>

      <div className="space-y-3 p-3">
        {/* Recipient */}
        <div>
          <label className="mb-1 block text-[11px] uppercase tracking-wide text-muted">
            To
          </label>
          {picked ? (
            <div className="flex items-center gap-2">
              <Badge tone="accent">{picked.name}</Badge>
              <Input
                value={to}
                onChange={(e) => setTo(e.target.value)}
                placeholder="phone / handle"
                className="flex-1"
              />
              <Button
                size="sm"
                variant="ghost"
                onClick={() => {
                  setPicked(null);
                  setTo("");
                }}
              >
                Change
              </Button>
            </div>
          ) : (
            <div className="relative">
              <Search
                size={14}
                className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-muted"
              />
              <Input
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search contacts or type a number…"
                className="pl-8"
                autoFocus
              />
              {debounced ? (
                <div className="absolute z-10 mt-1 max-h-56 w-full overflow-auto rounded-md border border-border bg-panel shadow-xl">
                  {results.loading ? (
                    <div className="px-3 py-2 text-xs text-muted">Searching…</div>
                  ) : (results.data ?? []).length === 0 ? (
                    <button
                      onClick={() => {
                        setTo(search.trim());
                        setPicked({ name: search.trim(), phones: [], emails: [] });
                      }}
                      className="block w-full px-3 py-2 text-left text-xs text-muted hover:bg-bg/60"
                    >
                      Use “{search.trim()}” as a raw recipient
                    </button>
                  ) : (
                    (results.data ?? []).map((c, i) => (
                      <button
                        key={`${c.name}-${i}`}
                        onClick={() => choose(c)}
                        className="block w-full border-b border-border/60 px-3 py-2 text-left last:border-0 hover:bg-bg/60"
                      >
                        <div className="text-[13px] text-fg">{c.name}</div>
                        <div className="truncate text-[11px] text-muted">
                          {[...c.phones, ...c.emails].join(" · ") || "no details"}
                        </div>
                      </button>
                    ))
                  )}
                </div>
              ) : null}
            </div>
          )}
        </div>

        {/* Body */}
        <div>
          <label className="mb-1 block text-[11px] uppercase tracking-wide text-muted">
            Message
          </label>
          <textarea
            value={text}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) {
                e.preventDefault();
                void send();
              }
            }}
            rows={4}
            placeholder="Write your message…  (⌘/Ctrl+Enter to send)"
            className={cn(
              "w-full resize-none rounded-md border border-border bg-bg px-3 py-2 text-[13px] text-fg",
              "placeholder:text-muted focus:border-accent/70 focus:outline-none",
            )}
          />
        </div>

        {err ? <ErrorNote error={err} /> : null}
        {!channel.connected ? (
          <div className="flex items-center gap-2 text-xs text-amber-400">
            <WifiOff size={13} /> {channel.label} is disconnected.
          </div>
        ) : null}

        <div className="flex justify-end">
          <Button
            variant="primary"
            disabled={!to.trim() || !text.trim() || sending || !channel.connected}
            onClick={() => void send()}
          >
            {sending ? <Spinner size={13} /> : <Send size={13} />} Send
          </Button>
        </div>
      </div>
    </Card>
  );
}

// ── Disconnected channel state ──────────────────────────────────────────────

function DisconnectedPane({ label }: { label: string }) {
  return (
    <Card className="flex flex-1 flex-col items-center justify-center gap-3 text-center">
      <div className="flex h-12 w-12 items-center justify-center rounded-full border border-border bg-bg text-muted">
        <WifiOff size={22} />
      </div>
      <div className="text-[13px] font-semibold text-fg">{label} not connected</div>
      <p className="max-w-xs text-xs leading-relaxed text-muted">
        Link this channel from Jarvis settings to load conversations and send
        messages.
      </p>
    </Card>
  );
}
