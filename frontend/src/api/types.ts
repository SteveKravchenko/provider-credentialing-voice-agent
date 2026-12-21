// Mirrors the backend's response models (see /api/docs).

export type Role = "admin" | "specialist" | "viewer";
export type Severity = "critical" | "warning" | "notice" | "ok";
export type ProviderStatus = "onboarding" | "active" | "flagged" | "inactive";
export type CredentialKind =
  | "state_license"
  | "dea"
  | "cds"
  | "board_certification"
  | "malpractice_insurance"
  | "caqh_attestation";
export type ExpiryState =
  | "expired"
  | "expiring_30"
  | "expiring_60"
  | "expiring_90"
  | "current"
  | "no_expiry";
export type VerificationStatus = "unverified" | "verified" | "mismatch" | "failed";
export type VerificationOutcome =
  | "verified"
  | "mismatch"
  | "excluded"
  | "not_found"
  | "manual_required"
  | "error";
export type EnrollmentStatus =
  | "not_submitted"
  | "submitted"
  | "in_review"
  | "pending_info"
  | "approved"
  | "denied"
  | "withdrawn";
export type EnrollmentKind = "initial" | "recredentialing" | "revalidation";
export type PayerType = "commercial" | "medicare" | "medicare_advantage" | "medicaid";
export type CallResultStatus =
  | "approved"
  | "in_review"
  | "pending_info"
  | "denied"
  | "not_found"
  | "unknown";
export type RunStatus =
  | "running"
  | "awaiting_approval"
  | "waiting_for_calls"
  | "completed"
  | "failed";
export type Json = Record<string, unknown>;

export interface Page<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
}

export interface User {
  id: string;
  email: string;
  full_name: string;
  role: Role;
  is_active: boolean;
  last_login_at: string | null;
  created_at: string;
}

export interface OrganizationSettings {
  auto_apply_confidence: number;
  followup_interval_days: number;
  transcript_retention_days: number;
  caller_name: string;
}

export interface Organization {
  id: string;
  name: string;
  slug: string;
  tax_id_masked: string | null;
  callback_phone: string | null;
  settings: OrganizationSettings;
}

export interface Session {
  access_token: string;
  expires_at: string;
  user: User;
  organization: Organization;
}

export interface ProviderSummary {
  id: string;
  first_name: string;
  last_name: string;
  degree: string | null;
  display_name: string;
  npi: string;
  specialty: string | null;
  primary_state: string | null;
  status: ProviderStatus;
  credential_count: number;
  worst_severity: Severity;
  next_expiry: string | null;
  created_at: string;
}

export interface Credential {
  id: string;
  provider_id: string;
  kind: CredentialKind;
  issuer: string | null;
  number_masked: string | null;
  state: string | null;
  issued_on: string | null;
  expires_on: string | null;
  days_remaining: number | null;
  expiry_state: ExpiryState;
  severity: Severity;
  verification_status: VerificationStatus;
  last_verified_at: string | null;
  notes: string | null;
}

export interface ExpiringCredential extends Credential {
  provider_name: string;
  provider_npi: string;
}

export interface ProviderDetail extends ProviderSummary {
  taxonomy_code: string | null;
  email: string | null;
  phone: string | null;
  caqh_id: string | null;
  notes: string | null;
  credentials: Credential[];
}

export interface Verification {
  id: string;
  provider_id: string;
  credential_id: string | null;
  source: "nppes" | "oig_leie" | "state_board";
  outcome: VerificationOutcome;
  summary: string;
  details: Json;
  checked_at: string;
}

export interface Payer {
  id: string;
  name: string;
  payer_type: PayerType;
  phone: string | null;
  portal_url: string | null;
  ivr_profile: Json;
  typical_turnaround_days: number | null;
  followup_interval_days: number | null;
  notes: string | null;
}

export interface Enrollment {
  id: string;
  provider_id: string;
  provider_name: string;
  provider_npi: string;
  payer_id: string;
  payer_name: string;
  kind: EnrollmentKind;
  status: EnrollmentStatus;
  application_ref: string | null;
  submitted_on: string | null;
  effective_date: string | null;
  payer_provider_id: string | null;
  missing_items: string[];
  last_reference_number: string | null;
  last_status_check_at: string | null;
  next_follow_up_on: string | null;
  days_in_process: number | null;
  is_due: boolean;
  notes: string | null;
  created_at: string;
}

export interface EnrollmentEvent {
  id: string;
  kind: string;
  from_status: string | null;
  to_status: string | null;
  summary: string;
  data: Json;
  source: "user" | "call" | "workflow";
  actor_label: string;
  created_at: string;
}

export interface EnrollmentDetail extends Enrollment {
  events: EnrollmentEvent[];
}

export interface Call {
  id: string;
  enrollment_id: string;
  workflow_run_id: string | null;
  provider_name: string;
  payer_name: string;
  channel: string;
  status: string;
  phase: string;
  to_number: string | null;
  started_at: string | null;
  ended_at: string | null;
  duration_seconds: number;
  hold_seconds: number;
  end_reason: string | null;
  outcome_status: CallResultStatus | null;
  confidence: number | null;
  applied: string | null;
  summary: string | null;
  requested_by: string;
  error: string | null;
}

export interface CallEvent {
  seq: number;
  t_ms: number;
  speaker: "agent" | "ivr" | "rep" | "hold" | "system";
  kind: string;
  text: string;
  data: Json;
}

export interface CallDetail extends Call {
  outcome: Json;
  events: CallEvent[];
}

export interface WorkflowNode {
  id: string;
  title: string;
  description: string;
  kind: "task" | "agent" | "gate" | "voice";
}

export interface Workflow {
  name: string;
  title: string;
  description: string;
  trigger: string;
  nodes: WorkflowNode[];
  runs: number;
  success_rate: number | null;
  last_run_at: string | null;
  last_status: RunStatus | null;
  active_run_id: string | null;
}

export interface Run {
  id: string;
  workflow: string;
  title: string;
  status: RunStatus;
  trigger: string;
  started_by: string;
  started_at: string;
  finished_at: string | null;
  duration_ms: number | null;
  steps_done: number;
  steps_total: number;
  summary: Json;
  error: string | null;
}

export interface Step {
  node: string;
  seq: number;
  status: "pending" | "running" | "done" | "waiting" | "skipped" | "failed";
  started_at: string | null;
  finished_at: string | null;
  duration_ms: number | null;
  output: Json;
}

export interface ReviewTask {
  id: string;
  run_id: string | null;
  kind: "credential_alert" | "call_result";
  severity: string;
  title: string;
  detail: string;
  entity_type: string;
  entity_id: string;
  payload: Json;
  status: "open" | "approved" | "rejected";
  decided_by: string | null;
  decided_at: string | null;
  reason: string | null;
  created_at: string;
}

export interface RunDetail extends Run {
  steps: Step[];
  review_tasks: ReviewTask[];
}

export interface Dashboard {
  providers: number;
  providers_flagged: number;
  credentials_expiring_30: number;
  credentials_expired: number;
  enrollments_open: number;
  enrollments_due: number;
  open_reviews: number;
  calls_7d: number;
  hold_minutes_7d: number;
  auto_applied_7d: number;
  runs_active: number;
  recent_runs: Run[];
}

export interface AuditEntry {
  id: number;
  actor_id: string | null;
  actor_label: string;
  action: string;
  entity_type: string;
  entity_id: string | null;
  data: Json;
  created_at: string;
  hash: string;
}
