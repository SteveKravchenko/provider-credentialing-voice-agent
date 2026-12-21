import { UserPlus } from "lucide-react";
import { useState, type FormEvent } from "react";

import {
  useCreateUser,
  useExclusionList,
  useOrganization,
  useUpdateOrganization,
  useUpdateUser,
  useUsers,
} from "../api/hooks";
import type { Organization } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { Badge, Button, Card, ErrorNote, Field, Input, Modal, PageHeader, Select, Spinner, Table, Td, Th } from "../components/ui";
import { formatDateTime, humanize, relativeTime } from "../lib/format";

function OrganizationForm({ org }: { org: Organization }) {
  const { isAdmin } = useAuth();
  const update = useUpdateOrganization();
  const [saved, setSaved] = useState(false);
  const [form, setForm] = useState({
    name: org.name,
    tax_id: "",
    callback_phone: org.callback_phone ?? "",
    caller_name: org.settings.caller_name,
    auto_apply_confidence: String(Math.round(org.settings.auto_apply_confidence * 100)),
    followup_interval_days: String(org.settings.followup_interval_days),
    transcript_retention_days: String(org.settings.transcript_retention_days),
  });
  const set = (key: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement>) => {
    setSaved(false);
    setForm({ ...form, [key]: e.target.value });
  };

  async function submit(event: FormEvent) {
    event.preventDefault();
    await update.mutateAsync({
      name: form.name.trim(),
      tax_id: form.tax_id.trim() || undefined,
      callback_phone: form.callback_phone.trim() || null,
      settings: {
        caller_name: form.caller_name.trim(),
        auto_apply_confidence: Number(form.auto_apply_confidence) / 100,
        followup_interval_days: Number(form.followup_interval_days),
        transcript_retention_days: Number(form.transcript_retention_days),
      },
    });
    setForm({ ...form, tax_id: "" });
    setSaved(true);
  }

  return (
    <form onSubmit={submit}>
      <fieldset disabled={!isAdmin} className="grid gap-4 sm:grid-cols-2">
        <Field label="Organization name">{(id) => <Input id={id} required value={form.name} onChange={set("name")} />}</Field>
        <Field label="Group tax ID (TIN)" hint={org.tax_id_masked ? `On file: ${org.tax_id_masked}. Enter a new one to replace it.` : "Used when a payer asks for it. Stored encrypted."}>
          {(id) => <Input id={id} placeholder="12-3456789" autoComplete="off" value={form.tax_id} onChange={set("tax_id")} />}
        </Field>
        <Field label="Callback phone" hint="Given to payer representatives who ask for a callback number">
          {(id) => <Input id={id} type="tel" value={form.callback_phone} onChange={set("callback_phone")} />}
        </Field>
        <Field label="Agent introduces itself as">
          {(id) => <Input id={id} required minLength={2} value={form.caller_name} onChange={set("caller_name")} />}
        </Field>
        <Field label="Apply call results automatically above (%)" hint="Adverse results always go to the review queue">
          {(id) => <Input id={id} type="number" min={50} max={100} required value={form.auto_apply_confidence} onChange={set("auto_apply_confidence")} />}
        </Field>
        <Field label="Days between status calls">
          {(id) => <Input id={id} type="number" min={1} max={90} required value={form.followup_interval_days} onChange={set("followup_interval_days")} />}
        </Field>
        <Field label="Keep call transcripts for (days)">
          {(id) => <Input id={id} type="number" min={30} max={3650} required value={form.transcript_retention_days} onChange={set("transcript_retention_days")} />}
        </Field>
      </fieldset>
      <div className="mt-4 flex items-center gap-3">
        {isAdmin && <Button type="submit" loading={update.isPending}>Save settings</Button>}
        {saved && <span className="text-sm text-emerald-700">Saved</span>}
        <ErrorNote error={update.error} />
      </div>
    </form>
  );
}

function Users() {
  const { isAdmin, user: me } = useAuth();
  const users = useUsers();
  const update = useUpdateUser();
  const [adding, setAdding] = useState(false);
  return (
    <Card
      title="Team"
      padded={false}
      action={
        isAdmin && (
          <Button variant="secondary" onClick={() => setAdding(true)}>
            <UserPlus className="size-4" aria-hidden /> Add user
          </Button>
        )
      }
    >
      <ErrorNote error={users.error ?? update.error} />
      {users.isLoading ? (
        <Spinner />
      ) : (
        <Table>
          <thead className="bg-slate-50">
            <tr>
              <Th>Name</Th>
              <Th>Role</Th>
              <Th>Last sign-in</Th>
              <Th>Access</Th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {users.data?.map((u) => (
              <tr key={u.id}>
                <Td>
                  <p className="font-medium text-slate-900">{u.full_name}</p>
                  <p className="text-xs text-slate-500">{u.email}</p>
                </Td>
                <Td>
                  {isAdmin && u.id !== me?.id ? (
                    <Select className="w-36" aria-label={`Role for ${u.full_name}`} value={u.role} onChange={(e) => update.mutate({ id: u.id, role: e.target.value })}>
                      <option value="admin">Admin</option>
                      <option value="specialist">Specialist</option>
                      <option value="viewer">Viewer</option>
                    </Select>
                  ) : (
                    humanize(u.role)
                  )}
                </Td>
                <Td>{u.last_login_at ? relativeTime(u.last_login_at) : "Never"}</Td>
                <Td>
                  {isAdmin && u.id !== me?.id ? (
                    <Button variant="ghost" onClick={() => update.mutate({ id: u.id, is_active: !u.is_active })}>
                      {u.is_active ? "Deactivate" : "Reactivate"}
                    </Button>
                  ) : (
                    <Badge tone={u.is_active ? "green" : "gray"}>{u.is_active ? "Active" : "Inactive"}</Badge>
                  )}
                </Td>
              </tr>
            ))}
          </tbody>
        </Table>
      )}
      <AddUserModal open={adding} onClose={() => setAdding(false)} />
    </Card>
  );
}

function AddUserModal({ open, onClose }: { open: boolean; onClose: () => void }) {
  const create = useCreateUser();
  const empty = { full_name: "", email: "", role: "specialist", password: "" };
  const [form, setForm] = useState(empty);
  const set = (key: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) =>
    setForm({ ...form, [key]: e.target.value });
  async function submit(event: FormEvent) {
    event.preventDefault();
    await create.mutateAsync(form);
    setForm(empty);
    onClose();
  }
  return (
    <Modal
      open={open}
      onClose={onClose}
      title="Add user"
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button type="submit" form="add-user" loading={create.isPending}>Add user</Button>
        </>
      }
    >
      <form id="add-user" onSubmit={submit} className="space-y-4">
        <Field label="Name">{(id) => <Input id={id} required value={form.full_name} onChange={set("full_name")} />}</Field>
        <Field label="Email">{(id) => <Input id={id} type="email" required value={form.email} onChange={set("email")} />}</Field>
        <Field label="Role" hint="Specialists can edit and decide reviews; viewers can only read">
          {(id) => (
            <Select id={id} value={form.role} onChange={set("role")}>
              <option value="specialist">Specialist</option>
              <option value="viewer">Viewer</option>
              <option value="admin">Admin</option>
            </Select>
          )}
        </Field>
        <Field label="Temporary password" hint="At least 10 characters, mixing letters and numbers">
          {(id) => <Input id={id} type="password" required minLength={10} autoComplete="new-password" value={form.password} onChange={set("password")} />}
        </Field>
        <ErrorNote error={create.error} />
      </form>
    </Modal>
  );
}

export default function SettingsPage() {
  const org = useOrganization();
  const oig = useExclusionList();
  return (
    <>
      <PageHeader title="Settings" description="Organization details, agent behaviour and your team." />
      <div className="space-y-6">
        <Card title="Organization and agent">
          {org.data ? <OrganizationForm key={org.data.id} org={org.data} /> : org.isLoading ? <Spinner /> : <ErrorNote error={org.error} />}
        </Card>
        <Users />
        <Card title="Data sources">
          <p className="text-sm text-slate-600">
            OIG exclusion list (LEIE):{" "}
            {oig.data?.imported ? (
              <>
                {oig.data.rows.toLocaleString()} records from {oig.data.source}, imported {formatDateTime(oig.data.imported_at)}.
                It refreshes weekly.
              </>
            ) : (
              "not imported yet. It downloads on the weekly refresh, or run python -m app.cli import-leie."
            )}
          </p>
          <p className="mt-2 text-sm text-slate-600">
            NPPES is queried live for each verification. State boards without a public API are marked for a manual check with a
            link to the board's lookup page.
          </p>
        </Card>
      </div>
    </>
  );
}
