import { clsx } from "clsx";
import {
  ClipboardCheck,
  FileClock,
  LayoutDashboard,
  LogOut,
  Menu,
  PhoneCall,
  ScrollText,
  Settings,
  Stethoscope,
  Workflow,
  X,
} from "lucide-react";
import { useState } from "react";
import { NavLink, Outlet } from "react-router";

import { useDashboard } from "../api/hooks";
import { useAuth } from "../auth/AuthContext";

const NAV = [
  { to: "/", label: "Dashboard", icon: LayoutDashboard, end: true },
  { to: "/providers", label: "Providers", icon: Stethoscope },
  { to: "/enrollments", label: "Enrollments", icon: FileClock },
  { to: "/calls", label: "Calls", icon: PhoneCall },
  { to: "/workflows", label: "Workflows", icon: Workflow },
  { to: "/reviews", label: "Review queue", icon: ClipboardCheck, badge: "reviews" },
  { to: "/audit", label: "Audit log", icon: ScrollText },
  { to: "/settings", label: "Settings", icon: Settings },
] as const;

export function Logo() {
  return (
    <div className="flex items-center gap-2">
      <img src="/favicon.svg" alt="" className="size-7" />
      <span className="text-base font-semibold tracking-tight">CredVoice</span>
    </div>
  );
}

function Sidebar({ onNavigate }: { onNavigate?: () => void }) {
  const { user, organization, logout } = useAuth();
  const dashboard = useDashboard();
  const openReviews = dashboard.data?.open_reviews ?? 0;
  return (
    <div className="flex h-full flex-col">
      <div className="px-5 py-5">
        <Logo />
        <p className="mt-1 truncate text-xs text-slate-500">{organization?.name}</p>
      </div>
      <nav className="flex-1 space-y-0.5 px-3" aria-label="Main">
        {NAV.map((item) => (
          <NavLink
            key={item.to}
            to={item.to}
            end={"end" in item}
            onClick={onNavigate}
            className={({ isActive }) =>
              clsx(
                "flex items-center gap-3 rounded-md px-3 py-2 text-sm font-medium",
                isActive
                  ? "bg-brand-50 text-brand-800"
                  : "text-slate-600 hover:bg-slate-100 hover:text-slate-900",
              )
            }
          >
            <item.icon className="size-4" aria-hidden />
            <span className="flex-1">{item.label}</span>
            {"badge" in item && openReviews > 0 && (
              <span className="rounded-full bg-amber-500 px-1.5 text-xs font-semibold text-white tabular-nums">
                {openReviews}
              </span>
            )}
          </NavLink>
        ))}
      </nav>
      <div className="border-t border-slate-200 px-5 py-4">
        <p className="truncate text-sm font-medium">{user?.full_name}</p>
        <p className="truncate text-xs text-slate-500">
          {user?.email} · {user?.role}
        </p>
        <button
          type="button"
          onClick={logout}
          className="mt-3 inline-flex items-center gap-2 text-sm text-slate-600 hover:text-slate-900"
        >
          <LogOut className="size-4" aria-hidden /> Sign out
        </button>
      </div>
    </div>
  );
}

export function Layout() {
  const [open, setOpen] = useState(false);
  return (
    <div className="min-h-screen lg:flex">
      <aside className="hidden w-64 shrink-0 border-r border-slate-200 bg-white lg:fixed lg:inset-y-0 lg:block">
        <Sidebar />
      </aside>
      <div className="flex items-center justify-between border-b border-slate-200 bg-white px-4 py-3 lg:hidden">
        <Logo />
        <button type="button" aria-label="Open menu" onClick={() => setOpen(true)} className="rounded p-1.5 hover:bg-slate-100">
          <Menu className="size-5" />
        </button>
      </div>
      {open && (
        <div className="fixed inset-0 z-40 lg:hidden">
          <div className="absolute inset-0 bg-slate-900/40" onClick={() => setOpen(false)} />
          <aside className="absolute inset-y-0 left-0 w-72 bg-white shadow-xl">
            <button type="button" aria-label="Close menu" onClick={() => setOpen(false)} className="absolute top-4 right-3 rounded p-1.5 hover:bg-slate-100">
              <X className="size-5" />
            </button>
            <Sidebar onNavigate={() => setOpen(false)} />
          </aside>
        </div>
      )}
      <main className="min-w-0 flex-1 lg:pl-64">
        <div className="mx-auto max-w-7xl px-4 py-6 sm:px-6 lg:px-8 lg:py-8">
          <Outlet />
        </div>
      </main>
    </div>
  );
}
