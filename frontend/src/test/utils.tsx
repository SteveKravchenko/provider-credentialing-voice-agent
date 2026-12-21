import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter, Route, Routes } from "react-router";
import { vi } from "vitest";

import { AuthProvider } from "../auth/AuthContext";

type Handler = (init: RequestInit & { url: string }) => unknown;

/** Replace fetch with a router of "METHOD /path" handlers that return JSON. */
export function mockApi(routes: Record<string, Handler | unknown>) {
  const calls: { method: string; url: string; body: unknown }[] = [];
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init: RequestInit = {}) => {
    const url = String(input);
    const method = init.method ?? "GET";
    const body = init.body ? JSON.parse(String(init.body)) : undefined;
    calls.push({ method, url, body });
    const key = `${method} ${url.split("?")[0]}`;
    if (!(key in routes)) return new Response(JSON.stringify({ detail: `No mock for ${key}` }), { status: 404 });
    const route = routes[key];
    const result = typeof route === "function" ? (route as Handler)({ ...init, url }) : route;
    if (result instanceof Response) return result;
    return new Response(JSON.stringify(result ?? null), { status: 200, headers: { "Content-Type": "application/json" } });
  });
  vi.stubGlobal("fetch", fetchMock);
  return calls;
}

export function renderApp(ui: ReactNode, { path = "/", route = "/" }: { path?: string; route?: string } = {}) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[route]}>
        <AuthProvider>
          <Routes>
            <Route path={path} element={ui} />
            <Route path="*" element={<p>Navigated away</p>} />
          </Routes>
        </AuthProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

export const USER = {
  id: "u1",
  email: "ada@acmebilling.com",
  full_name: "Ada Admin",
  role: "admin",
  is_active: true,
  last_login_at: null,
  created_at: "2026-12-01T10:00:00Z",
};
export const ORG = {
  id: "o1",
  name: "Acme Billing",
  slug: "acme-billing",
  tax_id_masked: null,
  callback_phone: null,
  settings: { auto_apply_confidence: 0.8, followup_interval_days: 14, transcript_retention_days: 365, caller_name: "CredVoice assistant" },
};
