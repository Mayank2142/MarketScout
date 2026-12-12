import { resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { expect, test, type Page } from "@playwright/test";

const output = fileURLToPath(new URL("../../output/playwright/review", import.meta.url));
const sizes = [[375, 812], [430, 932], [768, 1024], [1024, 768], [1440, 900], [1920, 1080]];

async function openFixtureReport(page: Page) {
  await page.getByRole("button", { name: /Data Analyst · Austin/ }).click();
  const [accepted] = await Promise.all([
    page.waitForResponse((response) => response.request().method() === "POST"
      && new URL(response.url()).pathname === "/api/v1/fixture/runs"),
    page.getByRole("button", { name: "Start search" }).click(),
  ]);
  expect(accepted.status()).toBe(202);
  const { run_id } = await accepted.json();
  await expect(page).toHaveURL(new RegExp(`/runs/fixture/${run_id}$`));
  await expect(page.getByRole("heading", { name: "Brief overview" })).toBeVisible({ timeout: 30_000 });
}

test("workspace has a static poster and fits representative viewports", async ({ page, browserName }) => {
  test.skip(browserName !== "chromium", "Chrome is used for the reference captures.");
  for (const [width, height] of sizes) {
    await page.setViewportSize({ width, height });
    await page.goto("/");
    await expect(page.getByRole("heading", { name: "Read the hiring market." })).toBeVisible();
    const poster = page.locator(".instrument-poster");
    await expect.poll(() => poster.evaluate((image: HTMLImageElement) => image.naturalWidth)).toBeGreaterThan(0);
    await expect(page.locator(".instrument canvas")).toHaveCount(0);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
    await page.screenshot({ path: resolve(output, `workspace-${width}x${height}.png`) });
  }
});

test("WebGL instrument renders, exposes layers, and stays separate from the form", async ({ page, browserName }) => {
  test.skip(browserName !== "chromium", "The real-time scene uses the Chrome reference renderer.");
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.emulateMedia({ reducedMotion: "no-preference" });
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await page.goto("/");
  const open = page.getByRole("button", { name: "Explore in 3D" });
  await expect(page.locator(".instrument canvas")).toHaveCount(0);
  await open.click();
  const control = page.getByRole("button", { name: "Inspect layers" });
  await expect(control).toBeVisible({ timeout: 25_000 });
  await expect(page.locator(".instrument canvas")).toBeVisible();
  await page.screenshot({ path: resolve(output, "workspace-webgl-1440x900.png") });
  await control.focus();
  await page.keyboard.press("Enter");
  await expect(control).toHaveAttribute("aria-pressed", "true");
  await page.screenshot({ path: resolve(output, "workspace-3d-layers-1440x900.png") });
  await expect(page.getByRole("button", { name: "Start search" })).toBeEnabled();
  expect(errors).toEqual([]);
});

test("missing WebGL context uses the same still and leaves the workspace usable", async ({ page }) => {
  test.setTimeout(75_000);
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.emulateMedia({ reducedMotion: "no-preference" });
  await page.addInitScript(() => {
    const original = HTMLCanvasElement.prototype.getContext;
    Object.defineProperty(HTMLCanvasElement.prototype, "getContext", {
      value: function (this: HTMLCanvasElement, kind: string, ...args: unknown[]) {
        if (kind.startsWith("webgl")) return null;
        return Reflect.apply(original, this, [kind, ...args]);
      },
    });
  });
  await page.goto("/");
  await expect.poll(() => page.locator(".instrument-poster").evaluate(
    (image: HTMLImageElement) => image.naturalWidth,
  )).toBeGreaterThan(0);
  await page.getByRole("button", { name: "Explore in 3D" }).click();
  await expect(page.getByRole("button", { name: "3D unavailable" })).toBeVisible();
  await expect(page.locator(".instrument")).toHaveAttribute("data-interactive", "false");
  await openFixtureReport(page);
});

test("report and evidence are usable at phone and desktop widths", async ({ page, browserName }) => {
  test.skip(browserName !== "chromium", "Chrome is used for the reference captures.");
  test.setTimeout(75_000);
  await page.goto("/");
  await openFixtureReport(page);
  for (const [width, height] of [[375, 812], [1440, 900]]) {
    await page.setViewportSize({ width, height });
    await page.getByRole("tab", { name: "Findings" }).click();
    await page.evaluate(() => window.scrollTo(0, 0));
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
    await page.screenshot({ path: resolve(output, `brief-${width}x${height}.png`) });
    await page.getByRole("tab", { name: "Evidence" }).click();
    await expect(page.getByRole("region", { name: "Supporting postings table" })).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
    await page.getByLabel("Finding to inspect").selectOption("pay_median");
    await expect(page.getByRole("columnheader", { name: "Annual midpoint" })).toBeVisible();
    await page.getByRole("tablist", { name: "Brief data" }).evaluate((tabs) => tabs.scrollIntoView({ block: "center" }));
    await page.screenshot({ path: resolve(output, `evidence-${width}x${height}.png`) });
  }
});
