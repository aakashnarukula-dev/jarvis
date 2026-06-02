import { Fragment, type ReactNode } from "react";

/**
 * Tiny zero-dependency markdown renderer for assistant replies.
 * Intentionally small: splits on ``` fences for code blocks, then renders
 * inline `code`, **bold**, and line breaks within prose. Not a full CommonMark
 * implementation — just enough to make agent output legible.
 */

interface Block {
  type: "code" | "prose";
  lang?: string;
  text: string;
}

/** Split a string into prose / fenced-code blocks on ``` lines. */
function splitFences(src: string): Block[] {
  const blocks: Block[] = [];
  // Match a fenced block: ```lang\n ... \n```  (lang optional)
  const fence = /```([^\n`]*)\n?([\s\S]*?)```/g;
  let last = 0;
  let m: RegExpExecArray | null;
  while ((m = fence.exec(src)) !== null) {
    if (m.index > last) {
      blocks.push({ type: "prose", text: src.slice(last, m.index) });
    }
    blocks.push({
      type: "code",
      lang: m[1].trim() || undefined,
      text: m[2].replace(/\n$/, ""),
    });
    last = fence.lastIndex;
  }
  if (last < src.length) {
    blocks.push({ type: "prose", text: src.slice(last) });
  }
  // An unterminated fence while streaming: render the trailing ``` chunk as code.
  if (blocks.length === 0 && src) {
    blocks.push({ type: "prose", text: src });
  }
  return blocks;
}

/** Render a single line of prose with inline `code` and **bold**. */
function renderInline(line: string, keyBase: string): ReactNode[] {
  // Tokenize on `code` and **bold**. Backtick code wins over bold.
  const out: ReactNode[] = [];
  const re = /(`[^`]+`)|(\*\*[^*]+\*\*)/g;
  let last = 0;
  let m: RegExpExecArray | null;
  let i = 0;
  while ((m = re.exec(line)) !== null) {
    if (m.index > last) out.push(line.slice(last, m.index));
    const tok = m[0];
    if (tok.startsWith("`")) {
      out.push(
        <code
          key={`${keyBase}-c${i}`}
          className="rounded bg-bg/80 px-1 py-0.5 text-[12px] text-accent"
        >
          {tok.slice(1, -1)}
        </code>,
      );
    } else {
      out.push(
        <strong key={`${keyBase}-b${i}`} className="font-semibold text-fg">
          {tok.slice(2, -2)}
        </strong>,
      );
    }
    last = re.lastIndex;
    i++;
  }
  if (last < line.length) out.push(line.slice(last));
  return out;
}

function Prose({ text, idx }: { text: string; idx: number }) {
  const lines = text.replace(/\n+$/, "").split("\n");
  return (
    <div className="whitespace-pre-wrap break-words text-[13px] leading-relaxed text-fg">
      {lines.map((line, i) => (
        <Fragment key={i}>
          {i > 0 ? <br /> : null}
          {renderInline(line, `p${idx}-l${i}`)}
        </Fragment>
      ))}
    </div>
  );
}

function CodeBlock({ lang, text }: { lang?: string; text: string }) {
  return (
    <div className="my-1.5 overflow-hidden rounded-md border border-border bg-bg">
      {lang ? (
        <div className="border-b border-border px-3 py-1 text-[10px] uppercase tracking-wide text-muted">
          {lang}
        </div>
      ) : null}
      <pre className="overflow-auto px-3 py-2 text-[12px] leading-relaxed text-fg">
        <code className="font-mono">{text}</code>
      </pre>
    </div>
  );
}

export function Markdown({ text }: { text: string }) {
  if (!text) return null;
  const blocks = splitFences(text);
  return (
    <div className="space-y-1">
      {blocks.map((b, i) =>
        b.type === "code" ? (
          <CodeBlock key={i} lang={b.lang} text={b.text} />
        ) : b.text.trim() ? (
          <Prose key={i} text={b.text} idx={i} />
        ) : null,
      )}
    </div>
  );
}
