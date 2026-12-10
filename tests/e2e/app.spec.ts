import { expect, test } from "@playwright/test";

// Mirrors the real POST /analyze payload (app_pkg/blueprints/api/routes.py):
// { success, output, error, meta: { language, executionTimeMs, issues,
//   ai_mentor_feedback, ai_mentor_status, mismatch, execution } }
const analyzeResponse = (meta: Record<string, unknown>, rest: Record<string, unknown> = {}) => ({
  success: true,
  output: "",
  error: "",
  ...rest,
  meta: { language: "python", executionTimeMs: 1, ...meta },
});

test("renders editor and can run code with mocked API", async ({ page }) => {
  await page.route("**/api/v1/analyze", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(
        analyzeResponse({
          issues: [],
          execution: {
            stdout: "hello from mocked backend\n",
            stderr: "",
            returncode: 0,
            timed_out: false,
            tool_missing: false,
            error: null,
          },
          ai_mentor_feedback: "LOOKS_GOOD",
          ai_mentor_status: "ok",
        }),
      ),
    });
  });

  await page.goto("/");
  await expect(page.getByText("AI Code Mentor")).toBeVisible();
  await expect(page.getByRole("button", { name: "Run" })).toBeEnabled();

  await page.getByRole("button", { name: "Run" }).click();
  await expect(page.getByText("hello from mocked backend")).toBeVisible();
});

test("shows a clear sandbox unavailable message", async ({ page }) => {
  await page.route("**/api/v1/analyze", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(
        analyzeResponse({
          issues: [],
          execution: {
            stdout: "",
            stderr: "Docker SDK is not installed on this server.",
            returncode: -1,
            timed_out: false,
            tool_missing: true,
            error: {
              type: "SandboxUnavailable",
              message: "Docker SDK is not installed on this server.",
              explanation: "Untrusted code execution requires a sandbox.",
            },
          },
          ai_mentor_feedback: "AI_MENTOR_DISABLED",
          ai_mentor_status: "disabled",
        }),
      ),
    });
  });

  await page.goto("/");
  await page.getByRole("button", { name: "Run" }).click();
  await expect(page.getByText("Sandbox unavailable: Docker is not available")).toBeVisible();
  await expect(page.getByText("AI Mentor is disabled.")).toBeVisible();
});

const aiFailureCases = [
  {
    status: "api_error",
    feedback: "AI_MENTOR_API_ERROR",
    text: "AI Mentor could not reach its AI provider.",
  },
  {
    status: "quota_exceeded",
    feedback: "AI_MENTOR_QUOTA_EXCEEDED",
    text: "AI Mentor quota is exhausted.",
  },
  {
    status: "bad_response",
    feedback: "AI_MENTOR_BAD_RESPONSE",
    text: "AI Mentor returned an unreadable response.",
  },
];

test("language switch loads the language starter and keeps separate drafts", async ({ page }) => {
  await page.goto("/");
  const editor = page.locator("textarea.code-textarea");

  await expect(editor).toHaveValue(/print\("Hello World!"\)/);
  await editor.fill('print("my Python draft")');

  await page.getByLabel("Select programming language").selectOption("java");
  await expect(editor).toHaveValue(/public class Main/);

  await page.getByLabel("Select programming language").selectOption("python");
  await expect(editor).toHaveValue('print("my Python draft")');
  await page.getByLabel("Select programming language").selectOption("java");
  await expect(editor).toHaveValue(/public class Main/);

  await page.route("**/api/v1/analyze", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(
        analyzeResponse(
          {
            language: "java",
            issues: [],
            execution: { stdout: "Java output\n", stderr: "", returncode: 0 },
            ai_mentor_feedback: "",
            ai_mentor_status: "ok",
          },
        ),
      ),
    });
  });

  await page.getByRole("button", { name: "Run" }).click();
  await expect(page.getByText("Java output")).toBeVisible();
});

test("editor draft survives a reload", async ({ page }) => {
  await page.goto("/");
  const editor = page.locator("textarea.code-textarea");
  await page.getByLabel("Select programming language").selectOption("java");
  await expect(editor).toHaveValue(/public class Main/);
  await editor.click();
  await page.keyboard.press("Control+A");
  await page.keyboard.type('public class Main {\n    public static void main(String[] args) {\n        System.out.println("draft survives");\n    }\n}');

  await page.waitForTimeout(400); // debounced localStorage write
  await page.reload();

  await expect(editor).toHaveValue(/draft survives/);
  await expect(page.getByLabel("Select programming language")).toHaveValue("java");
});

test("file upload shows toast for unsupported file type", async ({ page }) => {
  await page.goto("/");

  const fileInput = page.locator("input[type=file]");
  await fileInput.setInputFiles({
    name: "test.rs",
    mimeType: "text/plain",
    buffer: Buffer.from('fn main() { println!("hi"); }'),
  });

  await expect(page.getByText("Unsupported file type: rs")).toBeVisible({ timeout: 3000 });
});

test("static issues alone do not raise an execution error banner", async ({ page }) => {
  await page.route("**/api/v1/analyze", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(
        analyzeResponse({
          issues: [{ severity: "error", line: 1, message: "unused variable" }],
          execution: { stdout: "ran fine\n", stderr: "", returncode: 0 },
          ai_mentor_feedback: "",
          ai_mentor_status: "ok",
        }),
      ),
    });
  });

  await page.goto("/");
  await page.getByRole("button", { name: "Run" }).click();

  await expect(page.getByText("ran fine")).toBeVisible();
  await expect(page.getByText("unused variable")).toBeVisible();
  await expect(page.getByText("An execution error occurred.")).toHaveCount(0);
});

for (const aiCase of aiFailureCases) {
  test(`shows ${aiCase.status} AI Mentor state`, async ({ page }) => {
    await page.route("**/api/v1/analyze", async (route) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(
          analyzeResponse({
            issues: [],
            execution: {
              stdout: "hello\n",
              stderr: "",
              returncode: 0,
              timed_out: false,
              tool_missing: false,
              error: {},
            },
            ai_mentor_feedback: aiCase.feedback,
            ai_mentor_status: aiCase.status,
          }),
        ),
      });
    });

    await page.goto("/");
    await page.getByRole("button", { name: "Run" }).click();
    await expect(page.getByText(aiCase.text)).toBeVisible();
  });
}
