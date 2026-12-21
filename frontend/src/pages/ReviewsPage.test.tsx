import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { tokenStore } from "../api/client";
import { mockApi, ORG, renderApp, USER } from "../test/utils";
import ReviewsPage from "./ReviewsPage";

afterEach(() => vi.unstubAllGlobals());

const TASK = {
  id: "t1",
  run_id: "r1",
  kind: "call_result",
  severity: "critical",
  title: "Lone Star Health Plan: denied for Maria Lopez, MD",
  detail: "Payer reports the application was denied. Needs review because the payer reported denied.",
  entity_type: "call",
  entity_id: "c1",
  payload: { proposed_status: "denied", outcome: { status: "denied" } },
  status: "open",
  decided_by: null,
  decided_at: null,
  reason: null,
  created_at: "2026-12-21T10:00:00Z",
};

describe("ReviewsPage", () => {
  it("requires a reason before rejecting", async () => {
    tokenStore.set("tok");
    const calls = mockApi({
      "GET /api/auth/me": { user: USER, organization: ORG },
      "GET /api/reviews": { items: [TASK], total: 1, limit: 100, offset: 0 },
      "POST /api/reviews/t1/decision": { ...TASK, status: "rejected" },
    });
    renderApp(<ReviewsPage />);
    expect(await screen.findByText(TASK.title)).toBeInTheDocument();
    await waitFor(() => expect(screen.getByRole("button", { name: "Reject" })).toBeEnabled());
    await userEvent.click(screen.getByRole("button", { name: "Reject" }));
    const confirm = screen.getByRole("button", { name: "Reject" });
    expect(confirm).toBeDisabled();
    await userEvent.type(screen.getByLabelText("Reason for rejecting"), "Wrong provider on the call");
    await userEvent.click(confirm);
    await waitFor(() => expect(calls.some((c) => c.method === "POST")).toBe(true));
    expect(calls.find((c) => c.method === "POST")?.body).toEqual({
      decision: "reject",
      reason: "Wrong provider on the call",
    });
  });
});
