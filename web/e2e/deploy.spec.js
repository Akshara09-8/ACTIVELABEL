// Phase 6 tests: the free-hosting cold start and the 404 page.
import { expect, test } from "@playwright/test";

test("a sleeping server shows a waking-up message, then goes away", async ({ page }) => {
  // the API is "asleep" for its first 6 s: every health check before then waits until it wakes
  const wakesAt = Date.now() + 6000;
  await page.route("**/health", async (route) => {
    const left = wakesAt - Date.now();
    if (left > 0) await new Promise((r) => setTimeout(r, left));
    await route.continue();
  });
  await page.goto("/login");
  await expect(page.getByTestId("waking-up")).toContainText("Waking up the server");
  await expect(page.getByTestId("waking-up")).toBeHidden({ timeout: 30_000 });
});

test("unknown pages show a custom 404", async ({ page }) => {
  await page.goto("/no-such-page");
  await expect(page.getByRole("heading", { name: "This page does not exist" })).toBeVisible();
  await page.getByRole("link", { name: "Sign in" }).click();
  await expect(page).toHaveURL(/\/login$/);
});
