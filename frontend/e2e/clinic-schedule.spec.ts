import { expect, test } from "@playwright/test";

const syntheticSchedule = {
  schema_version: "1",
  generated_at: "2027-01-01T00:00:00Z",
  last_updated: "2027-01-01T00:00:00Z",
  next_offset: null,
  cancellations_next_offset: null,
  sessions: [
    {
      title: "Synthetic outpatient clinic",
      starts_at: "2027-01-04T03:00:00Z",
      ends_at: "2027-01-04T07:00:00Z",
      timezone: "Asia/Dhaka",
      location: "Synthetic Building, Room 3",
      status: "published",
      public_note: "Synthetic public information",
    },
  ],
  cancellations: [
    {
      title: "Synthetic cancelled clinic",
      starts_at: "2027-01-05T03:00:00Z",
      timezone: "Asia/Dhaka",
      location: "Synthetic Building, Room 3",
      status: "cancelled",
      public_notice: "Synthetic closure notice",
    },
  ],
};

test("public clinic schedule is anonymous, responsive and exposes its empty service state", async ({ page }) => {
  await page.route("**/api/public/clinic-sessions**", async (route) => {
    await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(syntheticSchedule) });
  });

  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.goto("/clinic-schedule");
  await expect(page.getByRole("heading", { name: "Plan your clinic visit with confidence." })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Synthetic outpatient clinic" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Cancellation notices" })).toBeVisible();
  await expect(page.getByText("Synthetic closure notice")).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(1440);
  await page.screenshot({ path: "test-results/phase09-clinic-schedule-desktop.png", fullPage: true });

  await page.setViewportSize({ width: 390, height: 844 });
  await page.reload();
  await expect(page.getByRole("heading", { name: "Synthetic outpatient clinic" })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await page.getByRole("searchbox", { name: "Search service or location" }).fill("Synthetic");
  await page.getByRole("button", { name: "Find sessions" }).click();
  await page.screenshot({ path: "test-results/phase09-clinic-schedule-mobile.png", fullPage: true });
});

test("disabled public schedule gives a clear patient-safe unavailable state", async ({ page }) => {
  await page.route("**/api/public/clinic-sessions**", async (route) => {
    await route.fulfill({ status: 503, contentType: "application/json", body: JSON.stringify({ detail: "The clinic schedule is not currently available." }) });
  });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/clinic-schedule");
  await expect(page.getByRole("heading", { name: "Online schedule temporarily unavailable" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Try again" })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
});

test("authenticated users can discover the patient schedule from workspace navigation", async ({ page }) => {
  await page.addInitScript(() => {
    window.sessionStorage.setItem("hospital-roster-auth", JSON.stringify({
      state: {
        token: "synthetic-user-token",
        user: { id: 9, email: "patient@example.test", full_name: "Synthetic Patient", role: "staff", is_active: true },
      },
      version: 0,
    }));
  });
  await page.route("**/api/notifications**", async (route) => {
    await route.fulfill({ status: 200, contentType: "application/json", body: "[]" });
  });
  await page.route("**/api/public/clinic-sessions**", async (route) => {
    await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(syntheticSchedule) });
  });
  await page.goto("/roster");
  await expect(page.getByRole("link", { name: "Clinic schedule" })).toBeVisible();
  await page.getByRole("link", { name: "Clinic schedule" }).click();
  await expect(page).toHaveURL(/\/clinic-schedule$/);
  await expect(page.getByRole("heading", { name: "Plan your clinic visit with confidence." })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Synthetic outpatient clinic" })).toBeVisible();
});

test("patient page paginates cancellation notices independently without duplicating sessions", async ({ page }) => {
  await page.route("**/api/public/clinic-sessions**", async (route) => {
    const url = new URL(route.request().url());
    const secondNoticePage = url.searchParams.get("cancellation_offset") === "1";
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        schema_version: "1",
        generated_at: "2027-01-01T00:00:00Z",
        last_updated: "2027-01-01T00:00:00Z",
        next_offset: null,
        cancellations_next_offset: secondNoticePage ? null : 1,
        sessions: [{
          title: "Synthetic single active session",
          starts_at: "2027-01-04T03:00:00Z",
          ends_at: "2027-01-04T07:00:00Z",
          timezone: "Asia/Dhaka",
          location: "Synthetic Building",
          status: "published",
          public_note: null,
        }],
        cancellations: [{
          title: secondNoticePage ? "Synthetic cancellation B" : "Synthetic cancellation A",
          starts_at: "2027-01-05T03:00:00Z",
          timezone: "Asia/Dhaka",
          location: "Synthetic Building",
          status: "cancelled",
          public_notice: "Synthetic public cancellation notice",
        }],
      }),
    });
  });

  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/clinic-schedule");
  await page.locator("#clinic-from").fill("2027-01-04");
  await page.locator("#clinic-to").fill("2027-01-10");
  await page.getByRole("button", { name: "Find sessions" }).click();
  await expect(page.getByRole("heading", { name: "Synthetic single active session" })).toBeVisible();
  await page.getByRole("button", { name: "Load more sessions" }).click();
  await expect(page.getByRole("heading", { name: "Synthetic cancellation B" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Synthetic single active session" })).toHaveCount(1);
  await expect(page.getByRole("heading", { name: "Synthetic cancellation A" })).toHaveCount(1);
});
