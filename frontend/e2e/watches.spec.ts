import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

test("the measure chooser shows gaps and withholds medians without three supported dates", async ({ page }) => {
  const id = crypto.randomUUID();
  const watch = {
    id, provider: "FixtureJobs", source: "fixture", signature: "synthetic", windows: [30],
    scope: { role: "Data Analyst", country: "in", location: "Pune", seniority: null, work_mode: null,
      currency: "INR", days: 30 }, currency: "INR", version: "v2", next_slot: null, expires: null,
    zone: null, remaining: 0, note: null, can_schedule: false, paused: false, muted: false, threshold: null,
  };
  const points = [1, 8, 15, 22].map(day => ({
    run: crypto.randomUUID(), at: new Date(Date.UTC(2026, 0, day)).toISOString(),
    size: 20, median: day > 8 ? 900000 : null, reason: day === 8 ? "Incomplete search or review" : null,
    skills: { SQL: 10 }, snippets: 20, pay: 18,
  }));
  await page.route("**/api/v1/watches", route => route.fulfill({ json: [watch] }));
  await page.route("**/api/v1/watches/*/captures", route => route.fulfill({
    json: { ...watch, points, qualifying: 3, weekly: 2, alerts: [] },
  }));
  await page.goto("/watches/" + id);
  const chart = page.getByRole("list", { name: "Historical observations" });
  await expect(chart.getByText("Incomplete search or review")).toBeVisible();
  await expect(page.getByText(/2 consecutive qualifying weeks/)).toBeVisible();
  await page.getByLabel("Chart measure").selectOption("skill:SQL");
  await expect(chart.getByText("50.0%")).toHaveCount(3);
  await page.getByLabel("Chart measure").selectOption("pay");
  await expect(chart).toHaveCount(0);
  await expect(page.getByText(/2 of 3 qualifying dates/)).toBeVisible();
});

test("a private watch links a saved brief, persists alert review and can be paused or removed", async ({ page }) => {
  test.setTimeout(110000);
  await page.setViewportSize({ width: 320, height: 860 });
  await page.goto("/");
  const id = crypto.randomUUID();
  const path = "/api/v1/fixture/runs";
  const accepted = await page.request.post(path, {
    headers: { "X-Scout-Request": "1", "Origin": new URL(page.url()).origin },
    data: { request: "Data Analyst, Bengaluru, India, INR", run_id: id },
  });
  expect(accepted.status()).toBe(202);
  await expect.poll(async () => (await (await page.request.get(path + "/" + id)).json()).run?.status,
    { timeout: 60000 }).toBe("complete");
  await page.goto("/runs/fixture/" + id);
  await page.getByRole("link", { name: "Track market" }).click();
  await page.getByRole("button", { name: "Track", exact: true }).click();
  await expect(page.getByText("1 qualifying capture")).toBeVisible();
  await page.getByRole("button", { name: "Mark reviewed" }).click();
  await expect(page.getByText("No unread alerts.")).toBeVisible();
  await page.getByLabel(/Change threshold/).fill("30");
  await page.getByRole("button", { name: "Save threshold" }).click();
  await expect(page.getByRole("button", { name: "Save threshold" })).toBeEnabled();
  await page.reload();
  await expect(page.getByLabel(/Change threshold/)).toHaveValue("30");
  await expect(page.getByText("No unread alerts.")).toBeVisible();
  await page.getByText("Schedule synthetic captures").click();
  await expect(page.getByLabel("Time zone")).toHaveValue("Asia/Kolkata");
  await expect(page.getByRole("link", { name: /Open brief/ })).toHaveAttribute("href", "/runs/fixture/" + id);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  const audit = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"]).analyze();
  expect(audit.violations.map(v => [v.id, v.nodes.map(n => n.target)])).toEqual([]);
  await page.getByRole("button", { name: "Pause watch" }).click();
  await expect(page.getByRole("button", { name: "Resume watch" })).toBeVisible();
  await page.getByRole("button", { name: "Remove watch" }).click();
  await page.getByRole("button", { name: "Confirm removal" }).click();
  await expect(page.getByRole("heading", { name: "Follow a hiring market" })).toBeVisible();
});
