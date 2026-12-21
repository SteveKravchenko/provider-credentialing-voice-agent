import { ArrowLeft, PhoneCall, PhoneOutgoing } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Link, useNavigate, useParams } from "react-router";

import { useAddNote, useCalls, useEnrollment, usePlaceCall, useUpdateEnrollment } from "../api/hooks";
import { useAuth } from "../auth/AuthContext";
import { CallStatusBadge, EnrollmentStatusBadge, ResultBadge } from "../components/badges";
import {
  Badge,
  Button,
  Card,
  DefinitionList,
  EmptyState,
  ErrorNote,
  Input,
  PageHeader,
  Select,
  Spinner,
  Textarea,
} from "../components/ui";
import { formatDate, formatDateTime, formatDuration, humanize, percent } from "../lib/format";

const SOURCE_TONE = { user: "gray", call: "teal", workflow: "violet" } as const;

export default function EnrollmentDetailPage() {
  const { id = "" } = useParams();
  const { canEdit } = useAuth();
  const navigate = useNavigate();
  const enrollment = useEnrollment(id);
  const calls = useCalls({ enrollment_id: id });
  const update = useUpdateEnrollment(id);
  const placeCall = usePlaceCall(id);
  const addNote = useAddNote(id);
  const [note, setNote] = useState("");

  if (enrollment.isLoading) return <Spinner />;
  if (!enrollment.data) return <ErrorNote error={enrollment.error} />;
  const e = enrollment.data;

  async function call() {
    const result = await placeCall.mutateAsync();
    navigate(`/calls/${result.id}`);
  }

  async function submitNote(event: FormEvent) {
    event.preventDefault();
    if (!note.trim()) return;
    await addNote.mutateAsync(note.trim());
    setNote("");
  }

  return (
    <>
      <PageHeader
        back={
          <Link to="/enrollments" className="inline-flex items-center gap-1 text-sm text-slate-500 hover:text-slate-900">
            <ArrowLeft className="size-4" aria-hidden /> Enrollments
          </Link>
        }
        title={
          <span className="flex flex-wrap items-center gap-3">
            {e.payer_name} <EnrollmentStatusBadge value={e.status} />
          </span>
        }
        description={
          <>
            <Link to={`/providers/${e.provider_id}`} className="hover:text-brand-700">{e.provider_name}</Link> · NPI {e.provider_npi} ·{" "}
            {humanize(e.kind)}
          </>
        }
        actions={
          canEdit && (
            <Button onClick={call} loading={placeCall.isPending}>
              <PhoneOutgoing className="size-4" aria-hidden /> Call payer now
            </Button>
          )
        }
      />
      <ErrorNote error={placeCall.error ?? update.error} />
      {placeCall.isPending && (
        <p className="mb-4 rounded-md bg-brand-50 px-3 py-2 text-sm text-brand-800">
          The agent is on the line: navigating the phone menu, waiting on hold and asking for the status…
        </p>
      )}

      <div className="grid gap-6 xl:grid-cols-3">
        <div className="space-y-6 xl:col-span-2">
          <Card title="Application">
            <DefinitionList
              items={[
                ["Application reference", e.application_ref],
                ["Submitted", formatDate(e.submitted_on)],
                ["Days in process", e.days_in_process === null ? "—" : `${e.days_in_process} days`],
                ["Last status check", formatDateTime(e.last_status_check_at)],
                ["Last call reference", e.last_reference_number],
                ["Payer provider ID", e.payer_provider_id],
                ["Effective date", formatDate(e.effective_date)],
                [
                  "Next status call",
                  e.is_due ? <Badge tone="amber">Due now</Badge> : formatDate(e.next_follow_up_on),
                ],
              ]}
            />
            {e.missing_items.length > 0 && (
              <div className="mt-5 rounded-md border border-amber-200 bg-amber-50 p-3">
                <p className="text-sm font-medium text-amber-900">The payer is waiting for:</p>
                <ul className="mt-1 list-disc pl-5 text-sm text-amber-900">
                  {e.missing_items.map((item) => (
                    <li key={item}>{item}</li>
                  ))}
                </ul>
              </div>
            )}
            {canEdit && (
              <div className="mt-5 flex flex-wrap items-end gap-3 border-t border-slate-100 pt-4">
                <label className="text-sm">
                  <span className="mb-1 block text-xs font-medium text-slate-500">Status</span>
                  <Select className="w-44" value={e.status} onChange={(ev) => update.mutate({ status: ev.target.value })}>
                    {["not_submitted", "submitted", "in_review", "pending_info", "approved", "denied", "withdrawn"].map((s) => (
                      <option key={s} value={s}>{humanize(s)}</option>
                    ))}
                  </Select>
                </label>
                <label className="text-sm">
                  <span className="mb-1 block text-xs font-medium text-slate-500">Next status call</span>
                  <Input
                    type="date"
                    className="w-44"
                    value={e.next_follow_up_on ?? ""}
                    onChange={(ev) => update.mutate({ next_follow_up_on: ev.target.value || null })}
                  />
                </label>
              </div>
            )}
          </Card>

          <Card title="History">
            {canEdit && (
              <form onSubmit={submitNote} className="mb-5 flex gap-2">
                <Textarea
                  rows={1}
                  aria-label="Add a note"
                  placeholder="Add a note (for example, documents re-sent)"
                  value={note}
                  onChange={(ev) => setNote(ev.target.value)}
                />
                <Button type="submit" variant="secondary" loading={addNote.isPending}>Add</Button>
              </form>
            )}
            {!e.events.length ? (
              <p className="text-sm text-slate-500">No history yet.</p>
            ) : (
              <ol className="relative space-y-5 border-l border-slate-200 pl-5">
                {e.events.map((event) => (
                  <li key={event.id} className="relative">
                    <span className="absolute top-1.5 -left-[25px] size-2.5 rounded-full border-2 border-white bg-brand-600" />
                    <div className="flex flex-wrap items-center gap-2 text-xs text-slate-500">
                      <Badge tone={SOURCE_TONE[event.source]}>{humanize(event.source)}</Badge>
                      <span>{formatDateTime(event.created_at)}</span>
                      <span>· {event.actor_label}</span>
                    </div>
                    <p className="mt-1 text-sm text-slate-800">{event.summary}</p>
                    {event.from_status && event.to_status && (
                      <p className="mt-1 text-xs text-slate-500">
                        {humanize(event.from_status)} → {humanize(event.to_status)}
                      </p>
                    )}
                  </li>
                ))}
              </ol>
            )}
          </Card>
        </div>

        <Card title="Status calls" padded={false}>
          {!calls.data?.items.length ? (
            <EmptyState icon={<PhoneCall className="size-6" />} title="No calls yet">
              The follow-up agent calls when this application is due, or call now.
            </EmptyState>
          ) : (
            <ul className="divide-y divide-slate-100">
              {calls.data.items.map((c) => (
                <li key={c.id}>
                  <Link to={`/calls/${c.id}`} className="block px-5 py-3 hover:bg-slate-50">
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-sm font-medium">{formatDateTime(c.started_at)}</span>
                      {c.outcome_status ? <ResultBadge value={c.outcome_status} /> : <CallStatusBadge value={c.status} />}
                    </div>
                    <p className="mt-1 text-xs text-slate-500">
                      {formatDuration(c.duration_seconds * 1000)} · {formatDuration(c.hold_seconds * 1000)} on hold
                      {c.confidence !== null && ` · ${percent(c.confidence)} confidence`}
                    </p>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>
    </>
  );
}
