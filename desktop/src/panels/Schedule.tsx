import { useState } from "react";
import { CalendarClock, Clock, Plus, Trash2 } from "lucide-react";
import {
  createScheduleJob,
  deleteScheduleJob,
  getSchedule,
  toggleScheduleJob,
  ApiError,
} from "../lib/api";
import type { ScheduleJob } from "../lib/types";
import { useAsync } from "../lib/useAsync";
import {
  Badge,
  Button,
  Card,
  CardBody,
  CardHeader,
  CenteredSpinner,
  Input,
  Table,
  Toggle,
  type Column,
} from "../components/ui";
import { ErrorNote, PanelShell } from "./PanelShell";

const CRON_PRESETS: { label: string; cron: string }[] = [
  { label: "every hour", cron: "0 * * * *" },
  { label: "daily 9am", cron: "0 9 * * *" },
  { label: "every 15 min", cron: "*/15 * * * *" },
  { label: "weekdays 8am", cron: "0 8 * * 1-5" },
  { label: "Mon 9am", cron: "0 9 * * 1" },
];

/** Best-effort human "in 3h 12m" / "5m ago" from an ISO/epoch next_run. */
function relativeTime(next: string | null): string {
  if (!next) return "—";
  const t = new Date(next).getTime();
  if (Number.isNaN(t)) return next; // backend already gave a human string
  const diff = t - Date.now();
  const abs = Math.abs(diff);
  const m = Math.round(abs / 60000);
  const h = Math.floor(m / 60);
  const d = Math.floor(h / 24);
  let span: string;
  if (m < 1) span = "now";
  else if (m < 60) span = `${m}m`;
  else if (h < 24) span = `${h}h ${m % 60}m`;
  else span = `${d}d ${h % 24}h`;
  if (span === "now") return "now";
  return diff >= 0 ? `in ${span}` : `${span} ago`;
}

export default function Schedule() {
  const { data, error, loading, reload } = useAsync(getSchedule);
  const [name, setName] = useState("");
  const [cron, setCron] = useState("");
  const [prompt, setPrompt] = useState("");
  const [busy, setBusy] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [pending, setPending] = useState<string | null>(null);

  async function add(e: React.FormEvent) {
    e.preventDefault();
    if (!name.trim() || !cron.trim() || !prompt.trim()) return;
    setBusy(true);
    setFormError(null);
    try {
      await createScheduleJob(name.trim(), cron.trim(), prompt.trim());
      setName("");
      setCron("");
      setPrompt("");
      reload();
    } catch (err) {
      setFormError(
        err instanceof ApiError ? err.message : "Failed to create job.",
      );
    } finally {
      setBusy(false);
    }
  }

  async function onToggle(j: ScheduleJob) {
    setPending(j.id);
    try {
      await toggleScheduleJob(j.id);
      reload();
    } finally {
      setPending(null);
    }
  }

  async function onDelete(j: ScheduleJob) {
    if (!window.confirm(`Delete scheduled job "${j.name}"?`)) return;
    setPending(j.id);
    try {
      await deleteScheduleJob(j.id);
      reload();
    } finally {
      setPending(null);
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
      render: (j) => (
        <code className="rounded bg-bg px-1.5 py-0.5 text-xs text-accent">
          {j.cron}
        </code>
      ),
    },
    {
      key: "next",
      header: "Next run",
      className: "w-40",
      render: (j) => (
        <span className="inline-flex items-center gap-1.5 text-xs text-muted">
          <Clock size={12} className="opacity-60" />
          {relativeTime(j.next_run)}
        </span>
      ),
    },
    {
      key: "enabled",
      header: "On",
      className: "w-16",
      render: (j) => (
        <Toggle
          checked={j.enabled}
          disabled={pending === j.id}
          onChange={() => void onToggle(j)}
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
          title="Delete job"
          disabled={pending === j.id}
          onClick={() => void onDelete(j)}
        >
          <Trash2 size={14} />
        </Button>
      ),
    },
  ];

  const jobs = data ?? [];
  const activeCount = jobs.filter((j) => j.enabled).length;

  return (
    <PanelShell
      title="Schedule"
      subtitle="Cron & proactive jobs — GET /api/schedule"
      onReload={reload}
      actions={
        <Badge tone="muted">
          {activeCount}/{jobs.length} active
        </Badge>
      }
    >
      {error ? (
        <div className="mb-4">
          <ErrorNote error={error} />
        </div>
      ) : null}

      <Card className="mb-4">
        <CardHeader
          title="Add job"
          subtitle="Run a prompt on a cron schedule — POST /api/schedule"
        />
        <CardBody>
          <form onSubmit={add} className="space-y-3">
            <div className="flex flex-wrap gap-3">
              <label className="flex flex-1 flex-col gap-1">
                <span className="text-xs text-muted">Name</span>
                <Input
                  value={name}
                  placeholder="Morning briefing"
                  onChange={(e) => setName(e.target.value)}
                />
              </label>
              <label className="flex flex-1 flex-col gap-1">
                <span className="text-xs text-muted">Cron expression</span>
                <Input
                  className="font-mono"
                  value={cron}
                  placeholder="0 9 * * *"
                  onChange={(e) => setCron(e.target.value)}
                />
              </label>
            </div>

            <div className="flex flex-wrap items-center gap-1.5">
              <span className="text-xs text-muted">Presets:</span>
              {CRON_PRESETS.map((p) => (
                <button
                  key={p.cron}
                  type="button"
                  onClick={() => setCron(p.cron)}
                  className={
                    "rounded border px-2 py-0.5 text-[11px] transition-colors " +
                    (cron === p.cron
                      ? "border-accent/60 bg-accent/10 text-accent"
                      : "border-border text-muted hover:border-muted hover:text-fg")
                  }
                >
                  {p.label}
                </button>
              ))}
            </div>

            <label className="flex flex-col gap-1">
              <span className="text-xs text-muted">Prompt</span>
              <textarea
                value={prompt}
                placeholder="What should Jarvis do when this fires?"
                onChange={(e) => setPrompt(e.target.value)}
                rows={3}
                className="w-full resize-y rounded-md border border-border bg-bg px-3 py-2 text-[13px] text-fg placeholder:text-muted focus:border-accent/70 focus:outline-none"
              />
            </label>

            {formError ? <ErrorNote error={formError} /> : null}

            <div className="flex justify-end">
              <Button
                type="submit"
                variant="primary"
                disabled={busy || !name.trim() || !cron.trim() || !prompt.trim()}
              >
                <Plus size={14} />
                {busy ? "Adding…" : "Add job"}
              </Button>
            </div>
          </form>
        </CardBody>
      </Card>

      {loading ? (
        <CenteredSpinner label="Loading schedule" />
      ) : jobs.length === 0 ? (
        <Card>
          <div className="flex flex-col items-center gap-2 px-4 py-12 text-center text-muted">
            <CalendarClock size={28} className="opacity-50" />
            <p className="text-sm text-fg">No scheduled jobs yet</p>
            <p className="max-w-xs text-xs">
              Add a cron job above to let Jarvis act proactively — a morning
              briefing, an hourly inbox sweep, a weekly digest.
            </p>
          </div>
        </Card>
      ) : (
        <Card>
          <Table
            columns={columns}
            rows={jobs}
            rowKey={(j) => j.id}
            empty="No scheduled jobs."
          />
        </Card>
      )}
    </PanelShell>
  );
}
