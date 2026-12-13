import { expect, test, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

async function accessible(page: Page) {
  await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  const { violations } = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"]).analyze();
  expect(violations.map(v => [v.id, v.nodes.map(n => n.target)])).toEqual([]);
}

test("project example, draft protection and India shortlist work without live providers", async ({ page, browserName }) => {
  test.setTimeout(100_000);
  const live: string[] = [];
  page.on("request", req => { if (req.url().includes("/live/") || req.url().endsWith("/questions")) live.push(req.url()); });
  await page.goto("/");
  const field = page.getByLabel("Hiring request");
  await field.fill("My unfinished search");
  await page.getByRole("button", { name: "Browse India roles" }).click();
  const city = page.getByLabel("Location in India");
  for (const name of ["Mumbai", "Pune", "Delhi"]) {
    await city.selectOption(name);
    await page.getByRole("button", { name: /Shortlist city/ }).click();
  }
  await expect(page.getByRole("button", { name: /Shortlist city/ })).toBeDisabled();
  await page.getByRole("button", { name: "Mumbai", exact: true }).click();
  await page.getByLabel("Seniority").selectOption("Senior");
  await page.getByLabel("Search window").selectOption("14");
  await page.getByLabel("Work mode").selectOption("hybrid");
  await page.getByLabel("Filter roles").fill("finance analyst");
  await page.getByRole("button", { name: "Financial Analyst", exact: true }).click();
  await expect(field).toHaveValue("My unfinished search");
  await page.getByRole("button", { name: "Replace request" }).click();
  const draft = "Senior Financial Analyst, Mumbai, India, hybrid, past 14 days, INR";
  await expect(field).toHaveValue(draft);
  await page.getByRole("button", { name: "Load example project" }).click();
  await expect(page.locator(".market-card")).toHaveCount(2, { timeout: 60_000 });
  await expect(page.getByRole("table")).toBeVisible();
  if (browserName === "chromium") {
    await page.emulateMedia({ reducedMotion: "no-preference" });
    await expect(page.locator(".instrument canvas")).toHaveCount(0);
    await page.getByRole("button", { name: "Explore in 3D" }).click();
    await page.getByRole("button", { name: "Inspect layers" }).click({ timeout: 30_000 });
    await page.locator(".instrument-layer").filter({ hasText: "Skills" }).click();
    await expect(page.getByLabel("Finding to inspect")).toHaveValue(/requested_skill/);
    await page.emulateMedia({ reducedMotion: "reduce" });
    await expect(page.locator(".instrument-poster")).toHaveCSS("opacity", "1");
    await expect(page.locator(".instrument canvas")).toHaveCount(0, { timeout: 30_000 });
  }
  await page.getByRole("link", { name: "Market Scout home" }).click();
  await expect(field).toHaveValue(draft);
  await expect(page.getByRole("link", { name: /Resume · Example/ }).first()).toBeVisible();
  expect(live).toEqual([]);
});

for (const width of [320, 1280]) {
  test("project board at " + width + "px keeps saved evidence filters without WebGL or model calls", async ({ page }) => {
    test.setTimeout(110_000);
    await page.setViewportSize({ width, height: 840 });
    await page.emulateMedia({ reducedMotion: "no-preference" });
    await page.addInitScript(() => {
      const original = HTMLCanvasElement.prototype.getContext;
      Object.defineProperty(HTMLCanvasElement.prototype, "getContext", {
        value: function (this: HTMLCanvasElement, kind: string, ...args: unknown[]) {
          return kind === "webgl2" ? null : Reflect.apply(original, this, [kind, ...args]);
        },
      });
    });
    const ids: string[] = [];
    for (const city of ["Pune", "Hyderabad"]) {
      await page.goto("/");
      await page.getByLabel("Hiring request").fill("Software Engineer, " + city + ", India, INR");
      await page.getByRole("button", { name: "Start search" }).click();
      await expect(page.getByRole("heading", { name: "Brief overview" })).toBeVisible({ timeout: 30_000 });
      ids.push(page.url().split("/").at(-1)!.slice(0, 8));
    }
    const calls: string[] = [];
    page.on("request", req => {
      if (req.method() === "POST" && !req.url().includes("/api/v1/projects")) calls.push(req.url());
    });
    await page.keyboard.press("Control+k");
    await page.getByLabel("Filter commands").fill("Projects");
    await page.keyboard.press("Tab");
    await page.keyboard.press("Enter");
    await page.getByLabel("Project name").fill("Engineering " + width);
    await page.getByRole("button", { name: "Create project" }).click();
    await page.getByRole("button", { name: "Attach saved brief" }).click();
    for (const id of ids) {
      await page.getByRole("button", { name: new RegExp("^Attach .*" + id) }).click();
      await expect(page.getByRole("button", { name: new RegExp("^Attached .*" + id) })).toBeDisabled();
    }
    await page.getByRole("button", { name: "Close brief picker" }).click();
    await expect(page.locator(".market-card:visible")).toHaveCount(width === 320 ? 1 : 2);
    if (width > 760) {
      await page.getByRole("button", { name: "Explore in 3D" }).click();
      await expect(page.getByRole("button", { name: "3D unavailable" })).toBeVisible();
    }
    await page.getByLabel("Selected market").selectOption({ index: 1 });
    const card = page.locator(".market-card[data-selected=true]");
    await card.locator(".skill-chip").first().click();
    await expect(page.getByLabel("Finding to inspect")).toHaveValue(/requested_skill/);
    await page.getByRole("button", { name: "Pin citation" }).click();
    await expect(page.getByRole("button", { name: "Unpin citation" })).toBeVisible();
    await page.getByLabel("Search postings").fill("Engineer");
    await page.getByLabel("Sort postings").selectOption("employer");
    await expect(page.getByRole("table")).toBeVisible();
    await accessible(page);
    if (width === 1280) {
      await page.setViewportSize({ width: 640, height: 420 });
      await accessible(page);
      await page.setViewportSize({ width, height: 840 });
    }
    await card.getByRole("link", { name: "Open brief" }).click();
    await expect(page.getByRole("heading", { name: "Brief overview" })).toBeVisible();
    await page.goBack();
    await expect(page.getByLabel("Search postings")).toHaveValue("Engineer");
    await expect(page.getByLabel("Sort postings")).toHaveValue("employer");
    await expect(page.getByRole("button", { name: "Unpin citation" })).toBeVisible();
    await page.getByRole("button", { name: "Archive project" }).click();
    await page.getByRole("button", { name: "Restore project" }).click();
    await expect(page.getByRole("button", { name: "Archive project" })).toBeVisible();
    expect(calls).toEqual([]);
  });
}
