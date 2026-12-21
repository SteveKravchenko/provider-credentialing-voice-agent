import { PhoneCall } from "lucide-react";
import { Link, useSearchParams } from "react-router";

import { useCalls } from "../api/hooks";
import { CallStatusBadge, ResultBadge } from "../components/badges";
import { Card, EmptyState, ErrorNote, PageHeader, Pager, Select, Spinner, Table, Td, Th } from "../components/ui";
import { formatDateTime, formatDuration, humanize, percent } from "../lib/format";

const APPLIED: Record<string, string> = {
  auto: "Applied automatically",
  approved: "Approved by reviewer",
  rejected: "Rejected by reviewer",
  pending_review: "Waiting for review",
  retry: "Retry scheduled",
};

export default function CallsPage() {
  const [params, setParams] = useSearchParams();
  const query = { status: params.get("status") ?? undefined, offset: Number(params.get("offset") ?? 0) };
  const calls = useCalls(query);
  const update = (key: string, value: string) => {
    const next = new URLSearchParams(params);
    if (value) next.set(key, value);
    else next.delete(key);
    if (key !== "offset") next.delete("offset");
    setParams(next, { replace: true });
  };

  return (
    <>
      <PageHeader title="Calls" description="Every status call the voice agent placed, with the full transcript." />
      <Card padded={false}>
        <div className="border-b border-slate-100 p-4">
          <Select aria-label="Call status" className="w-44" value={query.status ?? ""} onChange={(e) => update("status", e.target.value)}>
            <option value="">All calls</option>
            {["queued", "in_progress", "completed", "no_answer", "failed"].map((s) => (
              <option key={s} value={s}>{humanize(s)}</option>
            ))}
          </Select>
        </div>
        <ErrorNote error={calls.error} />
        {calls.isLoading ? (
          <Spinner />
        ) : !calls.data?.items.length ? (
          <EmptyState icon={<PhoneCall className="size-6" />} title="No calls yet">
            Calls appear here when the follow-up agent runs or someone calls a payer from an application.
          </EmptyState>
        ) : (
          <>
            <Table>
              <thead className="bg-slate-50">
                <tr>
                  <Th>When</Th>
                  <Th>Provider · payer</Th>
                  <Th>Call</Th>
                  <Th>Result</Th>
                  <Th>Duration</Th>
                  <Th>Record update</Th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {calls.data.items.map((c) => (
                  <tr key={c.id} className="hover:bg-slate-50">
                    <Td>
                      <Link to={`/calls/${c.id}`} className="font-medium text-slate-900 hover:text-brand-700">
                        {formatDateTime(c.started_at ?? c.ended_at)}
                      </Link>
                      <p className="text-xs text-slate-500">{c.channel === "twilio" ? "Phone" : "Simulated line"}</p>
                    </Td>
                    <Td>
                      <p>{c.provider_name}</p>
                      <p className="text-xs text-slate-500">{c.payer_name}</p>
                    </Td>
                    <Td>
                      <CallStatusBadge value={c.status} />
                    </Td>
                    <Td>
                      <ResultBadge value={c.outcome_status} />
                      {c.confidence !== null && <p className="mt-0.5 text-xs text-slate-500">{percent(c.confidence)} confidence</p>}
                    </Td>
                    <Td>
                      {formatDuration(c.duration_seconds * 1000)}
                      <p className="text-xs text-slate-500">{formatDuration(c.hold_seconds * 1000)} on hold</p>
                    </Td>
                    <Td className="text-xs text-slate-600">{c.applied ? APPLIED[c.applied] ?? humanize(c.applied) : "—"}</Td>
                  </tr>
                ))}
              </tbody>
            </Table>
            <Pager offset={calls.data.offset} limit={calls.data.limit} total={calls.data.total} onChange={(o) => update("offset", String(o))} />
          </>
        )}
      </Card>
    </>
  );
}
