import { useCallback, useEffect, useRef, useState } from "react";
import { Check, Download, Package, Search } from "lucide-react";
import { getSkillHub, installSkill } from "../lib/api";
import type { HubSkill } from "../lib/types";
import {
  Badge,
  Button,
  CenteredSpinner,
  Input,
  Spinner,
} from "../components/ui";
import { ErrorNote, PanelShell } from "./PanelShell";

/** Per-card install state: which ids are in-flight, freshly-installed, or errored. */
interface InstallState {
  pending: Set<string>;
  done: Set<string>;
  errors: Record<string, string>;
}

const EMPTY_INSTALL: InstallState = {
  pending: new Set(),
  done: new Set(),
  errors: {},
};

export default function SkillHub() {
  const [query, setQuery] = useState("");
  const [debounced, setDebounced] = useState("");
  const [skills, setSkills] = useState<HubSkill[] | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [install, setInstall] = useState<InstallState>(EMPTY_INSTALL);
  const mounted = useRef(true);

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

  // Debounce the search box (250ms).
  useEffect(() => {
    const t = setTimeout(() => setDebounced(query.trim()), 250);
    return () => clearTimeout(t);
  }, [query]);

  const load = useCallback(() => {
    setLoading(true);
    setError(null);
    getSkillHub(debounced || undefined)
      .then((d) => {
        if (mounted.current) setSkills(d);
      })
      .catch((e: unknown) => {
        if (mounted.current) setError(e instanceof Error ? e.message : String(e));
      })
      .finally(() => {
        if (mounted.current) setLoading(false);
      });
  }, [debounced]);

  useEffect(() => {
    load();
  }, [load]);

  const onInstall = useCallback(
    async (skill: HubSkill) => {
      const id = skill.id;
      // Optimistic: mark pending, clear any prior error.
      setInstall((s) => ({
        pending: new Set(s.pending).add(id),
        done: s.done,
        errors: omit(s.errors, id),
      }));
      try {
        const res = await installSkill(id);
        if (!mounted.current) return;
        if (res.ok && res.installed) {
          setInstall((s) => ({
            pending: remove(s.pending, id),
            done: new Set(s.done).add(id),
            errors: omit(s.errors, id),
          }));
          // Reflect server truth (installed:true) without a full reload flicker.
          setSkills((list) =>
            list?.map((x) => (x.id === id ? { ...x, installed: true } : x)) ?? list,
          );
        } else {
          setInstall((s) => ({
            pending: remove(s.pending, id),
            done: s.done,
            errors: { ...s.errors, [id]: res.error || "install failed" },
          }));
        }
      } catch (e: unknown) {
        if (!mounted.current) return;
        setInstall((s) => ({
          pending: remove(s.pending, id),
          done: s.done,
          errors: { ...s.errors, [id]: e instanceof Error ? e.message : String(e) },
        }));
      }
    },
    [],
  );

  const list = skills ?? [];

  return (
    <PanelShell
      title="Skill Hub"
      subtitle="Browse and install skills — agentskills.io open standard"
      onReload={load}
    >
      {/* search */}
      <div className="relative mb-4 max-w-md">
        <Search
          size={14}
          className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-muted"
        />
        <Input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Search skills by name, description, or tag…"
          className="pl-8"
          autoFocus
        />
      </div>

      {error ? <ErrorNote error={error} /> : null}

      {loading && skills === null ? (
        <CenteredSpinner label="Loading marketplace" />
      ) : list.length === 0 ? (
        <EmptyState query={debounced} />
      ) : (
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-3">
          {list.map((skill) => (
            <SkillCard
              key={skill.id}
              skill={skill}
              pending={install.pending.has(skill.id)}
              justInstalled={install.done.has(skill.id)}
              error={install.errors[skill.id]}
              onInstall={() => onInstall(skill)}
            />
          ))}
        </div>
      )}

      <p className="mt-5 flex items-center gap-1.5 text-xs text-muted">
        <Package size={12} className="text-accent" />
        Installed skills appear in the <span className="text-fg">Skills</span> panel
        and the agent can use them right away.
      </p>
    </PanelShell>
  );
}

// ── card ────────────────────────────────────────────────────────────────────

function SkillCard({
  skill,
  pending,
  justInstalled,
  error,
  onInstall,
}: {
  skill: HubSkill;
  pending: boolean;
  justInstalled: boolean;
  error?: string;
  onInstall: () => void;
}) {
  const installed = skill.installed || justInstalled;

  return (
    <div className="flex flex-col rounded-lg border border-border bg-panel p-3.5">
      <div className="mb-1 flex items-start justify-between gap-2">
        <h3 className="text-[13px] font-semibold leading-tight text-fg">
          {skill.name}
        </h3>
        {installed ? (
          <Badge tone="low" className="shrink-0 gap-1">
            <Check size={10} /> Installed
          </Badge>
        ) : null}
      </div>

      <p className="mb-2.5 line-clamp-3 text-xs leading-relaxed text-muted">
        {skill.description}
      </p>

      {skill.tags.length ? (
        <div className="mb-3 flex flex-wrap gap-1">
          {skill.tags.map((tag) => (
            <Badge key={tag} tone="muted">
              {tag}
            </Badge>
          ))}
        </div>
      ) : null}

      <div className="mt-auto flex items-center justify-between gap-2 pt-1">
        <span className="truncate text-[11px] text-muted">by {skill.author}</span>
        {installed ? (
          <Button size="sm" variant="ghost" disabled className="text-emerald-400">
            <Check size={13} /> Installed
          </Button>
        ) : (
          <Button
            size="sm"
            variant="primary"
            onClick={onInstall}
            disabled={pending}
          >
            {pending ? (
              <>
                <Spinner size={12} /> Installing…
              </>
            ) : (
              <>
                <Download size={13} /> Install
              </>
            )}
          </Button>
        )}
      </div>

      {error ? (
        <div className="mt-2 rounded border border-red-500/40 bg-red-500/10 px-2 py-1 text-[11px] text-red-400">
          {error}
        </div>
      ) : null}
    </div>
  );
}

// ── empty state ───────────────────────────────────────────────────────────────

function EmptyState({ query }: { query: string }) {
  return (
    <div className="flex flex-col items-center justify-center gap-2 py-14 text-center text-muted">
      <Package size={22} className="opacity-50" />
      <p className="text-sm">
        {query
          ? `No skills match “${query}”.`
          : "No skills available right now."}
      </p>
      {query ? (
        <p className="text-xs">Try a broader search term.</p>
      ) : null}
    </div>
  );
}

// ── set/record helpers ────────────────────────────────────────────────────────

function remove(set: Set<string>, id: string): Set<string> {
  const next = new Set(set);
  next.delete(id);
  return next;
}

function omit(rec: Record<string, string>, key: string): Record<string, string> {
  if (!(key in rec)) return rec;
  const { [key]: _drop, ...rest } = rec;
  return rest;
}
