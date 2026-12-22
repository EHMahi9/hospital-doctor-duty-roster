import { expect, test, type Page } from "@playwright/test";

test("new draft selection and stale confirmation across two sessions", async ({ page, browser }) => {
  test.skip(process.env.E2E_DISPOSABLE_DB !== "1", "Publishes a fictional roster. Use a disposable database.");
  test.setTimeout(120_000);

  async function login(tab: Page) {
    await tab.goto("/login");
    await tab.locator("#email").fill(process.env.E2E_ADMIN_EMAIL!);
    await tab.locator("#password").fill(process.env.E2E_ADMIN_PASSWORD!);
    await tab.getByRole("button", { name: "Sign in" }).click();
    await expect(tab).not.toHaveURL(/\/login$/);
    await tab.goto("/roster?month=2&year=2027");
  }

  async function generate() {
    await page.getByRole("button", { name: "Generate draft", exact: true }).click();
    const response = page.waitForResponse(r => r.url().endsWith("/drafts/generate") && r.request().method() === "POST");
    await page.getByRole("button", { name: /Generate draft for/ }).click();
    const { draft } = await (await response).json();
    await expect(page.getByText(`Draft #${draft.id}`, { exact: true }).first()).toBeVisible();
    return draft.id;
  }

  await login(page);
  const first = await generate();
  const id = await generate();
  expect(id).not.toBe(first);
  await expect(page.getByLabel("Review draft")).toHaveValue(String(id));
  const publish = page.getByRole("button", { name: "Publish draft", exact: true });
  const confirm = page.getByRole("button", { name: "Confirm publish" });
  await publish.click();
  await expect(page.getByText(`Confirm publication of draft #${id}`)).toBeVisible();

  const editor = await browser.newPage();
  try {
    await login(editor);
    await editor.getByLabel("Review draft").selectOption(String(id));
    await expect(editor.getByText(`Draft #${id}`, { exact: true }).first()).toBeVisible();
    const remove = editor.getByRole("button", { name: /^Remove .* from / }).first();
    const label = await remove.getAttribute("aria-label");
    const doctor = label!.slice("Remove ".length).split(" from ")[0];
    await remove.click();
    await expect(editor.getByText("Draft rev 2", { exact: true })).toBeVisible();
    await editor.locator("select").filter({ has: editor.locator("option", { hasText: "Select doctor" }) })
      .first().selectOption({ label: doctor });
    await editor.getByRole("button", { name: "Assign", exact: true }).first().click();
    await expect(editor.getByText("Draft rev 3", { exact: true })).toBeVisible();
  } finally {
    await editor.close();
  }

  async function submit(revision: number) {
    const response = page.waitForResponse(r => r.url().endsWith(`/drafts/${id}/publish`) && r.request().method() === "POST");
    await confirm.click();
    const result = await response;
    expect(result.request().postDataJSON().expected_draft_revision).toBe(revision);
    return result;
  }

  const stale = await submit(1);
  expect(stale.status()).toBe(409);
  expect((await stale.json()).detail.code).toBe("STALE_DRAFT_REVISION");
  await expect(page.getByText("Draft rev 3", { exact: true })).toBeVisible();
  await expect(confirm).toHaveCount(0);
  await publish.click();
  expect((await submit(3)).status()).toBe(200);
});
