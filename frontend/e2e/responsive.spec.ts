import { expect, test } from "@playwright/test";

test("responsive navigation, theme, schedule and keyboard dialogs", async ({ page }) => {
  const email = process.env.E2E_ADMIN_EMAIL;
  const password = process.env.E2E_ADMIN_PASSWORD;
  test.skip(!email || !password, "Requires a seeded test administrator.");
  test.setTimeout(120000);
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/login");
  await page.locator("#email").fill(email!);
  await page.locator("#password").fill(password!);
  const button = (name: string) => page.getByRole("button", { name, exact: true });
  await button("Sign in").click();
  await expect(page.getByRole("heading", { name: "Overview" })).toBeVisible();
  await button("Dark mode").click();
  await page.reload();
  await expect(button("Light mode")).toBeVisible();
  await button("Light mode").click();
  await button("Open navigation").click();
  await page.getByRole("dialog").getByRole("link", { name: "Doctors" }).click();
  await button("Add doctor").click();
  await expect(page.getByRole("dialog").getByLabel("Name", { exact: true })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(button("Add doctor")).toBeFocused();

  await page.goto("/roster");
  await expect(button("Agenda")).toHaveAttribute("aria-pressed", "true");
  await button("Week").click();
  await expect(page.locator(".day-list:visible")).toHaveCount(7);
  await button("Month").click();
  await expect(page.locator(".day-button").first()).toBeVisible();
  await page.locator(".day-button").first().click();
  await expect(page.locator(".day-button").first()).toHaveAttribute("aria-pressed", "true");
  await button("Generate draft").click();
  await expect(page.getByRole("dialog", { name: "Generate draft roster" })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(button("Generate draft")).toBeFocused();
  await page.locator(".share summary").click();
  await button("Copy daily roster").click();
  await expect(page.getByRole("dialog", { name: "Copy daily roster" })).toBeVisible();
  await page.keyboard.press("Escape");
  await page.locator(".day-list:visible .duty-row").first().click();
  await expect(page.locator("#selected-duty")).toBeFocused();
  for (const width of [320, 360, 390, 768, 1024, 1100, 1280, 1440]) {
    await page.setViewportSize({ width, height: 900 });
    await expect
      .poll(() => page.evaluate(() => document.documentElement.scrollWidth))
      .toBeLessThanOrEqual(width);
  }
  await button("Collapse sidebar").click();
  await expect(button("Expand sidebar")).toBeVisible();
  await expect(page.locator("#workspace > div").first()).toHaveCSS("animation-name", "none");
});
