import { AlertTriangle, ArrowRight, PhoneCall } from "lucide-react";
import { Link } from "react-router";

import { useDashboard, useExpiring } from "../api/hooks";
import { RunStatusBadge, SeverityBadge } from "../components/badges";
import { Card, EmptyState, ErrorNote, PageHeader, Spinner, Stat, Table, Td, Th } from "../components/ui";
import { CREDENTIAL_LABELS, daysLabel, formatDate, formatDuration, relativeTime } from "../lib/format";

export function DashboardPage() {
  const dashboard = useDashboard();
  const expiring = useExpiring(60);
  const d = dashboard.data;

  return (
    <>
      <PageHeader title="Dashboard" description="What needs attention across your providers and payers." />
      <ErrorNote error={dashboard.error} />
      {!d ? (
        dashboard.isLoading && <Spinner />
      ) : (
        <>
          {d.open_reviews > 0 && (
            <Link
              to="/reviews"
              className="mb-6 flex items-center gap-3 rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900 hover:bg-amber-100"
            >
              <AlertTriangle className="size-4 shrink-0" aria-hidden />
              <span className="flex-1">
                {d.open_reviews} {d.open_reviews === 1 ? "decision is" : "decisions are"} waiting for a reviewer.
              </span>
              <ArrowRight className="size-4" aria-hidden />
            </Link>
          )}
          <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
            <Stat label="Active providers" value={d.providers} hint={`${d.providers_flagged} flagged`} />
            <Stat
              label="Expired credentials"
              value={d.credentials_expired}
              tone={d.credentials_expired ? "alert" : "default"}
              hint={`${d.credentials_expiring_30} more expire within 30 days`}
            />
            <Stat label="Open applications" value={d.enrollments_open} hint={`${d.enrollments_due} due for a status call`} />
            <Stat
              label="Calls, last 7 days"
              value={d.calls_7d}
              hint={`${d.hold_minutes_7d} min on hold handled · ${d.auto_applied_7d} auto-applied`}
              tone="good"
            />
          </div>

          <div className="mt-6 grid gap-6 xl:grid-cols-5">
            <Card
              className="xl:col-span-3"
              title="Credentials expiring in the next 60 days"
              action={<Link to="/providers?severity=critical" className="text-sm text-brand-700 hover:underline">All providers</Link>}
              padded={false}
            >
              {expiring.isLoading ? (
                <Spinner />
              ) : !expiring.data?.length ? (
                <EmptyState title="Nothing expiring soon">Every tracked credential is current for the next 60 days.</EmptyState>
              ) : (
                <Table>
                  <thead className="bg-slate-50">
                    <tr>
                      <Th>Provider</Th>
                      <Th>Credential</Th>
                      <Th>Expires</Th>
                      <Th>Status</Th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {expiring.data.slice(0, 8).map((c) => (
                      <tr key={c.id}>
                        <Td>
                          <Link to={`/providers/${c.provider_id}`} className="font-medium text-slate-900 hover:text-brand-700">
                            {c.provider_name}
                          </Link>
                        </Td>
                        <Td>
                          {CREDENTIAL_LABELS[c.kind]}
                          {c.state && <span className="text-slate-400"> · {c.state}</span>}
                        </Td>
                        <Td>{formatDate(c.expires_on)}</Td>
                        <Td>
                          <SeverityBadge value={c.severity}>{daysLabel(c.days_remaining)}</SeverityBadge>
                        </Td>
                      </tr>
                    ))}
                  </tbody>
                </Table>
              )}
            </Card>

            <Card
              className="xl:col-span-2"
              title="Recent agent runs"
              action={<Link to="/workflows" className="text-sm text-brand-700 hover:underline">Workflows</Link>}
              padded={false}
            >
              {!d.recent_runs.length ? (
                <EmptyState icon={<PhoneCall className="size-6" />} title="No runs yet">
                  Start the credential monitor or a follow-up sweep from Workflows.
                </EmptyState>
              ) : (
                <ul className="divide-y divide-slate-100">
                  {d.recent_runs.map((run) => (
                    <li key={run.id}>
                      <Link
                        to={`/workflows/${run.workflow}?run=${run.id}`}
                        className="flex items-center justify-between gap-3 px-5 py-3 hover:bg-slate-50"
                      >
                        <div className="min-w-0">
                          <p className="truncate text-sm font-medium">{run.title}</p>
                          <p className="text-xs text-slate-500">
                            {relativeTime(run.started_at)} · {run.trigger} · {formatDuration(run.duration_ms)}
                          </p>
                        </div>
                        <RunStatusBadge value={run.status} />
                      </Link>
                    </li>
                  ))}
                </ul>
              )}
            </Card>
          </div>
        </>
      )}
    </>
  );
}
