import { clsx } from "clsx";
import { Play, Workflow as WorkflowIcon } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";

import { ApiError } from "../api/client";
import { useRun, useRuns, useStartRun, useWorkflows } from "../api/hooks";
import type { Run, RunDetail, Workflow } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { RunStatusBadge } from "../components/badges";
import { WorkflowCanvas } from "../components/WorkflowCanvas";
import { Button, Card, EmptyState, ErrorNote, PageHeader, Spinner } from "../components/ui";
import { formatDateTime, formatDuration, humanize, percent, relativeTime } from "../lib/format";

const SUMMARY_LABELS: Record<string, string> = {
  providers: "Providers checked",
  findings: "Findings",
  critical: "Critical",
  warning: "Warnings",
  notice: "Notices",
  flagged: "Providers flagged",
  dismissed: "Dismissed",
  due: "Applications due",
  calls: "Calls placed",
  reached_rep: "Reached a person",
  hold_minutes: "Minutes on hold",
  by_severity: "By severity",
  statuses: "Call outcomes",
  results: "Payer answers",
  applied: "Record updates",
  auto_applied: "Applied automatically",
  review: "Sent to review",
  retry: "Retry tomorrow",
  review_tasks: "Review tasks",
  skipped: "Skipped",
};

function WorkflowList({ workflows, active }: { workflows: Workflow[]; active: string }) {
  return (
    <nav className="grid gap-3 md:grid-cols-2" aria-label="Workflows">
      {workflows.map((w) => (
        <Link
          key={w.name}
          to={`/workflows/${w.name}`}
          className={clsx(
            "block rounded-lg border p-4 transition-colors",
            w.name === active ? "border-brand-600 bg-brand-50" : "border-slate-200 bg-white hover:border-slate-300",
          )}
        >
          <div className="flex items-center justify-between gap-2">
            <p className="text-sm font-semibold">{w.title}</p>
            {w.last_status && <RunStatusBadge value={w.last_status} />}
          </div>
          <p className="mt-1 text-xs text-slate-500">{w.trigger}</p>
          <dl className="mt-3 grid grid-cols-3 gap-2 text-xs">
            <div>
              <dt className="text-slate-500">Runs</dt>
              <dd className="font-semibold tabular-nums">{w.runs}</dd>
            </div>
            <div>
              <dt className="text-slate-500">Success</dt>
              <dd className="font-semibold tabular-nums">{percent(w.success_rate)}</dd>
            </div>
            <div>
              <dt className="text-slate-500">Last run</dt>
              <dd className="font-semibold">{relativeTime(w.last_run_at)}</dd>
            </div>
          </dl>
        </Link>
      ))}
    </nav>
  );
}

function RunHistory({ runs, selected, onSelect }: { runs: Run[]; selected: string | undefined; onSelect: (id: string) => void }) {
  if (!runs.length) return <EmptyState title="No runs yet">Start a run to see each step here.</EmptyState>;
  return (
    <ul className="divide-y divide-slate-100">
      {runs.map((run) => (
        <li key={run.id}>
          <button
            type="button"
            onClick={() => onSelect(run.id)}
            className={clsx("w-full px-4 py-3 text-left hover:bg-slate-50", run.id === selected && "bg-brand-50/60")}
          >
            <div className="flex items-center justify-between gap-2">
              <span className="text-sm font-medium">{formatDateTime(run.started_at)}</span>
              <RunStatusBadge value={run.status} />
            </div>
            <div className="mt-1.5 flex items-center gap-2 text-xs text-slate-500">
              <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-slate-100">
                <div className="h-full bg-brand-600" style={{ width: `${(run.steps_done / Math.max(run.steps_total, 1)) * 100}%` }} />
              </div>
              <span className="tabular-nums">
                {run.steps_done}/{run.steps_total}
              </span>
            </div>
            <p className="mt-1 text-xs text-slate-500">
              {humanize(run.trigger)} · {run.started_by.replace("agent:", "")} · {formatDuration(run.duration_ms)}
            </p>
          </button>
        </li>
      ))}
    </ul>
  );
}

function StepOutput({ output }: { output: Record<string, unknown> }) {
  const waiting = output.waiting as { review_task_ids?: string[]; waiting_for_calls?: string[] } | undefined;
  const entries = Object.entries(output).filter(([key]) => key !== "waiting");
  if (!waiting && !entries.length) return null;
  return (
    <div className="mt-3 space-y-3">
      {waiting?.review_task_ids && (
        <p className="rounded-md bg-amber-50 px-3 py-2 text-sm text-amber-900">
          Waiting for {waiting.review_task_ids.length} review {waiting.review_task_ids.length === 1 ? "decision" : "decisions"}.
        </p>
      )}
      {waiting?.waiting_for_calls && (
        <p className="rounded-md bg-violet-50 px-3 py-2 text-sm text-violet-800">
          Waiting for {waiting.waiting_for_calls.length} live {waiting.waiting_for_calls.length === 1 ? "call" : "calls"} to finish.
        </p>
      )}
      {entries.length > 0 && (
        <dl className="grid grid-cols-2 gap-3 text-sm">
          {entries.map(([key, value]) => (
            <div key={key} className={typeof value === "object" && value !== null ? "col-span-2" : undefined}>
              <dt className="text-xs text-slate-500">{SUMMARY_LABELS[key] ?? humanize(key)}</dt>
              <dd className="font-medium">
                {typeof value === "object" && value !== null ? (
                  <span className="flex flex-wrap gap-1.5">
                    {Object.entries(value as Record<string, unknown>).map(([k, v]) => (
                      <span key={k} className="rounded bg-slate-100 px-2 py-0.5 text-xs font-normal">
                        {humanize(k)}: {String(v)}
                      </span>
                    ))}
                  </span>
                ) : typeof value === "boolean" ? (
                  value ? "Yes" : "No"
                ) : (
                  String(value)
                )}
              </dd>
            </div>
          ))}
        </dl>
      )}
    </div>
  );
}

function RunPanel({ run, workflow, selectedNode }: { run: RunDetail; workflow: Workflow; selectedNode: string | null }) {
  const step = run.steps.find((s) => s.node === selectedNode);
  const node = workflow.nodes.find((n) => n.id === selectedNode);
  const openTasks = run.review_tasks.filter((t) => t.status === "open");
  const summary = Object.entries(run.summary).filter(([, v]) => typeof v === "number");
  return (
    <div className="grid gap-6 lg:grid-cols-2">
      <Card title={node ? `Step: ${node.title}` : "Step details"}>
        {!step || !node ? (
          <p className="text-sm text-slate-500">Select a step on the canvas.</p>
        ) : (
          <>
            <p className="text-sm text-slate-600">{node.description}</p>
            <p className="mt-2 text-xs text-slate-500">
              {humanize(step.status)} · started {formatDateTime(step.started_at)} · {formatDuration(step.duration_ms)}
            </p>
            <StepOutput output={step.output} />
          </>
        )}
      </Card>
      <Card title="Run result">
        {run.error && <ErrorNote error={new Error(run.error)} />}
        {openTasks.length > 0 && (
          <Link
            to="/reviews"
            className="mb-4 block rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-900 hover:bg-amber-100"
          >
            Paused for {openTasks.length} review {openTasks.length === 1 ? "decision" : "decisions"}. Open the review queue →
          </Link>
        )}
        {run.status === "waiting_for_calls" && (
          <p className="mb-4 rounded-md bg-violet-50 px-3 py-2 text-sm text-violet-800">
            Waiting for live calls to finish. The run continues by itself when they end.
          </p>
        )}
        {summary.length ? (
          <dl className="grid grid-cols-2 gap-3 text-sm sm:grid-cols-3">
            {summary.map(([key, value]) => (
              <div key={key}>
                <dt className="text-xs text-slate-500">{SUMMARY_LABELS[key] ?? humanize(key)}</dt>
                <dd className="text-lg font-semibold tabular-nums">{String(value)}</dd>
              </div>
            ))}
          </dl>
        ) : (
          !run.error && <p className="text-sm text-slate-500">The summary appears when the run completes.</p>
        )}
        {run.review_tasks.length > 0 && (
          <ul className="mt-4 space-y-2 border-t border-slate-100 pt-4">
            {run.review_tasks.map((t) => (
              <li key={t.id} className="flex items-start justify-between gap-3 text-sm">
                <span>{t.title}</span>
                <span className="shrink-0 text-xs text-slate-500">{humanize(t.status)}</span>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}

export default function WorkflowsPage() {
  const { canEdit } = useAuth();
  const navigate = useNavigate();
  const { name } = useParams();
  const [params, setParams] = useSearchParams();
  const workflows = useWorkflows();
  const active = name ?? workflows.data?.[0]?.name ?? "";
  const workflow = workflows.data?.find((w) => w.name === active);
  const runs = useRuns({ workflow: active || undefined });
  const runId = params.get("run") ?? runs.data?.items[0]?.id;
  const run = useRun(runId);
  const start = useStartRun();
  const [node, setNode] = useState<string | null>(null);

  if (workflows.isLoading) return <Spinner />;
  if (!workflows.data) return <ErrorNote error={workflows.error} />;

  const selectedNode =
    node ?? run.data?.steps.find((s) => ["running", "waiting", "failed"].includes(s.status))?.node ?? workflow?.nodes[0]?.id ?? null;

  async function startRun() {
    const created = await start.mutateAsync(active);
    setNode(null);
    setParams({ run: created.id }, { replace: true });
  }

  const busy = start.error instanceof ApiError && start.error.status === 409;

  return (
    <>
      <PageHeader title="Agent workflows" description="Each run is checkpointed; gates pause for a person and resume where they stopped." />
      <WorkflowList workflows={workflows.data} active={active} />
      <div className="mt-6 grid gap-6 xl:grid-cols-[1fr_20rem]">
        <div className="min-w-0 space-y-6">
          {workflow ? (
            <Card
              title={workflow.title}
              padded={false}
              action={
                canEdit && (
                  <Button onClick={startRun} loading={start.isPending} disabled={Boolean(workflow.active_run_id)}>
                    <Play className="size-4" aria-hidden /> Run now
                  </Button>
                )
              }
            >
              <p className="px-5 pt-4 text-sm text-slate-600">{workflow.description}</p>
              {(busy || workflow.active_run_id) && (
                <p className="px-5 pt-2 text-xs text-amber-700">
                  A run is already in progress.{" "}
                  {workflow.active_run_id && (
                    <button type="button" className="underline" onClick={() => setParams({ run: workflow.active_run_id! })}>
                      Show it
                    </button>
                  )}
                </p>
              )}
              {start.error && !busy && (
                <div className="px-5 pt-2">
                  <ErrorNote error={start.error} />
                </div>
              )}
              <WorkflowCanvas nodes={workflow.nodes} steps={run.data?.steps ?? []} selected={selectedNode} onSelect={setNode} />
            </Card>
          ) : (
            <EmptyState icon={<WorkflowIcon className="size-6" />} title="Unknown workflow">
              <button type="button" className="underline" onClick={() => navigate("/workflows")}>
                Back to workflows
              </button>
            </EmptyState>
          )}
          {run.data && workflow && <RunPanel run={run.data} workflow={workflow} selectedNode={selectedNode} />}
        </div>

        <Card title="Run history" padded={false}>
          {runs.isLoading ? (
            <Spinner />
          ) : (
            <RunHistory
              runs={runs.data?.items ?? []}
              selected={runId}
              onSelect={(id) => {
                setNode(null);
                setParams({ run: id }, { replace: true });
              }}
            />
          )}
        </Card>
      </div>
    </>
  );
}
