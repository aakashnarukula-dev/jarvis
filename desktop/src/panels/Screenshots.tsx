import { useState } from "react";
import { Camera, ExternalLink, X } from "lucide-react";
import { getScreenshots, openScreenshotX, screenshotFileUrl } from "../lib/api";
import { useAsync } from "../lib/useAsync";
import { Button, CenteredSpinner } from "../components/ui";
import { ErrorNote, PanelShell } from "./PanelShell";

function ago(ts: number): string {
  const s = Math.max(0, Date.now() / 1000 - ts);
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)}m ago`;
  if (s < 86400) return `${Math.floor(s / 3600)}h ago`;
  return `${Math.floor(s / 86400)}d ago`;
}

export default function Screenshots() {
  const { data, error, loading, reload } = useAsync(getScreenshots, []);
  const [zoom, setZoom] = useState<string | null>(null);
  const [opening, setOpening] = useState(false);

  async function capture() {
    setOpening(true);
    try {
      await openScreenshotX();
      // give the user a moment to capture, then refresh the grid
      setTimeout(reload, 2500);
    } catch {
      /* ignore */
    } finally {
      setOpening(false);
    }
  }

  const items = data?.items ?? [];

  return (
    <PanelShell
      title="Screenshots"
      subtitle={data?.dir ? `ScreenshotX · ${data.dir}` : "ScreenshotX"}
      onReload={reload}
      actions={
        <Button size="sm" variant="primary" onClick={() => void capture()} disabled={opening}>
          <Camera size={13} /> {opening ? "Opening…" : "Capture (ScreenshotX)"}
        </Button>
      }
    >
      {error ? <ErrorNote error={error} /> : null}

      {data && !data.installed ? (
        <div className="mb-4 rounded-md border border-amber-500/40 bg-amber-500/10 px-3 py-2 text-xs text-amber-300">
          ScreenshotX app not found. Build it in <span className="text-fg">~/Developer/screenshotx</span> or
          install it to ~/Applications — screenshots still display from{" "}
          <span className="text-fg">~/Desktop/ScreenshotX</span>.
        </div>
      ) : null}

      {loading && !data ? (
        <CenteredSpinner label="Loading screenshots" />
      ) : items.length === 0 ? (
        <div className="flex flex-col items-center justify-center gap-3 py-16 text-center">
          <div className="flex h-12 w-12 items-center justify-center rounded-full border border-border bg-bg text-accent">
            <Camera size={22} />
          </div>
          <div className="text-[13px] font-semibold text-fg">No screenshots yet</div>
          <p className="max-w-xs text-xs leading-relaxed text-muted">
            Hit <span className="text-fg">Capture</span> (or ask Jarvis to “take a screenshot”) — they
            save to ~/Desktop/ScreenshotX and appear here.
          </p>
        </div>
      ) : (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-4">
          {items.map((s) => (
            <button
              key={s.name}
              onClick={() => setZoom(s.name)}
              className="group flex flex-col overflow-hidden rounded-lg border border-border bg-panel text-left transition-colors hover:border-accent/50"
              title={s.name}
            >
              <div className="aspect-video w-full overflow-hidden bg-bg">
                <img
                  src={screenshotFileUrl(s.name)}
                  alt={s.name}
                  loading="lazy"
                  className="h-full w-full object-cover transition-transform group-hover:scale-[1.03]"
                />
              </div>
              <div className="flex items-center justify-between gap-2 px-2.5 py-1.5">
                <span className="truncate text-[11px] text-fg">{s.name}</span>
                <span className="shrink-0 text-[10px] text-muted">{ago(s.ts)}</span>
              </div>
            </button>
          ))}
        </div>
      )}

      {/* lightbox */}
      {zoom ? (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 p-8"
          onClick={() => setZoom(null)}
        >
          <img
            src={screenshotFileUrl(zoom)}
            alt={zoom}
            className="max-h-full max-w-full rounded-lg border border-border object-contain"
            onClick={(e) => e.stopPropagation()}
          />
          <div className="absolute right-4 top-4 flex gap-2">
            <a
              href={screenshotFileUrl(zoom)}
              target="_blank"
              rel="noreferrer"
              onClick={(e) => e.stopPropagation()}
            >
              <Button size="icon" variant="ghost" title="Open in browser">
                <ExternalLink size={15} />
              </Button>
            </a>
            <Button size="icon" variant="ghost" onClick={() => setZoom(null)} title="Close">
              <X size={15} />
            </Button>
          </div>
        </div>
      ) : null}
    </PanelShell>
  );
}
