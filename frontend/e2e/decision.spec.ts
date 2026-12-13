import { readFile } from "node:fs/promises";
import { expect, test } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

test("decision board keeps three-market differences and posting detail consistent across exports", async ({ page }) => {
  test.setTimeout(150000);
  const ids: string[] = [];
  for (const request of ["Data Analyst, Pune, India, INR", "Data Analyst, Indore, India, INR",
    "Senior Data Analyst, Mumbai, India, INR, remote only"]) {
    await page.goto("/");
    await page.getByLabel("Hiring request").fill(request);
    await page.getByRole("button", { name: "Start search" }).click();
    await expect(page.getByRole("heading", { name: "Brief overview" })).toBeVisible({ timeout: 30000 });
    ids.push(page.url().split("/").at(-1)!);
  }
  await page.getByRole("link", { name: "Saved briefs" }).click();
  for (const id of ids) {
    await page.getByLabel("Find a brief").fill(id);
    await page.getByRole("button", { name: "Search", exact: true }).click();
    const rows = page.getByRole("list", { name: "Matching briefs" });
    await expect(rows.locator("a")).toHaveAttribute("href", "/runs/fixture/" + id);
    await rows.getByRole("checkbox").check();
  }
  const preview = page.waitForResponse("**/api/v1/decision/preview");
  await page.getByRole("link", { name: "Compare briefs" }).click();
  const decision = await (await preview).json();
  const pairs = page.locator(".pair-result");
  await expect(pairs).toHaveCount(3);
  expect(decision.pairs[0].pay_label).toBe("+62,500 INR per year");
  expect(decision.pairs[0].disclosure_label).toMatch(/^-/);
  await page.getByLabel("Decision question").fill("Which markets support pay decisions?");
  await page.getByLabel("Human notes").fill("Validate independently");
  const download = async (name: string) => {
    const result = page.waitForEvent("download");
    await page.getByRole("button", { name }).click();
    return readFile(await (await result).path(), "utf8");
  };
  const json = JSON.parse(await download("Memo JSON"));
  const md = await download("Memo Markdown");
  expect(json.notes).toBe("Validate independently");
  expect(json.pairs).toEqual(decision.pairs);
  expect(md).toContain(json.notes);
  expect(json.markets[0].evidence[0].path).toContain("&digest=" + json.markets[0].evidence[0].digest);
  await page.reload();
  await expect(page.getByLabel("Human notes")).toHaveValue("");
  const reopen = async (memo: unknown) => {
    const chooser = page.waitForEvent("filechooser");
    await page.getByRole("button", { name: "Reopen saved memo" }).click();
    await (await chooser).setFiles({
      name: "private.json", mimeType: "application/json", buffer: Buffer.from(JSON.stringify(memo)),
    });
  };
  const changed = structuredClone(json);
  changed.markets[0].median = 999;
  await reopen(changed);
  await expect(page.getByText(/Could not restore this memo/)).toBeVisible();
  await expect(page.getByLabel("Human notes")).toHaveValue("");
  await reopen(json);
  await expect(page.getByLabel("Human notes")).toHaveValue(json.notes);
  await expect(page.getByLabel("Decision question")).toHaveValue(json.question);
  for (const [i, pair] of json.pairs.entries()) {
    if (i > 0) {
      expect(pair.result.median_difference).toBeNull();
      expect(pair.result.disclosure_difference).toBeNull();
      expect(pair.result.blockers.length).toBeGreaterThan(0);
    }
    for (const text of [pair.pay_label, pair.disclosure_label, ...pair.result.blockers]) {
      await expect(pairs.nth(i)).toContainText(text);
      expect(md).toContain(text);
    }
  }
  await page.setViewportSize({ width: 320, height: 810 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(320);
  await page.locator(".compare-card").nth(1).getByRole("link", { name: /search observed/ }).click();
  await expect(page.getByLabel("Finding to inspect")).toHaveValue("observed_postings");
  await page.getByText("Compensation explorer", { exact: true }).click();
  await expect(page.getByText(/Comparable base pay · 17 of 18/)).toBeVisible();
  await expect(page.getByText(/Annual median · INR .*lakh/)).toBeVisible();
  await page.getByText("Skill overlap matrix", { exact: true }).click();
  await expect(page.getByRole("region", { name: "Skill overlap table" })).toBeVisible();
  await page.locator(".refine summary").click();
  await page.getByRole("combobox", { name: "Comparable pay", exact: true }).selectOption("no", { timeout: 8000 });
  await expect(page.locator(".refine summary")).toContainText("1 of 18");
  await expect(page.getByText(/Comparable base pay · 17 of 18/)).toBeVisible();
  await page.getByRole("button", { name: "Clear filters" }).click();
  await expect(page.locator(".refine summary")).toContainText("18 of 18");
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(320);
  await page.getByLabel("Finding to inspect").selectOption("requested_skill_1");
  await page.getByRole("button", { name: "Why this figure?" }).click();
  await expect(page.getByRole("dialog").locator("blockquote")).toContainText("required");
  await page.keyboard.press("Escape");
  await expect(page.getByRole("button", { name: "Why this figure?" })).toBeFocused();
  const result = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"]).analyze();
  expect(result.violations.map(v => [v.id, v.nodes.map(n => n.target)])).toEqual([]);
});
