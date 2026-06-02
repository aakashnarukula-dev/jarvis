import { useState } from "react";
import {
  getChannels,
  getMessages,
  getThreads,
  sendMessage,
} from "../lib/api";
import { useAsync } from "../lib/useAsync";
import {
  Badge,
  Button,
  Card,
  CenteredSpinner,
  Input,
} from "../components/ui";
import { cn } from "../lib/cn";
import { ErrorNote, PanelShell } from "./PanelShell";

// Phase 2: contact autocomplete in composer, unread counts, optimistic send.
export default function Messaging() {
  const channels = useAsync(getChannels);
  const [channel, setChannel] = useState<string | null>(null);
  const [thread, setThread] = useState<string | null>(null);

  const activeChannel = channel ?? channels.data?.[0]?.id ?? null;

  return (
    <PanelShell
      title="Messaging"
      subtitle="Unified inbox — WhatsApp / Telegram"
      onReload={channels.reload}
    >
      {channels.error ? <ErrorNote error={channels.error} /> : null}
      <div className="flex h-full gap-3">
        <div className="flex w-44 shrink-0 flex-col gap-1">
          {(channels.data ?? []).map((c) => (
            <button
              key={c.id}
              onClick={() => {
                setChannel(c.id);
                setThread(null);
              }}
              className={cn(
                "flex items-center justify-between rounded-md border px-2.5 py-1.5 text-left text-[13px]",
                activeChannel === c.id
                  ? "border-accent/50 bg-accent/10 text-accent"
                  : "border-border text-fg hover:bg-bg/60",
              )}
            >
              <span>{c.label}</span>
              <Badge tone={c.connected ? "low" : "muted"}>
                {c.connected ? "on" : "off"}
              </Badge>
            </button>
          ))}
        </div>

        {activeChannel ? (
          <ThreadList
            channel={activeChannel}
            thread={thread}
            onSelect={setThread}
          />
        ) : (
          <Card className="flex-1" />
        )}

        {activeChannel && thread ? (
          <MessageView channel={activeChannel} thread={thread} />
        ) : (
          <Card className="flex flex-1 items-center justify-center text-xs text-muted">
            Select a thread.
          </Card>
        )}
      </div>
    </PanelShell>
  );
}

function ThreadList({
  channel,
  thread,
  onSelect,
}: {
  channel: string;
  thread: string | null;
  onSelect: (id: string) => void;
}) {
  const { data, error, loading } = useAsync(() => getThreads(channel), [channel]);
  return (
    <Card className="flex w-64 shrink-0 flex-col overflow-auto">
      {error ? (
        <div className="p-3">
          <ErrorNote error={error} />
        </div>
      ) : loading ? (
        <CenteredSpinner />
      ) : (
        (data ?? []).map((t) => (
          <button
            key={t.id}
            onClick={() => onSelect(t.id)}
            className={cn(
              "border-b border-border/60 px-3 py-2 text-left",
              thread === t.id ? "bg-bg/60" : "hover:bg-bg/40",
            )}
          >
            <div className="flex items-center justify-between">
              <span className="text-[13px] text-fg">{t.name}</span>
              {t.unread > 0 ? <Badge tone="accent">{t.unread}</Badge> : null}
            </div>
            <div className="truncate text-xs text-muted">{t.last}</div>
          </button>
        ))
      )}
    </Card>
  );
}

function MessageView({ channel, thread }: { channel: string; thread: string }) {
  const { data, error, loading, reload } = useAsync(
    () => getMessages(channel, thread),
    [channel, thread],
  );
  const [text, setText] = useState("");

  async function onSend() {
    const t = text.trim();
    if (!t) return;
    setText("");
    await sendMessage(channel, thread, t);
    reload();
  }

  return (
    <Card className="flex flex-1 flex-col">
      <div className="flex-1 space-y-2 overflow-auto p-3">
        {error ? (
          <ErrorNote error={error} />
        ) : loading ? (
          <CenteredSpinner />
        ) : (
          (data ?? []).map((m, i) => (
            <div
              key={i}
              className={cn(
                "max-w-[75%] rounded-lg border px-2.5 py-1.5",
                m.mine
                  ? "ml-auto border-accent/30 bg-accent/5"
                  : "mr-auto border-border bg-panel",
              )}
            >
              <div className="text-[13px] text-fg">{m.text}</div>
              <div className="mt-0.5 text-[10px] text-muted">{m.ts}</div>
            </div>
          ))
        )}
      </div>
      <div className="flex items-center gap-2 border-t border-border p-2.5">
        <Input
          value={text}
          placeholder="Reply…"
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter") void onSend();
          }}
        />
        <Button variant="primary" onClick={() => void onSend()}>
          Send
        </Button>
      </div>
    </Card>
  );
}
