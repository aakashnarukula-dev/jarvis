import { useEffect, useMemo, useRef, useState } from "react";
import { Eraser, FlaskConical, Image as ImageIcon } from "lucide-react";
import { clearCanvas, getCanvas, setCanvas, subscribeCanvas } from "../lib/api";
import type { CanvasState } from "../lib/types";
import { Badge, Button } from "../components/ui";
import { PanelShell } from "./PanelShell";

const EMPTY: CanvasState = { kind: "empty", content: "", title: "", ts: 0 };

const SAMPLE_HTML = `<!doctype html><html><head><meta charset="utf-8">
<style>
  :root { color-scheme: dark; }
  body { margin:0; font:13px "JetBrains Mono","SF Mono",Menlo,monospace;
    background:#0a0e14; color:#c5d1e0; padding:20px; }
  h2 { color:#22d3ee; font-size:14px; margin:0 0 14px; }
  .bars { display:flex; align-items:flex-end; gap:14px; height:160px;
    border-bottom:1px solid #1d2735; padding-bottom:2px; }
  .bar { width:42px; background:linear-gradient(#22d3ee,#0e7490);
    border-radius:4px 4px 0 0; position:relative; }
  .bar span { position:absolute; top:-18px; left:0; right:0; text-align:center;
    color:#5b6b80; font-size:11px; }
  .lbl { display:flex; gap:14px; margin-top:6px; color:#5b6b80; }
  .lbl b { width:42px; text-align:center; font-weight:500; }
</style></head><body>
  <h2>Sample chart — agent-rendered canvas</h2>
  <div class="bars">
    <div class="bar" style="height:55%"><span>55</span></div>
    <div class="bar" style="height:80%"><span>80</span></div>
    <div class="bar" style="height:35%"><span>35</span></div>
    <div class="bar" style="height:100%"><span>100</span></div>
    <div class="bar" style="height:62%"><span>62</span></div>
  </div>
  <div class="lbl"><b>Mon</b><b>Tue</b><b>Wed</b><b>Thu</b><b>Fri</b></div>
</body></html>`;

export default function Canvas() {
  const [state, setState] = useState<CanvasState>(EMPTY);
  const [busy, setBusy] = useState(false);
  const liveRef = useRef(true);

  // Initial fetch + live SSE subscription.
  useEffect(() => {
    liveRef.current = true;
    getCanvas()
      .then((s) => {
        if (liveRef.current) setState(s);
      })
      .catch(() => {});
    const unsub = subscribeCanvas((s) => {
      if (liveRef.current) setState(s);
    });
    return () => {
      liveRef.current = false;
      unsub();
    };
  }, []);

  async function onClear() {
    setBusy(true);
    try {
      await clearCanvas();
      setState(EMPTY);
    } catch {
      // SSE will reconcile.
    } finally {
      setBusy(false);
    }
  }

  async function onTest() {
    setBusy(true);
    try {
      await setCanvas({
        kind: "html",
        content: SAMPLE_HTML,
        title: "Test chart",
      });
    } catch {
      // ignore; SSE reflects the store.
    } finally {
      setBusy(false);
    }
  }

  const subtitle =
    state.kind === "empty"
      ? "Nothing rendered"
      : `${state.kind}${state.ts ? ` · ${new Date(state.ts * 1000).toLocaleTimeString()}` : ""}`;

  return (
    <PanelShell
      title={state.title || "Live Canvas"}
      subtitle={subtitle}
      actions={
        <div className="flex items-center gap-2">
          <Badge tone={state.kind === "empty" ? "muted" : "accent"}>
            {state.kind}
          </Badge>
          <Button
            size="sm"
            variant="default"
            onClick={() => void onTest()}
            disabled={busy}
            title="Render a sample chart"
          >
            <FlaskConical size={13} />
            Test
          </Button>
          <Button
            size="sm"
            variant="danger"
            onClick={() => void onClear()}
            disabled={busy || state.kind === "empty"}
            title="Clear the canvas"
          >
            <Eraser size={13} />
            Clear
          </Button>
        </div>
      }
    >
      <CanvasView state={state} />
    </PanelShell>
  );
}

function CanvasView({ state }: { state: CanvasState }) {
  if (state.kind === "empty") return <EmptyState />;

  if (state.kind === "html") {
    return (
      <iframe
        // Sandboxed with no allow-scripts: agent-supplied HTML renders inertly
        // (no JS, no top-nav). If interactive charts are ever needed, add
        // "allow-scripts" here — that re-enables script execution of untrusted
        // content, so only do it knowingly.
        sandbox=""
        srcDoc={state.content}
        title={state.title || "Canvas"}
        className="h-full w-full rounded-lg border border-border bg-bg"
      />
    );
  }

  if (state.kind === "image") {
    return (
      <div className="flex h-full items-center justify-center rounded-lg border border-border bg-bg p-4">
        <img
          src={state.content}
          alt={state.title || "Canvas image"}
          className="max-h-full max-w-full rounded object-contain"
        />
      </div>
    );
  }

  if (state.kind === "markdown") {
    return (
      <div className="h-full overflow-auto rounded-lg border border-border bg-bg p-5">
        <Markdown text={state.content} />
      </div>
    );
  }

  // json
  return (
    <pre className="h-full overflow-auto rounded-lg border border-border bg-bg p-4 text-xs leading-relaxed text-fg">
      {prettyJson(state.content)}
    </pre>
  );
}

function EmptyState() {
  return (
    <div className="flex h-full flex-col items-center justify-center gap-3 text-center">
      <div className="flex h-12 w-12 items-center justify-center rounded-full border border-border bg-bg text-accent">
        <ImageIcon size={22} />
      </div>
      <div className="text-[13px] font-semibold text-fg">Canvas is empty</div>
      <p className="max-w-xs text-xs leading-relaxed text-muted">
        The agent hasn&apos;t drawn anything yet. Ask it in Chat to render
        something — e.g. &ldquo;draw me a bar chart of last week&rsquo;s
        spend&rdquo;.
      </p>
    </div>
  );
}

function prettyJson(raw: string): string {
  try {
    return JSON.stringify(JSON.parse(raw), null, 2);
  } catch {
    return raw;
  }
}

// ── Tiny hand-rolled markdown renderer (no new deps) ────────────────────────
// Supports: # headings, **bold**, *italic*, `code`, - / * bullet lists,
// ``` fenced code blocks, [text](url) links, and paragraphs. HTML is escaped
// first so rendered content can't inject markup.

function escapeHtml(s: string): string {
  return s
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;");
}

function inline(s: string): string {
  let out = escapeHtml(s);
  out = out.replace(
    /`([^`]+)`/g,
    '<code class="rounded bg-panel px-1 py-0.5 text-accent">$1</code>',
  );
  out = out.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
  out = out.replace(/(^|[^*])\*([^*]+)\*/g, "$1<em>$2</em>");
  out = out.replace(
    /\[([^\]]+)\]\((https?:[^)\s]+)\)/g,
    '<a href="$2" target="_blank" rel="noreferrer" class="text-accent underline">$1</a>',
  );
  return out;
}

function Markdown({ text }: { text: string }) {
  const html = useMemo(() => {
    const lines = text.replace(/\r\n/g, "\n").split("\n");
    const out: string[] = [];
    let listOpen = false;
    let codeOpen = false;
    const closeList = () => {
      if (listOpen) {
        out.push("</ul>");
        listOpen = false;
      }
    };
    for (const line of lines) {
      const fence = line.trim().startsWith("```");
      if (fence) {
        closeList();
        if (codeOpen) {
          out.push("</code></pre>");
          codeOpen = false;
        } else {
          out.push(
            '<pre class="my-2 overflow-auto rounded border border-border bg-panel p-3 text-xs"><code>',
          );
          codeOpen = true;
        }
        continue;
      }
      if (codeOpen) {
        out.push(escapeHtml(line));
        continue;
      }
      const heading = /^(#{1,6})\s+(.*)$/.exec(line);
      if (heading) {
        closeList();
        const level = heading[1].length;
        const size =
          level <= 1
            ? "text-base"
            : level === 2
              ? "text-sm"
              : "text-[13px]";
        out.push(
          `<h${level} class="mt-3 mb-1.5 font-semibold text-fg ${size}">${inline(heading[2])}</h${level}>`,
        );
        continue;
      }
      const bullet = /^\s*[-*]\s+(.*)$/.exec(line);
      if (bullet) {
        if (!listOpen) {
          out.push('<ul class="my-1.5 list-disc space-y-1 pl-5">');
          listOpen = true;
        }
        out.push(`<li>${inline(bullet[1])}</li>`);
        continue;
      }
      if (!line.trim()) {
        closeList();
        continue;
      }
      closeList();
      out.push(`<p class="my-1.5 leading-relaxed">${inline(line)}</p>`);
    }
    closeList();
    if (codeOpen) out.push("</code></pre>");
    return out.join("\n");
  }, [text]);

  return (
    <div
      className="text-[13px] text-fg"
      // Content is escaped in escapeHtml() before any tags are added, so only
      // the renderer's own markup reaches the DOM — never raw canvas content.
      dangerouslySetInnerHTML={{ __html: html }}
    />
  );
}
