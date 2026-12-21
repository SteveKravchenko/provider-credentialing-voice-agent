import { ShieldCheck, ShieldAlert } from "lucide-react";
import { useState } from "react";

import { useAudit, useAuditVerify } from "../api/hooks";
import { Badge, Button, Card, EmptyState, ErrorNote, Input, PageHeader, Pager, Spinner, Table, Td, Th } from "../components/ui";
import { formatDateTime } from "../lib/format";

export default function AuditPage() {
  const [action, setAction] = useState("");
  const [applied, setApplied] = useState("");
  const [offset, setOffset] = useState(0);
  const audit = useAudit({ action: applied || undefined, offset });
  const verify = useAuditVerify();

  return (
    <>
      <PageHeader
        title="Audit log"
        description="Every change, reveal and agent action, chained by hash so tampering is detectable."
        actions={
          <Button variant="secondary" onClick={() => verify.mutate()} loading={verify.isPending}>
            <ShieldCheck className="size-4" aria-hidden /> Verify integrity
          </Button>
        }
      />
      {verify.data && (
        <p
          role="status"
          className={`mb-4 flex items-center gap-2 rounded-md border px-3 py-2 text-sm ${
            verify.data.valid ? "border-emerald-200 bg-emerald-50 text-emerald-800" : "border-red-200 bg-red-50 text-red-700"
          }`}
        >
          {verify.data.valid ? <ShieldCheck className="size-4" /> : <ShieldAlert className="size-4" />}
          {verify.data.valid
            ? `All ${verify.data.entries} entries verified; the chain is intact.`
            : `The chain breaks at entry ${verify.data.broken_at}.`}
        </p>
      )}
      <ErrorNote error={verify.error ?? audit.error} />
      <Card padded={false}>
        <form
          className="flex gap-2 border-b border-slate-100 p-4"
          onSubmit={(e) => {
            e.preventDefault();
            setOffset(0);
            setApplied(action.trim());
          }}
        >
          <Input
            aria-label="Filter by action"
            className="max-w-xs"
            placeholder="Action, e.g. call.completed"
            value={action}
            onChange={(e) => setAction(e.target.value)}
          />
          <Button type="submit" variant="secondary">Filter</Button>
        </form>
        {audit.isLoading ? (
          <Spinner />
        ) : !audit.data?.items.length ? (
          <EmptyState title="No entries" />
        ) : (
          <>
            <Table>
              <thead className="bg-slate-50">
                <tr>
                  <Th>When</Th>
                  <Th>Who</Th>
                  <Th>Action</Th>
                  <Th>Details</Th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {audit.data.items.map((entry) => (
                  <tr key={entry.id}>
                    <Td className="whitespace-nowrap">{formatDateTime(entry.created_at)}</Td>
                    <Td>
                      {entry.actor_label.startsWith("agent:") ? (
                        <Badge tone="violet">{entry.actor_label.replace("agent:", "agent · ")}</Badge>
                      ) : (
                        entry.actor_label
                      )}
                    </Td>
                    <Td className="font-mono text-xs">{entry.action}</Td>
                    <Td className="max-w-md truncate font-mono text-xs text-slate-500" >
                      <span title={JSON.stringify(entry.data)}>{JSON.stringify(entry.data)}</span>
                    </Td>
                  </tr>
                ))}
              </tbody>
            </Table>
            <Pager offset={audit.data.offset} limit={audit.data.limit} total={audit.data.total} onChange={setOffset} />
          </>
        )}
      </Card>
    </>
  );
}
