import { useState } from "react";
import {
  KeyRound,
  Lock,
  Mic,
  Plus,
  ShieldCheck,
  Trash2,
  Volume2,
} from "lucide-react";
import {
  ApiError,
  deleteSecret,
  getGoogleStatus,
  getSecrets,
  googleLogin,
  setSecret,
  voiceListen,
  voiceSay,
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
  Tabs,
} from "../components/ui";
import { ErrorNote, PanelShell } from "./PanelShell";

type Tab = "secrets" | "google" | "voice";

export default function Settings() {
  const [tab, setTab] = useState<Tab>("secrets");
  return (
    <PanelShell
      title="Settings"
      subtitle="Secrets, Google & voice"
      actions={
        <Tabs
          value={tab}
          onChange={(id) => setTab(id as Tab)}
          items={[
            { id: "secrets", label: "Secrets" },
            { id: "google", label: "Google" },
            { id: "voice", label: "Voice" },
          ]}
        />
      }
    >
      {tab === "secrets" ? (
        <SecretsTab />
      ) : tab === "google" ? (
        <GoogleTab />
      ) : (
        <VoiceTab />
      )}
    </PanelShell>
  );
}

// ── Secrets ─────────────────────────────────────────────────────────────────

function SecretsTab() {
  const { data, error, loading, reload } = useAsync(getSecrets);
  const [name, setName] = useState("");
  const [value, setValue] = useState("");
  const [busy, setBusy] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [pending, setPending] = useState<string | null>(null);

  async function add(e: React.FormEvent) {
    e.preventDefault();
    if (!name.trim() || !value) return;
    setBusy(true);
    setFormError(null);
    try {
      await setSecret(name.trim(), value);
      setName("");
      setValue("");
      reload();
    } catch (err) {
      setFormError(
        err instanceof ApiError ? err.message : "Failed to store secret.",
      );
    } finally {
      setBusy(false);
    }
  }

  async function onDelete(n: string) {
    if (
      !window.confirm(
        `Delete secret "${n}" from the macOS Keychain? This cannot be undone.`,
      )
    )
      return;
    setPending(n);
    try {
      await deleteSecret(n);
      reload();
    } finally {
      setPending(null);
    }
  }

  const names = data?.names ?? [];

  return (
    <div className="max-w-2xl space-y-4">
      <Card>
        <CardHeader
          title="Add secret"
          subtitle="Written straight to the macOS Keychain — never shown again"
          actions={<KeyRound size={15} className="text-accent" />}
        />
        <CardBody className="space-y-3">
          <div className="flex items-start gap-2 rounded-md border border-accent/30 bg-accent/5 px-3 py-2 text-xs text-muted">
            <Lock size={13} className="mt-0.5 shrink-0 text-accent" />
            <span>
              Values are write-only. Jarvis stores them in the{" "}
              <span className="text-fg">macOS Keychain</span> and the API only
              ever returns the <span className="text-fg">names</span>. Once
              saved you cannot read a value back — re-enter it to change it.
            </span>
          </div>

          <form onSubmit={add} className="flex flex-wrap items-end gap-2">
            <label className="flex flex-1 flex-col gap-1">
              <span className="text-xs text-muted">Name</span>
              <Input
                value={name}
                placeholder="OPENAI_API_KEY"
                autoCapitalize="off"
                autoComplete="off"
                spellCheck={false}
                onChange={(e) => setName(e.target.value)}
              />
            </label>
            <label className="flex flex-1 flex-col gap-1">
              <span className="text-xs text-muted">Value (write-only)</span>
              <Input
                type="password"
                value={value}
                placeholder="••••••••••••"
                autoComplete="new-password"
                onChange={(e) => setValue(e.target.value)}
              />
            </label>
            <Button
              type="submit"
              variant="primary"
              disabled={busy || !name.trim() || !value}
            >
              <Plus size={14} />
              {busy ? "Saving…" : "Save"}
            </Button>
          </form>

          {formError ? <ErrorNote error={formError} /> : null}
        </CardBody>
      </Card>

      <Card>
        <CardHeader
          title="Stored secrets"
          subtitle="Names only — GET /api/secrets"
          actions={<Badge tone="muted">{names.length}</Badge>}
        />
        <CardBody>
          {error ? (
            <ErrorNote error={error} />
          ) : loading ? (
            <CenteredSpinner />
          ) : names.length === 0 ? (
            <p className="py-4 text-center text-xs text-muted">
              No secrets stored in the Keychain.
            </p>
          ) : (
            <div className="space-y-1">
              {names.map((n) => (
                <div
                  key={n}
                  className="flex items-center justify-between rounded border border-border/60 px-2.5 py-1.5"
                >
                  <code className="flex items-center gap-1.5 text-[13px] text-fg">
                    <KeyRound size={12} className="text-muted" />
                    {n}
                  </code>
                  <Button
                    size="icon"
                    variant="ghost"
                    title="Delete secret"
                    disabled={pending === n}
                    onClick={() => void onDelete(n)}
                  >
                    <Trash2 size={13} />
                  </Button>
                </div>
              ))}
            </div>
          )}
        </CardBody>
      </Card>
    </div>
  );
}

// ── Google ──────────────────────────────────────────────────────────────────

function GoogleTab() {
  const { data, error, loading, reload } = useAsync(getGoogleStatus);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [loginError, setLoginError] = useState<string | null>(null);

  async function login() {
    setBusy(true);
    setNotice(null);
    setLoginError(null);
    try {
      const res = await googleLogin();
      if (res.url) window.open(res.url, "_blank", "noopener");
      setNotice(
        "Browser opened — complete sign-in there, then reload this panel.",
      );
    } catch (err) {
      setLoginError(
        err instanceof ApiError ? err.message : "Failed to start Google login.",
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="max-w-2xl">
      <Card>
        <CardHeader
          title="Google"
          subtitle="OAuth — Gmail, Calendar, Contacts"
          actions={
            data ? (
              <Badge tone={data.logged_in ? "low" : "muted"}>
                {data.logged_in ? "connected" : "disconnected"}
              </Badge>
            ) : null
          }
        />
        <CardBody className="space-y-4">
          {error ? <ErrorNote error={error} /> : null}
          {loading ? (
            <CenteredSpinner />
          ) : (
            <>
              <div className="flex items-center gap-2">
                <ShieldCheck
                  size={16}
                  className={data?.logged_in ? "text-emerald-400" : "text-muted"}
                />
                <span className="text-[13px] text-fg">
                  {data?.logged_in
                    ? (data.email ?? "(signed in — no email)")
                    : "Not signed in"}
                </span>
              </div>

              {data?.scopes.length ? (
                <div>
                  <div className="mb-1 text-xs text-muted">Granted scopes</div>
                  <div className="flex flex-wrap gap-1">
                    {data.scopes.map((s) => (
                      <Badge key={s} tone="muted">
                        {s.replace(/^https?:\/\/www\.googleapis\.com\/auth\//, "")}
                      </Badge>
                    ))}
                  </div>
                </div>
              ) : null}

              {notice ? (
                <div className="rounded-md border border-accent/30 bg-accent/5 px-3 py-2 text-xs text-accent">
                  {notice}
                </div>
              ) : null}
              {loginError ? <ErrorNote error={loginError} /> : null}

              <div className="flex items-center gap-2">
                <Button
                  variant="primary"
                  disabled={busy}
                  onClick={() => void login()}
                >
                  {busy
                    ? "Opening…"
                    : data?.logged_in
                      ? "Re-authenticate"
                      : "Sign in with Google"}
                </Button>
                <Button variant="ghost" onClick={reload}>
                  Refresh status
                </Button>
              </div>
            </>
          )}
        </CardBody>
      </Card>
    </div>
  );
}

// ── Voice ───────────────────────────────────────────────────────────────────

function VoiceTab() {
  const [listenBusy, setListenBusy] = useState(false);
  const [sayBusy, setSayBusy] = useState(false);
  const [text, setText] = useState("");
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function testListen() {
    setListenBusy(true);
    setNotice(null);
    setError(null);
    try {
      await voiceListen();
      setNotice("Listening triggered — speak now; check the voice HUD.");
    } catch (err) {
      setError(
        err instanceof ApiError ? err.message : "Failed to trigger listen.",
      );
    } finally {
      setListenBusy(false);
    }
  }

  async function testSpeak(e: React.FormEvent) {
    e.preventDefault();
    if (!text.trim()) return;
    setSayBusy(true);
    setNotice(null);
    setError(null);
    try {
      await voiceSay(text.trim());
      setNotice("Sent to TTS.");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to speak.");
    } finally {
      setSayBusy(false);
    }
  }

  return (
    <div className="max-w-2xl space-y-4">
      <Card>
        <CardHeader
          title="Voice"
          subtitle="Test the listen + speak pipeline"
          actions={<Volume2 size={15} className="text-accent" />}
        />
        <CardBody className="space-y-4">
          <div>
            <div className="mb-1.5 flex items-center gap-1.5 text-[13px] font-medium text-fg">
              <Mic size={13} className="text-accent" />
              Test listen
            </div>
            <p className="mb-2 text-xs text-muted">
              Triggers a one-shot capture on the daemon (POST /api/voice/listen).
            </p>
            <Button
              variant="primary"
              disabled={listenBusy}
              onClick={() => void testListen()}
            >
              {listenBusy ? "Listening…" : "Test listen"}
            </Button>
          </div>

          <div className="h-px bg-border" />

          <form onSubmit={testSpeak}>
            <div className="mb-1.5 flex items-center gap-1.5 text-[13px] font-medium text-fg">
              <Volume2 size={13} className="text-accent" />
              Test speak
            </div>
            <p className="mb-2 text-xs text-muted">
              Sends text to the TTS engine (POST /api/voice/say).
            </p>
            <div className="flex items-end gap-2">
              <Input
                value={text}
                placeholder="Say something…"
                onChange={(e) => setText(e.target.value)}
              />
              <Button type="submit" variant="primary" disabled={sayBusy || !text.trim()}>
                {sayBusy ? "Speaking…" : "Speak"}
              </Button>
            </div>
          </form>

          {notice ? (
            <div className="rounded-md border border-accent/30 bg-accent/5 px-3 py-2 text-xs text-accent">
              {notice}
            </div>
          ) : null}
          {error ? <ErrorNote error={error} /> : null}
        </CardBody>
      </Card>

      <Card>
        <CardHeader title="Wake word & microphone" subtitle="Always-on voice agent" />
        <CardBody className="space-y-2 text-xs text-muted">
          <p>
            The wake word and continuous microphone run in the{" "}
            <span className="text-fg">always-on voice agent</span>, a separate
            process from this desktop GUI. The buttons above only nudge that
            daemon — they don't open the mic here.
          </p>
          <p>
            To choose a specific input device, set the{" "}
            <code className="rounded bg-bg px-1 py-0.5 text-accent">
              JARVIS_MIC_DEVICE
            </code>{" "}
            environment variable (a device name or index) before starting the
            voice agent. There is no device-picker endpoint; the daemon reads
            this on launch.
          </p>
        </CardBody>
      </Card>
    </div>
  );
}
