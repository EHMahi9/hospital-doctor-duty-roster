import { test, expect, type Page } from "@playwright/test";

test("mobile doctor exchange, coordinator coverage and scoped inbox", async ({ browser }) => {
  const password = process.env.E2E_WORKFORCE_PASSWORD;
  test.skip(
    !password || process.env.E2E_DISPOSABLE_DB !== "1",
    "Requires a fresh disposable workforce fixture.",
  );
  test.setTimeout(150000);
  const pages: Page[] = [];
  async function login(name: string, width: number) {
    const tab = await browser.newPage({ viewport: { width, height: 844 } });
    pages.push(tab);
    tab.setDefaultTimeout(15000);
    await tab.goto("/login");
    await tab.locator("#email").fill(name + "@workforce.example.com");
    await tab.locator("#password").fill(password!);
    await tab.getByRole("button", { name: "Sign in" }).click();
    await expect(tab).not.toHaveURL(/\/login$/);
    return tab;
  }
  const button = (p: Page, name: string) => p.getByRole("button", { name, exact: true });
  const fits = async (p: Page) =>
    expect(await p.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  try {
    const ada = await login("ada", 390);
    await expect(ada.getByRole("heading", { name: "My schedule" })).toBeVisible();
    await expect(button(ada, "Swap duty")).toBeVisible();
    await fits(ada);
    await expect(ada.getByText("Signed in successfully")).toHaveCount(0, {timeout:10000});
    await ada.screenshot({ path: test.info().outputPath("my-week.png") });
    await button(ada, "Next week").click();
    await expect(ada.getByText("No duty", { exact: true })).toHaveCount(7);
    await button(ada, "Today").click();
    await button(ada, "Swap duty").click();
    const date = ada.getByLabel("Preferred date");
    const first = await date.inputValue();
    const second = new Date(Date.parse(first) + 86400000).toISOString().slice(0, 10);
    await date.fill(second);
    await ada.getByLabel("Eligible exchange").selectOption({ label: "Ben · Emergency Morning" });
    await fits(ada);
    await button(ada, "Send request").click();
    await expect(ada.getByText(/Awaiting colleague/)).toBeVisible();
    const ben = await login("ben", 360);
    await ben.goto("/swaps");
    await button(ben, "Accept swap").click();
    await expect(ben.getByText(/Awaiting coordinator/)).toBeVisible();
    await fits(ben);
    await ben.screenshot({ path: test.info().outputPath("exchange.png") });
    const manager = await login("manager", 1440);
    await manager.goto("/swaps");
    await button(manager, "Approve swap").click();
    await expect(manager.getByText(/#\d+ · approved/)).toBeVisible();
    await ada.goto("/");
    await expect(button(ada, "Swap " + second)).toBeVisible();
    await ada.getByRole("link", { name: "Request leave" }).click();
    await ada.getByLabel("Leave date").fill(second);
    await ada.getByLabel("Reason").fill("Synthetic leave case");
    await button(ada, "Submit leave").click();
    await expect(button(ada, "Cancel request")).toBeVisible();
    await fits(ada);
    await manager.goto("/leaves");
    await button(manager, "Check coverage").click();
    await manager.getByLabel("Recommended cover").selectOption({ index: 1 });
    await manager.screenshot({ path: test.info().outputPath("coverage.png"), fullPage: true });
    await button(manager, "Confirm cover and approve").click();
    await expect(manager.locator("div").filter({ hasText: /^approved$/ }).first()).toBeVisible();
    await ada.goto("/inbox");
    await expect(ada.getByRole("heading", { name: "Leave approved" })).toBeVisible();
    await button(ada, "Mark read").first().click();
    await expect(ada.getByText(/· Read$/).first()).toBeVisible();
    await fits(ada);
    await ada.goto("/");
    await expect(ada.getByText("On leave", { exact: true })).toBeVisible();
    const clerk = await login("clerk", 390);
    await clerk.goto("/swaps");
    await expect(clerk).toHaveURL(/\/roster/);
    await expect(button(clerk, "Approve swap")).toHaveCount(0);
  } finally {
    await Promise.all(pages.map((p) => p.close()));
  }
});
