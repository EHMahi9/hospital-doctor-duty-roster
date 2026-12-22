import { expect, test } from "@playwright/test";

test("admin can draft, preview and publish a patient-safe clinic session", async ({ page }) => {
  const rows: Array<Record<string, unknown>> = [];
  let nextId = 1;
  await page.addInitScript(() => {
    window.sessionStorage.setItem("hospital-roster-auth", JSON.stringify({
      state: {
        token: "synthetic-admin-token",
        user: { id: 7, email: "admin@example.test", full_name: "Synthetic Admin", role: "admin", is_active: true },
      },
      version: 0,
    }));
  });
  await page.route("**/api/**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const path = url.pathname;
    if (path.endsWith("/notifications")) {
      await route.fulfill({ status: 200, contentType: "application/json", body: "[]" });
      return;
    }
    if (path.endsWith("/doctors/departments")) {
      await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify([{ id: 3, name: "Synthetic Cardiology", code: "SYN-CARD", is_active: true }]) });
      return;
    }
    if (path.endsWith("/doctors")) {
      await route.fulfill({ status: 200, contentType: "application/json", body: "[]" });
      return;
    }
    if (path.endsWith("/clinic-sessions/admin") && request.method() === "GET") {
      await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(rows) });
      return;
    }
    if (path.endsWith("/clinic-sessions/admin") && request.method() === "POST") {
      const body = request.postDataJSON() as Record<string, unknown>;
      expect(body.starts_at).toBe("2027-01-04T03:00:00.000Z");
      expect(body.ends_at).toBe("2027-01-04T07:00:00.000Z");
      const row = {
        id: nextId++, ...body, status: "draft", revision: 1,
        created_by_id: 7, updated_by_id: 7, published_by_id: null, published_at: null,
        cancelled_by_id: null, cancelled_at: null,
        created_at: "2026-12-22T00:00:00Z", updated_at: "2026-12-22T00:00:00Z",
      };
      rows.push(row);
      await route.fulfill({ status: 201, contentType: "application/json", body: JSON.stringify(row) });
      return;
    }
    if (path.endsWith("/preview")) {
      const row = rows[0];
      await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({
        id: row.id, department_id: row.department_id, doctor_id: null, title: row.display_title,
        starts_at: row.starts_at, ends_at: row.ends_at, timezone: row.timezone,
        location: row.location_name, status: row.status, public_note: row.public_note,
      }) });
      return;
    }
    if (path.endsWith("/publish")) {
      const row = rows[0];
      row.status = "published";
      row.revision = Number(row.revision) + 1;
      row.published_by_id = 7;
      row.published_at = "2026-12-22T00:00:00Z";
      await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(row) });
      return;
    }
    if (path.endsWith("/events")) {
      await route.fulfill({ status: 200, contentType: "application/json", body: "[]" });
      return;
    }
    await route.fulfill({ status: 404, contentType: "application/json", body: JSON.stringify({ detail: "Unexpected synthetic API request" }) });
  });

  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.goto("/clinic-sessions");
  await expect(page.getByRole("heading", { name: "Clinic sessions" })).toBeVisible();
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await page.getByRole("button", { name: "New draft session" }).click();
  await page.getByLabel("Public session title").fill("Synthetic outpatient clinic");
  await page.getByLabel("Department").selectOption("3");
  await page.getByLabel("IANA timezone").fill("Asia/Dhaka");
  await page.getByLabel("Starts at in selected timezone").fill("2027-01-04T09:00");
  await page.getByLabel("Ends at in selected timezone").fill("2027-01-04T13:00");
  await page.getByLabel("Public location").fill("Synthetic Building, Room 3");
  await page.getByLabel("Patient-facing note (optional)").fill("Synthetic public note");
  await page.getByRole("button", { name: "Save draft" }).click();
  await expect(page.getByRole("heading", { name: "Synthetic outpatient clinic" })).toBeVisible();
  await page.getByRole("button", { name: "Preview" }).click();
  await expect(page.getByRole("heading", { name: "Patient-safe preview" })).toBeVisible();
  await expect(page.getByRole("dialog", { name: "Patient-safe session preview" }).getByText("Synthetic public note")).toBeVisible();
  await page.getByRole("button", { name: "Done" }).click();
  await page.getByRole("button", { name: "Publish", exact: true }).click();
  await page.getByRole("button", { name: "Confirm publish" }).click();
  await expect(page.getByText("published", { exact: true })).toBeVisible();
  await expect(page.getByText("Revision 2 · Asia/Dhaka")).toBeVisible();
});
