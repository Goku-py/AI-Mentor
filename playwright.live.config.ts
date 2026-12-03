import { defineConfig, devices } from "@playwright/test";

// Production-like locally built SPA served by Flask on port 5056.
// scripts/verify-all.ps1 starts/stops that server.
export default defineConfig({
  testDir: "./tests/e2e",
  testMatch: "live.spec.ts",
  timeout: 60_000,
  use: { baseURL: "http://127.0.0.1:5056", trace: "off" },
  projects: [
    {
      name: "chrome",
      use: {
        ...devices["Desktop Chrome"],
        channel: process.env.PLAYWRIGHT_CHANNEL as
          | "chrome"
          | "msedge"
          | undefined,
      },
    },
  ],
});
