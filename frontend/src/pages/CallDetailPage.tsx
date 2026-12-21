import { clsx } from "clsx";
import { ArrowLeft, Bot, Hash, Music, Phone, User } from "lucide-react";
import { Link, useParams } from "react-router";

import { useCall } from "../api/hooks";
import type { CallEvent } from "../api/types";
import { CallStatusBadge, ResultBadge } from "../components/badges";
import { Card, DefinitionList, ErrorNote, PageHeader, Spinner } from "../components/ui";
import { appliedLabel, clock, formatDate, formatDateTime, formatDuration, humanize, percent } from "../lib/format";

const PHASE_COLORS: Record<string, string> = {
  ivr: "bg-sky-400",
  on_hold: "bg-amber-300",
  with_rep: "bg-brand-500",
};
const PHASE_LABELS: Record<string, string> = { ivr: "Phone menu", on_hold: "On hold", with_rep: "With representative" };

/** Turn phase-change events into segments across the call's length. */
export function phaseSegments(events: CallEvent[], totalMs: number) {
  const phases = events.filter((e) => e.kind === "phase");
  const segments: { phase: string; start: number; end: number }[] = [];
  phases.forEach((event, i) => {
    const end = phases[i + 1]?.t_ms ?? totalMs;
    if (event.text !== "ended" && end > event.t_ms) segments.push({ phase: event.text, start: event.t_ms, end });
  });
  return segments;
}

function Utterance({ event }: { event: CallEvent }) {
  if (event.kind === "phase") {
    return (
      <li className="flex items-center gap-3 py-1 text-xs text-slate-400">
        <span className="h-px flex-1 bg-slate-200" />
        {PHASE_LABELS[event.text] ?? humanize(event.text)} · {clock(event.t_ms)}
        <span className="h-px flex-1 bg-slate-200" />
      </li>
    );
  }
  if (event.kind === "note") {
    return <li className="text-center text-xs text-slate-500 italic">{event.text}</li>;
  }
  const agent = event.speaker === "agent";
  const Icon = agent ? (event.kind === "dtmf" ? Hash : Bot) : event.speaker === "hold" ? Music : event.speaker === "ivr" ? Phone : User;
  const who = { agent: "Agent", rep: "Representative", ivr: "Phone menu", hold: "Hold", system: "System" }[event.speaker];
  return (
    <li className={clsx("flex gap-3", agent && "flex-row-reverse")}>
      <span
        className={clsx(
          "mt-0.5 flex size-7 shrink-0 items-center justify-center rounded-full",
          agent ? "bg-brand-700 text-white" : event.speaker === "rep" ? "bg-slate-800 text-white" : "bg-slate-100 text-slate-500",
        )}
        aria-hidden
      >
        <Icon className="size-3.5" />
      </span>
      <div className={clsx("max-w-[80%]", agent && "text-right")}>
        <p className="text-xs text-slate-400">
          {who} · {clock(event.t_ms)}
          {event.kind === "disclosure" && " · disclosure"}
        </p>
        <p
          className={clsx(
            "mt-0.5 inline-block rounded-lg px-3 py-2 text-left text-sm",
            agent ? "bg-brand-50 text-brand-900" : event.speaker === "hold" ? "bg-amber-50 text-amber-900 italic" : "bg-slate-100 text-slate-800",
          )}
        >
          {event.text}
        </p>
      </div>
    </li>
  );
}

export default function CallDetailPage() {
  const { id = "" } = useParams();
  const call = useCall(id);
  if (call.isLoading) return <Spinner />;
  if (!call.data) return <ErrorNote error={call.error} />;
  const c = call.data;
  const totalMs = Math.max(c.duration_seconds * 1000, ...c.events.map((e) => e.t_ms), 1);
  const segments = phaseSegments(c.events, totalMs);
  const outcome = c.outcome as {
    reference_number?: string;
    rep_name?: string;
    effective_date?: string;
    missing_items?: string[];
    payer_provider_id?: string;
    method?: string;
  };
  // collapse long runs of hold music into one line
  const events = c.events.filter(
    (e, i) => !(e.speaker === "hold" && c.events[i - 1]?.speaker === "hold" && e.kind === "music"),
  );

  return (
    <>
      <PageHeader
        back={
          <Link to={`/enrollments/${c.enrollment_id}`} className="inline-flex items-center gap-1 text-sm text-slate-500 hover:text-slate-900">
            <ArrowLeft className="size-4" aria-hidden /> Application
          </Link>
        }
        title={
          <span className="flex flex-wrap items-center gap-3">
            Status call to {c.payer_name} <CallStatusBadge value={c.status} />
          </span>
        }
        description={`${c.provider_name} · ${formatDateTime(c.started_at)} · requested by ${c.requested_by}`}
      />
      <ErrorNote error={c.error ? new Error(c.error) : null} />

      <div className="grid gap-6 xl:grid-cols-3">
        <Card title="Transcript" className="xl:col-span-2">
          {segments.length > 0 && (
            <div className="mb-5">
              <div className="flex h-3 overflow-hidden rounded-full bg-slate-100" role="img" aria-label="Call timeline">
                {segments.map((s, i) => (
                  <div
                    key={i}
                    className={PHASE_COLORS[s.phase] ?? "bg-slate-300"}
                    style={{ width: `${((s.end - s.start) / totalMs) * 100}%` }}
                    title={`${PHASE_LABELS[s.phase] ?? s.phase}: ${formatDuration(s.end - s.start)}`}
                  />
                ))}
              </div>
              <div className="mt-2 flex flex-wrap gap-4 text-xs text-slate-500">
                {Object.entries(PHASE_LABELS).map(([key, label]) => (
                  <span key={key} className="inline-flex items-center gap-1.5">
                    <span className={clsx("size-2 rounded-full", PHASE_COLORS[key])} /> {label}
                  </span>
                ))}
              </div>
            </div>
          )}
          {c.status === "queued" || c.status === "in_progress" ? (
            <Spinner label="The call is in progress" />
          ) : (
            <ol className="space-y-3">
              {events.map((event) => (
                <Utterance key={event.seq} event={event} />
              ))}
            </ol>
          )}
        </Card>

        <div className="space-y-6">
          <Card title="What the payer said">
            <div className="mb-4 flex items-center gap-2">
              <ResultBadge value={c.outcome_status} />
              {c.confidence !== null && <span className="text-xs text-slate-500">{percent(c.confidence)} confidence</span>}
            </div>
            {c.summary && <p className="mb-4 text-sm text-slate-700">{c.summary}</p>}
            <DefinitionList
              items={[
                ["Reference number", outcome.reference_number],
                ["Representative", outcome.rep_name],
                ["Effective date", outcome.effective_date ? formatDate(outcome.effective_date) : null],
                ["Payer provider ID", outcome.payer_provider_id],
                ["Read by", outcome.method === "model+rules" ? "Claude, checked by rules" : outcome.method ? "Rules" : null],
              ]}
            />
            {outcome.missing_items && outcome.missing_items.length > 0 && (
              <div className="mt-4">
                <p className="text-xs font-medium text-slate-500">Missing items</p>
                <ul className="mt-1 list-disc pl-5 text-sm">
                  {outcome.missing_items.map((m) => (
                    <li key={m}>{m}</li>
                  ))}
                </ul>
              </div>
            )}
          </Card>
          <Card title="Call details">
            <DefinitionList
              items={[
                ["Line", c.channel === "twilio" ? "Phone (Twilio)" : "Simulated payer line"],
                ["Dialled", c.to_number],
                ["Duration", formatDuration(c.duration_seconds * 1000)],
                ["On hold", formatDuration(c.hold_seconds * 1000)],
                ["Ended because", c.end_reason],
                ["Record update", appliedLabel(c.applied)],
              ]}
            />
            {c.workflow_run_id && (
              <Link
                to={`/workflows/enrollment_followup?run=${c.workflow_run_id}`}
                className="mt-4 inline-block text-sm text-brand-700 hover:underline"
              >
                View the workflow run
              </Link>
            )}
          </Card>
        </div>
      </div>
    </>
  );
}
