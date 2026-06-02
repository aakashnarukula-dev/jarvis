import { getSkills } from "../lib/api";
import type { Skill } from "../lib/types";
import { useAsync } from "../lib/useAsync";
import { Badge, Card, CenteredSpinner, Table, type Column } from "../components/ui";
import { ErrorNote, PanelShell } from "./PanelShell";

// Phase 2: Framer-Motion created/used/improved/retired timeline + detail drawer.
const columns: Column<Skill>[] = [
  {
    key: "name",
    header: "Skill",
    render: (s) => (
      <div>
        <div className="font-medium text-fg">{s.name}</div>
        <div className="text-xs text-muted">{s.description}</div>
      </div>
    ),
  },
  { key: "uses", header: "Uses", className: "w-16", render: (s) => s.uses },
  {
    key: "rate",
    header: "Success",
    className: "w-24",
    render: (s) => (
      <Badge tone={s.success_rate >= 0.7 ? "low" : s.success_rate >= 0.4 ? "medium" : "high"}>
        {Math.round((s.success_rate ?? 0) * 100)}%
      </Badge>
    ),
  },
  {
    key: "improved",
    header: "Improved",
    className: "w-20",
    render: (s) => s.improved_count,
  },
];

export default function Skills() {
  const { data, error, loading, reload } = useAsync(getSkills);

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
            rows={data ?? []}
            rowKey={(s) => s.name}
            empty="No skills yet."
          />
        </Card>
      )}
    </PanelShell>
  );
}
