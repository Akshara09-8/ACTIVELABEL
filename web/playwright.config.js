// End-to-end tests: a fresh seeded API (port 8020) and the web app (port 5190), driven by Chromium.
import { defineConfig, devices } from "@playwright/test";

const API = "http://127.0.0.1:8020";
const WEB = "http://127.0.0.1:5190";
const py = process.platform === "win32" ? ".venv\\Scripts\\python.exe" : ".venv/bin/python";

export default defineConfig({
  testDir: "e2e",
  fullyParallel: false,
  workers: 1, // tests share one seeded database and run in file order
  timeout: 90_000,
  expect: { timeout: 10_000 },
  reporter: [["list"]],
  use: { baseURL: WEB, trace: "retain-on-failure", ...devices["Desktop Chrome"] },
  webServer: [
    {
      command: `${py} -m api.seed_demo --fresh && ${py} -m uvicorn api.main:app --host 127.0.0.1 --port 8020`,
      cwd: "..",
      url: `${API}/health`,
      reuseExistingServer: false,
      timeout: 120_000,
      env: {
        DATABASE_URL: "sqlite:///data/e2e.db",
        AUTH_JWT_SECRET: "e2e-only-secret-0123456789-abcdefghijklmnop",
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
