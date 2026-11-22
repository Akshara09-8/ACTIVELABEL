// End-to-end tests, driven by Chromium.
// Local (default): a fresh seeded API on :8020 and the web app on :5190.
// Deployed: set E2E_BASE_URL and E2E_API_URL; no servers are started (see DEPLOY.md).
import { defineConfig, devices } from "@playwright/test";

const DEPLOYED = Boolean(process.env.E2E_BASE_URL);
const API = process.env.E2E_API_URL || "http://127.0.0.1:8020";
const WEB = process.env.E2E_BASE_URL || "http://127.0.0.1:5190";
const py = process.platform === "win32" ? ".venv\\Scripts\\python.exe" : ".venv/bin/python";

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
      command: `${py} -m api.seed_demo --fresh && ${py} -m uvicorn api.main:app --host 127.0.0.1 --port 8020`,
      cwd: "..",
      url: `${API}/health`,
      reuseExistingServer: false,
      timeout: 120_000,
      env: {
        DATABASE_URL: "sqlite:///data/e2e.db",
        AUTH_DEV_LOGIN: "1",
        ADMIN_EMAILS: "admin@example.com",
        CORS_ORIGINS: WEB,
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
