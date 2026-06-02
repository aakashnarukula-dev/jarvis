import { useState } from "react";
import { Trash2 } from "lucide-react";
import {
  deleteSecret,
  getGoogleStatus,
  getSecrets,
  googleLogin,
  setSecret,
} from "../lib/api";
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

// Phase 2: voice device picker, wake-word toggle, theme — for now Secrets + Google.
export default function Settings() {
  return (
    <PanelShell title="Settings" subtitle="Secrets, Google & voice">
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <SecretsCard />
        <GoogleCard />
      </div>
    </PanelShell>
  );
}

function SecretsCard() {
  const { data, error, loading, reload } = useAsync(getSecrets);
  const [name, setName] = useState("");
  const [value, setValue] = useState("");
  const [busy, setBusy] = useState(false);

  async function add(e: React.FormEvent) {
    e.preventDefault();
    if (!name.trim() || !value) return;
    setBusy(true);
    try {
      await setSecret(name.trim(), value);
      setName("");
      setValue("");
      reload();
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card>
      <CardHeader title="Secrets" subtitle="Keychain — names only, values write-only" />
      <CardBody className="space-y-3">
        {error ? <ErrorNote error={error} /> : null}
        <form onSubmit={add} className="flex items-end gap-2">
          <label className="flex flex-1 flex-col gap-1">
            <span className="text-xs text-muted">Name</span>
            <Input value={name} onChange={(e) => setName(e.target.value)} />
          </label>
          <label className="flex flex-1 flex-col gap-1">
            <span className="text-xs text-muted">Value</span>
            <Input
              type="password"
              value={value}
              onChange={(e) => setValue(e.target.value)}
            />
          </label>
          <Button type="submit" variant="primary" disabled={busy}>
            Save
          </Button>
        </form>

        {loading ? (
          <CenteredSpinner />
        ) : (
          <div className="space-y-1">
            {(data?.names ?? []).length === 0 ? (
              <p className="text-xs text-muted">No secrets stored.</p>
            ) : (
              data!.names.map((n) => (
                <div
                  key={n}
                  className="flex items-center justify-between rounded border border-border/60 px-2 py-1"
                >
                  <code className="text-[13px] text-fg">{n}</code>
                  <Button
                    size="icon"
                    variant="ghost"
                    title="Delete"
                    onClick={async () => {
                      await deleteSecret(n);
                      reload();
                    }}
                  >
                    <Trash2 size={13} />
                  </Button>
                </div>
              ))
            )}
          </div>
        )}
      </CardBody>
    </Card>
  );
}

function GoogleCard() {
  const { data, error, loading, reload } = useAsync(getGoogleStatus);

  async function login() {
    const res = await googleLogin();
    if (res.url) window.open(res.url, "_blank");
    reload();
  }

  return (
    <Card>
      <CardHeader
        title="Google"
        subtitle="OAuth login status"
        actions={
          data ? (
            <Badge tone={data.logged_in ? "low" : "muted"}>
              {data.logged_in ? "connected" : "disconnected"}
            </Badge>
          ) : null
        }
      />
      <CardBody className="space-y-3">
        {error ? <ErrorNote error={error} /> : null}
        {loading ? (
          <CenteredSpinner />
        ) : (
          <>
            <div className="text-[13px] text-fg">
              {data?.logged_in ? data.email ?? "(no email)" : "Not signed in"}
            </div>
            {data?.scopes.length ? (
              <div className="flex flex-wrap gap-1">
                {data.scopes.map((s) => (
                  <Badge key={s} tone="muted">
                    {s}
                  </Badge>
                ))}
              </div>
            ) : null}
            <Button variant="primary" onClick={() => void login()}>
              {data?.logged_in ? "Re-authenticate" : "Sign in with Google"}
            </Button>
          </>
        )}
      </CardBody>
    </Card>
  );
}
