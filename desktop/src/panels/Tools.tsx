import { useState } from "react";
import { getMcp, getTools, toggleTool } from "../lib/api";
import type { Tool } from "../lib/types";
import { useAsync } from "../lib/useAsync";
import {
  Badge,
  Card,
  CardBody,
  CardHeader,
  CenteredSpinner,
  riskTone,
  Table,
  Tabs,
  Toggle,
  type Column,
} from "../components/ui";
import { ErrorNote, PanelShell } from "./PanelShell";

// Phase 2: group-by-category accordions, MCP add-server flow (no JSON).
export default function Tools() {
  const [tab, setTab] = useState<"tools" | "mcp">("tools");
  return (
    <PanelShell
      title="Tools"
      subtitle="Tool registry + MCP servers"
      actions={
        <Tabs
          value={tab}
          onChange={(id) => setTab(id as "tools" | "mcp")}
          items={[
            { id: "tools", label: "Tools" },
            { id: "mcp", label: "MCP Servers" },
          ]}
        />
      }
    >
      {tab === "tools" ? <ToolsTab /> : <McpTab />}
    </PanelShell>
  );
}

function ToolsTab() {
  const { data, error, loading, reload } = useAsync(getTools);
  const [pending, setPending] = useState<string | null>(null);

  async function onToggle(t: Tool) {
    setPending(t.name);
    try {
      await toggleTool(t.name);
      reload();
    } finally {
      setPending(null);
    }
  }

  const columns: Column<Tool>[] = [
    {
      key: "name",
      header: "Tool",
      render: (t) => (
        <div>
          <div className="font-medium text-fg">{t.name}</div>
          <div className="text-xs text-muted">{t.description}</div>
        </div>
      ),
    },
    {
      key: "category",
      header: "Category",
      className: "w-32",
      render: (t) => <Badge tone="muted">{t.category}</Badge>,
    },
    {
      key: "risk",
      header: "Risk",
      className: "w-20",
      render: (t) => <Badge tone={riskTone(t.risk)}>{t.risk}</Badge>,
    },
    {
      key: "enabled",
      header: "On",
      className: "w-16",
      render: (t) => (
        <Toggle
          checked={t.enabled}
          disabled={pending === t.name}
          onChange={() => void onToggle(t)}
          label={`Toggle ${t.name}`}
        />
      ),
    },
  ];

  if (error) return <ErrorNote error={error} />;
  if (loading) return <CenteredSpinner label="Loading tools" />;
  return (
    <Card>
      <Table columns={columns} rows={data ?? []} rowKey={(t) => t.name} empty="No tools." />
    </Card>
  );
}

function McpTab() {
  const { data, error, loading } = useAsync(getMcp);
  if (error) return <ErrorNote error={error} />;
  if (loading) return <CenteredSpinner label="Loading MCP servers" />;
  const servers = data?.servers ?? [];
  return (
    <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
      {servers.length === 0 ? (
        <p className="text-xs text-muted">No MCP servers configured.</p>
      ) : (
        servers.map((srv) => (
          <Card key={srv.name}>
            <CardHeader
              title={srv.name}
              actions={
                <Badge tone={srv.status === "connected" ? "low" : "muted"}>
                  {srv.status}
                </Badge>
              }
            />
            <CardBody>
              <div className="flex flex-wrap gap-1.5">
                {srv.tools.map((t) => (
                  <Badge key={t} tone="default">
                    {t}
                  </Badge>
                ))}
              </div>
            </CardBody>
          </Card>
        ))
      )}
    </div>
  );
}
