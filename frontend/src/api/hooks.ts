import {
  keepPreviousData,
  useMutation,
  useQuery,
  useQueryClient,
  type QueryKey,
} from "@tanstack/react-query";

import { api } from "./client";
import type {
  AuditEntry,
  CallDetail,
  Call,
  Credential,
  Dashboard,
  Enrollment,
  EnrollmentDetail,
  EnrollmentEvent,
  ExpiringCredential,
  Organization,
  Page,
  Payer,
  ProviderDetail,
  ProviderSummary,
  ReviewTask,
  Run,
  RunDetail,
  User,
  Verification,
  Workflow,
} from "./types";

type Body = Record<string, unknown>;

/** Mutation that refreshes the given query keys when it succeeds. */
function useAction<TVars, TResult>(
  fn: (vars: TVars) => Promise<TResult>,
  invalidate: QueryKey[],
) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: async () => {
      await Promise.all(invalidate.map((key) => client.invalidateQueries({ queryKey: key })));
    },
  });
}

// --- dashboard & organization --------------------------------------------------------

export const useDashboard = () =>
  useQuery({
    queryKey: ["dashboard"],
    queryFn: () => api<Dashboard>("/api/dashboard"),
    refetchInterval: 15_000,
  });

export const useOrganization = () =>
  useQuery({ queryKey: ["organization"], queryFn: () => api<Organization>("/api/organization") });

export const useUpdateOrganization = () =>
  useAction(
    (body: Body) => api<Organization>("/api/organization", { method: "PATCH", body }),
    [["organization"], ["me"]],
  );

export const useUsers = () =>
  useQuery({ queryKey: ["users"], queryFn: () => api<User[]>("/api/users") });

export const useCreateUser = () =>
  useAction((body: Body) => api<User>("/api/users", { method: "POST", body }), [["users"]]);

export const useUpdateUser = () =>
  useAction(
    ({ id, ...body }: Body & { id: string }) =>
      api<User>(`/api/users/${id}`, { method: "PATCH", body }),
    [["users"]],
  );

export const useAudit = (query: { action?: string; entity_type?: string; offset?: number }) =>
  useQuery({
    queryKey: ["audit", query],
    queryFn: () => api<Page<AuditEntry>>("/api/audit", { query: { limit: 50, ...query } }),
    placeholderData: keepPreviousData,
  });

export const useAuditVerify = () =>
  useMutation({
    mutationFn: () =>
      api<{ valid: boolean; entries: number; broken_at: number | null }>("/api/audit/verify"),
  });

// --- providers & credentials -----------------------------------------------------------

export const useProviders = (query: {
  search?: string;
  status?: string;
  severity?: string;
  offset?: number;
}) =>
  useQuery({
    queryKey: ["providers", query],
    queryFn: () =>
      api<Page<ProviderSummary>>("/api/providers", { query: { limit: 25, ...query } }),
    placeholderData: keepPreviousData,
  });

export const useProviderOptions = () =>
  useQuery({
    queryKey: ["providers", "options"],
    queryFn: () => api<Page<ProviderSummary>>("/api/providers", { query: { limit: 200 } }),
  });

export const useProvider = (id: string) =>
  useQuery({
    queryKey: ["provider", id],
    queryFn: () => api<ProviderDetail>(`/api/providers/${id}`),
  });

export const useCreateProvider = () =>
  useAction(
    (body: Body) => api<ProviderDetail>("/api/providers", { method: "POST", body }),
    [["providers"], ["dashboard"]],
  );

export const useUpdateProvider = (id: string) =>
  useAction(
    (body: Body) => api<ProviderDetail>(`/api/providers/${id}`, { method: "PATCH", body }),
    [["provider", id], ["providers"]],
  );

export const useAddCredential = (providerId: string) =>
  useAction(
    (body: Body) =>
      api<Credential>(`/api/providers/${providerId}/credentials`, { method: "POST", body }),
    [["provider", providerId], ["providers"], ["expiring"], ["dashboard"]],
  );

export const useDeleteCredential = (providerId: string) =>
  useAction(
    (id: string) => api<void>(`/api/credentials/${id}`, { method: "DELETE" }),
    [["provider", providerId], ["providers"], ["expiring"]],
  );

export const useRevealCredential = () =>
  useMutation({
    mutationFn: (id: string) =>
      api<{ number: string | null }>(`/api/credentials/${id}/reveal`, { method: "POST" }),
  });

export const useExpiring = (withinDays = 90) =>
  useQuery({
    queryKey: ["expiring", withinDays],
    queryFn: () =>
      api<ExpiringCredential[]>("/api/credentials/expiring", {
        query: { within_days: withinDays, include_expired: true },
      }),
  });

export const useVerifications = (providerId: string) =>
  useQuery({
    queryKey: ["verifications", providerId],
    queryFn: () => api<Verification[]>(`/api/providers/${providerId}/verifications`),
  });

export const useVerifyProvider = (providerId: string) =>
  useAction(
    () => api<Verification[]>(`/api/providers/${providerId}/verify`, { method: "POST" }),
    [["verifications", providerId], ["provider", providerId], ["providers"]],
  );

// --- payers & enrollments ----------------------------------------------------------------

export const usePayers = () =>
  useQuery({ queryKey: ["payers"], queryFn: () => api<Payer[]>("/api/payers") });

export const useCreatePayer = () =>
  useAction((body: Body) => api<Payer>("/api/payers", { method: "POST", body }), [["payers"]]);

export const useEnrollments = (query: {
  status?: string;
  provider_id?: string;
  payer_id?: string;
  open_only?: boolean;
  due?: boolean;
  offset?: number;
}) =>
  useQuery({
    queryKey: ["enrollments", query],
    queryFn: () => api<Page<Enrollment>>("/api/enrollments", { query: { limit: 25, ...query } }),
    placeholderData: keepPreviousData,
  });

export const useEnrollment = (id: string) =>
  useQuery({
    queryKey: ["enrollment", id],
    queryFn: () => api<EnrollmentDetail>(`/api/enrollments/${id}`),
  });

export const useCreateEnrollment = () =>
  useAction(
    (body: Body) => api<Enrollment>("/api/enrollments", { method: "POST", body }),
    [["enrollments"], ["dashboard"]],
  );

export const useUpdateEnrollment = (id: string) =>
  useAction(
    (body: Body) => api<Enrollment>(`/api/enrollments/${id}`, { method: "PATCH", body }),
    [["enrollment", id], ["enrollments"], ["dashboard"]],
  );

export const useAddNote = (id: string) =>
  useAction(
    (text: string) =>
      api<EnrollmentEvent>(`/api/enrollments/${id}/notes`, { method: "POST", body: { text } }),
    [["enrollment", id]],
  );

export const usePlaceCall = (enrollmentId: string) =>
  useAction(
    () => api<CallDetail>(`/api/enrollments/${enrollmentId}/calls`, { method: "POST" }),
    [["enrollment", enrollmentId], ["enrollments"], ["calls"], ["reviews"], ["dashboard"]],
  );

// --- calls -------------------------------------------------------------------------------

export const useCalls = (query: { enrollment_id?: string; status?: string; offset?: number }) =>
  useQuery({
    queryKey: ["calls", query],
    queryFn: () => api<Page<Call>>("/api/calls", { query: { limit: 25, ...query } }),
    placeholderData: keepPreviousData,
    refetchInterval: (q) =>
      q.state.data?.items.some((c) => c.status === "queued" || c.status === "in_progress")
        ? 5_000
        : false,
  });

export const useCall = (id: string) =>
  useQuery({
    queryKey: ["call", id],
    queryFn: () => api<CallDetail>(`/api/calls/${id}`),
    refetchInterval: (q) =>
      q.state.data && ["queued", "in_progress"].includes(q.state.data.status) ? 3_000 : false,
  });

// --- workflows & reviews -----------------------------------------------------------------

const ACTIVE = ["running", "waiting_for_calls"];

export const useWorkflows = () =>
  useQuery({
    queryKey: ["workflows"],
    queryFn: () => api<Workflow[]>("/api/workflows"),
    refetchInterval: 10_000,
  });

export const useRuns = (query: { workflow?: string; status?: string; offset?: number }) =>
  useQuery({
    queryKey: ["runs", query],
    queryFn: () => api<Page<Run>>("/api/workflow-runs", { query: { limit: 20, ...query } }),
    placeholderData: keepPreviousData,
    refetchInterval: (q) =>
      q.state.data?.items.some((r) => ACTIVE.includes(r.status)) ? 3_000 : 15_000,
  });

export const useRun = (id: string | undefined) =>
  useQuery({
    queryKey: ["run", id],
    queryFn: () => api<RunDetail>(`/api/workflow-runs/${id}`),
    enabled: Boolean(id),
    refetchInterval: (q) => (q.state.data && ACTIVE.includes(q.state.data.status) ? 1_500 : false),
  });

export const useStartRun = () =>
  useAction(
    (name: string) => api<Run>(`/api/workflows/${name}/runs`, { method: "POST" }),
    [["workflows"], ["runs"], ["dashboard"]],
  );

export const useReviews = (status: string) =>
  useQuery({
    queryKey: ["reviews", status],
    queryFn: () => api<Page<ReviewTask>>("/api/reviews", { query: { status, limit: 100 } }),
    refetchInterval: 15_000,
  });

export const useDecide = () =>
  useAction(
    ({
      id,
      ...body
    }: {
      id: string;
      decision: "approve" | "reject";
      reason?: string;
      status_override?: string;
    }) =>
      api<ReviewTask>(`/api/reviews/${id}/decision`, { method: "POST", body }),
    [["reviews"], ["runs"], ["run"], ["dashboard"], ["providers"], ["enrollments"], ["workflows"]],
  );

export const useExclusionList = () =>
  useQuery({
    queryKey: ["oig"],
    queryFn: () =>
      api<{ imported: boolean; rows: number; source: string | null; imported_at: string | null }>(
        "/api/verification-sources/oig",
      ),
  });
