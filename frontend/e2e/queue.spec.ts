import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

test("approve and reopen a three-city batch without duplicating a lost response", async ({ page }) => {
  test.setTimeout(150000);
  await page.setViewportSize({ width: 320, height: 850 });
  await page.goto("/");
  const panel = page.getByRole("region", { name: "City searches" });
  const open = panel.getByRole("button", { name: /Search multiple cities/ });
  await open.click();
  await panel.getByLabel("Batch role").selectOption({ label: "Data Analyst" });
  const keys: string[] = [];
  await page.route("**/fixture/batches", async route => {
    keys.push(route.request().postDataJSON().batch_id);
    if (keys.length === 1) {
      const response = await route.fetch();
      expect(response.status()).toBe(202);
      await route.abort("failed");
    } else await route.continue();
  });
  await panel.getByRole("button", { name: "Preview city searches" }).click();
  await expect(panel.locator(".mq-cities article")).toHaveCount(3);
  await expect(panel.getByText(/Combined cap/)).toContainText("18 jobs and 30 model");
  expect(keys).toHaveLength(0);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await panel.getByRole("button", { name: "Run synthetic searches" }).click();
  await panel.getByRole("button", { name: "Retry approved searches" }).click();
  await expect(panel.getByText(/Searches accepted/)).toBeVisible();
  expect(keys).toEqual([keys[0], keys[0]]);
  await expect(panel.locator(".mq-group").first().locator('[data-state="complete"], [data-state="partial"]'))
    .toHaveCount(3, { timeout: 90000 });
  const hrefs = await panel.locator(".mq-group").first().locator("li a").evaluateAll(links =>
    links.map(link => link.getAttribute("href")));
  expect(new Set(hrefs).size).toBe(3);
  await page.reload();
  await open.click();
  const group = panel.locator(".mq-group").first();
  await expect(group.getByRole("link", { name: /Compare available/ })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  const audit = await new AxeBuilder({ page }).include(".mq")
    .withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"]).analyze();
  expect(audit.violations.map(v => [v.id, v.nodes.map(n => n.target)])).toEqual([]);
  await group.getByRole("link", { name: /Compare available/ }).click();
  await expect(page.getByRole("heading", { name: "Decision memo" })).toBeVisible();
});
