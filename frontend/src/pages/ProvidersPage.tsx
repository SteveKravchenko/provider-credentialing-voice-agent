import { Plus, Search, Stethoscope } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";

import { useCreateProvider, useProviders } from "../api/hooks";
import { ProviderStatusBadge, SeverityBadge } from "../components/badges";
import { useAuth } from "../auth/AuthContext";
import {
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
import { formatDate } from "../lib/format";

export default function ProvidersPage() {
  const { canEdit } = useAuth();
  const [params, setParams] = useSearchParams();
  const [search, setSearch] = useState(params.get("search") ?? "");
  const [adding, setAdding] = useState(false);
  const query = {
    search: params.get("search") ?? undefined,
    status: params.get("status") ?? undefined,
    severity: params.get("severity") ?? undefined,
    offset: Number(params.get("offset") ?? 0),
  };
  const providers = useProviders(query);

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
        title="Providers"
        description="Clinicians you credential, with their worst open issue."
        actions={
          canEdit && (
            <Button onClick={() => setAdding(true)}>
              <Plus className="size-4" aria-hidden /> Add provider
            </Button>
          )
        }
      />
      <Card padded={false}>
        <form
          className="flex flex-wrap gap-3 border-b border-slate-100 p-4"
          onSubmit={(e) => {
            e.preventDefault();
            update("search", search.trim());
          }}
        >
          <div className="relative min-w-60 flex-1">
            <Search className="pointer-events-none absolute top-2.5 left-3 size-4 text-slate-400" aria-hidden />
            <Input
              aria-label="Search providers"
              placeholder="Search by name or NPI"
              className="pl-9"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
          </div>
          <Select aria-label="Status" className="w-40" value={query.status ?? ""} onChange={(e) => update("status", e.target.value)}>
            <option value="">All statuses</option>
            <option value="active">Active</option>
            <option value="onboarding">Onboarding</option>
            <option value="flagged">Flagged</option>
            <option value="inactive">Inactive</option>
          </Select>
          <Select aria-label="Severity" className="w-44" value={query.severity ?? ""} onChange={(e) => update("severity", e.target.value)}>
            <option value="">Any severity</option>
            <option value="critical">Critical issues</option>
            <option value="warning">Warnings</option>
            <option value="notice">Notices</option>
          </Select>
        </form>
        <ErrorNote error={providers.error} />
        {providers.isLoading ? (
          <Spinner />
        ) : !providers.data?.items.length ? (
          <EmptyState icon={<Stethoscope className="size-6" />} title="No providers found">
            {query.search || query.status || query.severity
              ? "Try clearing the filters."
              : "Add your first provider to start tracking credentials."}
          </EmptyState>
        ) : (
          <>
            <Table>
              <thead className="bg-slate-50">
                <tr>
                  <Th>Provider</Th>
                  <Th>NPI</Th>
                  <Th>Specialty</Th>
                  <Th>Status</Th>
                  <Th>Worst issue</Th>
                  <Th>Next expiry</Th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {providers.data.items.map((p) => (
                  <tr key={p.id} className="hover:bg-slate-50">
                    <Td>
                      <Link to={`/providers/${p.id}`} className="font-medium text-slate-900 hover:text-brand-700">
                        {p.display_name}
                      </Link>
                      <p className="text-xs text-slate-500">{p.credential_count} credentials</p>
                    </Td>
                    <Td className="font-mono text-xs">{p.npi}</Td>
                    <Td>
                      {p.specialty ?? "—"}
                      {p.primary_state && <span className="text-slate-400"> · {p.primary_state}</span>}
                    </Td>
                    <Td>
                      <ProviderStatusBadge value={p.status} />
                    </Td>
                    <Td>
                      <SeverityBadge value={p.worst_severity} />
                    </Td>
                    <Td>{formatDate(p.next_expiry)}</Td>
                  </tr>
                ))}
              </tbody>
            </Table>
            <Pager
              offset={providers.data.offset}
              limit={providers.data.limit}
              total={providers.data.total}
              onChange={(offset) => update("offset", String(offset))}
            />
          </>
        )}
      </Card>
      <AddProviderModal open={adding} onClose={() => setAdding(false)} />
    </>
  );
}

function AddProviderModal({ open, onClose }: { open: boolean; onClose: () => void }) {
  const create = useCreateProvider();
  const navigate = useNavigate();
  const empty = { first_name: "", last_name: "", degree: "", npi: "", specialty: "", primary_state: "", status: "onboarding" };
  const [form, setForm] = useState(empty);
  const set = (key: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) =>
    setForm({ ...form, [key]: e.target.value });

  async function submit(event: FormEvent) {
    event.preventDefault();
    const body = Object.fromEntries(Object.entries(form).map(([k, v]) => [k, v.trim() || null]));
    const provider = await create.mutateAsync(body);
    setForm(empty);
    onClose();
    navigate(`/providers/${provider.id}`);
  }

  return (
    <Modal
      open={open}
      onClose={onClose}
      title="Add provider"
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button type="submit" form="add-provider" loading={create.isPending}>Add provider</Button>
        </>
      }
    >
      <form id="add-provider" onSubmit={submit} className="grid grid-cols-2 gap-4">
        <Field label="First name">{(id) => <Input id={id} required value={form.first_name} onChange={set("first_name")} />}</Field>
        <Field label="Last name">{(id) => <Input id={id} required value={form.last_name} onChange={set("last_name")} />}</Field>
        <Field label="NPI" hint="10 digits; checked with the Luhn check digit">
          {(id) => <Input id={id} required inputMode="numeric" pattern="\d{10}" value={form.npi} onChange={set("npi")} />}
        </Field>
        <Field label="Degree">{(id) => <Input id={id} placeholder="MD, DO, NP…" value={form.degree} onChange={set("degree")} />}</Field>
        <Field label="Specialty">{(id) => <Input id={id} value={form.specialty} onChange={set("specialty")} />}</Field>
        <Field label="Primary state">
          {(id) => <Input id={id} maxLength={2} placeholder="TX" value={form.primary_state} onChange={set("primary_state")} />}
        </Field>
        <Field label="Status">
          {(id) => (
            <Select id={id} value={form.status} onChange={set("status")}>
              <option value="onboarding">Onboarding</option>
              <option value="active">Active</option>
            </Select>
          )}
        </Field>
        <div className="col-span-2">
          <ErrorNote error={create.error} />
        </div>
      </form>
    </Modal>
  );
}
