// Records the ~2-minute backup walkthrough video and the README screenshots from the real app.
// Usage (from web/):  node e2e/walkthrough.mjs
// Writes ../docs/media/walkthrough.webm and ../docs/screenshots/{login,label,dashboard,settings}.png
import { spawn, spawnSync } from "node:child_process";
import { copyFileSync, mkdirSync, mkdtempSync, readFileSync, readdirSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { chromium } from "@playwright/test";

const API = "http://127.0.0.1:8022";
const WEB = "http://127.0.0.1:5192";
const py = process.platform === "win32" ? ".venv\\Scripts\\python.exe" : ".venv/bin/python";
const env = {
  ...process.env,
  DATABASE_URL: "sqlite:///data/walkthrough.db",
  AUTH_DEV_LOGIN: "1",
  ADMIN_EMAILS: "admin@example.com",
  CORS_ORIGINS: WEB,
};
const SIZE = { width: 1280, height: 720 };
const wait = (ms) => new Promise((r) => setTimeout(r, ms));

async function up(url) {
  for (let i = 0; i < 240; i++) {
    try {
      if ((await fetch(url)).ok) return;
    } catch {
      /* not yet */
    }
    await wait(500);
  }
  throw new Error(`${url} did not start`);
}

async function caption(page, text, ms = 3500) {
  await page.evaluate((t) => {
    let el = document.getElementById("walkthrough-caption");
    if (!el) {
      el = document.createElement("div");
      el.id = "walkthrough-caption";
      el.style.cssText =
        "position:fixed;left:50%;bottom:28px;transform:translateX(-50%);z-index:9999;max-width:900px;" +
        "padding:12px 20px;border-radius:12px;background:rgba(14,19,29,.92);border:1px solid #7C9CFF;" +
        "color:#E7EBF3;font:600 18px/1.4 Inter,system-ui,sans-serif;text-align:center;box-shadow:0 8px 30px #0008";
      document.body.appendChild(el);
    }
    el.textContent = t;
  }, text);
  await wait(ms);
}

async function shot(page, path, fullPage = false) {
  await page.evaluate(() => document.getElementById("walkthrough-caption")?.remove());
  await page.screenshot({ path, fullPage });
}

async function signIn(page, email) {
  await page.goto(`${WEB}/login`);
  await page.getByLabel("Email").pressSequentially(email, { delay: 40 });
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.waitForURL((u) => !u.pathname.endsWith("/login"));
}

const children = [];
try {
  spawnSync(
    py,
    ["-m", "api.seed_demo", "--fresh", "--batch-size", "6", "--prelabel-rounds", "5", "--truth-out", "data/walkthrough_truth.json"],
    { cwd: "..", env, stdio: "inherit" },
  );
  const truth = JSON.parse(readFileSync("../data/walkthrough_truth.json", "utf8"));
  children.push(spawn(py, ["-m", "uvicorn", "api.main:app", "--port", "8022"], { cwd: "..", env, stdio: "ignore" }));
  const built = spawnSync(process.execPath, ["node_modules/vite/bin/vite.js", "build"], {
    env: { ...process.env, VITE_API_URL: API },
    stdio: "inherit",
  });
  if (built.status !== 0) throw new Error("build failed");
  children.push(
    spawn(process.execPath, ["node_modules/vite/bin/vite.js", "preview", "--host", "127.0.0.1", "--port", "5192", "--strictPort"], {
      stdio: "ignore",
    }),
  );
  await Promise.all([up(`${API}/health`), up(WEB)]);

  const videoDir = mkdtempSync(join(tmpdir(), "walkthrough-"));
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: SIZE, recordVideo: { dir: videoDir, size: SIZE } });
  const page = await ctx.newPage();
  mkdirSync("../docs/screenshots", { recursive: true });
  mkdirSync("../docs/media", { recursive: true });

  // 1. the question
  await page.goto(`${WEB}/login`);
  await shot(page, "../docs/screenshots/login.png");
  await caption(page, "ActiveLabel: if an expert can only label 5% of the clips, which 5% should they label?", 5000);
  await caption(page, "The model picks the clips it is least sure about. People label them. It retrains.", 4500);

  // 2. annotator labels a batch with the keyboard
  await signIn(page, "annotator@example.com");
  await page.getByTestId("clip-heading").waitFor();
  await shot(page, "../docs/screenshots/label.png");
  await caption(page, "An annotator signs in and gets one clip at a time, with the reason it was picked.", 5000);
  await caption(page, "Keys 1-3 pick negative, neutral or positive. Enter submits. S skips.", 4000);
  for (let i = 0; i < 6; i++) {
    // the demo data is synthetic, so the "expert" answer is known; a person would watch the clip
    const key = (await page.getByTestId("media-placeholder").innerText()).match(/Clip (\S+)/)[1];
    await page.keyboard.press(String(truth[key] + 1));
    await wait(900);
    await page.keyboard.press("Enter");
    await wait(1300);
  }
  await page.getByTestId("notice").waitFor();
  await caption(page, "Finishing the batch retrains the model and queues the next uncertain clips.", 5000);

  // 3. dashboard
  await page.getByRole("link", { name: "Dashboard" }).click();
  await page.getByTestId("curve-chart").waitFor();
  await caption(page, "The dashboard shows the learning curve: one point per round, on a fixed test set.", 5000);
  await caption(page, "(Demo data: the earlier rounds were labelled by a simulated expert.)", 3500);
  const chart = page.getByTestId("curve-chart");
  const box = await chart.boundingBox();
  for (const f of [0.2, 0.6, 0.95]) {
    await page.mouse.move(box.x + box.width * f, box.y + box.height / 2, { steps: 12 });
    await wait(900);
  }
  await page.getByText("Show the numbers").click();
  await caption(page, "Every point is also in a table, read straight from the API.", 4000);

  // 4. admin settings
  await page.getByRole("button", { name: "Sign out" }).click();
  await signIn(page, "admin@example.com");
  await page.goto(`${WEB}/settings`);
  await page.getByRole("heading", { name: "Project settings" }).waitFor();
  await caption(page, "Admins choose the strategy, the label budget and the batch size.", 4500);
  await page.getByRole("radio", { name: /k-means/i }).click();
  await wait(800);
  await page.getByRole("radio", { name: /least confidence/i }).click();
  await page.getByRole("button", { name: "Start next round" }).hover();
  await caption(page, "They can start a round, export the labels as CSV, and invite annotators.", 4500);
  await page.getByLabel("Invite someone").pressSequentially("friend@example.com", { delay: 40 });
  await caption(page, "Inviting by email: the invite links up the first time that person signs in.", 4000);
  await shot(page, "../docs/screenshots/settings.png", true);

  await page.goto(`${WEB}/dashboard`);
  await page.getByTestId("curve-chart").waitFor();
  await shot(page, "../docs/screenshots/dashboard.png", true);

  // 5. the finding
  await caption(page, "The offline experiment on CMU-MOSEI (facial + text features):", 4000);
  await caption(page, "uncertainty sampling reaches with 5% of the labels what random picking needs 10% for.", 6000);
  await caption(page, "Random is hard to beat when features are weak; uncertainty pays off once they are informative.", 6000);

  // 6. guest view
  await page.getByRole("button", { name: "Sign out" }).click();
  await signIn(page, "guest@example.com");
  await caption(page, "Guests see the results only. Projects they are not part of stay invisible.", 5000);

  await ctx.close();
  await browser.close();
  const file = readdirSync(videoDir).find((f) => f.endsWith(".webm"));
  copyFileSync(join(videoDir, file), "../docs/media/walkthrough.webm");
  console.log("wrote ../docs/media/walkthrough.webm and 4 screenshots");
} finally {
  for (const c of children) c.kill();
  if (process.platform === "win32")
    for (const c of children) spawnSync("taskkill", ["/pid", String(c.pid), "/t", "/f"], { stdio: "ignore" });
}
