import { defineConfig, devices } from "@playwright/test";

/**
 * End-to-end tests: a real browser against the real frontend, API and PostgreSQL database.
 *
 * Needs the backend running on port 8000 with the demo accounts (python -m app.seed --demo-users); the frontend dev
 * server is started here, or reused if it already runs. One-time browser download: npx playwright install chromium
 * See docs/SETUP.md, "Run the tests".
 */
export default defineConfig({
  testDir: "e2e",
  fullyParallel: false, // the tests share one database
  workers: 1,
  retries: 0,
  reporter: process.env.CI ? [["list"], ["html", { open: "never" }]] : "list",
  use: {
    baseURL: "http://127.0.0.1:5173",
    trace: "retain-on-failure",
    // Optional: use an already-installed Chromium instead of Playwright's download.
    launchOptions: process.env.PLAYWRIGHT_CHROMIUM_PATH ? { executablePath: process.env.PLAYWRIGHT_CHROMIUM_PATH } : {},
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: {
    command: "npm run dev -- --host 127.0.0.1 --port 5173 --strictPort",
    url: "http://127.0.0.1:5173",
    reuseExistingServer: !process.env.CI,
    timeout: 60_000,
  },
});
