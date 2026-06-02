import { useMemo, useState } from "react";
import {
  ChevronDown,
  ChevronRight,
  Plug,
  Search,
  ServerCog,
  Wrench,
} from "lucide-react";
import { getMcp, getTools, toggleMcp, toggleTool } from "../lib/api";
import type { McpServer, Tool } from "../lib/types";
import { useAsync } from "../lib/useAsync";
import {
  Badge,
  Card,
  CardBody,
  CardHeader,
  CenteredSpinner,
  Input,
  riskTone,
  Tabs,
  Toggle,
} from "../components/ui";
import { cn } from "../lib/cn";
import { ErrorNote, PanelShell } from "./PanelShell";

export default function Tools() {
  const [tab, setTab] = useState<"tools" | "mcp">("tools");
  const tools = useAsync(getTools);
  const mcp = useAsync(getMcp);

  const enabledCount = (tools.data ?? []).filter((t) => t.enabled).length;
  const total = tools.data?.length ?? 0;

  return (
    <PanelShell
      title="Tools"
      subtitle={
        tab === "tools"
          ? `${enabledCount}/${total} enabled`
          : `${mcp.data?.servers.length ?? 0} MCP server(s)`
      }
      onReload={tab === "tools" ? tools.reload : mcp.reload}
      actions={
        <Tabs
          value={tab}
          onChange={(id) => setTab(id as "tools" | "mcp")}
          items={[
            { id: "tools", label: "Tools" },
            { id: "mcp", label: "MCP" },
          ]}
        />
      }
    >
      {tab === "tools" ? (
        <ToolsTab state={tools} />
      ) : (
        <McpTab state={mcp} />
      )}
    </PanelShell>
  );
}

// ── Tools tab ──────────────────────────────────────────────────────────────

type ToolsState = ReturnType<typeof useAsync<Tool[]>>;

function ToolsTab({ state }: { state: ToolsState }) {
  const { data, error, loading, reload } = state;
  // Optimistic overlay: name -> enabled. Cleared on reload via key reset.
  const [optimistic, setOptimistic] = useState<Record<string, boolean>>({});
  const [pending, setPending] = useState<Set<string>>(new Set());
  const [query, setQuery] = useState("");
  const [collapsed, setCollapsed] = useState<Set<string>>(new Set());

  const tools: Tool[] = useMemo(
    () =>
      (data ?? []).map((t) =>
        t.name in optimistic ? { ...t, enabled: optimistic[t.name] } : t,
      ),
    [data, optimistic],
  );

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return tools;
    return tools.filter(
      (t) =>
        t.name.toLowerCase().includes(q) ||
        t.description.toLowerCase().includes(q) ||
        t.category.toLowerCase().includes(q),
    );
  }, [tools, query]);

  const groups = useMemo(() => {
    const map = new Map<string, Tool[]>();
    for (const t of filtered) {
      const list = map.get(t.category) ?? [];
      list.push(t);
      map.set(t.category, list);
    }
    return [...map.entries()].sort((a, b) => a[0].localeCompare(b[0]));
  }, [filtered]);

  async function onToggle(t: Tool) {
    const next = !t.enabled;
    setOptimistic((o) => ({ ...o, [t.name]: next }));
    setPending((p) => new Set(p).add(t.name));
    try {
      const res = await toggleTool(t.name);
      setOptimistic((o) => ({ ...o, [t.name]: res.enabled }));
    } catch {
      // revert on error
      setOptimistic((o) => {
        const { [t.name]: _drop, ...rest } = o;
        return rest;
      });
    } finally {
      setPending((p) => {
        const n = new Set(p);
        n.delete(t.name);
        return n;
      });
    }
  }

  function toggleGroup(cat: string) {
    setCollapsed((c) => {
      const n = new Set(c);
      if (n.has(cat)) n.delete(cat);
      else n.add(cat);
      return n;
    });
  }

  if (error) {
    return (
      <div className="space-y-3">
        <ErrorNote error={error} />
        <button
          onClick={reload}
          className="text-xs text-accent hover:underline"
        >
          Retry
        </button>
      </div>
    );
  }
  if (loading) return <CenteredSpinner label="Loading tools" />;

  const totalShown = filtered.length;
  const enabledShown = filtered.filter((t) => t.enabled).length;

  return (
    <div className="flex h-full flex-col gap-3">
      <div className="flex items-center gap-3">
        <div className="relative flex-1">
          <Search
            size={14}
            className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-muted"
          />
          <Input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Filter tools by name, description…"
            className="pl-8"
          />
        </div>
        <span className="shrink-0 whitespace-nowrap text-xs text-muted">
          {enabledShown}/{totalShown} enabled
        </span>
      </div>

      {groups.length === 0 ? (
        <Card className="flex flex-1 items-center justify-center text-xs text-muted">
          No tools match “{query}”.
        </Card>
      ) : (
        <div className="space-y-2">
          {groups.map(([cat, rows]) => {
            const isCollapsed = collapsed.has(cat);
            const on = rows.filter((r) => r.enabled).length;
            return (
              <Card key={cat} className="overflow-hidden">
                <button
                  onClick={() => toggleGroup(cat)}
                  className="flex w-full items-center justify-between gap-2 px-4 py-2.5 text-left hover:bg-bg/40"
                >
                  <span className="flex items-center gap-2 text-[13px] font-semibold text-fg">
                    {isCollapsed ? (
                      <ChevronRight size={14} className="text-muted" />
                    ) : (
                      <ChevronDown size={14} className="text-muted" />
                    )}
                    <Wrench size={13} className="text-accent" />
                    {cat}
                  </span>
                  <span className="flex items-center gap-2">
                    <Badge tone="muted">{rows.length}</Badge>
                    <Badge tone={on > 0 ? "accent" : "muted"}>{on} on</Badge>
                  </span>
                </button>
                {!isCollapsed ? (
                  <div className="divide-y divide-border/60 border-t border-border">
                    {rows.map((t) => (
                      <ToolRow
                        key={t.name}
                        tool={t}
                        pending={pending.has(t.name)}
                        onToggle={() => void onToggle(t)}
                      />
                    ))}
                  </div>
                ) : null}
              </Card>
            );
          })}
        </div>
      )}
    </div>
  );
}

function ToolRow({
  tool,
  pending,
  onToggle,
}: {
  tool: Tool;
  pending: boolean;
  onToggle: () => void;
}) {
  return (
    <div className="flex items-center gap-3 px-4 py-2.5">
      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-2">
          <span className="truncate font-medium text-fg">{tool.name}</span>
          <Badge tone={riskTone(tool.risk)}>{tool.risk}</Badge>
        </div>
        {tool.description ? (
          <p className="mt-0.5 truncate text-xs text-muted">
            {tool.description}
          </p>
        ) : null}
      </div>
      <Toggle
        checked={tool.enabled}
        disabled={pending}
        onChange={onToggle}
        label={`Toggle ${tool.name}`}
      />
    </div>
  );
}

// ── MCP tab ────────────────────────────────────────────────────────────────

type McpState = ReturnType<typeof useAsync<{ servers: McpServer[] }>>;

function McpTab({ state }: { state: McpState }) {
  const { data, error, loading } = state;
  const [optimistic, setOptimistic] = useState<Record<string, boolean>>({});
  const [pending, setPending] = useState<Set<string>>(new Set());

  if (error) return <ErrorNote error={error} />;
  if (loading) return <CenteredSpinner label="Loading MCP servers" />;

  const servers = data?.servers ?? [];

  function isOn(srv: McpServer): boolean {
    if (srv.name in optimistic) return optimistic[srv.name];
    return srv.status === "connected";
  }

  async function onToggle(srv: McpServer) {
    const next = !isOn(srv);
    setOptimistic((o) => ({ ...o, [srv.name]: next }));
    setPending((p) => new Set(p).add(srv.name));
    try {
      const res = await toggleMcp(srv.name);
      setOptimistic((o) => ({ ...o, [srv.name]: res.enabled }));
    } catch {
      setOptimistic((o) => {
        const { [srv.name]: _drop, ...rest } = o;
        return rest;
      });
    } finally {
      setPending((p) => {
        const n = new Set(p);
        n.delete(srv.name);
        return n;
      });
    }
  }

  if (servers.length === 0) {
    return (
      <Card className="mx-auto max-w-lg">
        <CardBody className="flex flex-col items-center gap-3 py-10 text-center">
          <div className="flex h-12 w-12 items-center justify-center rounded-full border border-border bg-bg text-accent">
            <ServerCog size={22} />
          </div>
          <div className="text-[13px] font-semibold text-fg">
            No MCP servers connected
          </div>
          <p className="max-w-sm text-xs leading-relaxed text-muted">
            Model Context Protocol servers let Jarvis reach external tools
            (Slack, Figma, Playwright…). Add one by registering it in your
            Jarvis config, then reload this panel — no JSON editing in the UI
            required.
          </p>
          <div className="rounded-md border border-border bg-bg px-3 py-2 text-left text-[11px] text-muted">
            jarvis mcp add &lt;name&gt; --command "&lt;cmd&gt;"
          </div>
        </CardBody>
      </Card>
    );
  }

  return (
    <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
      {servers.map((srv) => {
        const on = isOn(srv);
        return (
          <Card key={srv.name}>
            <CardHeader
              title={
                <span className="flex items-center gap-2">
                  <Plug
                    size={13}
                    className={cn(on ? "text-accent" : "text-muted")}
                  />
                  {srv.name}
                </span>
              }
              actions={
                <div className="flex items-center gap-2">
                  <Badge tone={on ? "low" : "muted"}>{srv.status}</Badge>
                  <Toggle
                    checked={on}
                    disabled={pending.has(srv.name)}
                    onChange={() => void onToggle(srv)}
                    label={`Toggle ${srv.name}`}
                  />
                </div>
              }
            />
            <CardBody>
              {srv.tools.length === 0 ? (
                <p className="text-xs text-muted">No tools exposed.</p>
              ) : (
                <div className="flex flex-wrap gap-1.5">
                  {srv.tools.map((t) => (
                    <Badge key={t} tone="default">
                      {t}
                    </Badge>
                  ))}
                </div>
              )}
            </CardBody>
          </Card>
        );
      })}
    </div>
  );
}
