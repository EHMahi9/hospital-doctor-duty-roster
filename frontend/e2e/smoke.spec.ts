import { expect, test } from "@playwright/test";

test("login, draft generation and roster deep-link refresh", async ({ page }) => {
  const email = process.env.E2E_ADMIN_EMAIL;
  const password = process.env.E2E_ADMIN_PASSWORD;
  test.skip(!email || !password, "Set E2E_ADMIN_EMAIL and E2E_ADMIN_PASSWORD for browser smoke tests.");

  await page.goto("/login");
  await expect(page.getByText("Secure Login")).toBeVisible();
  await page.locator("#email").fill(email ?? "");
  await page.locator("#password").fill(password ?? "");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).not.toHaveURL(/\/login$/);

  const month = new Date().getMonth() + 1;
  const year = new Date().getFullYear();
  await page.goto(`/roster?month=${month}&year=${year}`);
  await expect(page.getByText("Draft review & publication")).toBeVisible();
  await page.reload();
  await expect(page).toHaveURL(new RegExp(`/roster\\?month=${month}&year=${year}`));
  await expect(page.getByText("Scheduler")).toBeVisible();

  await page.getByRole("button", { name: "Generate draft" }).click();
  const dialog = page.getByRole("dialog", { name: "Generate draft roster" });
  await expect(dialog).toBeVisible();
  const generated = page.waitForResponse(r => r.url().endsWith("/drafts/generate") && r.request().method() === "POST");
  await dialog.getByRole("button", { name: new RegExp("Generate draft for") }).click();
  const response = await generated;
  expect(response.status()).toBe(201);
  const { draft } = await response.json();
  await expect(page.getByLabel("Review draft")).toHaveValue(String(draft.id), { timeout: 30_000 });
  await expect(page.getByText(`Draft #${draft.id}`, { exact: true })).toBeVisible();
});
