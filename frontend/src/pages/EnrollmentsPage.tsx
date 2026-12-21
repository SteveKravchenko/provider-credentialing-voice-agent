import { Building2, FileClock, Plus } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";

import { useCreateEnrollment, useCreatePayer, useEnrollments, usePayers, useProviderOptions } from "../api/hooks";
import { useAuth } from "../auth/AuthContext";
import { EnrollmentStatusBadge } from "../components/badges";
import {
  Badge,
  Button,
  Card,
  EmptyState,
  ErrorNote,
  Field,
  Input,
  Modal,
  PageHeader,
  Pager,
  Select,
  Spinner,
  Table,
  Td,
  Th,
} from "../components/ui";
import { formatDate, humanize, relativeTime } from "../lib/format";

const STATUSES = ["not_submitted", "submitted", "in_review", "pending_info", "approved", "denied", "withdrawn"];

export default function EnrollmentsPage() {
  const { canEdit } = useAuth();
  const [params, setParams] = useSearchParams();
  const [adding, setAdding] = useState(false);
  const [payersOpen, setPayersOpen] = useState(false);
  const view = params.get("view") ?? "open";
  const query = {
    status: params.get("status") ?? undefined,
    open_only: view === "open" ? true : undefined,
    due: view === "due" ? true : undefined,
    offset: Number(params.get("offset") ?? 0),
  };
  const enrollments = useEnrollments(query);
  const update = (key: string, value: string) => {
    const next = new URLSearchParams(params);
    if (value) next.set(key, value);
    else next.delete(key);
    if (key !== "offset") next.delete("offset");
    setParams(next, { replace: true });
  };

  return (
    <>
      <PageHeader
        title="Payer enrollments"
        description="Applications with each payer. Due applications get a status call from the agent."
        actions={
          <>
            <Button variant="secondary" onClick={() => setPayersOpen(true)}>
              <Building2 className="size-4" aria-hidden /> Payers
            </Button>
            {canEdit && (
              <Button onClick={() => setAdding(true)}>
                <Plus className="size-4" aria-hidden /> New application
              </Button>
            )}
          </>
        }
      />
      <Card padded={false}>
        <div className="flex flex-wrap items-center gap-3 border-b border-slate-100 p-4">
          <div className="inline-flex rounded-md border border-slate-300 p-0.5" role="tablist" aria-label="View">
            {[
              ["open", "Open"],
              ["due", "Due for a call"],
              ["all", "All"],
            ].map(([value, label]) => (
              <button
                key={value}
                role="tab"
                aria-selected={view === value}
                onClick={() => update("view", value === "open" ? "" : value!)}
                className={`rounded px-3 py-1.5 text-sm ${view === value ? "bg-brand-700 text-white" : "text-slate-600 hover:bg-slate-100"}`}
              >
                {label}
              </button>
            ))}
          </div>
          <Select aria-label="Status" className="w-44" value={query.status ?? ""} onChange={(e) => update("status", e.target.value)}>
            <option value="">Any status</option>
            {STATUSES.map((s) => (
              <option key={s} value={s}>{humanize(s)}</option>
            ))}
          </Select>
        </div>
        <ErrorNote error={enrollments.error} />
        {enrollments.isLoading ? (
          <Spinner />
        ) : !enrollments.data?.items.length ? (
          <EmptyState icon={<FileClock className="size-6" />} title="No applications here">
            {view === "due" ? "Nothing is due for a status call today." : "Create an application to start tracking it."}
          </EmptyState>
        ) : (
          <>
            <Table>
              <thead className="bg-slate-50">
                <tr>
                  <Th>Provider</Th>
                  <Th>Payer</Th>
                  <Th>Status</Th>
                  <Th>Submitted</Th>
                  <Th>In process</Th>
                  <Th>Last checked</Th>
                  <Th>Next call</Th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {enrollments.data.items.map((e) => (
                  <tr key={e.id} className="hover:bg-slate-50">
                    <Td>
                      <Link to={`/enrollments/${e.id}`} className="font-medium text-slate-900 hover:text-brand-700">
                        {e.provider_name}
                      </Link>
                      <p className="text-xs text-slate-500">{e.application_ref ? `Ref ${e.application_ref}` : humanize(e.kind)}</p>
                    </Td>
                    <Td>{e.payer_name}</Td>
                    <Td>
                      <EnrollmentStatusBadge value={e.status} />
                    </Td>
                    <Td>{formatDate(e.submitted_on)}</Td>
                    <Td>{e.days_in_process === null ? "—" : `${e.days_in_process} days`}</Td>
                    <Td>{e.last_status_check_at ? relativeTime(e.last_status_check_at) : "—"}</Td>
                    <Td>
                      {e.is_due ? <Badge tone="amber">Due now</Badge> : formatDate(e.next_follow_up_on)}
                    </Td>
                  </tr>
                ))}
              </tbody>
            </Table>
            <Pager
              offset={enrollments.data.offset}
              limit={enrollments.data.limit}
              total={enrollments.data.total}
              onChange={(offset) => update("offset", String(offset))}
            />
          </>
        )}
      </Card>
      <NewEnrollmentModal open={adding} onClose={() => setAdding(false)} />
      <PayersModal open={payersOpen} onClose={() => setPayersOpen(false)} />
    </>
  );
}

export function NewEnrollmentModal({
  open,
  onClose,
  providerId,
}: {
  open: boolean;
  onClose: () => void;
  providerId?: string;
}) {
  const navigate = useNavigate();
  const providers = useProviderOptions();
  const payers = usePayers();
  const create = useCreateEnrollment();
  const empty = {
    provider_id: providerId ?? "",
    payer_id: "",
    kind: "initial",
    status: "submitted",
    application_ref: "",
    submitted_on: new Date().toISOString().slice(0, 10),
  };
  const [form, setForm] = useState(empty);
  const set = (key: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) =>
    setForm({ ...form, [key]: e.target.value });

  async function submit(event: FormEvent) {
    event.preventDefault();
    const body = Object.fromEntries(Object.entries(form).map(([k, v]) => [k, v.trim() || null]));
    const enrollment = await create.mutateAsync(body);
    setForm(empty);
    onClose();
    navigate(`/enrollments/${enrollment.id}`);
  }

  return (
    <Modal
      open={open}
      onClose={onClose}
      title="New payer application"
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button type="submit" form="new-enrollment" loading={create.isPending}>Create</Button>
        </>
      }
    >
      <form id="new-enrollment" onSubmit={submit} className="grid grid-cols-2 gap-4">
        <div className="col-span-2">
          <Field label="Provider">
            {(id) => (
              <Select id={id} required value={form.provider_id} onChange={set("provider_id")} disabled={Boolean(providerId)}>
                <option value="">Choose a provider</option>
                {providers.data?.items.map((p) => (
                  <option key={p.id} value={p.id}>{p.display_name} · {p.npi}</option>
                ))}
              </Select>
            )}
          </Field>
        </div>
        <div className="col-span-2">
          <Field label="Payer" hint={payers.data?.length === 0 ? "Add a payer first from the Payers button." : undefined}>
            {(id) => (
              <Select id={id} required value={form.payer_id} onChange={set("payer_id")}>
                <option value="">Choose a payer</option>
                {payers.data?.map((p) => (
                  <option key={p.id} value={p.id}>{p.name}</option>
                ))}
              </Select>
            )}
          </Field>
        </div>
        <Field label="Type">
          {(id) => (
            <Select id={id} value={form.kind} onChange={set("kind")}>
              <option value="initial">Initial</option>
              <option value="recredentialing">Recredentialing</option>
              <option value="revalidation">Revalidation</option>
            </Select>
          )}
        </Field>
        <Field label="Status">
          {(id) => (
            <Select id={id} value={form.status} onChange={set("status")}>
              <option value="not_submitted">Not submitted</option>
              <option value="submitted">Submitted</option>
              <option value="in_review">In review</option>
            </Select>
          )}
        </Field>
        <Field label="Application reference">
          {(id) => <Input id={id} value={form.application_ref} onChange={set("application_ref")} />}
        </Field>
        <Field label="Submitted on">
          {(id) => <Input id={id} type="date" value={form.submitted_on} onChange={set("submitted_on")} />}
        </Field>
        <div className="col-span-2">
          <ErrorNote error={create.error} />
        </div>
      </form>
    </Modal>
  );
}

function PayersModal({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { canEdit } = useAuth();
  const payers = usePayers();
  const create = useCreatePayer();
  const empty = { name: "", payer_type: "commercial", phone: "", typical_turnaround_days: "90", portal_url: "" };
  const [form, setForm] = useState(empty);
  const set = (key: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) =>
    setForm({ ...form, [key]: e.target.value });

  async function submit(event: FormEvent) {
    event.preventDefault();
    await create.mutateAsync({
      name: form.name.trim(),
      payer_type: form.payer_type,
      phone: form.phone.trim() || null,
      portal_url: form.portal_url.trim() || null,
      typical_turnaround_days: form.typical_turnaround_days ? Number(form.typical_turnaround_days) : null,
    });
    setForm(empty);
  }

  return (
    <Modal open={open} onClose={onClose} title="Payers">
      {payers.isLoading ? (
        <Spinner />
      ) : !payers.data?.length ? (
        <p className="text-sm text-slate-500">No payers yet.</p>
      ) : (
        <ul className="divide-y divide-slate-100 rounded-md border border-slate-200">
          {payers.data.map((p) => (
            <li key={p.id} className="flex items-center justify-between gap-3 px-3 py-2.5 text-sm">
              <div>
                <p className="font-medium">{p.name}</p>
                <p className="text-xs text-slate-500">
                  {humanize(p.payer_type)} · {p.phone ?? "no phone"}
                  {p.typical_turnaround_days ? ` · ~${p.typical_turnaround_days} days` : ""}
                </p>
              </div>
            </li>
          ))}
        </ul>
      )}
      {canEdit && (
        <form onSubmit={submit} className="mt-5 grid grid-cols-2 gap-3 border-t border-slate-100 pt-4">
          <p className="col-span-2 text-sm font-medium">Add a payer</p>
          <Field label="Name">{(id) => <Input id={id} required value={form.name} onChange={set("name")} />}</Field>
          <Field label="Type">
            {(id) => (
              <Select id={id} value={form.payer_type} onChange={set("payer_type")}>
                <option value="commercial">Commercial</option>
                <option value="medicare">Medicare</option>
                <option value="medicare_advantage">Medicare Advantage</option>
                <option value="medicaid">Medicaid</option>
              </Select>
            )}
          </Field>
          <Field label="Provider services phone">
            {(id) => <Input id={id} type="tel" placeholder="+1 800 555 0101" value={form.phone} onChange={set("phone")} />}
          </Field>
          <Field label="Typical turnaround (days)">
            {(id) => <Input id={id} type="number" min={1} value={form.typical_turnaround_days} onChange={set("typical_turnaround_days")} />}
          </Field>
          <div className="col-span-2">
            <Field label="Provider portal URL">
              {(id) => <Input id={id} type="url" value={form.portal_url} onChange={set("portal_url")} />}
            </Field>
          </div>
          <div className="col-span-2 flex items-center justify-between gap-3">
            <ErrorNote error={create.error} />
            <Button type="submit" loading={create.isPending} className="ml-auto">Add payer</Button>
          </div>
        </form>
      )}
    </Modal>
  );
}
