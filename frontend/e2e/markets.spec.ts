import { expect, test } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

test("ask my markets stays within the selected runs and opens the cited posting", async ({ page }) => {
  test.setTimeout(120000);
  await page.setViewportSize({ width: 320, height: 810 });
  await page.goto("/");
  await page.getByRole("button", { name: "Load example project" }).click();
  const panel = page.getByRole("region", { name: "Ask my markets" });
  await expect(panel.getByRole("checkbox")).toHaveCount(2, { timeout: 60000 });
  const calls: string[] = [];
  page.on("request", request => {
    if (request.method() === "POST" && !/projects\/[^/]+\/(questions|pins|open)$/.test(request.url())) {
      calls.push(request.url());
    }
  });
  const input = panel.getByLabel("Market question");
  const ask = async (text: string) => {
    await input.fill(text);
    await input.press("Control+Enter");
    await expect(panel.locator(".ask-result")).toBeVisible();
  };
  await ask("How many ads require both SQL and Python?");
  await expect(panel.locator("article")).toHaveCount(2);
  await expect(panel.getByText(/18 of 18 postings with text/)).toHaveCount(2);
  await ask("Compare median pay");
  await expect(panel.locator("article")).toHaveCount(1);
  await expect(panel.getByRole("link")).toHaveCount(2);
  await ask("Is Mumbai higher than Bengaluru?");
  await expect(panel.getByText(/Which metric/)).toBeVisible();
  await ask("How long to hire?");
  await expect(panel.getByText(/Hiring duration/)).toBeVisible();
  await panel.getByRole("checkbox").nth(1).uncheck();
  await ask("Median salary in Mumbai");
  await expect(panel.getByText(/Clarification needed/)).toBeVisible();
  await expect(panel.getByRole("link")).toHaveCount(0);
  await ask("Show Python requirements");
  await expect(panel.getByText(/Examples only/)).toBeVisible();
  await panel.getByRole("button", { name: "Pin source finding" }).first().click();
  await expect(panel.getByText("Source finding pinned").first()).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  const result = await new AxeBuilder({ page }).include(".ask-markets")
    .withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"]).analyze();
  expect(result.violations.map(v => [v.id, v.nodes.map(n => n.target)])).toEqual([]);
  await panel.getByRole("link").first().click();
  await expect(page.getByLabel("Finding to inspect")).toHaveValue("observed_postings");
  await expect(page.getByLabel("Search postings")).toHaveValue(/^fixture:in:/);
  await expect(page.getByText("1 posting · Page 1 of 1")).toBeVisible();
  await page.goBack();
  await expect(input).toHaveValue("");
  expect(calls).toEqual([]);
});
