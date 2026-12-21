import { useQueryClient } from "@tanstack/react-query";
import { createContext, use, useCallback, useEffect, useMemo, useState, type ReactNode } from "react";

import { api, setUnauthorizedHandler, tokenStore } from "../api/client";
import type { Organization, Session, User } from "../api/types";

interface AuthState {
  user: User | null;
  organization: Organization | null;
  loading: boolean;
  login: (email: string, password: string) => Promise<void>;
  signup: (body: {
    organization_name: string;
    full_name: string;
    email: string;
    password: string;
  }) => Promise<void>;
  logout: () => void;
  canEdit: boolean;
  isAdmin: boolean;
}

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const [user, setUser] = useState<User | null>(null);
  const [organization, setOrganization] = useState<Organization | null>(null);
  const [loading, setLoading] = useState(() => tokenStore.get() !== null);

  const logout = useCallback(() => {
    tokenStore.clear();
    setUser(null);
    setOrganization(null);
    queryClient.clear();
  }, [queryClient]);

  useEffect(() => {
    setUnauthorizedHandler(logout);
    return () => setUnauthorizedHandler(null);
  }, [logout]);

  useEffect(() => {
    if (!tokenStore.get()) return;
    api<{ user: User; organization: Organization }>("/api/auth/me")
      .then((me) => {
        setUser(me.user);
        setOrganization(me.organization);
      })
      .catch(() => tokenStore.clear())
      .finally(() => setLoading(false));
  }, []);

  const accept = useCallback((session: Session) => {
    tokenStore.set(session.access_token);
    setUser(session.user);
    setOrganization(session.organization);
  }, []);

  const value = useMemo<AuthState>(
    () => ({
      user,
      organization,
      loading,
      login: async (email, password) =>
        accept(await api<Session>("/api/auth/login", { method: "POST", body: { email, password } })),
      signup: async (body) =>
        accept(await api<Session>("/api/auth/signup", { method: "POST", body })),
      logout,
      canEdit: user?.role === "admin" || user?.role === "specialist",
      isAdmin: user?.role === "admin",
    }),
    [user, organization, loading, accept, logout],
  );

  return <AuthContext value={value}>{children}</AuthContext>;
}

export function useAuth(): AuthState {
  const context = use(AuthContext);
  if (!context) throw new Error("useAuth must be used inside AuthProvider");
  return context;
}
