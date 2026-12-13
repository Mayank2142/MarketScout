import { expect, test } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

test("a local decision stays private and keeps section citations across reload", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 860 });
  await page.goto("/projects");
  await page.getByLabel("Project name").fill("Private board");
  await page.getByLabel(/Private notes/).fill("Never put this into a memo");
  await page.getByRole("button", { name: "Create project" }).click();
  await page.getByRole("link", { name: "Decision room" }).click();
  await page.getByLabel("Memo title").fill("Hiring scope");
  await page.getByLabel(/Memo sections/).fill("Validate the title.\nKeep the city fixed.");
  await page.getByLabel(/I reviewed this memo/).check();
  await page.getByRole("button", { name: "Save private memo" }).click();
  await page.getByLabel("Cite a section").selectOption("2");
  await page.getByLabel(/Comment visible/).fill("Confirm with the hiring lead.");
  await page.getByRole("button", { name: "Add comment" }).click();
  await expect(page.getByText("Comment · §2")).toBeVisible();
  await page.getByRole("button", { name: "Request changes" }).click();
  await expect(page.locator(".memo-paper")).toContainText("changes requested");
  await page.reload();
  await expect(page.getByText(/Confirm with the hiring lead/)).toBeVisible();
  await expect(page.getByText(/Never put/)).toHaveCount(0);
  await expect(page.getByText("Memo access")).toHaveCount(0);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  const { violations } = await new AxeBuilder({ page }).include(".memo")
    .withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
  expect(violations.map(v => [v.id, v.nodes.map(n => n.target)])).toEqual([]);
});
