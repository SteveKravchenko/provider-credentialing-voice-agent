import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { tokenStore } from "../api/client";
import { mockApi, ORG, renderApp, USER } from "../test/utils";
import { LoginPage } from "./AuthPages";

afterEach(() => vi.unstubAllGlobals());

describe("LoginPage", () => {
  it("signs in and stores the token", async () => {
    const calls = mockApi({
      "POST /api/auth/login": { access_token: "tok-1", expires_at: "2026-12-22T00:00:00Z", user: USER, organization: ORG },
    });
    renderApp(<LoginPage />, { path: "/login", route: "/login" });
    await userEvent.type(screen.getByLabelText("Work email"), "ada@acmebilling.com");
    await userEvent.type(screen.getByLabelText("Password"), "Sup3r-secret-pw");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    await waitFor(() => expect(screen.getByText("Navigated away")).toBeInTheDocument());
    expect(tokenStore.get()).toBe("tok-1");
    expect(calls[0]?.body).toEqual({ email: "ada@acmebilling.com", password: "Sup3r-secret-pw" });
  });

  it("shows the server's error", async () => {
    mockApi({
      "POST /api/auth/login": () => new Response(JSON.stringify({ detail: "Incorrect email or password" }), { status: 401 }),
    });
    renderApp(<LoginPage />, { path: "/login", route: "/login" });
    await userEvent.type(screen.getByLabelText("Work email"), "ada@acmebilling.com");
    await userEvent.type(screen.getByLabelText("Password"), "wrong-password-1");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Incorrect email or password");
    expect(tokenStore.get()).toBeNull();
  });
});
