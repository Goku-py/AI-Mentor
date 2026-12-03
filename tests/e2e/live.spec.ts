import { expect, test } from "@playwright/test";

test("built app under real Flask CSP: no blocked scripts, main features work", async ({ page, request }) => {
  const consoleErrors: string[] = [];
  const pageErrors: string[] = [];
  page.on("console", (msg) => {
    if (msg.type() === "error") consoleErrors.push(msg.text());
  });
  page.on("pageerror", (err) => pageErrors.push(err.message));

  const home = await request.get("/");
  const csp = home.headers()["content-security-policy"] ?? "";
  expect(csp).toContain("script-src 'self'");
  expect((await request.get("/theme-init.js")).status()).toBe(200);

  await page.goto("/");
  await expect(page).toHaveTitle(/AI Code Mentor — Run, Debug/);
  await expect(page.getByRole("button", { name: "Run" })).toBeEnabled();

  await page.getByRole("button", { name: "Run" }).click();
  await expect(page.locator(".output-pane")).toContainText("Hello World", { timeout: 30_000 });

  await page.getByRole("button", { name: "Clear output" }).click();
  await expect(page.getByText("Outputs and issues will appear here")).toBeVisible();

  const editor = page.locator("textarea.code-textarea");
  await editor.click();
  await page.keyboard.press("Control+A");
  await page.keyboard.type('print("Hello World")');
  await page.getByRole("button", { name: "Run" }).click();
  await expect(page.locator(".output-pane")).toContainText("Hello World", { timeout: 30_000 });
  const before = await editor.evaluate((el) => getComputedStyle(el).fontSize);
  await page.getByRole("button", { name: "Increase font size" }).click();
  await expect.poll(async () => editor.evaluate((el) => getComputedStyle(el).fontSize)).not.toBe(before);

  await page.getByRole("button", { name: "Toggle dark mode" }).click();
  await expect.poll(async () => page.locator("html").getAttribute("class")).toContain("light-mode");
  await page.reload();
  await expect.poll(async () => page.locator("html").getAttribute("class")).toContain("light-mode");

  await page.locator("input[type=file]").setInputFiles({
    name: "hello.py",
    mimeType: "text/x-python",
    buffer: Buffer.from('print("uploaded")\n'),
  });
  await expect(editor).toHaveValue('print("uploaded")\n');

  await page.goto("/does-not-exist");
  await expect(page.getByRole("heading", { name: "Page not found" })).toBeVisible();
  await page.getByRole("button", { name: "Sign in" }).first().click();
  await expect(page.locator("#auth-email")).toBeVisible();

  expect(pageErrors).toEqual([]);
  expect(consoleErrors.filter((t) => /Content Security Policy|Refused to/i.test(t))).toEqual([]);
});
