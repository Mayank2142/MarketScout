import { expect, test } from "@playwright/test";

test("signal lab explains skill overlap and links a pair to the unique supporting ads", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await page.getByLabel("Hiring request").fill("Data Analyst, Pune, India, INR");
  await page.getByRole("button", { name: "Start search" }).click();
  await page.getByRole("tab", { name: "Signal lab" }).click({ timeout: 30000 });
  const lab = page.locator(".sig");
  await lab.getByRole("button", { name: /Data Engineer/ }).click();
  await expect(lab.locator(".sig-detail")).toContainText("Apache Spark");
  await lab.getByLabel("Explore a skill").selectOption("SQL");
  const pair = lab.locator("details").filter({ hasText: "SQL + Tableau" });
  await expect(pair).toContainText("12 of 18");
  await pair.locator("summary").click();
  await expect(pair.getByRole("listitem")).toHaveCount(12);
  await lab.getByLabel("Explore a skill").selectOption("Tableau");
  await expect(lab.getByText("12 of 12 postings that require Tableau also require SQL.")).toBeVisible();
  await lab.getByRole("button", { name: "All mentions" }).click();
  await expect(lab.getByText(/incidental references/)).toBeVisible();
  expect(await lab.evaluate(el => el.scrollWidth <= el.clientWidth + 1)).toBe(true);
});
