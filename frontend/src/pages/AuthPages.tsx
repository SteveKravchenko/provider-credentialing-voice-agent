import { useState, type FormEvent, type ReactNode } from "react";
import { Link, Navigate, useLocation, useNavigate } from "react-router";

import { useAuth } from "../auth/AuthContext";
import { Logo } from "../components/Layout";
import { Button, ErrorNote, Field, Input } from "../components/ui";

function AuthShell({ title, children, footer }: { title: string; children: ReactNode; footer: ReactNode }) {
  return (
    <div className="flex min-h-screen">
      <div className="hidden flex-1 flex-col justify-between bg-brand-900 p-12 text-brand-50 lg:flex">
        <div className="[&_span]:text-white">
          <Logo />
        </div>
        <div className="max-w-md">
          <p className="text-3xl font-semibold leading-snug text-white">
            Credentialing that keeps itself current, and calls the payer so your team doesn't have to.
          </p>
          <ul className="mt-6 space-y-2 text-sm text-brand-100">
            <li>• Primary-source checks against NPPES, the OIG exclusion list and state boards</li>
            <li>• Expiry tracking with a daily monitoring agent</li>
            <li>• A voice agent that waits on hold and asks for your application status</li>
            <li>• A person approves anything adverse before it changes a record</li>
          </ul>
        </div>
        <p className="text-xs text-brand-100/70">© 2026 CredVoice</p>
      </div>
      <div className="flex flex-1 items-center justify-center px-6 py-12">
        <div className="w-full max-w-sm">
          <div className="mb-8 lg:hidden">
            <Logo />
          </div>
          <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
          <div className="mt-6">{children}</div>
          <p className="mt-6 text-sm text-slate-500">{footer}</p>
        </div>
      </div>
    </div>
  );
}

export function LoginPage() {
  const { login, user } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const from = (location.state as { from?: string } | null)?.from ?? "/";

  if (user) return <Navigate to={from} replace />;

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await login(email, password);
      navigate(from, { replace: true });
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  return (
    <AuthShell
      title="Sign in"
      footer={
        <>
          New to CredVoice?{" "}
          <Link to="/signup" className="font-medium text-brand-700 hover:underline">
            Create an organization
          </Link>
        </>
      }
    >
      <form onSubmit={submit} className="space-y-4">
        <Field label="Work email">
          {(id) => (
            <Input id={id} type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
          )}
        </Field>
        <Field label="Password">
          {(id) => (
            <Input id={id} type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
          )}
        </Field>
        <ErrorNote error={error} />
        <Button type="submit" loading={busy} className="w-full">
          Sign in
        </Button>
      </form>
    </AuthShell>
  );
}

export function SignupPage() {
  const { signup, user } = useAuth();
  const navigate = useNavigate();
  const [form, setForm] = useState({ organization_name: "", full_name: "", email: "", password: "" });
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  if (user) return <Navigate to="/" replace />;
  const set = (key: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement>) =>
    setForm({ ...form, [key]: e.target.value });

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await signup(form);
      navigate("/", { replace: true });
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  return (
    <AuthShell
      title="Create your organization"
      footer={
        <>
          Already have an account?{" "}
          <Link to="/login" className="font-medium text-brand-700 hover:underline">
            Sign in
          </Link>
        </>
      }
    >
      <form onSubmit={submit} className="space-y-4">
        <Field label="Organization name">
          {(id) => <Input id={id} required value={form.organization_name} onChange={set("organization_name")} />}
        </Field>
        <Field label="Your name">
          {(id) => <Input id={id} required autoComplete="name" value={form.full_name} onChange={set("full_name")} />}
        </Field>
        <Field label="Work email">
          {(id) => <Input id={id} type="email" required autoComplete="email" value={form.email} onChange={set("email")} />}
        </Field>
        <Field label="Password" hint="At least 10 characters, mixing letters and numbers">
          {(id) => (
            <Input id={id} type="password" required minLength={10} autoComplete="new-password" value={form.password} onChange={set("password")} />
          )}
        </Field>
        <ErrorNote error={error} />
        <Button type="submit" loading={busy} className="w-full">
          Create organization
        </Button>
      </form>
    </AuthShell>
  );
}
