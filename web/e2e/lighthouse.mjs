// Lighthouse performance score of the signed-in dashboard, on a production build.
// Usage (from web/):  node e2e/lighthouse.mjs
import { spawn, spawnSync } from "node:child_process";
import { mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { chromium } from "@playwright/test";
import lighthouse from "lighthouse";
import desktopConfig from "lighthouse/core/config/desktop-config.js";

const API = "http://127.0.0.1:8021";
const WEB = "http://127.0.0.1:5191";
const PORT = 9333;
const py = process.platform === "win32" ? ".venv\\Scripts\\python.exe" : ".venv/bin/python";
const env = {
  ...process.env,
  DATABASE_URL: "sqlite:///data/lighthouse.db",
  AUTH_JWT_SECRET: "lighthouse-only-secret-0123456789-abcdefgh",
  AUTH_DEV_LOGIN: "1",
  ADMIN_EMAILS: "admin@example.com",
  CORS_ORIGINS: WEB,
};

async function waitFor(url) {
  for (let i = 0; i < 240; i++) {
    try {
      if ((await fetch(url)).ok) return;
    } catch {
      /* not up yet */
    }
    await new Promise((r) => setTimeout(r, 500));
  }
  throw new Error(`${url} did not start`);
}

const children = [];
try {
  spawnSync(py, ["-m", "api.seed_demo", "--fresh"], { cwd: "..", env, stdio: "inherit" });
  children.push(spawn(py, ["-m", "uvicorn", "api.main:app", "--port", "8021"], { cwd: "..", env, stdio: "ignore" }));
  const built = spawnSync(process.execPath, ["node_modules/vite/bin/vite.js", "build"], {
    env: { ...process.env, VITE_API_URL: API },
    stdio: "inherit",
  });
  if (built.status !== 0) throw new Error("build failed");
  children.push(
    spawn(process.execPath, ["node_modules/vite/bin/vite.js", "preview", "--host", "127.0.0.1", "--port", "5191", "--strictPort"], {
      stdio: "ignore",
    }),
  );
  await Promise.all([waitFor(`${API}/health`), waitFor(WEB)]);

  const ctx = await chromium.launchPersistentContext(mkdtempSync(join(tmpdir(), "lh-")), {
    headless: true,
    args: [`--remote-debugging-port=${PORT}`],
  });
  const page = ctx.pages()[0] ?? (await ctx.newPage());
  await page.goto(`${WEB}/login`);
  await page.getByLabel("Email").fill("annotator@example.com");
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.waitForURL(/\/label$/);

  const results = {};
  for (const [name, config] of [["mobile", undefined], ["desktop", desktopConfig]]) {
    const run = await lighthouse(
      `${WEB}/dashboard`,
      { port: PORT, onlyCategories: ["performance"], disableStorageReset: true, output: "json", logLevel: "error" },
      config,
    );
    const lhr = run.lhr;
    results[name] = {
      score: Math.round(lhr.categories.performance.score * 100),
      fcp: lhr.audits["first-contentful-paint"].displayValue,
      lcp: lhr.audits["largest-contentful-paint"].displayValue,
      tbt: lhr.audits["total-blocking-time"].displayValue,
      cls: lhr.audits["cumulative-layout-shift"].displayValue,
      url: lhr.finalDisplayedUrl,
    };
  }
  await ctx.close();
  writeFileSync("test-results/lighthouse.json", JSON.stringify(results, null, 2));
  console.log(JSON.stringify(results, null, 2));
  const low = Object.entries(results).filter(([, r]) => r.score < 80);
  if (low.length) {
    console.error(`below 80: ${low.map(([n, r]) => `${n} ${r.score}`).join(", ")}`);
    process.exitCode = 1;
  }
} finally {
  for (const c of children) c.kill();
  if (process.platform === "win32")
    for (const c of children) spawnSync("taskkill", ["/pid", String(c.pid), "/t", "/f"], { stdio: "ignore" });
}
