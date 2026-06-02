import { useEffect, useMemo, useState } from "react";
import { Mail, MessageSquare, Phone, Search } from "lucide-react";
import { getContacts } from "../lib/api";
import type { Contact } from "../lib/types";
import { useAsync } from "../lib/useAsync";
import { useStore } from "../lib/store";
import {
  Badge,
  Button,
  Card,
  CenteredSpinner,
  Input,
} from "../components/ui";
import { cn } from "../lib/cn";
import { ErrorNote, PanelShell } from "./PanelShell";

// Cross-panel handoff key. Messaging may read this to prefill a new message.
const MESSAGE_TARGET_KEY = "jarvis.messaging.target";

function initials(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  if (parts.length === 0) return "?";
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase();
}

export default function Contacts() {
  const [q, setQ] = useState("");
  const [query, setQuery] = useState("");
  const setPanel = useStore((s) => s.setPanel);

  // Debounce the search input by 250ms.
  useEffect(() => {
    const id = setTimeout(() => setQuery(q.trim()), 250);
    return () => clearTimeout(id);
  }, [q]);

  const { data, error, loading, reload } = useAsync(
    () => getContacts(query || undefined),
    [query],
  );

  const contacts = useMemo(() => data ?? [], [data]);

  function onMessage(c: Contact) {
    try {
      sessionStorage.setItem(
        MESSAGE_TARGET_KEY,
        JSON.stringify({
          name: c.name,
          phones: c.phones,
          emails: c.emails,
        }),
      );
    } catch {
      // sessionStorage may be unavailable; navigation still works.
    }
    setPanel("messaging");
  }

  return (
    <PanelShell
      title="Contacts"
      subtitle="Google contacts"
      onReload={reload}
      actions={
        <div className="relative w-72">
          <Search
            size={14}
            className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-muted"
          />
          <Input
            value={q}
            placeholder="Search name, phone, email…"
            onChange={(e) => setQ(e.target.value)}
            className="pl-8"
            autoFocus
          />
        </div>
      }
    >
      {error ? (
        <ErrorNote error={error} />
      ) : loading && contacts.length === 0 ? (
        <CenteredSpinner label="Loading contacts" />
      ) : contacts.length === 0 ? (
        <Card className="flex flex-col items-center justify-center gap-1 py-12 text-center">
          <span className="text-[13px] text-fg">No contacts found</span>
          <span className="text-xs text-muted">
            {query ? `Nothing matches “${query}”.` : "Your contact list is empty."}
          </span>
        </Card>
      ) : (
        <div className="space-y-2">
          {loading ? (
            <p className="px-1 text-[11px] text-muted">Searching…</p>
          ) : (
            <p className="px-1 text-[11px] text-muted">
              {contacts.length} contact{contacts.length === 1 ? "" : "s"}
            </p>
          )}
          {contacts.map((c, i) => (
            <ContactRow
              key={`${c.name}-${i}`}
              contact={c}
              onMessage={() => onMessage(c)}
            />
          ))}
        </div>
      )}
    </PanelShell>
  );
}

function ContactRow({
  contact,
  onMessage,
}: {
  contact: Contact;
  onMessage: () => void;
}) {
  return (
    <Card className="flex items-center gap-3 px-3 py-2.5">
      <div
        className={cn(
          "flex h-9 w-9 shrink-0 items-center justify-center rounded-full",
          "border border-accent/50 bg-accent/10 text-[11px] font-semibold text-accent",
        )}
        aria-hidden
      >
        {initials(contact.name)}
      </div>

      <div className="min-w-0 flex-1">
        <div className="truncate text-[13px] font-medium text-fg">
          {contact.name}
        </div>
        <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1">
          {contact.phones.length === 0 && contact.emails.length === 0 ? (
            <span className="text-[11px] text-muted">No contact details</span>
          ) : null}
          {contact.phones.map((p) => (
            <span
              key={p}
              className="inline-flex items-center gap-1 text-[11px] text-muted"
            >
              <Phone size={11} className="text-muted" />
              {p}
            </span>
          ))}
          {contact.emails.map((e) => (
            <span
              key={e}
              className="inline-flex items-center gap-1 text-[11px] text-muted"
            >
              <Mail size={11} className="text-muted" />
              {e}
            </span>
          ))}
        </div>
      </div>

      {contact.phones.length > 0 ? (
        <Badge tone="muted" className="hidden sm:inline-flex">
          {contact.phones.length} #
        </Badge>
      ) : null}

      <Button size="sm" variant="ghost" onClick={onMessage} title="Message">
        <MessageSquare size={13} /> Message
      </Button>
    </Card>
  );
}
