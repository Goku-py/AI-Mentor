import { existsSync } from "node:fs";
import { defineConfig, devices } from "@playwright/test";

// Local runs prefer the project venv; CI has no venv, so fall back to the
// system interpreter (python on Windows, python3 on Unix).
const venvCandidates =
  process.platform === "win32"
    ? [".venv311\\Scripts\\python.exe", ".venv\\Scripts\\python.exe"]
    : [".venv311/bin/python", ".venv/bin/python"];
const venvPython = venvCandidates.find((candidate) => existsSync(candidate));
const pythonBin =
  process.env.PYTHON_BIN ?? venvPython ?? (process.platform === "win32" ? "python" : "python3");

export default defineConfig({
  testDir: "./tests/e2e",
  testIgnore: "live.spec.ts", // production-like run uses playwright.live.config.ts
  timeout: 60_000,
  use: {
    baseURL: "http://127.0.0.1:5173",
    trace: "on-first-retry",
  },
  webServer: [
    {
      // Quote the interpreter: the project path contains a space. Run
      // migrations first so the spec works on a fresh checkout.
      command: `"${pythonBin}" -m flask db upgrade && "${pythonBin}" app.py`,
      port: 5000,
      timeout: 120_000,
      reuseExistingServer: !process.env.CI,
      env: {
        FLASK_ENV: "development",
        PORT: "5000",
        // CI provides Docker; local runs can set HOST_EXECUTION_ENABLED=1.
        HOST_EXECUTION_ENABLED: process.env.HOST_EXECUTION_ENABLED ?? "0",
      },
    },
    {
      command: "npm run dev -- --host 127.0.0.1 --port 5173",
      port: 5173,
      timeout: 120_000,
      reuseExistingServer: !process.env.CI,
    },
  ],
  projects: [
    {
      name: "chromium",
      use: {
        ...devices["Desktop Chrome"],
        // CI/local default is Playwright Chromium. verify-all.ps1 sets this
        // to "chrome" when only system Chrome is available.
        channel: (process.env.PLAYWRIGHT_CHANNEL as "chrome" | "msedge" | undefined) ?? undefined,
      },
    },
  ],
});
