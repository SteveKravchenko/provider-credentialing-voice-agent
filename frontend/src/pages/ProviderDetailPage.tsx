import { ArrowLeft, Eye, Plus, ShieldCheck, Trash2 } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Link, useParams } from "react-router";

import {
  useAddCredential,
  useDeleteCredential,
  useEnrollments,
  useProvider,
  useRevealCredential,
  useUpdateProvider,
  useVerifications,
  useVerifyProvider,
} from "../api/hooks";
import type { Credential } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import {
  EnrollmentStatusBadge,
  ProviderStatusBadge,
  SeverityBadge,
  VerificationBadge,
} from "../components/badges";
import {
  Button,
  Card,
  DefinitionList,
  EmptyState,
  ErrorNote,
  Field,
  Input,
  Modal,
  PageHeader,
  Select,
  Spinner,
  Table,
  Td,
  Textarea,
  Th,
} from "../components/ui";
import { CREDENTIAL_LABELS, daysLabel, formatDate, formatDateTime, humanize } from "../lib/format";
import { NewEnrollmentModal } from "./EnrollmentsPage";

const SOURCE_LABELS: Record<string, string> = {
  nppes: "NPPES registry",
  oig_leie: "OIG exclusion list",
  state_board: "State board",
};

export default function ProviderDetailPage() {
  const { id = "" } = useParams();
  const { canEdit } = useAuth();
  const provider = useProvider(id);
  const verifications = useVerifications(id);
  const verify = useVerifyProvider(id);
  const update = useUpdateProvider(id);
  const enrollments = useEnrollments({ provider_id: id });
  const [addingCredential, setAddingCredential] = useState(false);
  const [addingEnrollment, setAddingEnrollment] = useState(false);

  if (provider.isLoading) return <Spinner />;
  if (!provider.data) return <ErrorNote error={provider.error} />;
  const p = provider.data;

  return (
    <>
      <PageHeader
        back={
          <Link to="/providers" className="inline-flex items-center gap-1 text-sm text-slate-500 hover:text-slate-900">
            <ArrowLeft className="size-4" aria-hidden /> Providers
          </Link>
        }
        title={
          <span className="flex items-center gap-3">
            {p.display_name} <ProviderStatusBadge value={p.status} />
          </span>
        }
        description={`NPI ${p.npi}${p.specialty ? ` · ${p.specialty}` : ""}`}
        actions={
          canEdit && (
            <>
              <Select
                aria-label="Provider status"
                className="w-36"
                value={p.status}
                onChange={(e) => update.mutate({ status: e.target.value })}
              >
                <option value="onboarding">Onboarding</option>
                <option value="active">Active</option>
                <option value="flagged">Flagged</option>
                <option value="inactive">Inactive</option>
              </Select>
              <Button onClick={() => verify.mutate()} loading={verify.isPending}>
                <ShieldCheck className="size-4" aria-hidden /> Verify now
              </Button>
            </>
          )
        }
      />
      <ErrorNote error={verify.error ?? update.error} />

      <div className="grid gap-6 xl:grid-cols-3">
        <div className="space-y-6 xl:col-span-2">
          <Card
            title="Credentials"
            padded={false}
            action={
              canEdit && (
                <Button variant="secondary" onClick={() => setAddingCredential(true)}>
                  <Plus className="size-4" aria-hidden /> Add
                </Button>
              )
            }
          >
            {!p.credentials.length ? (
              <EmptyState title="No credentials yet">Add licences, DEA, board certification and insurance.</EmptyState>
            ) : (
              <Table>
                <thead className="bg-slate-50">
                  <tr>
                    <Th>Credential</Th>
                    <Th>Number</Th>
                    <Th>Expires</Th>
                    <Th>Verification</Th>
                    <Th />
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {p.credentials.map((c) => (
                    <CredentialRow key={c.id} credential={c} providerId={id} canEdit={canEdit} />
                  ))}
                </tbody>
              </Table>
            )}
          </Card>

          <Card
            title="Payer enrollments"
            padded={false}
            action={
              canEdit && (
                <Button variant="secondary" onClick={() => setAddingEnrollment(true)}>
                  <Plus className="size-4" aria-hidden /> New application
                </Button>
              )
            }
          >
            {!enrollments.data?.items.length ? (
              <EmptyState title="No payer applications">Track each payer application and let the agent call for status.</EmptyState>
            ) : (
              <ul className="divide-y divide-slate-100">
                {enrollments.data.items.map((e) => (
                  <li key={e.id}>
                    <Link to={`/enrollments/${e.id}`} className="flex items-center justify-between gap-4 px-5 py-3 hover:bg-slate-50">
                      <div>
                        <p className="text-sm font-medium">{e.payer_name}</p>
                        <p className="text-xs text-slate-500">
                          {humanize(e.kind)} · submitted {formatDate(e.submitted_on)}
                          {e.application_ref && ` · ref ${e.application_ref}`}
                        </p>
                      </div>
                      <EnrollmentStatusBadge value={e.status} />
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </div>

        <div className="space-y-6">
          <Card title="Details">
            <DefinitionList
              items={[
                ["Degree", p.degree],
                ["Primary state", p.primary_state],
                ["Taxonomy", p.taxonomy_code],
                ["CAQH ID", p.caqh_id],
                ["Email", p.email],
                ["Phone", p.phone],
              ]}
            />
            {p.notes && <p className="mt-4 text-sm whitespace-pre-line text-slate-600">{p.notes}</p>}
          </Card>
          <Card title="Primary-source checks" padded={false}>
            {verifications.isLoading ? (
              <Spinner />
            ) : !verifications.data?.length ? (
              <EmptyState title="Not verified yet">Run “Verify now” to check NPPES, the OIG list and state boards.</EmptyState>
            ) : (
              <ul className="divide-y divide-slate-100">
                {verifications.data.map((v) => (
                  <li key={v.id} className="px-5 py-3">
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-sm font-medium">{SOURCE_LABELS[v.source] ?? v.source}</span>
                      <VerificationBadge value={v.outcome} />
                    </div>
                    <p className="mt-1 text-sm text-slate-600">{v.summary}</p>
                    <p className="mt-0.5 text-xs text-slate-400">{formatDateTime(v.checked_at)}</p>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </div>
      </div>

      <AddCredentialModal open={addingCredential} onClose={() => setAddingCredential(false)} providerId={id} />
      <NewEnrollmentModal open={addingEnrollment} onClose={() => setAddingEnrollment(false)} providerId={id} />
    </>
  );
}

function CredentialRow({ credential: c, providerId, canEdit }: { credential: Credential; providerId: string; canEdit: boolean }) {
  const reveal = useRevealCredential();
  const remove = useDeleteCredential(providerId);
  return (
    <tr>
      <Td>
        <p className="font-medium text-slate-900">{CREDENTIAL_LABELS[c.kind]}</p>
        <p className="text-xs text-slate-500">
          {[c.issuer, c.state].filter(Boolean).join(" · ") || "—"}
        </p>
      </Td>
      <Td className="font-mono text-xs">
        {reveal.data ? reveal.data.number : c.number_masked ?? "—"}
        {canEdit && c.number_masked && !reveal.data && (
          <button
            type="button"
            onClick={() => reveal.mutate(c.id)}
            className="ml-2 inline-flex align-middle text-slate-400 hover:text-slate-700"
            aria-label="Show full number (audited)"
            title="Show full number (audited)"
          >
            <Eye className="size-3.5" />
          </button>
        )}
      </Td>
      <Td>
        <p>{formatDate(c.expires_on)}</p>
        <SeverityBadge value={c.severity}>{daysLabel(c.days_remaining)}</SeverityBadge>
      </Td>
      <Td>
        <VerificationBadge value={c.verification_status} />
      </Td>
      <Td className="text-right">
        {canEdit && (
          <button
            type="button"
            className="rounded p-1 text-slate-400 hover:bg-red-50 hover:text-red-600"
            aria-label={`Delete ${CREDENTIAL_LABELS[c.kind]}`}
            onClick={() => {
              if (confirm(`Delete this ${CREDENTIAL_LABELS[c.kind]}?`)) remove.mutate(c.id);
            }}
          >
            <Trash2 className="size-4" />
          </button>
        )}
      </Td>
    </tr>
  );
}

function AddCredentialModal({ open, onClose, providerId }: { open: boolean; onClose: () => void; providerId: string }) {
  const add = useAddCredential(providerId);
  const empty = { kind: "state_license", issuer: "", number: "", state: "", issued_on: "", expires_on: "", notes: "" };
  const [form, setForm] = useState(empty);
  const set = (key: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) =>
    setForm({ ...form, [key]: e.target.value });

  async function submit(event: FormEvent) {
    event.preventDefault();
    await add.mutateAsync(Object.fromEntries(Object.entries(form).map(([k, v]) => [k, v.trim() || null])));
    setForm(empty);
    onClose();
  }

  return (
    <Modal
      open={open}
      onClose={onClose}
      title="Add credential"
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button type="submit" form="add-credential" loading={add.isPending}>Save</Button>
        </>
      }
    >
      <form id="add-credential" onSubmit={submit} className="grid grid-cols-2 gap-4">
        <div className="col-span-2">
          <Field label="Type">
            {(id) => (
              <Select id={id} value={form.kind} onChange={set("kind")}>
                {Object.entries(CREDENTIAL_LABELS).map(([value, label]) => (
                  <option key={value} value={value}>{label}</option>
                ))}
              </Select>
            )}
          </Field>
        </div>
        <Field label="Issuer">{(id) => <Input id={id} value={form.issuer} onChange={set("issuer")} />}</Field>
        <Field label="State">{(id) => <Input id={id} maxLength={2} value={form.state} onChange={set("state")} />}</Field>
        <Field label="Number" hint="Stored encrypted; shown masked">
          {(id) => <Input id={id} autoComplete="off" value={form.number} onChange={set("number")} />}
        </Field>
        <div />
        <Field label="Issued on">{(id) => <Input id={id} type="date" value={form.issued_on} onChange={set("issued_on")} />}</Field>
        <Field label="Expires on">{(id) => <Input id={id} type="date" value={form.expires_on} onChange={set("expires_on")} />}</Field>
        <div className="col-span-2">
          <Field label="Notes">{(id) => <Textarea id={id} rows={2} value={form.notes} onChange={set("notes")} />}</Field>
        </div>
        <div className="col-span-2">
          <ErrorNote error={add.error} />
        </div>
      </form>
    </Modal>
  );
}
