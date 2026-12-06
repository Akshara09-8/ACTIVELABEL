// End-to-end tests, driven by Chromium.
// Local (default): a fresh seeded API on :8020 and the web app on :5190.
// Deployed: set E2E_BASE_URL and E2E_API_URL; no servers are started (see DEPLOY.md).
import { defineConfig, devices } from "@playwright/test";
import { py } from "./e2e/python.js";

const DEPLOYED = Boolean(process.env.E2E_BASE_URL);
const API = process.env.E2E_API_URL || "http://127.0.0.1:8020";
const WEB = process.env.E2E_BASE_URL || "http://127.0.0.1:5190";

export default defineConfig({
  testDir: "e2e",
  fullyParallel: false,
  workers: 1, // tests share one seeded database and run in file order
  timeout: 90_000,
  expect: { timeout: 10_000 },
  reporter: [["list"]],
  use: { baseURL: WEB, trace: "retain-on-failure", ...devices["Desktop Chrome"] },
  webServer: DEPLOYED ? undefined : [
    {
      // one process (seed, then serve) so the runner can stop it cleanly on Windows too
      command: `${py} -m api.serve_demo --host 127.0.0.1 --port 8020`,
      cwd: "..",
      url: `${API}/health`,
      reuseExistingServer: false,
      timeout: 120_000,
      env: {
        DATABASE_URL: "sqlite:///data/e2e.db",
        AUTH_DEV_LOGIN: "1",
        ADMIN_EMAILS: "admin@example.com",
        CORS_ORIGINS: WEB,
        PYTHONUNBUFFERED: "1",
      },
    },
    {
      command: "node node_modules/vite/bin/vite.js --host 127.0.0.1 --port 5190 --strictPort",
      url: WEB,
      reuseExistingServer: false,
      timeout: 120_000,
      env: { VITE_API_URL: API },
    },
  ],
});

export { API };
