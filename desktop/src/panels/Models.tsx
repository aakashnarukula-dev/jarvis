import { useEffect, useMemo, useState } from "react";
import { Cloud, Cpu, Gauge, Save, Zap } from "lucide-react";
import {
  ApiError,
  getCost,
  getModels,
  getStatus,
  updateModels,
} from "../lib/api";
import type { Cost, ModelsConfig, Status } from "../lib/types";
import { useAsync } from "../lib/useAsync";
import {
  Badge,
  Button,
  Card,
  CardBody,
  CardHeader,
  CenteredSpinner,
} from "../components/ui";
import { ErrorNote, PanelShell } from "./PanelShell";

const COST_REFRESH_MS = 5000;

function isLocal(model: string): boolean {
  return model.startsWith("ollama_chat/") || model.startsWith("ollama/");
}

/** Flatten provider model lists into a unique, sorted option set. */
function allModels(cfg: ModelsConfig | null): string[] {
  if (!cfg) return [];
  const set = new Set<string>();
  for (const p of cfg.providers) for (const m of p.models) set.add(m);
  // Guarantee the currently-selected values appear even if a provider dropped.
  if (cfg.cheap) set.add(cfg.cheap);
  if (cfg.strong) set.add(cfg.strong);
  return [...set].sort();
}

export default function Models() {
  const models = useAsync(getModels);

  return (
    <PanelShell
      title="Models"
      subtitle="Hybrid brain — cheap vs strong routing"
      onReload={() => models.reload()}
    >
      {models.error ? (
        <div className="mb-4">
          <ErrorNote error={models.error} />
        </div>
      ) : null}

      {models.loading ? (
        <CenteredSpinner label="Loading models" />
      ) : (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          <RoutingCard cfg={models.data} onSaved={() => models.reload()} />
          <CostMeter />
          <ProvidersCard cfg={models.data} />
        </div>
      )}
    </PanelShell>
  );
}

function RoutingCard({
  cfg,
  onSaved,
}: {
  cfg: ModelsConfig | null;
  onSaved: () => void;
}) {
  const options = useMemo(() => allModels(cfg), [cfg]);
  const [cheap, setCheap] = useState(cfg?.cheap ?? "");
  const [strong, setStrong] = useState(cfg?.strong ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);

  // Re-sync local state when the backing config reloads.
  useEffect(() => {
    setCheap(cfg?.cheap ?? "");
    setStrong(cfg?.strong ?? "");
  }, [cfg?.cheap, cfg?.strong]);

  const dirty = cheap !== (cfg?.cheap ?? "") || strong !== (cfg?.strong ?? "");

  async function save() {
    setBusy(true);
    setError(null);
    setSaved(false);
    try {
      await updateModels({ cheap, strong });
      setSaved(true);
      onSaved();
      window.setTimeout(() => setSaved(false), 2000);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to save models.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card>
      <CardHeader
        title="Active routing"
        subtitle="Pick the two-tier brain — POST /api/models"
        actions={
          saved ? <Badge tone="low">saved</Badge> : dirty ? (
            <Badge tone="medium">unsaved</Badge>
          ) : null
        }
      />
      <CardBody className="space-y-4">
        <ModelSelect
          icon={<Zap size={13} className="text-emerald-400" />}
          label="Cheap"
          hint="fast / low-cost — most turns"
          value={cheap}
          options={options}
          onChange={setCheap}
        />
        <ModelSelect
          icon={<Cpu size={13} className="text-accent" />}
          label="Strong"
          hint="deep reasoning — escalations"
          value={strong}
          options={options}
          onChange={setStrong}
        />

        <div>
          <div className="mb-1 text-xs text-muted">Routing rules</div>
          <pre className="max-h-40 overflow-auto rounded border border-border bg-bg p-2 text-xs text-muted">
            {JSON.stringify(cfg?.routing ?? {}, null, 2)}
          </pre>
        </div>

        {error ? <ErrorNote error={error} /> : null}

        <div className="flex justify-end">
          <Button variant="primary" disabled={busy || !dirty} onClick={() => void save()}>
            <Save size={14} />
            {busy ? "Saving…" : "Save"}
          </Button>
        </div>
      </CardBody>
    </Card>
  );
}

function ModelSelect({
  icon,
  label,
  hint,
  value,
  options,
  onChange,
}: {
  icon: React.ReactNode;
  label: string;
  hint: string;
  value: string;
  options: string[];
  onChange: (v: string) => void;
}) {
  return (
    <label className="block">
      <div className="mb-1 flex items-center gap-1.5">
        {icon}
        <span className="text-[13px] font-medium text-fg">{label}</span>
        {value ? (
          <Badge tone={isLocal(value) ? "low" : "accent"}>
            {isLocal(value) ? "local" : "cloud"}
          </Badge>
        ) : null}
        <span className="ml-auto text-[11px] text-muted">{hint}</span>
      </div>
      <select
        value={value}
        onChange={(e) => onChange(e.target.value)}
        className="h-8 w-full rounded-md border border-border bg-bg px-2 font-mono text-[13px] text-fg focus:border-accent/70 focus:outline-none"
      >
        {value && !options.includes(value) ? (
          <option value={value}>{value}</option>
        ) : null}
        {options.map((m) => (
          <option key={m} value={m}>
            {m}
          </option>
        ))}
      </select>
    </label>
  );
}

function CostMeter() {
  const [cost, setCost] = useState<Cost | null>(null);
  const [status, setStatus] = useState<Status | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [firstLoad, setFirstLoad] = useState(true);

  useEffect(() => {
    let alive = true;
    async function tick() {
      try {
        const [c, s] = await Promise.all([getCost(), getStatus()]);
        if (!alive) return;
        setCost(c);
        setStatus(s);
        setError(null);
      } catch (err) {
        if (!alive) return;
        setError(
          err instanceof ApiError ? err.message : "Failed to load cost.",
        );
      } finally {
        if (alive) setFirstLoad(false);
      }
    }
    void tick();
    const id = window.setInterval(() => void tick(), COST_REFRESH_MS);
    return () => {
      alive = false;
      window.clearInterval(id);
    };
  }, []);

  return (
    <Card>
      <CardHeader
        title="Cost meter"
        subtitle="GET /api/cost + /api/status · live 5s"
        actions={
          <span className="flex items-center gap-1.5 text-[10px] uppercase tracking-wide text-muted">
            <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-accent" />
            live
          </span>
        }
      />
      <CardBody className="space-y-3">
        {firstLoad ? (
          <CenteredSpinner />
        ) : error ? (
          <ErrorNote error={error} />
        ) : (
          <>
            <div className="grid grid-cols-2 gap-2">
              <Stat
                icon={<Gauge size={14} className="text-accent" />}
                label="Today"
                value={`$${(cost?.today_usd ?? 0).toFixed(4)}`}
              />
              <Stat
                label="Total"
                value={`$${(cost?.total_usd ?? 0).toFixed(4)}`}
              />
              <Stat
                label="Tokens in"
                value={(status?.tokens_in ?? 0).toLocaleString()}
              />
              <Stat
                label="Tokens out"
                value={(status?.tokens_out ?? 0).toLocaleString()}
              />
            </div>

            <div className="flex items-center justify-between rounded border border-border/60 bg-bg px-2.5 py-1.5">
              <span className="text-xs text-muted">Current model</span>
              <span className="flex items-center gap-1.5">
                {status?.model ? (
                  <>
                    <Badge tone={isLocal(status.model) ? "low" : "accent"}>
                      {isLocal(status.model) ? "local" : "cloud"}
                    </Badge>
                    <code className="text-[13px] text-fg">{status.model}</code>
                  </>
                ) : (
                  <span className="text-[13px] text-muted">—</span>
                )}
              </span>
            </div>

            {cost && Object.keys(cost.by_model).length > 0 ? (
              <div className="space-y-1">
                <div className="text-xs text-muted">By model</div>
                {Object.entries(cost.by_model)
                  .sort((a, b) => b[1] - a[1])
                  .map(([m, v]) => (
                    <div
                      key={m}
                      className="flex items-center justify-between text-xs"
                    >
                      <span className="flex items-center gap-1.5">
                        {isLocal(m) ? (
                          <Cpu size={11} className="text-emerald-400" />
                        ) : (
                          <Cloud size={11} className="text-accent" />
                        )}
                        <code className="text-fg">{m}</code>
                      </span>
                      <span className="text-muted">${v.toFixed(4)}</span>
                    </div>
                  ))}
              </div>
            ) : null}
          </>
        )}
      </CardBody>
    </Card>
  );
}

function Stat({
  icon,
  label,
  value,
}: {
  icon?: React.ReactNode;
  label: string;
  value: string;
}) {
  return (
    <div className="rounded border border-border/60 bg-bg px-2.5 py-1.5">
      <div className="flex items-center gap-1.5 text-[10px] uppercase tracking-wide text-muted">
        {icon}
        {label}
      </div>
      <div className="mt-0.5 font-mono text-[15px] text-fg">{value}</div>
    </div>
  );
}

function ProvidersCard({ cfg }: { cfg: ModelsConfig | null }) {
  const providers = cfg?.providers ?? [];
  return (
    <Card className="lg:col-span-2">
      <CardHeader
        title="Providers"
        subtitle={`${providers.length} configured · local runs on-device, cloud bills per token`}
      />
      <CardBody className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {providers.length === 0 ? (
          <p className="text-xs text-muted">No providers configured.</p>
        ) : (
          providers.map((p) => {
            const local = p.models.length > 0 && p.models.every(isLocal);
            return (
              <div
                key={p.name}
                className="rounded border border-border/60 p-2.5"
              >
                <div className="mb-1.5 flex items-center justify-between gap-2">
                  <span className="flex items-center gap-1.5 text-[13px] font-medium text-fg">
                    {local ? (
                      <Cpu size={13} className="text-emerald-400" />
                    ) : (
                      <Cloud size={13} className="text-accent" />
                    )}
                    {p.name}
                  </span>
                  <Badge tone={local ? "low" : "accent"}>
                    {local ? "local" : "cloud"}
                  </Badge>
                </div>
                <div className="flex flex-wrap gap-1">
                  {p.models.length === 0 ? (
                    <span className="text-[11px] text-muted">no models</span>
                  ) : (
                    p.models.map((m) => (
                      <Badge key={m} tone={isLocal(m) ? "low" : "muted"}>
                        {m}
                      </Badge>
                    ))
                  )}
                </div>
              </div>
            );
          })
        )}
      </CardBody>
    </Card>
  );
}
