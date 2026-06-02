import { useState } from "react";
import { getMemory } from "../lib/api";
import { useAsync } from "../lib/useAsync";
import {
  Badge,
  Card,
  CardBody,
  CardHeader,
  CenteredSpinner,
  Input,
} from "../components/ui";
import { ErrorNote, PanelShell } from "./PanelShell";

// Phase 2: kind filter, user-card editor, fact provenance.
export default function Memory() {
  const [q, setQ] = useState("");
  const [query, setQuery] = useState("");
  const { data, error, loading, reload } = useAsync(
    () => getMemory(query || undefined),
    [query],
  );

  return (
    <PanelShell
      title="Memory"
      subtitle="Facts, sessions & user card — GET /api/memory"
      onReload={reload}
      actions={
        <form
          className="w-72"
          onSubmit={(e) => {
            e.preventDefault();
            setQuery(q);
          }}
        >
          <Input
            value={q}
            placeholder="Search memory…"
            onChange={(e) => setQ(e.target.value)}
          />
        </form>
      }
    >
      {error ? <ErrorNote error={error} /> : null}
      {loading ? (
        <CenteredSpinner label="Searching memory" />
      ) : (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
          <Card className="lg:col-span-2">
            <CardHeader title="Facts" subtitle={`${data?.facts.length ?? 0} results`} />
            <CardBody className="space-y-2">
              {(data?.facts ?? []).length === 0 ? (
                <p className="text-xs text-muted">No facts.</p>
              ) : (
                data!.facts.map((f) => (
                  <div
                    key={f.id}
                    className="flex items-start justify-between gap-2 rounded border border-border/60 px-2 py-1.5"
                  >
                    <span className="text-[13px] text-fg">{f.text}</span>
                    <Badge tone="muted">{f.kind}</Badge>
                  </div>
                ))
              )}
            </CardBody>
          </Card>

          <div className="space-y-4">
            <Card>
              <CardHeader title="Sessions" />
              <CardBody className="space-y-2">
                {(data?.sessions ?? []).length === 0 ? (
                  <p className="text-xs text-muted">No sessions.</p>
                ) : (
                  data!.sessions.map((s) => (
                    <div key={s.id} className="text-xs">
                      <div className="text-muted">{s.ts}</div>
                      <div className="text-fg">{s.summary}</div>
                    </div>
                  ))
                )}
              </CardBody>
            </Card>

            <Card>
              <CardHeader title="User card" />
              <CardBody>
                <pre className="overflow-auto text-xs text-muted">
                  {JSON.stringify(data?.user_card ?? {}, null, 2)}
                </pre>
              </CardBody>
            </Card>
          </div>
        </div>
      )}
    </PanelShell>
  );
}
