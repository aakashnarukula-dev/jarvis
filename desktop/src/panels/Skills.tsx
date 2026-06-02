import { useEffect, useMemo, useState } from "react";
import { ArrowDown, ArrowUp, ChevronsUpDown } from "lucide-react";
import { getSkill, getSkills } from "../lib/api";
import type { Skill, SkillDetail } from "../lib/types";
import { useAsync } from "../lib/useAsync";
import {
  Badge,
  Card,
  CenteredSpinner,
  Drawer,
  Spinner,
  Table,
  type Column,
} from "../components/ui";
import { ErrorNote, PanelShell } from "./PanelShell";
import { SkillTimeline } from "./skills/Timeline";

type SortKey = "name" | "uses" | "success_rate" | "improved_count" | "last_used_at";
type SortDir = "asc" | "desc";

function fmtDate(v: string | null): string {
  if (!v) return "—";
  const d = new Date(v);
  return isNaN(d.getTime()) ? v : d.toLocaleDateString();
}

/** Inline success-rate bar. */
function RateBar({ rate }: { rate: number }) {
  const pct = Math.round((rate ?? 0) * 100);
  const tone =
    pct >= 70 ? "bg-emerald-400" : pct >= 40 ? "bg-amber-400" : "bg-red-400";
  return (
    <div className="flex items-center gap-2">
      <div className="h-1.5 w-16 overflow-hidden rounded-full bg-bg">
        <div className={`h-full rounded-full ${tone}`} style={{ width: `${pct}%` }} />
      </div>
      <span className="w-9 text-right text-xs text-muted">{pct}%</span>
    </div>
  );
}

function SortHeader({
  label,
  active,
  dir,
  onClick,
}: {
  label: string;
  active: boolean;
  dir: SortDir;
  onClick: () => void;
}) {
  return (
    <button
      onClick={onClick}
      className="inline-flex items-center gap-1 uppercase tracking-wide hover:text-fg"
    >
      {label}
      {active ? (
        dir === "asc" ? (
          <ArrowUp size={11} className="text-accent" />
        ) : (
          <ArrowDown size={11} className="text-accent" />
        )
      ) : (
        <ChevronsUpDown size={11} className="opacity-40" />
      )}
    </button>
  );
}

export default function Skills() {
  const { data, error, loading, reload } = useAsync(getSkills);
  const [sortKey, setSortKey] = useState<SortKey>("uses");
  const [sortDir, setSortDir] = useState<SortDir>("desc");
  const [selected, setSelected] = useState<string | null>(null);

  function toggleSort(key: SortKey) {
    if (key === sortKey) {
      setSortDir((d) => (d === "asc" ? "desc" : "asc"));
    } else {
      setSortKey(key);
      setSortDir(key === "name" ? "asc" : "desc");
    }
  }

  const rows = useMemo(() => {
    const list = [...(data ?? [])];
    list.sort((a, b) => {
      let av: number | string;
      let bv: number | string;
      switch (sortKey) {
        case "name":
          av = a.name.toLowerCase();
          bv = b.name.toLowerCase();
          break;
        case "last_used_at":
          av = a.last_used_at ? new Date(a.last_used_at).getTime() : 0;
          bv = b.last_used_at ? new Date(b.last_used_at).getTime() : 0;
          break;
        default:
          av = a[sortKey] ?? 0;
          bv = b[sortKey] ?? 0;
      }
      if (av < bv) return sortDir === "asc" ? -1 : 1;
      if (av > bv) return sortDir === "asc" ? 1 : -1;
      return 0;
    });
    return list;
  }, [data, sortKey, sortDir]);

  const header = (label: string, key: SortKey) => (
    <SortHeader
      label={label}
      active={sortKey === key}
      dir={sortDir}
      onClick={() => toggleSort(key)}
    />
  );

  const columns: Column<Skill>[] = [
    {
      key: "name",
      header: header("Skill", "name"),
      render: (s) => (
        <div>
          <div className="font-medium text-fg">{s.name}</div>
          <div className="line-clamp-1 text-xs text-muted">{s.description}</div>
        </div>
      ),
    },
    {
      key: "uses",
      header: header("Uses", "uses"),
      className: "w-16",
      render: (s) => <span className="text-fg">{s.uses}</span>,
    },
    {
      key: "success_rate",
      header: header("Success", "success_rate"),
      className: "w-32",
      render: (s) => <RateBar rate={s.success_rate} />,
    },
    {
      key: "improved_count",
      header: header("Improved", "improved_count"),
      className: "w-20",
      render: (s) =>
        s.improved_count > 0 ? (
          <Badge tone="low">×{s.improved_count}</Badge>
        ) : (
          <span className="text-muted">—</span>
        ),
    },
    {
      key: "last_used_at",
      header: header("Last used", "last_used_at"),
      className: "w-28",
      render: (s) => <span className="text-xs text-muted">{fmtDate(s.last_used_at)}</span>,
    },
  ];

  return (
    <PanelShell
      title="Skills"
      subtitle="Self-improving skill library — GET /api/skills"
      onReload={reload}
    >
      {error ? <ErrorNote error={error} /> : null}
      {loading ? (
        <CenteredSpinner label="Loading skills" />
      ) : (
        <Card>
          <Table
            columns={columns}
            rows={rows}
            rowKey={(s) => s.name}
            onRowClick={(s) => setSelected(s.name)}
            empty="No skills yet — Jarvis learns them as you go."
          />
        </Card>
      )}

      <SkillDrawer name={selected} onClose={() => setSelected(null)} />
    </PanelShell>
  );
}

// ── detail drawer ──────────────────────────────────────────────────────────

function SkillDrawer({
  name,
  onClose,
}: {
  name: string | null;
  onClose: () => void;
}) {
  const [detail, setDetail] = useState<SkillDetail | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!name) return;
    let alive = true;
    setLoading(true);
    setErr(null);
    setDetail(null);
    getSkill(name)
      .then((d) => alive && setDetail(d))
      .catch((e: unknown) => alive && setErr(e instanceof Error ? e.message : String(e)))
      .finally(() => alive && setLoading(false));
    return () => {
      alive = false;
    };
  }, [name]);

  return (
    <Drawer open={name !== null} onClose={onClose} title={name ?? ""} width={460}>
      {loading ? (
        <div className="flex items-center gap-2 text-xs text-muted">
          <Spinner size={14} /> loading skill…
        </div>
      ) : err ? (
        <ErrorNote error={err} />
      ) : detail ? (
        <div className="space-y-5">
          {/* stats */}
          <div className="flex flex-wrap items-center gap-2">
            <Badge tone="accent">{detail.uses} uses</Badge>
            <Badge tone={detail.success_rate >= 0.7 ? "low" : detail.success_rate >= 0.4 ? "medium" : "high"}>
              {Math.round((detail.success_rate ?? 0) * 100)}% success
            </Badge>
            {detail.improved_count > 0 ? (
              <Badge tone="low">improved ×{detail.improved_count}</Badge>
            ) : null}
          </div>

          {detail.description ? (
            <p className="text-[13px] leading-relaxed text-fg">
              {detail.description}
            </p>
          ) : null}

          {/* steps */}
          {detail.steps?.length ? (
            <div>
              <h3 className="mb-1.5 text-[11px] font-semibold uppercase tracking-wide text-muted">
                Steps
              </h3>
              <ol className="space-y-1">
                {detail.steps.map((step, i) => (
                  <li key={i} className="flex gap-2 text-[12px] text-fg">
                    <span className="text-accent">{i + 1}.</span>
                    <span className="break-words">{step}</span>
                  </li>
                ))}
              </ol>
            </div>
          ) : null}

          {/* timeline */}
          <div>
            <h3 className="mb-2 text-[11px] font-semibold uppercase tracking-wide text-muted">
              Timeline
            </h3>
            <SkillTimeline entries={detail.timeline ?? []} />
          </div>
        </div>
      ) : null}
    </Drawer>
  );
}
