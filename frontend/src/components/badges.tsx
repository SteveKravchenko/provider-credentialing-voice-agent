import type { ReactNode } from "react";

import { humanize } from "../lib/format";
import { Badge, type Tone } from "./ui";

const SEVERITY: Record<string, Tone> = { critical: "red", warning: "amber", notice: "blue", ok: "green" };
const PROVIDER: Record<string, Tone> = { active: "green", onboarding: "blue", flagged: "red", inactive: "gray" };
const ENROLLMENT: Record<string, Tone> = {
  not_submitted: "gray",
  submitted: "blue",
  in_review: "violet",
  pending_info: "amber",
  approved: "green",
  denied: "red",
  withdrawn: "gray",
};
const RUN: Record<string, Tone> = {
  running: "blue",
  awaiting_approval: "amber",
  waiting_for_calls: "violet",
  completed: "green",
  failed: "red",
};
const CALL: Record<string, Tone> = {
  queued: "gray",
  in_progress: "blue",
  completed: "green",
  no_answer: "amber",
  failed: "red",
};
const VERIFICATION: Record<string, Tone> = {
  verified: "green",
  mismatch: "amber",
  excluded: "red",
  not_found: "amber",
  manual_required: "gray",
  error: "red",
  unverified: "gray",
  failed: "red",
};
const RESULT: Record<string, Tone> = {
  approved: "green",
  in_review: "violet",
  pending_info: "amber",
  denied: "red",
  not_found: "red",
  unknown: "gray",
};

function make(map: Record<string, Tone>, labels: Record<string, string> = {}) {
  return function StatusBadge({ value, children }: { value: string | null; children?: ReactNode }) {
    if (!value) return <span className="text-slate-400">—</span>;
    return <Badge tone={map[value] ?? "gray"}>{children ?? labels[value] ?? humanize(value)}</Badge>;
  };
}

export const SeverityBadge = make(SEVERITY, { ok: "OK" });
export const ProviderStatusBadge = make(PROVIDER);
export const EnrollmentStatusBadge = make(ENROLLMENT, { pending_info: "Info requested" });
export const RunStatusBadge = make(RUN, {
  awaiting_approval: "Needs approval",
  waiting_for_calls: "Calls in progress",
});
export const CallStatusBadge = make(CALL);
export const VerificationBadge = make(VERIFICATION, { manual_required: "Manual check" });
export const ResultBadge = make(RESULT, { pending_info: "Info requested" });
