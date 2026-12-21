import { CheckCircle2, ClipboardCheck } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";

import { useDecide, useReviews } from "../api/hooks";
import type { ReviewTask } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { SeverityBadge } from "../components/badges";
import { Badge, Button, Card, EmptyState, ErrorNote, PageHeader, Select, Spinner, Textarea } from "../components/ui";
import { formatDateTime, humanize } from "../lib/format";

const RESULTS = ["approved", "in_review", "pending_info", "denied", "not_found"];

function TaskCard({ task }: { task: ReviewTask }) {
  const { canEdit } = useAuth();
  const decide = useDecide();
  const [rejecting, setRejecting] = useState(false);
  const [reason, setReason] = useState("");
  const proposed = (task.payload.proposed_status as string | null) ?? null;
  const outcome = (task.payload.outcome as { status?: string } | undefined)?.status;
  const [applyAs, setApplyAs] = useState(outcome ?? "");
  const isCall = task.kind === "call_result";
  const open = task.status === "open";

  return (
    <Card>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <SeverityBadge value={task.severity} />
            <Badge tone={isCall ? "teal" : "violet"}>{isCall ? "Call result" : "Credential alert"}</Badge>
            <span className="text-xs text-slate-500">{formatDateTime(task.created_at)}</span>
          </div>
          <h3 className="mt-2 text-base font-semibold">{task.title}</h3>
          <p className="mt-1 text-sm text-slate-600">{task.detail}</p>
          <div className="mt-2 flex flex-wrap gap-4 text-sm">
            {isCall ? (
              <Link to={`/calls/${task.entity_id}`} className="text-brand-700 hover:underline">
                Read the transcript
              </Link>
            ) : (
              <Link to={`/providers/${task.entity_id}`} className="text-brand-700 hover:underline">
                Open the provider
              </Link>
            )}
            {task.run_id && (
              <Link
                to={`/workflows/${isCall ? "enrollment_followup" : "credential_monitor"}?run=${task.run_id}`}
                className="text-slate-500 hover:underline"
              >
                Workflow run
              </Link>
            )}
          </div>
        </div>
      </div>

      {open && canEdit && (
        <div className="mt-4 border-t border-slate-100 pt-4">
          {isCall && (
            <label className="mb-3 flex flex-wrap items-center gap-2 text-sm">
              <span className="text-slate-600">On approval, record the payer's answer as</span>
              <Select className="w-44" value={applyAs} onChange={(e) => setApplyAs(e.target.value)} aria-label="Record as">
                {RESULTS.map((r) => (
                  <option key={r} value={r}>{humanize(r)}</option>
                ))}
              </Select>
              {proposed && <span className="text-xs text-slate-500">(application becomes {humanize(proposed)})</span>}
            </label>
          )}
          {rejecting ? (
            <div className="space-y-2">
              <Textarea
                rows={2}
                autoFocus
                aria-label="Reason for rejecting"
                placeholder={isCall ? "Why is this result wrong? The agent will call again tomorrow." : "Why is this finding not a problem?"}
                value={reason}
                onChange={(e) => setReason(e.target.value)}
              />
              <div className="flex gap-2">
                <Button
                  variant="danger"
                  disabled={!reason.trim()}
                  loading={decide.isPending}
                  onClick={() => decide.mutate({ id: task.id, decision: "reject", reason: reason.trim() })}
                >
                  Reject
                </Button>
                <Button variant="ghost" onClick={() => setRejecting(false)}>Cancel</Button>
              </div>
            </div>
          ) : (
            <div className="flex flex-wrap gap-2">
              <Button
                loading={decide.isPending}
                onClick={() =>
                  decide.mutate({
                    id: task.id,
                    decision: "approve",
                    status_override: isCall && applyAs && applyAs !== outcome ? applyAs : undefined,
                  })
                }
              >
                {isCall ? "Approve and update the application" : "Approve and flag the provider"}
              </Button>
              <Button variant="secondary" onClick={() => setRejecting(true)}>
                Reject
              </Button>
            </div>
          )}
          <div className="mt-2">
            <ErrorNote error={decide.error} />
          </div>
        </div>
      )}
      {!open && (
        <p className="mt-4 border-t border-slate-100 pt-3 text-sm text-slate-600">
          {humanize(task.status)} by {task.decided_by} · {formatDateTime(task.decided_at)}
          {task.reason && <span className="block text-slate-500">“{task.reason}”</span>}
        </p>
      )}
    </Card>
  );
}

export default function ReviewsPage() {
  const [status, setStatus] = useState("open");
  const reviews = useReviews(status);
  return (
    <>
      <PageHeader
        title="Review queue"
        description="Adverse or uncertain results wait here. Nothing changes a record until a person approves it."
        actions={
          <div className="inline-flex rounded-md border border-slate-300 p-0.5" role="tablist" aria-label="Review status">
            {["open", "approved", "rejected"].map((s) => (
              <button
                key={s}
                role="tab"
                aria-selected={status === s}
                onClick={() => setStatus(s)}
                className={`rounded px-3 py-1.5 text-sm ${status === s ? "bg-brand-700 text-white" : "text-slate-600 hover:bg-slate-100"}`}
              >
                {humanize(s)}
              </button>
            ))}
          </div>
        }
      />
      <ErrorNote error={reviews.error} />
      {reviews.isLoading ? (
        <Spinner />
      ) : !reviews.data?.items.length ? (
        <Card>
          <EmptyState
            icon={status === "open" ? <CheckCircle2 className="size-6 text-emerald-500" /> : <ClipboardCheck className="size-6" />}
            title={status === "open" ? "All caught up" : `No ${status} items`}
          >
            {status === "open" && "The agents will add items here when something needs a decision."}
          </EmptyState>
        </Card>
      ) : (
        <div className="space-y-4">
          {reviews.data.items.map((task) => (
            <TaskCard key={task.id} task={task} />
          ))}
        </div>
      )}
    </>
  );
}
