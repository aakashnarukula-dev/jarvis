import { useState } from "react";
import { Trash2 } from "lucide-react";
import {
  createScheduleJob,
  deleteScheduleJob,
  getSchedule,
  toggleScheduleJob,
} from "../lib/api";
import type { ScheduleJob } from "../lib/types";
import { useAsync } from "../lib/useAsync";
import {
  Badge,
  Button,
  Card,
  CenteredSpinner,
  Input,
  Table,
  Toggle,
  type Column,
} from "../components/ui";
import { ErrorNote, PanelShell } from "./PanelShell";

// Phase 2: cron builder, run-now, next-run countdowns, edit drawer.
export default function Schedule() {
  const { data, error, loading, reload } = useAsync(getSchedule);
  const [name, setName] = useState("");
  const [cron, setCron] = useState("");
  const [prompt, setPrompt] = useState("");
  const [busy, setBusy] = useState(false);

  async function add(e: React.FormEvent) {
    e.preventDefault();
    if (!name.trim() || !cron.trim()) return;
    setBusy(true);
    try {
      await createScheduleJob(name.trim(), cron.trim(), prompt.trim());
      setName("");
      setCron("");
      setPrompt("");
      reload();
    } finally {
      setBusy(false);
    }
  }

  const columns: Column<ScheduleJob>[] = [
    {
      key: "name",
      header: "Job",
      render: (j) => <span className="font-medium text-fg">{j.name}</span>,
    },
    {
      key: "cron",
      header: "Cron",
      className: "w-40",
      render: (j) => <code className="text-xs text-muted">{j.cron}</code>,
    },
    {
      key: "next",
      header: "Next run",
      className: "w-44",
      render: (j) => (
        <span className="text-xs text-muted">{j.next_run ?? "—"}</span>
      ),
    },
    {
      key: "enabled",
      header: "On",
      className: "w-16",
      render: (j) => (
        <Toggle
          checked={j.enabled}
          onChange={async () => {
            await toggleScheduleJob(j.id);
            reload();
          }}
          label={`Toggle ${j.name}`}
        />
      ),
    },
    {
      key: "del",
      header: "",
      className: "w-12",
      render: (j) => (
        <Button
          size="icon"
          variant="ghost"
          title="Delete"
          onClick={async () => {
            await deleteScheduleJob(j.id);
            reload();
          }}
        >
          <Trash2 size={14} />
        </Button>
      ),
    },
  ];

  return (
    <PanelShell
      title="Schedule"
      subtitle="Cron & proactive jobs — GET /api/schedule"
      onReload={reload}
    >
      {error ? <ErrorNote error={error} /> : null}

      <form
        onSubmit={add}
        className="mb-4 flex flex-wrap items-end gap-2 rounded-lg border border-border bg-panel p-3"
      >
        <label className="flex flex-col gap-1">
          <span className="text-xs text-muted">Name</span>
          <Input
            className="w-40"
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
        </label>
        <label className="flex flex-col gap-1">
          <span className="text-xs text-muted">Cron</span>
          <Input
            className="w-40"
            placeholder="0 9 * * *"
            value={cron}
            onChange={(e) => setCron(e.target.value)}
          />
        </label>
        <label className="flex flex-1 flex-col gap-1">
          <span className="text-xs text-muted">Prompt</span>
          <Input value={prompt} onChange={(e) => setPrompt(e.target.value)} />
        </label>
        <Button type="submit" variant="primary" disabled={busy}>
          Add job
        </Button>
      </form>

      {loading ? (
        <CenteredSpinner label="Loading schedule" />
      ) : (
        <Card>
          <Table
            columns={columns}
            rows={data ?? []}
            rowKey={(j) => j.id}
            empty="No scheduled jobs."
          />
        </Card>
      )}

      <div className="mt-2">
        <Badge tone="muted">{data?.length ?? 0} jobs</Badge>
      </div>
    </PanelShell>
  );
}
