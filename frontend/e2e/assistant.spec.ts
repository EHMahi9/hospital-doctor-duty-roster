import { test, expect } from "@playwright/test";

test("assistant scopes lookups and requires preview and confirmation", async ({ browser }) => {
  const password = process.env.E2E_WORKFORCE_PASSWORD;
  test.skip(!password || process.env.E2E_DISPOSABLE_DB !== "1", "Requires isolated workforce data.");
  test.setTimeout(120000);
  for (const [name, width] of [
    ["ada", 390],
    ["clerk", 320],
    ["manager", 1440],
  ] as const) {
    const page = await browser.newPage({ viewport: { width, height: width === 1440 ? 950 : 844 } });
    try {
      const writes: string[] = [];
      page.on("request", (r) => {
        if (r.method() === "POST" && r.url().endsWith("/roster/edits")) writes.push(r.url());
      });
      await page.goto("/login");
      await page.locator("#email").fill(name + "@workforce.example.com");
      await page.locator("#password").fill(password!);
      const button = (label: string) => page.getByRole("button", { name: label, exact: true });
      await button("Sign in").click();
      await button("Roster Assistant").click();
      const panel = page.getByRole("dialog", { name: "Roster Assistant" });
      await expect(panel).toBeVisible();
      const answer = panel.locator(".ask-answer").last();
      const fits = async () =>
        expect(
          await panel.evaluate(
            (el) => el.scrollWidth <= el.clientWidth && el.getBoundingClientRect().width <= window.innerWidth,
          ),
        ).toBe(true);
      if (name === "ada") {
        await button("My next shift").click();
        await expect(answer).toContainText("Emergency Morning");
        await button("বাংলা").click();
        await button("আমার পরের ডিউটি").click();
        await expect(answer).toContainText("পরবর্তী");
        await expect(answer).not.toContainText("Ben");
      } else if (name === "clerk") {
        await button("Find gaps").click();
        await expect(answer).toContainText("uncovered");
        await expect(button("Suggest")).toHaveCount(0);
      } else {
        await page.getByLabel("Schedule source").selectOption("draft");
        await button("Find gaps").click();
        await expect(answer).toContainText("No open draft");
        await page.getByLabel("Schedule source").selectOption("published");
        await page.getByLabel("Roster question").fill("Which shifts are uncovered tomorrow?");
        await button("Send question").click();
        await button("Suggest").first().click();
        await expect(answer).toContainText("eligible");
        await expect(answer).toContainText("Already assigned");
        await page.screenshot({ path: test.info().outputPath("recommend.png") });
        await button("Preview").first().click();
        await expect(panel).toContainText("immediately updates");
        await button("Cancel").click();
        await button("Preview").first().click();
        await expect(button("Confirm assignment")).toBeVisible();
        expect(writes).toHaveLength(0);
        for (const w of [320, 360, 390, 768, 1024, 1440]) {
          await page.setViewportSize({ width: w, height: 844 });
          await fits();
          await expect(button("Confirm assignment")).toBeInViewport();
        }
        await page.screenshot({ path: test.info().outputPath("confirm.png") });
        const saved = page.waitForResponse((r) => r.url().endsWith("/roster/edits"));
        await button("Confirm assignment").click();
        expect((await saved).status()).toBe(200);
        await expect(page).toHaveURL(/roster\?.*day=/);
        await expect(page.locator(".day-list:visible .duty-row")).toHaveCount(2);
        expect(writes).toHaveLength(1);
        continue;
      }
      await fits();
      await page.screenshot({ path: test.info().outputPath(name + ".png") });
      await page.keyboard.press("Escape");
      await expect(button("Roster Assistant")).toBeFocused();
      expect(writes).toHaveLength(0);
    } finally {
      await page.close();
    }
  }
});
