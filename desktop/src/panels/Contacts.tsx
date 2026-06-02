import { useState } from "react";
import { MessageSquare } from "lucide-react";
import { getContacts } from "../lib/api";
import type { Contact } from "../lib/types";
import { useAsync } from "../lib/useAsync";
import { useStore } from "../lib/store";
import {
  Button,
  Card,
  CenteredSpinner,
  Input,
  Table,
  type Column,
} from "../components/ui";
import { ErrorNote, PanelShell } from "./PanelShell";

// Phase 2: avatars, group filters, dedupe by source.
export default function Contacts() {
  const [q, setQ] = useState("");
  const [query, setQuery] = useState("");
  const setPanel = useStore((s) => s.setPanel);
  const { data, error, loading, reload } = useAsync(
    () => getContacts(query || undefined),
    [query],
  );

  const columns: Column<Contact>[] = [
    {
      key: "name",
      header: "Name",
      render: (c) => <span className="font-medium text-fg">{c.name}</span>,
    },
    {
      key: "phones",
      header: "Phones",
      render: (c) => <span className="text-muted">{c.phones.join(", ")}</span>,
    },
    {
      key: "emails",
      header: "Emails",
      render: (c) => <span className="text-muted">{c.emails.join(", ")}</span>,
    },
    {
      key: "action",
      header: "",
      className: "w-28",
      render: () => (
        <Button size="sm" variant="ghost" onClick={() => setPanel("messaging")}>
          <MessageSquare size={13} /> Message
        </Button>
      ),
    },
  ];

  return (
    <PanelShell
      title="Contacts"
      subtitle="Google contacts — GET /api/contacts"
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
            placeholder="Search contacts…"
            onChange={(e) => setQ(e.target.value)}
          />
        </form>
      }
    >
      {error ? <ErrorNote error={error} /> : null}
      {loading ? (
        <CenteredSpinner label="Loading contacts" />
      ) : (
        <Card>
          <Table
            columns={columns}
            rows={data ?? []}
            rowKey={(c, i) => `${c.name}-${i}`}
            empty="No contacts."
          />
        </Card>
      )}
    </PanelShell>
  );
}
