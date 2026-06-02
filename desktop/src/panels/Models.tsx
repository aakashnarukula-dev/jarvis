import { getCost, getModels } from "../lib/api";
import { useAsync } from "../lib/useAsync";
import {
  Badge,
  Card,
  CardBody,
  CardHeader,
  CenteredSpinner,
} from "../components/ui";
import { ErrorNote, PanelShell } from "./PanelShell";

// Phase 2: editable cheap/strong selectors -> POST /api/models, routing rules UI.
export default function Models() {
  const models = useAsync(getModels);
  const cost = useAsync(getCost);

  return (
    <PanelShell
      title="Models"
      subtitle="Hybrid brain — cheap vs strong routing"
      onReload={() => {
        models.reload();
        cost.reload();
      }}
    >
      {models.error ? <ErrorNote error={models.error} /> : null}
      {models.loading ? (
        <CenteredSpinner label="Loading models" />
      ) : (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          <Card>
            <CardHeader title="Active routing" />
            <CardBody className="space-y-3">
              <Row label="Cheap" value={models.data?.cheap} />
              <Row label="Strong" value={models.data?.strong} />
              <div>
                <div className="mb-1 text-xs text-muted">Routing</div>
                <pre className="overflow-auto rounded border border-border bg-bg p-2 text-xs text-muted">
                  {JSON.stringify(models.data?.routing ?? {}, null, 2)}
                </pre>
              </div>
            </CardBody>
          </Card>

          <Card>
            <CardHeader
              title="Cost meter"
              subtitle="GET /api/cost"
              actions={
                cost.data ? (
                  <Badge tone="accent">
                    ${cost.data.today_usd.toFixed(4)} today
                  </Badge>
                ) : null
              }
            />
            <CardBody className="space-y-2">
              {cost.error ? (
                <ErrorNote error={cost.error} />
              ) : cost.loading ? (
                <CenteredSpinner />
              ) : (
                <>
                  <Row
                    label="Total"
                    value={`$${(cost.data?.total_usd ?? 0).toFixed(4)}`}
                  />
                  <div className="mt-2 space-y-1">
                    {Object.entries(cost.data?.by_model ?? {}).map(([m, v]) => (
                      <div
                        key={m}
                        className="flex items-center justify-between text-xs"
                      >
                        <span className="text-fg">{m}</span>
                        <span className="text-muted">${v.toFixed(4)}</span>
                      </div>
                    ))}
                  </div>
                </>
              )}
            </CardBody>
          </Card>

          <Card className="lg:col-span-2">
            <CardHeader title="Providers" />
            <CardBody className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
              {(models.data?.providers ?? []).map((p) => (
                <div
                  key={p.name}
                  className="rounded border border-border/60 p-2"
                >
                  <div className="mb-1 text-[13px] font-medium text-fg">
                    {p.name}
                  </div>
                  <div className="flex flex-wrap gap-1">
                    {p.models.map((m) => (
                      <Badge key={m} tone="muted">
                        {m}
                      </Badge>
                    ))}
                  </div>
                </div>
              ))}
            </CardBody>
          </Card>
        </div>
      )}
    </PanelShell>
  );
}

function Row({ label, value }: { label: string; value?: string }) {
  return (
    <div className="flex items-center justify-between">
      <span className="text-xs text-muted">{label}</span>
      <span className="text-[13px] text-fg">{value ?? "—"}</span>
    </div>
  );
}
