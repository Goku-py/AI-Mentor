import { expect, test } from "@playwright/test";

test.describe("full-stack (real backend via Vite proxy)", () => {
  test.beforeAll(async ({ request }) => {
    const health = await request.get("/api/v1/health");
    if (!health.ok()) {
      test.skip(true, "Backend not running on :5000 (start python app.py)");
    }
  });

  test("health via proxy", async ({ request }) => {
    const res = await request.get("/api/v1/health");
    expect(res.ok()).toBeTruthy();
    const body = await res.json();
    expect(body.status).toBeDefined();
  });

  test("editor loads and runs Python against real API", async ({ page, request }) => {
    const health = await request.get("/api/v1/health");
    const healthBody = await health.json();
    test.skip(!healthBody.sandbox?.ok, "The backend has no available code execution sandbox.");

    await page.goto("/");
    await expect(page.getByText("AI Code Mentor")).toBeVisible();
    await page.getByRole("button", { name: "Run" }).click();
    await expect(page.locator(".output-pane")).toContainText("Hello World", {
      timeout: 30_000,
    });
  });

  test("theme toggle changes document class", async ({ page }) => {
    await page.goto("/");
    const html = page.locator("html");
    const before = await html.getAttribute("class");
    const themeBtn = page.getByRole("button", { name: "Toggle dark/light" });
    if (await themeBtn.count()) {
      await themeBtn.click();
      const after = await html.getAttribute("class");
      expect(after).not.toBe(before);
    }
  });
});
