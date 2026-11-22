// Phase 5 tests. They run in order against one freshly seeded database (see playwright.config.js):
// project "Sentiment demo" (round 1 done, batches of 5) and "Fresh project" (no rounds yet).
import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";
import { PAGES, apiGet, signIn, useProject } from "./helpers";

test.describe.configure({ mode: "serial" });

// --- major ---------------------------------------------------------------------------------------
test("sign in, label 5 clips, finish the batch, dashboard shows a new point", async ({ page }) => {
  await signIn(page, "annotator@example.com");
  await expect(page).toHaveURL(/\/label$/);
  const before = await apiGet(page, "/projects/1/metrics");

  for (let i = 1; i <= 5; i++) {
    await expect(page.getByTestId("clip-heading")).toContainText(`clip ${i} of 5`);
    await page.getByRole("radio", { name: /positive/i }).click();
    await page.getByRole("button", { name: "Submit and next (Enter)" }).click();
  }
  await expect(page.getByTestId("notice")).toContainText("Batch finished");
  await expect(page.getByTestId("clip-heading")).toContainText("Round 2 · clip 1 of 5");

  await page.getByRole("link", { name: "Dashboard" }).click();
  await expect(page.getByTestId("stat-rounds")).toHaveText(String(before.length + 1));
  await page.getByText("Show the numbers").click();
  await expect(page.getByTestId("metrics-table").locator("tbody tr")).toHaveCount(before.length + 1);
});

test("keyboard labelling: 1-3 pick a label, Enter submits, S skips", async ({ page }) => {
  await signIn(page, "annotator@example.com");
  const heading = page.getByTestId("clip-heading");
  await expect(heading).toContainText("clip 1 of 5");
  for (const [key, name] of [["1", /negative/i], ["2", /neutral/i], ["3", /positive/i]]) {
    await page.keyboard.press(key);
    await expect(page.getByRole("radio", { name })).toHaveAttribute("aria-checked", "true");
  }
  await page.keyboard.press("Enter");
  await expect(heading).toContainText("clip 2 of 5");
  const skipped = await page.getByTestId("media-placeholder").innerText();
  await page.keyboard.press("s");
  await expect(heading).toContainText("clip 3 of 5");
  await expect(page.getByTestId("media-placeholder")).not.toHaveText(skipped);
  // Enter with nothing picked does nothing
  await page.keyboard.press("Enter");
  await expect(heading).toContainText("clip 3 of 5");
});

test("dashboard curve matches the API's /metrics values", async ({ page }) => {
  await signIn(page, "admin@example.com");
  await page.goto("/dashboard");
  await useProject(page, "Sentiment demo");
  const metrics = await apiGet(page, "/projects/1/metrics");
  expect(metrics.length).toBeGreaterThanOrEqual(2);

  await page.getByText("Show the numbers").click();
  const rows = page.getByTestId("metrics-table").locator("tbody tr");
  await expect(rows).toHaveCount(metrics.length);
  for (const [i, m] of metrics.entries()) {
    await expect(rows.nth(i)).toHaveText(
      [m.round, m.n_labelled, m.macro_f1.toFixed(3), m.accuracy.toFixed(3)].join(""),
    );
  }
  // one dot per round on each of the two lines
  const chart = page.getByTestId("curve-chart");
  await expect(chart.locator("circle.dot")).toHaveCount(2 * metrics.length);
  const last = metrics[metrics.length - 1];
  await expect(chart).toContainText(`Macro-F1 ${last.macro_f1.toFixed(2)}`);
  await expect(page.getByTestId("stat-f1")).toHaveText(last.macro_f1.toFixed(3));
});

// --- minor ---------------------------------------------------------------------------------------
test("every page passes WCAG 2 AA checks (axe)", async ({ page }) => {
  const check = async (where) => {
    const res = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
    const found = res.violations.map((v) => `${where}: ${v.id} (${v.nodes.length}) ${v.help}`);
    expect(found).toEqual([]);
  };
  await page.goto("/login");
  await check("/login");
  await signIn(page, "admin@example.com");
  for (const path of PAGES) {
    await page.goto(path);
    await page.waitForLoadState("networkidle");
    await check(path);
  }
});

test("layout fits a 375 px wide phone", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 });
  const fits = async (where) => {
    const width = await page.evaluate(() => document.documentElement.scrollWidth);
    expect(width, `${where} scrolls sideways`).toBeLessThanOrEqual(375);
  };
  await page.goto("/login");
  await fits("/login");
  await signIn(page, "admin@example.com");
  for (const path of PAGES) {
    await page.goto(path);
    await page.waitForLoadState("networkidle");
    await fits(path);
  }
});

test("loading and empty states are shown", async ({ page }) => {
  await signIn(page, "admin@example.com");
  await useProject(page, "Fresh project");
  await page.goto("/label");
  await expect(page.getByTestId("empty-state")).toContainText("No batch to label yet");
  await page.goto("/dashboard");
  await expect(page.getByTestId("empty-state")).toContainText("No rounds yet");

  // slow API: the labelling page says it is loading instead of showing nothing
  await useProject(page, "Sentiment demo");
  await page.route("**/queue?n=1", async (route) => {
    await new Promise((r) => setTimeout(r, 1500));
    await route.continue();
  });
  await page.goto("/label");
  await expect(page.getByRole("status")).toContainText("Fetching your next clip");
  await expect(page.getByTestId("clip-heading")).toBeVisible();
});

test("guests see results but no labelling", async ({ page }) => {
  await signIn(page, "guest@example.com");
  await expect(page).toHaveURL(/\/dashboard$/);
  await expect(page.getByRole("link", { name: "Label", exact: true })).toHaveCount(0);
  await page.goto("/label");
  await expect(page.getByTestId("empty-state")).toContainText("Guests can view results only");
});

test("signing out in one tab signs out every tab", async ({ context }) => {
  const one = await context.newPage();
  await signIn(one, "annotator@example.com");
  const two = await context.newPage();
  await two.goto("/dashboard");
  await expect(two.getByTestId("stat-rounds")).toBeVisible();
  await one.getByRole("button", { name: "Sign out" }).click();
  await expect(one).toHaveURL(/\/login$/);
  await expect(two).toHaveURL(/\/login$/);
});
