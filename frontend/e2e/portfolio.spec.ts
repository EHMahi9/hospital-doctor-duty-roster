import { test, expect } from "@playwright/test";

test("portfolio visitor can change roles and review changes in a separate workspace", async ({ browser }) => {
  test.skip(process.env.E2E_PORTFOLIO !== "1", "Requires a disposable portfolio deployment.");
  test.setTimeout(150000);
  const page = await browser.newPage({ viewport: { width: 1440, height: 990 } });
  page.setDefaultTimeout(15000);
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  const button = (name: string) => page.getByRole("button", { name, exact: true });
  const role = page.getByLabel("Switch demo role");
  const capture = async (name: string) => {
    await page.evaluate(() => document.fonts.ready);
    await page.screenshot({
      path: test.info().outputPath(name + ".png"),
      animations: "disabled",
      fullPage: name === "mobile",
    });
  };
  const sizes = async () => {
    for (const width of [320, 360, 390, 768, 1024, 1440]) {
      await page.setViewportSize({ width, height: width > 1000 ? 990 : 844 });
      await expect
        .poll(() => page.evaluate(() => document.documentElement.scrollWidth))
        .toBeLessThanOrEqual(width);
    }
  };
  const ready = await page.request.get("/ready");
  expect(ready.ok()).toBeTruthy();
  expect((await page.request.post("/api/demo/session", { data: { role: "super_admin" } })).status()).toBe(
    422,
  );
  expect((await page.request.post("/api/auth/login", { data: {} })).status()).toBe(403);
  await page.goto("/");
  await expect(page.getByText("Choose your role")).toBeVisible();
  await sizes();
  await capture("portfolio");
  await page.setViewportSize({ width: 390, height: 844 });
  await capture("mobile");
  await page.getByText("Explore as coordinator").click();
  await expect(page.getByText("Overview", { exact: true })).toBeVisible();
  await expect(page.locator(".team-row").first()).toBeVisible();
  await sizes();
  await capture("coordinator");
  await button("Roster Assistant").click();
  await button("Eligible doctors").click();
  await expect(page.locator(".ask-answer")).toContainText("Outdoor");
  await button("Preview").first().click();
  await button("Confirm assignment").click();
  await expect(page).toHaveURL(/roster\?.*day=/);
  await expect(page.locator(".day-list:visible .duty-row")).toHaveCount(6);
  const second = await browser.newPage({ viewport: { width: 390, height: 844 } });
  await second.goto("/");
  await second.getByText("Explore as staff").click();
  await expect(second.locator(".day-list:visible .duty-row")).toHaveCount(5);
  await second.close();
  await role.selectOption("doctor");
  await expect(page.getByRole("heading", { name: "My schedule" })).toBeVisible();
  await expect(page.locator(".next-day")).toContainText("Emergency Morning");
  await page.setViewportSize({ width: 390, height: 844 });
  await capture("doctor");
  await page.reload();
  await expect(role).toHaveValue("doctor");
  await page.goto("/analytics");
  await expect(page).not.toHaveURL(/analytics/);
  await role.selectOption("staff");
  await expect(page).toHaveURL(/roster/);
  await expect(role).toHaveValue("staff");
  await expect(page.locator(".day-list:visible .duty-row")).toHaveCount(6);
  await expect(button("Generate draft")).toHaveCount(0);
  await capture("staff");
  await role.selectOption("admin");
  await expect(page.getByText("Overview", { exact: true })).toBeVisible();
  await page.setViewportSize({ width: 1440, height: 990 });
  await page.goto("/roster");
  await button("Generate draft").click();
  await page.getByRole("button", { name: /Generate draft for/ }).click();
  await button("Publish draft").click();
  const publication = page.waitForResponse(
    (r) => r.url().endsWith("/publish") && r.request().method() === "POST",
  );
  await button("Confirm publish").click();
  expect((await publication).ok()).toBeTruthy();
  await expect(page.getByText(/Published as version/).first()).toBeVisible();
  page.once("dialog", (d) => d.accept());
  await button("Start over").click();
  await expect(page.getByText("Choose your role")).toBeVisible();
  await page.getByText("Explore as staff").click();
  await expect(page.locator(".day-list:visible .duty-row")).toHaveCount(5);
  expect(errors).toEqual([]);
  await page.close();
});
