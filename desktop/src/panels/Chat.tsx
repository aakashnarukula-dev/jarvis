import { useRef, useState } from "react";
import { Mic, Send } from "lucide-react";
import { streamChat, voiceListen } from "../lib/api";
import type { ChatEvent } from "../lib/types";
import { useStore } from "../lib/store";
import { Button, Input } from "../components/ui";
import { PanelShell } from "./PanelShell";

interface ChatLine {
  role: "user" | "assistant";
  text: string;
}

// Phase 2: markdown+code rendering, @agent routing, /skill chips + doc popover.
export default function Chat() {
  const [lines, setLines] = useState<ChatLine[]>([]);
  const [input, setInput] = useState("");
  const [streaming, setStreaming] = useState(false);
  const abortRef = useRef<(() => void) | null>(null);
  const voice = useStore((s) => s.voiceState);

  function send() {
    const text = input.trim();
    if (!text || streaming) return;
    setInput("");
    setLines((l) => [...l, { role: "user", text }, { role: "assistant", text: "" }]);
    setStreaming(true);

    const append = (chunk: string) =>
      setLines((l) => {
        const next = [...l];
        const last = next[next.length - 1];
        if (last?.role === "assistant") {
          next[next.length - 1] = { ...last, text: last.text + chunk };
        }
        return next;
      });

    abortRef.current = streamChat(
      text,
      (ev: ChatEvent) => {
        if (ev.type === "token") append(ev.text);
        else if (ev.type === "tool") append(`\n[tool: ${ev.name}]\n`);
        else if (ev.type === "done") {
          setLines((l) => {
            const next = [...l];
            next[next.length - 1] = { role: "assistant", text: ev.reply };
            return next;
          });
        }
      },
      {
        onClose: () => setStreaming(false),
        onError: (e) => {
          append(`\n[error: ${e instanceof Error ? e.message : String(e)}]`);
          setStreaming(false);
        },
      },
    );
  }

  return (
    <PanelShell
      title="Chat"
      subtitle={`voice: ${voice.state}`}
    >
      <div className="mx-auto flex h-full max-w-3xl flex-col">
        <div className="flex-1 space-y-3 overflow-auto pb-4">
          {lines.length === 0 ? (
            <p className="text-xs text-muted">
              Talk to the agent. Streaming over POST /api/chat (SSE).
            </p>
          ) : (
            lines.map((line, i) => (
              <div
                key={i}
                className={
                  line.role === "user"
                    ? "ml-auto max-w-[80%] rounded-lg border border-border bg-panel px-3 py-2"
                    : "mr-auto max-w-[80%] rounded-lg border border-accent/30 bg-accent/5 px-3 py-2"
                }
              >
                <div className="mb-0.5 text-[10px] uppercase tracking-wide text-muted">
                  {line.role}
                </div>
                <div className="whitespace-pre-wrap text-[13px] text-fg">
                  {line.text || (line.role === "assistant" ? "…" : "")}
                </div>
              </div>
            ))
          )}
        </div>

        <div className="flex items-center gap-2 border-t border-border pt-3">
          <Button
            size="icon"
            variant="ghost"
            title="Voice listen"
            onClick={() => void voiceListen()}
          >
            <Mic size={15} />
          </Button>
          <Input
            value={input}
            placeholder="Message Jarvis…  (@agent, /skill)"
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                send();
              }
            }}
          />
          <Button variant="primary" onClick={send} disabled={streaming}>
            <Send size={14} />
          </Button>
        </div>
      </div>
    </PanelShell>
  );
}
