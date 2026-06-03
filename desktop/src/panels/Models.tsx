import { useEffect, useMemo, useState } from "react";
import {
  Check,
  ChevronDown,
  Cloud,
  Cpu,
  Gauge,
  KeyRound,
  Save,
  Server,
  Trash2,
  Zap,
} from "lucide-react";
import {
  ApiError,
  deleteSecret,
  getCost,
  getModels,
  getStatus,
  setSecret,
  updateModels,
} from "../lib/api";
import type {
  CatalogModel,
  Cost,
  ModelsConfig,
  ModelsUpdateResult,
  Status,
} from "../lib/types";
import { useAsync } from "../lib/useAsync";
import {
  Badge,
  Button,
  Card,
  CardBody,
  CardHeader,
  CenteredSpinner,
  Input,
} from "../components/ui";
import { ErrorNote, PanelShell } from "./PanelShell";

const COST_REFRESH_MS = 5000;

function isLocal(model: string): boolean {
  return model.startsWith("ollama_chat/") || model.startsWith("ollama/");
}

/** Stable provider order for the grouped picker (mirrors the catalog order). */
function providerOrder(catalog: CatalogModel[]): string[] {
  const seen: string[] = [];
  for (const m of catalog) if (!seen.includes(m.provider)) seen.push(m.provider);
  return seen;
}

/** Group catalog entries by provider, preserving catalog order. */
function groupByProvider(
  catalog: CatalogModel[],
): { provider: string; models: CatalogModel[] }[] {
  return providerOrder(catalog).map((provider) => ({
    provider,
    models: catalog.filter((m) => m.provider === provider),
  }));
}

/** Tier badge: Local / Cloud / Key, matching how the model is accessed. */
function tierBadge(m: CatalogModel) {
  if (m.local) return <Badge tone="low">local</Badge>;
  if (m.key_env) return <Badge tone="accent">cloud · key</Badge>;
  return <Badge tone="accent">cloud</Badge>;
}

export default function Models() {
  const models = useAsync(getModels);

  return (
    <PanelShell
      title="Models"
      subtitle="Hybrid brain — pick fast & strong models, manage provider keys"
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
          <PickerCard cfg={models.data} onSaved={() => models.reload()} />
          <CostMeter />
          <ProviderKeysCard cfg={models.data} onSaved={() => models.reload()} />
        </div>
      )}
    </PanelShell>
  );
}

// ── Role picker (Fast + Strong) ─────────────────────────────────────────────

function PickerCard({
  cfg,
  onSaved,
}: {
  cfg: ModelsConfig | null;
  onSaved: () => void;
}) {
  const catalog = cfg?.catalog ?? [];
  const [cheap, setCheap] = useState(cfg?.cheap ?? "");
  const [strong, setStrong] = useState(cfg?.strong ?? "");

  // Re-sync local state when the backing config reloads.
  useEffect(() => {
    setCheap(cfg?.cheap ?? "");
    setStrong(cfg?.strong ?? "");
  }, [cfg?.cheap, cfg?.strong]);

  return (
    <Card className="lg:col-span-2">
      <CardHeader
        title="Active routing"
        subtitle="Pick the two-tier brain — proprietary + open-source (Ollama)"
      />
      <CardBody className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <RoleSelector
          icon={<Zap size={13} className="text-emerald-400" />}
          role="cheap"
          title="Fast (cheap)"
          hint="most turns — low latency & cost"
          current={cfg?.cheap ?? ""}
          selected={cheap}
          catalog={catalog}
          onSelect={setCheap}
          onSaved={onSaved}
        />
        <RoleSelector
          icon={<Cpu size={13} className="text-accent" />}
          role="strong"
          title="Strong"
          hint="deep reasoning — escalations"
          current={cfg?.strong ?? ""}
          selected={strong}
          catalog={catalog}
          onSelect={setStrong}
          onSaved={onSaved}
        />
        <div className="lg:col-span-2">
          <div className="mb-1 text-xs text-muted">Routing rules</div>
          <pre className="max-h-32 overflow-auto rounded border border-border bg-bg p-2 text-xs text-muted">
            {JSON.stringify(cfg?.routing ?? {}, null, 2)}
          </pre>
        </div>
      </CardBody>
    </Card>
  );
}

function RoleSelector({
  icon,
  role,
  title,
  hint,
  current,
  selected,
  catalog,
  onSelect,
  onSaved,
}: {
  icon: React.ReactNode;
  role: "cheap" | "strong";
  title: string;
  hint: string;
  current: string;
  selected: string;
  catalog: CatalogModel[];
  onSelect: (id: string) => void;
  onSaved: () => void;
}) {
  const groups = useMemo(() => groupByProvider(catalog), [catalog]);
  const chosen = catalog.find((m) => m.id === selected);
  const dirty = selected !== current;

  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  // When a save returns needs_key, hold the prompt state here.
  const [keyPrompt, setKeyPrompt] = useState<ModelsUpdateResult | null>(null);
  const [keyValue, setKeyValue] = useState("");

  function flashSaved() {
    setSaved(true);
    window.setTimeout(() => setSaved(false), 2000);
  }

  async function doUpdate(): Promise<ModelsUpdateResult | null> {
    const body = role === "cheap" ? { cheap: selected } : { strong: selected };
    return updateModels(body);
  }

  async function save() {
    setBusy(true);
    setError(null);
    setSaved(false);
    setKeyPrompt(null);
    try {
      const res = await doUpdate();
      if (res && res.ok === false && res.needs_key) {
        setKeyPrompt(res);
      } else {
        flashSaved();
        onSaved();
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to save model.");
    } finally {
      setBusy(false);
    }
  }

  async function submitKey() {
    if (!keyPrompt?.needs_key || !keyValue.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const stored = await setSecret(keyPrompt.needs_key, keyValue.trim());
      if (!stored.ok) {
        setError(`Could not save ${keyPrompt.needs_key} to the Keychain.`);
        return;
      }
      setKeyValue("");
      // Retry the switch now that the key is stored.
      const res = await doUpdate();
      if (res && res.ok === false && res.needs_key) {
        setError("Key saved but the model still reports it as missing.");
      } else {
        setKeyPrompt(null);
        flashSaved();
        onSaved();
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to save key.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="rounded-lg border border-border/70 bg-bg p-3">
      <div className="mb-2 flex items-center gap-1.5">
        {icon}
        <span className="text-[13px] font-medium text-fg">{title}</span>
        {chosen ? tierBadge(chosen) : null}
        {saved ? (
          <Badge tone="low">saved</Badge>
        ) : dirty ? (
          <Badge tone="medium">unsaved</Badge>
        ) : null}
        <span className="ml-auto text-[11px] text-muted">{hint}</span>
      </div>

      <div className="relative">
        <select
          value={selected}
          onChange={(e) => {
            onSelect(e.target.value);
            setKeyPrompt(null);
            setError(null);
          }}
          className="h-8 w-full appearance-none rounded-md border border-border bg-panel px-2 pr-7 font-mono text-[13px] text-fg focus:border-accent/70 focus:outline-none"
        >
          {selected && !catalog.some((m) => m.id === selected) ? (
            <option value={selected}>{selected}</option>
          ) : null}
          {groups.map((g) => (
            <optgroup key={g.provider} label={g.provider}>
              {g.models.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.label}
                  {m.local ? " · local" : m.key_env ? " · cloud" : " · cloud"}
                  {m.key_present ? " ✓" : " 🔑"}
                  {m.note ? ` — ${m.note}` : ""}
                </option>
              ))}
            </optgroup>
          ))}
        </select>
        <ChevronDown
          size={14}
          className="pointer-events-none absolute right-2 top-1/2 -translate-y-1/2 text-muted"
        />
      </div>

      {chosen ? (
        <div className="mt-1.5 flex items-center gap-1.5 text-[11px] text-muted">
          {chosen.local ? (
            <Cpu size={11} className="text-emerald-400" />
          ) : (
            <Cloud size={11} className="text-accent" />
          )}
          <code className="text-fg/80">{chosen.id}</code>
          {chosen.key_env ? (
            chosen.key_present ? (
              <span className="ml-auto flex items-center gap-1 text-emerald-400">
                <Check size={11} /> key set
              </span>
            ) : (
              <span className="ml-auto flex items-center gap-1 text-amber-400">
                <KeyRound size={11} /> needs key
              </span>
            )
          ) : (
            <span className="ml-auto text-emerald-400">no key needed</span>
          )}
        </div>
      ) : null}

      {error ? (
        <div className="mt-2">
          <ErrorNote error={error} />
        </div>
      ) : null}

      {keyPrompt?.needs_key ? (
        <div className="mt-2 rounded-md border border-amber-500/40 bg-amber-500/5 p-2.5">
          <div className="mb-1.5 flex items-center gap-1.5 text-[12px] text-amber-300">
            <KeyRound size={12} />
            {chosen?.label ?? keyPrompt.model} needs{" "}
            <code className="text-amber-200">{keyPrompt.needs_key}</code>
          </div>
          <div className="flex gap-2">
            <Input
              type="password"
              autoFocus
              placeholder={`Paste ${keyPrompt.needs_key}…`}
              value={keyValue}
              onChange={(e) => setKeyValue(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") void submitKey();
              }}
            />
            <Button
              variant="primary"
              disabled={busy || !keyValue.trim()}
              onClick={() => void submitKey()}
            >
              <Save size={13} />
              {busy ? "Saving…" : "Save key"}
            </Button>
          </div>
          <p className="mt-1 text-[10px] text-muted">
            Stored encrypted in the macOS Keychain. The key value is never shown.
          </p>
        </div>
      ) : (
        <div className="mt-2 flex justify-end">
          <Button
            variant="primary"
            disabled={busy || !dirty}
            onClick={() => void save()}
          >
            <Save size={13} />
            {busy ? "Saving…" : "Use this model"}
          </Button>
        </div>
      )}
    </div>
  );
}

// ── Provider keys (pre-add / status) ────────────────────────────────────────

function ProviderKeysCard({
  cfg,
  onSaved,
}: {
  cfg: ModelsConfig | null;
  onSaved: () => void;
}) {
  // Build one row per distinct proprietary provider (those with a key_env).
  const rows = useMemo(() => {
    const byEnv = new Map<string, { provider: string; key_env: string }>();
    for (const m of cfg?.catalog ?? []) {
      if (m.key_env && !byEnv.has(m.key_env)) {
        byEnv.set(m.key_env, { provider: m.provider, key_env: m.key_env });
      }
    }
    return [...byEnv.values()];
  }, [cfg?.catalog]);

  const keys = cfg?.keys ?? {};

  return (
    <Card className="lg:col-span-2">
      <CardHeader
        title="Provider keys"
        subtitle="Pre-add API keys — saved to the macOS Keychain, values never shown"
        actions={<Server size={14} className="text-muted" />}
      />
      <CardBody className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
        {rows.length === 0 ? (
          <p className="text-xs text-muted">No proprietary providers.</p>
        ) : (
          rows.map((r) => (
            <ProviderKeyRow
              key={r.key_env}
              provider={r.provider}
              keyEnv={r.key_env}
              present={!!keys[r.key_env]}
              onSaved={onSaved}
            />
          ))
        )}
        <div className="sm:col-span-2 mt-1 flex items-center gap-1.5 rounded border border-border/60 bg-bg px-2.5 py-1.5 text-[11px] text-muted">
          <Cpu size={12} className="text-emerald-400" />
          Ollama Local models run fully on-device — no key required.
        </div>
      </CardBody>
    </Card>
  );
}

function ProviderKeyRow({
  provider,
  keyEnv,
  present,
  onSaved,
}: {
  provider: string;
  keyEnv: string;
  present: boolean;
  onSaved: () => void;
}) {
  const [open, setOpen] = useState(false);
  const [value, setValue] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);

  async function save() {
    if (!value.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const res = await setSecret(keyEnv, value.trim());
      if (!res.ok) {
        setError(`Could not save ${keyEnv}.`);
        return;
      }
      setValue("");
      setOpen(false);
      setSaved(true);
      window.setTimeout(() => setSaved(false), 2000);
      onSaved();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to save key.");
    } finally {
      setBusy(false);
    }
  }

  async function del() {
    setBusy(true);
    setError(null);
    try {
      await deleteSecret(keyEnv);
      setOpen(false);
      onSaved();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to delete key.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="rounded border border-border/60 p-2.5">
      <div className="flex items-center justify-between gap-2">
        <div className="min-w-0">
          <div className="truncate text-[13px] font-medium text-fg">
            {provider}
          </div>
          <code className="text-[10px] text-muted">{keyEnv}</code>
        </div>
        {present ? (
          <Badge tone="low">
            <Check size={10} className="mr-0.5" />
            key set
          </Badge>
        ) : (
          <Button size="sm" variant="ghost" onClick={() => setOpen((o) => !o)}>
            <KeyRound size={12} />
            {open ? "Cancel" : "Add key"}
          </Button>
        )}
        {saved ? <Badge tone="low">saved</Badge> : null}
      </div>

      {present ? (
        <div className="mt-1 flex items-center gap-3">
          <button
            className="text-[10px] text-muted underline-offset-2 hover:text-fg hover:underline"
            onClick={() => setOpen((o) => !o)}
          >
            {open ? "Cancel" : "Replace key"}
          </button>
          <button
            className="flex items-center gap-1 text-[10px] text-red-400/80 underline-offset-2 hover:text-red-400 hover:underline disabled:opacity-50"
            disabled={busy}
            onClick={() => void del()}
          >
            <Trash2 size={10} />
            Delete key
          </button>
        </div>
      ) : null}

      {open ? (
        <div className="mt-2 space-y-1.5">
          <div className="flex gap-2">
            <Input
              type="password"
              autoFocus
              placeholder={`Paste ${keyEnv}…`}
              value={value}
              onChange={(e) => setValue(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") void save();
              }}
            />
            <Button
              variant="primary"
              disabled={busy || !value.trim()}
              onClick={() => void save()}
            >
              <Save size={13} />
              {busy ? "…" : "Save"}
            </Button>
          </div>
          {error ? <ErrorNote error={error} /> : null}
        </div>
      ) : null}
    </div>
  );
}

// ── Cost meter (kept from the original panel) ───────────────────────────────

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
