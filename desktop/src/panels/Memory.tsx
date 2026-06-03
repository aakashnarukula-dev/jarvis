import { useEffect, useMemo, useRef, useState } from "react";
import { Search } from "lucide-react";
import { getMemory } from "../lib/api";
import type { MemoryFact, MemorySession, UserCard } from "../lib/types";
import { useAsync } from "../lib/useAsync";
import {
  Badge,
  Card,
  CardBody,
  CardHeader,
  CenteredSpinner,
  Input,
  Table,
  Tabs,
  type Column,
  type TabItem,
} from "../components/ui";
import { ErrorNote, PanelShell } from "./PanelShell";

const TABS: TabItem[] = [
  { id: "search", label: "Search" },
  { id: "about", label: "About me" },
];

/** Format a session's Unix-epoch-seconds timestamp as a readable time. */
function fmtWhen(ts: string | number, full = false): string {
  const sec = typeof ts === "number" ? ts : parseFloat(ts);
  if (!isFinite(sec) || sec <= 0) return String(ts);
  const d = new Date(sec * 1000);
  if (full) return d.toLocaleString();
  const diff = (Date.now() - d.getTime()) / 1000;
  if (diff < 60) return "just now";
  if (diff < 3600) return `${Math.floor(diff / 60)}m ago`;
  if (diff < 86400) return `${Math.floor(diff / 3600)}h ago`;
  if (diff < 7 * 86400) return `${Math.floor(diff / 86400)}d ago`;
  return d.toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

/** Debounce a value by `ms`. */
function useDebounced<T>(value: T, ms: number): T {
  const [debounced, setDebounced] = useState(value);
  useEffect(() => {
    const id = setTimeout(() => setDebounced(value), ms);
    return () => clearTimeout(id);
  }, [value, ms]);
  return debounced;
}

export default function Memory() {
  const [tab, setTab] = useState("search");
  const [q, setQ] = useState("");
  const debouncedQ = useDebounced(q, 250);

  const { data, error, loading, reload } = useAsync(
    () => getMemory(debouncedQ || undefined),
    [debouncedQ],
  );

  // keep last good user_card so the About tab survives an empty search reload
  const userCardRef = useRef<UserCard>({});
  if (data?.user_card && Object.keys(data.user_card).length) {
    userCardRef.current = data.user_card;
  }

  return (
    <PanelShell
      title="Memory"
      subtitle="Facts, sessions & user card — GET /api/memory"
      onReload={reload}
      actions={
        <Tabs items={TABS} value={tab} onChange={setTab} />
      }
    >
      {error ? <ErrorNote error={error} /> : null}

      {tab === "search" ? (
        <SearchTab
          q={q}
          setQ={setQ}
          loading={loading}
          searching={debouncedQ !== q}
          facts={data?.facts ?? []}
          sessions={data?.sessions ?? []}
        />
      ) : (
        <AboutTab userCard={data?.user_card ?? userCardRef.current} loading={loading} />
      )}
    </PanelShell>
  );
}

// ── Search tab ─────────────────────────────────────────────────────────────

function scoreBadge(score?: number) {
  if (score === undefined) return null;
  const pct = Math.round(score <= 1 ? score * 100 : score);
  return <Badge tone="accent">{pct}%</Badge>;
}

function SearchTab({
  q,
  setQ,
  loading,
  searching,
  facts,
  sessions,
}: {
  q: string;
  setQ: (v: string) => void;
  loading: boolean;
  searching: boolean;
  facts: MemoryFact[];
  sessions: MemorySession[];
}) {
  const sessionCols: Column<MemorySession>[] = [
    {
      key: "ts",
      header: "When",
      className: "w-32",
      render: (s) => (
        <span className="text-xs text-muted" title={fmtWhen(s.ts, true)}>
          {fmtWhen(s.ts)}
        </span>
      ),
    },
    {
      key: "summary",
      header: "Summary",
      render: (s) => <span className="break-words text-[13px] text-fg">{s.summary}</span>,
    },
  ];

  return (
    <div className="space-y-4">
      <div className="relative max-w-md">
        <Search
          size={14}
          className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-muted"
        />
        <Input
          value={q}
          placeholder="Search facts & sessions…"
          onChange={(e) => setQ(e.target.value)}
          className="pl-8"
          autoFocus
        />
      </div>

      {loading && !searching ? (
        <CenteredSpinner label="Searching memory" />
      ) : (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          {/* facts */}
          <Card>
            <CardHeader title="Facts" subtitle={`${facts.length} result${facts.length === 1 ? "" : "s"}`} />
            <CardBody className="space-y-2">
              {facts.length === 0 ? (
                <p className="py-2 text-xs text-muted">
                  {q ? "No matching facts." : "No facts stored yet."}
                </p>
              ) : (
                facts.map((f) => (
                  <div
                    key={f.id}
                    className="rounded-md border border-border/60 bg-bg/40 px-2.5 py-2"
                  >
                    <div className="mb-1 flex items-center justify-between gap-2">
                      <Badge tone="muted">{f.kind}</Badge>
                      {scoreBadge(f.score)}
                    </div>
                    <p className="break-words text-[13px] leading-relaxed text-fg">
                      {f.text}
                    </p>
                  </div>
                ))
              )}
            </CardBody>
          </Card>

          {/* sessions */}
          <Card>
            <CardHeader title="Sessions" subtitle={`${sessions.length} session${sessions.length === 1 ? "" : "s"}`} />
            <CardBody className="p-0">
              <Table
                columns={sessionCols}
                rows={sessions}
                rowKey={(s) => s.id}
                empty={q ? "No matching sessions." : "No sessions yet."}
              />
            </CardBody>
          </Card>
        </div>
      )}
    </div>
  );
}

// ── About tab ──────────────────────────────────────────────────────────────

/** Render an unknown value as a readable string. */
function renderValue(v: unknown): string {
  if (v === null || v === undefined) return "—";
  if (Array.isArray(v)) return v.map((x) => renderValue(x)).join(", ");
  if (typeof v === "object") return JSON.stringify(v);
  return String(v);
}

function humanize(key: string): string {
  return key.replace(/[_-]+/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}

function AboutTab({ userCard, loading }: { userCard: UserCard; loading: boolean }) {
  const entries = useMemo(() => Object.entries(userCard ?? {}), [userCard]);

  if (loading && entries.length === 0) {
    return <CenteredSpinner label="Loading profile" />;
  }

  return (
    <div className="mx-auto max-w-2xl">
      <Card>
        <CardHeader title="About me" subtitle="What Jarvis has learned about you" />
        <CardBody className="p-0">
          {entries.length === 0 ? (
            <p className="px-4 py-6 text-center text-xs text-muted">
              No profile yet. Jarvis builds this as you interact.
            </p>
          ) : (
            <dl className="divide-y divide-border/60">
              {entries.map(([k, v]) => (
                <div key={k} className="flex gap-4 px-4 py-2.5">
                  <dt className="w-40 shrink-0 text-[12px] uppercase tracking-wide text-muted">
                    {humanize(k)}
                  </dt>
                  <dd className="min-w-0 flex-1 break-words text-[13px] text-fg">
                    {renderValue(v)}
                  </dd>
                </div>
              ))}
            </dl>
          )}
        </CardBody>
      </Card>
    </div>
  );
}
