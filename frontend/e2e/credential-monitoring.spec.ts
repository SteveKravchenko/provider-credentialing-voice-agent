import { expect, test } from "@playwright/test";

import { addProvider, isoDay, PASSWORD, signUp } from "./helpers";

test("an expired licence pauses the monitor until a reviewer flags the provider", async ({ page }) => {
  const email = await signUp(page);
  await addProvider(page, { first: "Maria", last: "Lopez", npi: "1003000001" });

  await page.getByRole("button", { name: "Add", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "Add credential" });
  await dialog.getByLabel("Issuer").fill("Texas Medical Board");
  await dialog.getByLabel("State").fill("TX");
  await dialog.getByLabel("Number").fill("Q48213");
  await dialog.getByLabel("Expires on").fill(isoDay(-5));
  await dialog.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("Expired 5 d ago")).toBeVisible();
  await expect(page.getByText(/^•+8213$/)).toBeVisible();

  await page.getByRole("link", { name: "Workflows", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Credential monitoring" })).toBeVisible();
  await page.getByRole("button", { name: "Run now" }).click();
  await expect(page.getByText(/Paused for \d+ review/)).toBeVisible();

  await page.getByRole("link", { name: /Review queue/ }).click();
  await expect(page.getByText(/state licence \(TX\) expired 5 days ago/)).toBeVisible();
  const approve = page.getByRole("button", { name: "Approve and flag the provider" });
  // the expired date and the state board's own record each raise a critical alert
  await expect(approve).toHaveCount(2);
  await approve.first().click();
  await expect(approve).toHaveCount(1);
  await approve.first().click();
  await expect(page.getByText("All caught up")).toBeVisible();

  await page.getByRole("link", { name: "Workflows", exact: true }).click();
  await expect(page.getByText("Run result")).toBeVisible();
  await expect(page.getByText("Providers flagged")).toBeVisible();

  await page.getByRole("link", { name: "Providers", exact: true }).click();
  await expect(page.getByRole("row", { name: /Maria Lopez/ }).getByText("Flagged")).toBeVisible();

  // sign out, then back in
  await page.getByRole("button", { name: "Sign out" }).click();
  await page.goto("/login");
  await page.getByLabel("Work email").fill(email);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  // signing in again returns to the page the user left, with their data intact
  await expect(page.getByRole("heading", { name: "Providers", level: 1 })).toBeVisible();
  await expect(page.getByRole("row", { name: /Maria Lopez/ }).getByText("Flagged")).toBeVisible();
});
