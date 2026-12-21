import { expect, test } from "@playwright/test";

import { addProvider, isoDay, signUp } from "./helpers";

test("the voice agent calls the payer and records the approval", async ({ page }) => {
  await signUp(page, "Riverbend Pediatrics");
  await addProvider(page, { first: "Maria", last: "Lopez", npi: "1003000001" });

  await page.getByRole("link", { name: "Enrollments", exact: true }).click();
  await page.getByRole("button", { name: "Payers" }).click();
  const payers = page.getByRole("dialog", { name: "Payers" });
  await payers.getByLabel("Name").fill("Lone Star Health Plan");
  await payers.getByLabel("Provider services phone").fill("+1 800 555 0101");
  await payers.getByRole("button", { name: "Add payer" }).click();
  await expect(payers.getByText("Lone Star Health Plan")).toBeVisible();
  await payers.getByRole("button", { name: "Close" }).click();

  await page.getByRole("button", { name: "New application" }).click();
  const form = page.getByRole("dialog", { name: "New payer application" });
  await form.getByLabel("Provider").selectOption({ label: "Maria Lopez, MD · 1003000001" });
  await form.getByLabel("Payer").selectOption({ label: "Lone Star Health Plan" });
  await form.getByLabel("Application reference").fill("APP-1001");
  await form.getByLabel("Submitted on").fill(isoDay(-60));
  await form.getByRole("button", { name: "Create" }).click();
  await expect(page.getByRole("heading", { name: /Lone Star Health Plan/ })).toBeVisible();

  await page.getByRole("button", { name: "Call payer now" }).click();
  await expect(page.getByRole("heading", { name: /Status call to Lone Star Health Plan/ })).toBeVisible();
  await expect(page.getByText("What the payer said")).toBeVisible();
  await expect(page.getByText(/automated assistant calling on behalf of Riverbend Pediatrics/)).toBeVisible();
  await expect(page.getByLabel("Call timeline")).toBeVisible();
  await expect(page.getByText("Applied automatically")).toBeVisible();

  await page.getByRole("link", { name: "Application" }).click();
  await expect(page.getByRole("heading", { name: /Lone Star Health Plan/ }).getByText("Approved")).toBeVisible();
  await expect(page.getByText(/Payer reports/).first()).toBeVisible();
});
