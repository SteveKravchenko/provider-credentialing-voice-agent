import { expect, type Page } from "@playwright/test";

export const PASSWORD = "E2e-password-2026";

/** Each test gets its own organization, so tests never share data. */
export async function signUp(page: Page, organization = "Northwind Clinic"): Promise<string> {
  const email = `owner+${Date.now()}${Math.floor(Math.random() * 1000)}@northwindclinic.com`;
  await page.goto("/signup");
  await page.getByLabel("Organization name").fill(organization);
  await page.getByLabel("Your name").fill("Olivia Owner");
  await page.getByLabel("Work email").fill(email);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Create organization" }).click();
  await expect(page.getByRole("heading", { name: "Dashboard" })).toBeVisible();
  return email;
}

export async function addProvider(
  page: Page,
  { first, last, npi }: { first: string; last: string; npi: string },
): Promise<void> {
  await page.getByRole("link", { name: "Providers", exact: true }).click();
  await page.getByRole("button", { name: "Add provider" }).click();
  const dialog = page.getByRole("dialog", { name: "Add provider" });
  await dialog.getByLabel("First name").fill(first);
  await dialog.getByLabel("Last name").fill(last);
  await dialog.getByLabel("NPI").fill(npi);
  await dialog.getByLabel("Degree").fill("MD");
  await dialog.getByLabel("Primary state").fill("TX");
  await dialog.getByLabel("Status").selectOption("active");
  await dialog.getByRole("button", { name: "Add provider" }).click();
  await expect(page.getByRole("heading", { name: new RegExp(`${first} ${last}`) })).toBeVisible();
}

export function isoDay(offset: number): string {
  const day = new Date();
  day.setDate(day.getDate() + offset);
  return day.toISOString().slice(0, 10);
}
