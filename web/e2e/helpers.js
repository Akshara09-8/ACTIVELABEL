import { expect } from "@playwright/test";

export const API = process.env.E2E_API_URL || "http://127.0.0.1:8020";
export const PAGES = ["/label", "/dashboard", "/settings"];

export async function signIn(page, email) {
  await page.goto("/login");
  await page.getByLabel("Email").fill(email);
  await page.getByRole("button", { name: "Sign in" }).click();
  // the first sign-in of a run reaches a freshly started API, which can take a while to answer
  await expect(page).not.toHaveURL(/\/login$/, { timeout: 30_000 });
}

export async function apiGet(page, path) {
  return page.evaluate(
    async ([api, p]) => {
      const token = localStorage.getItem("activelabel.devToken");
      const res = await fetch(api + p, { headers: { Authorization: `Bearer ${token}` } });
      return res.json();
    },
    [API, path],
  );
}

export async function useProject(page, name) {
  await page.getByLabel("Project").selectOption({ label: name });
}
