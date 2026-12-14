import { readFile } from "node:fs/promises";
import { expect, test, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

async function start(page: Page, example: RegExp) {
  await page.goto("/");
  await page.getByRole("button", { name: example }).click();
  await page.getByRole("button", { name: "Start search" }).click();
  await expect(page).toHaveURL(/\/runs\/fixture\/[a-f0-9-]+$/);
  return page.url().split("/").at(-1)!;
}

async function checkAccess(page: Page) {
  const results = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"]).analyze();
  expect(results.violations, JSON.stringify(results.violations.map(({ id, nodes }) =>
    ({ id, nodes: nodes.map((node) => node.target) })))).toEqual([]);
}

test("browses Indian roles on mobile and opens a finance brief", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await page.getByRole("button", { name: "Browse India roles" }).click();
  await page.getByLabel("Location in India").selectOption("India");
  await page.getByLabel(/Use INR for this search/).uncheck();
  await page.getByRole("button", { name: "Software Engineer", exact: true }).click();
  await expect(page.getByLabel("Hiring request")).toHaveValue("Software Engineer, India");
  await page.getByRole("button", { name: "Browse India roles" }).click();
  await page.getByLabel(/Use INR for this search/).check();
  await page.getByLabel("Location in India").selectOption("Mumbai");
  await page.getByRole("combobox", { name: "Category" }).selectOption("Finance, banking & accounting");
  await page.getByLabel("Filter roles").fill("finance analyst");
  await page.getByRole("button", { name: "Financial Analyst", exact: true }).click();
  await expect(page.getByLabel("Hiring request")).toHaveValue("Financial Analyst, Mumbai, India, INR");
  await page.getByRole("button", { name: "Start search" }).click();
  await expect(page.getByRole("heading", { name: "Brief overview" })).toBeVisible();
  const run = page.url().split("/").at(-1);
  const response = await page.request.get("/api/v1/fixture/runs/" + run + "/export/json");
  const report = await response.json();
  expect(report.recommendations.salary_band.currency).toBe("INR");
  expect(report.recommendations.skills).toContain("Financial Modeling");
  expect(report.run_notes.versions.data_policy).toBe("fixture-v1");
  expect(report.insights[0].reference).toMatchObject({
    source: "fixture", run_id: run, finding_id: report.insights[0].id,
  });
  await page.getByRole("tab", { name: "Run notes" }).click();
  await page.getByText("Evidence versions", { exact: true }).click();
  await expect(page.getByText("fixture-v1", { exact: true })).toBeVisible();
});

test("applies seniority, remote-only and an explicit window to fixture evidence", async ({ page }) => {
  await page.goto("/");
  await page.getByLabel("Hiring request").fill("Senior Data Analyst, Austin, Texas, remote only, past 14 days");
  await page.getByRole("checkbox", { name: "Review search plan before fetching jobs" }).check();
  await page.getByRole("button", { name: "Start search" }).click();
  const plan = page.getByRole("region", { name: "Review search plan" });
  await expect(plan.getByText("senior", { exact: true })).toBeVisible();
  await expect(plan.getByText("remote", { exact: true })).toBeVisible();
  await expect(plan.getByText("14 days before search begins")).toBeVisible();
  await plan.getByRole("button", { name: "Approve and search" }).click();
  await expect(page.getByRole("heading", { name: "Brief overview" })).toBeVisible();
  await expect(page.getByText("Insufficient sample", { exact: true })).toBeVisible();
  await page.getByRole("tab", { name: "Run notes" }).click();
  await expect(page.getByText(/The search found 1 of 50 targeted relevant postings/)).toBeVisible();
  await expect(page.getByText("3 of 3 retrieved, 3 exhausted")).toBeVisible();
});

test("saves currency, edits a checkpointed search plan, and shows the approved scope", async ({ page }) => {
  test.setTimeout(90_000);
  await page.goto("/");
  try {
    await page.getByRole("link", { name: "Settings" }).click();
    const provider = page.getByLabel("AI provider", { exact: true });
    await expect(provider).toHaveValue("gemini");
    await expect(provider.locator('option[value="openai"]')).toBeDisabled();
    await expect(page.getByRole("button", { name: "Save provider" })).toBeDisabled();
    const currency = page.getByLabel("Default report currency");
    await currency.selectOption("CAD");
    await page.getByRole("button", { name: "Save preference" }).click();
    await expect(page.getByText("Preference saved.", { exact: true })).toBeVisible();
    await page.reload();
    await expect(currency).toHaveValue("CAD");
    await checkAccess(page);

    await page.getByRole("link", { name: "Market Scout home" }).click();
    await page.getByRole("button", { name: /Data Analyst · Austin/ }).click();
    await page.getByRole("checkbox", { name: "Review search plan before fetching jobs" }).check();
    await page.getByRole("button", { name: "Start search" }).click();
    const heading = page.getByRole("heading", { name: "Review search plan" });
    await expect(heading).toBeVisible();
    const path = new URL(page.url()).pathname;
    const id = path.split("/").at(-1);
    const waiting = await (await page.request.get("/api/v1/fixture/runs/" + id)).json();
    expect(waiting.run.progress_counts.jobs_calls).toBe(0);
    await page.reload();
    await expect(heading).toBeVisible();
    await expect(page.getByText("CAD", { exact: true })).toBeVisible();
    await page.setViewportSize({ width: 375, height: 812 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375);
    await checkAccess(page);
    await page.getByLabel("Relevant-posting target").fill("3");
    await page.getByRole("checkbox", { name: "Allow the window to widen to 60 days" }).uncheck();
    await page.getByRole("checkbox", { name: "Analytics Analyst", exact: true }).uncheck();
    await page.getByRole("button", { name: "Approve and search" }).click();
    await expect(page.getByRole("heading", { name: "Brief overview" })).toBeVisible();
    expect(new URL(page.url()).pathname).toBe(path);
    await page.getByRole("tab", { name: "Run notes" }).click();
    await expect(page.getByText("CAD (saved preference)")).toBeVisible();
    await page.getByText("Search-plan approval", { exact: true }).click();
    await expect(page.getByText(/3 relevant postings · up to 30 days/)).toBeVisible();
  } finally {
    await page.request.post("/api/v1/settings/preferences", {
      headers: { "X-Scout-Request": "1", Origin: new URL(page.url()).origin },
      data: { preferred_currency: null },
    });
  }
});

test("a location-only edit preserves the requested currency and reopens approval", async ({ page }) => {
  test.setTimeout(90_000);
  await page.goto("/");
  await page.getByLabel("Hiring request").fill("Data Analyst, Austin, Texas, USD");
  await page.getByRole("checkbox", { name: "Review search plan before fetching jobs" }).check();
  await page.getByRole("button", { name: "Start search" }).click();
  const plan = page.getByRole("region", { name: "Review search plan" });
  await expect(plan.getByText("USD", { exact: true })).toBeVisible();
  const id = new URL(page.url()).pathname.split("/").at(-1);
  const apiPath = "/api/v1/fixture/runs/" + id;
  const original = (await (await page.request.get(apiPath)).json()).run;
  await plan.getByRole("button", { name: "Change role or location" }).click();
  await plan.getByLabel("Hiring location").fill("Denver, Colorado");
  await plan.getByRole("button", { name: "Rebuild search plan" }).click();
  await expect(plan.getByText("Denver, Colorado · US")).toBeVisible();
  await expect(plan.getByText("USD", { exact: true })).toBeVisible();
  const revised = (await (await page.request.get(apiPath)).json()).run;
  expect(revised.interrupt_id).not.toBe(original.interrupt_id);
  expect(revised.progress_counts.jobs_calls).toBe(0);
  await plan.getByRole("button", { name: "Approve and search" }).click();
  await expect(page.getByRole("heading", { name: "Brief overview" })).toBeVisible();
  await page.getByRole("tab", { name: "Run notes" }).click();
  await expect(page.getByText("USD (request)")).toBeVisible();
  await page.getByText("Search-plan approval", { exact: true }).click();
  await expect(page.getByText(/Austin, Texas.*Denver, Colorado/)).toBeVisible();
});

test("runs fixture search, inspects evidence, exports both formats, reopens the brief", async ({ page }) => {
  test.setTimeout(90_000);
  const id = await start(page, /Data Analyst · Austin/);
  await expect(page.getByRole("heading", { name: "Brief overview" })).toBeVisible();
  await expect(page.getByText("USD 65,000", { exact: true })).toBeVisible();
  await expect(page.getByText("6 of 6 relevant postings with comparable pay (100%)", { exact: true })).toBeVisible();
  await expect(page.getByText("Directional estimate", { exact: true })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Hiring outlook" })).toBeVisible();
  await expect(page.getByText("Competitive", { exact: true })).toBeVisible();
  await expect(page.getByText("Provisional · Low confidence", { exact: true })).toBeVisible();
  const chart = page.getByRole("group", { name: "Skills in reviewed snippets" });
  await expect(chart.getByText("SQL", { exact: true }).first()).toBeAttached();
  await expect(chart.locator(".recharts-bar-rectangle").first()).toBeVisible();
  await checkAccess(page);

  await page.getByRole("button", { name: "View Python request evidence" }).click();
  await expect(page.getByLabel("Finding to inspect")).toHaveValue("requested_skill_1");
  await expect(page.getByRole("region", { name: "Supporting postings table" }).getByText(/Python \(required\)/).first()).toBeVisible();
  await page.getByLabel("Finding to inspect").selectOption("pay_median");
  const evidence = page.getByRole("region", { name: "Supporting postings table" });
  await expect(evidence.getByText("Annual midpoint")).toBeVisible();
  await expect(evidence.getByText("No listing URL").first()).toBeVisible();
  const search = page.getByRole("searchbox", { name: "Search postings" });
  await search.fill("no such employer");
  await expect(page.getByText("No postings match your search.")).toBeVisible();
  await search.fill("Fixture Employer 1");
  await expect(evidence.getByText("Fixture Employer 1").first()).toBeVisible();
  await checkAccess(page);
  await page.getByRole("tab", { name: "Run notes" }).click();
  await expect(page.getByText("Synthetic fixture data is used for this run.")).toBeVisible();
  await expect(page.getByText("The search found 6 of 50 targeted relevant postings. The approved search scope was exhausted.")).toBeVisible();

  for (const [name, extension] of [["Markdown", "md"], ["JSON", "json"]]) {
    const [download] = await Promise.all([
      page.waitForEvent("download", { timeout: 12_000 }),
      page.getByRole("button", { name, exact: true }).click(),
    ]);
    expect(download.suggestedFilename()).toBe(`talent-brief-${id}.${extension}`);
    const content = await readFile(await download.path(), "utf8");
    if (extension === "json") {
      const saved = JSON.parse(content);
      expect(saved.run_notes.accepted_ads).toBe(6);
      expect(saved.run_notes.search_coverage.expansion_rounds).toBe(2);
      expect(saved.hiring_outlook.qualification).toBe("Provisional · Low confidence");
    } else {
      expect(content).toContain("Synthetic fixture");
      expect(content).toContain("**Competitive** (Provisional · Low confidence)");
      expect(content).toContain("The search found 6 of 50 targeted relevant postings.");
    }
  }
  await page.reload();
  await expect(page.getByRole("heading", { name: "Brief overview" })).toBeVisible();
  await page.goto(`/?run=${id}&source=fixture`);
  await expect(page).toHaveURL(new RegExp(`/runs/fixture/${id}$`));
  await expect(page.getByRole("heading", { name: "Data Analyst", exact: true })).toBeVisible();
});

test("finds saved briefs and compares them without surfacing a sparse median", async ({ page }) => {
  test.setTimeout(90_000);
  const first = await start(page, /Data Analyst · Austin/);
  await expect(page.getByRole("heading", { name: "Brief overview" })).toBeVisible();
  await page.getByRole("button", { name: /Pay disclosure.*100%/ }).click();
  await expect(page.getByLabel("Finding to inspect")).toHaveValue("pay_disclosure");

  const second = await start(page, /Data Analyst · Austin/);
  await expect(page.getByRole("heading", { name: "Brief overview" })).toBeVisible();
  await page.route("**/api/v1/fixture/runs/" + second + "/brief", async (route) => {
    const response = await route.fetch();
    const brief = await response.json();
    const median = brief.insights.find((item: { id: string }) => item.id === "pay_median");
    median.support_count = 1;
    brief.recommendations.salary_band = null;
    brief.pay_benchmark = { status: "insufficient", observations: 1, eligible: 6 };
    brief.summary = "The observed postings did not support a suggested salary range.";
    await route.fulfill({ response, json: brief });
  });
  await page.reload();
  await expect(page.getByText("Insufficient sample", { exact: true })).toBeVisible();
  await expect(page.getByText("USD 65,000", { exact: true })).toHaveCount(0);
  await page.unroute("**/api/v1/fixture/runs/" + second + "/brief");
  await page.getByRole("link", { name: "Saved briefs" }).click();
  await expect(page.getByRole("heading", { name: "Saved briefs", exact: true })).toBeVisible();
  const search = page.getByRole("searchbox", { name: "Find a brief" });
  await search.fill(second);
  await page.getByRole("button", { name: "Search", exact: true }).click();
  const rows = page.getByRole("list", { name: "Matching briefs" });
  await expect(rows.getByRole("listitem")).toHaveCount(1);
  await rows.getByRole("checkbox").check();
  await search.fill(first);
  await page.getByRole("button", { name: "Search", exact: true }).click();
  await expect(rows.locator("a")).toHaveAttribute("href", "/runs/fixture/" + first);
  await rows.getByRole("checkbox").check();
  await page.getByRole("link", { name: "Compare briefs" }).click();
  await expect(page.getByRole("heading", { name: "Compare briefs" })).toBeVisible();
  await expect(page.getByText(/Median differences require complete/)).toBeVisible();
  await expect(page.getByText("Search stopped", { exact: true })).toHaveCount(2);
  await expect(page.getByRole("link", { name: "Open brief" })).toHaveCount(2);
  await checkAccess(page);
  await page.setViewportSize({ width: 375, height: 812 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375);
});

test("finds a paused run in the library and resumes it on the same ID", async ({ page }) => {
  const id = await start(page, /Engineer · Texas/);
  await expect(page.getByRole("heading", { name: "Clarify your request" })).toBeVisible();
  await checkAccess(page);
  await page.getByRole("link", { name: "Saved briefs" }).click();
  await page.getByRole("button", { name: "Needs input" }).click();
  const search = page.getByRole("searchbox", { name: "Find a paused run" });
  await search.fill(id);
  await page.getByRole("button", { name: "Search", exact: true }).click();
  const rows = page.getByRole("list", { name: "Matching runs" });
  await expect(rows.getByRole("link")).toHaveAttribute("href", `/runs/fixture/${id}`);
  await expect(rows.getByRole("checkbox")).toHaveCount(0);
  await checkAccess(page);
  await rows.getByRole("link").click();
  await expect(page.getByRole("heading", { name: "Clarify your request" })).toBeVisible();
  const first = page.getByRole("textbox", { name: /engineering discipline/ });
  await first.fill("Mechanical engineer");
  await page.getByRole("button", { name: "Resume search" }).click();
  await expect(page.getByText("Enter an answer.")).toBeVisible();
  await page.getByRole("textbox", { name: /city or region/ }).fill("Austin, Texas");
  await page.getByRole("button", { name: "Resume search" }).click();
  await expect(page.getByRole("heading", { name: "Mechanical Engineer", exact: true })).toBeVisible();
  await expect(page).toHaveURL(new RegExp(`/runs/fixture/${id}$`));
  await page.getByRole("tab", { name: "Run notes" }).click();
  await expect(page.getByRole("heading", { name: "Clarification", exact: true })).toBeVisible();
});

test("offers recovery for a saved action before the first checkpoint", async ({ page }) => {
  const id = "9b6a68d7-7670-401a-bf26-84d6dfc387bc";
  const endpoint = `**/api/v1/fixture/runs/${id}`;
  let recovered = false;
  await page.route(endpoint, (route) => route.fulfill({ json: {
    run: null,
    read_only: false,
    activity: { active: recovered, recoverable: !recovered, operation: "start", events: [], error_code: null },
  } }));
  await page.route(endpoint + "/recover", (route) => {
    expect(route.request().method()).toBe("POST");
    recovered = true;
    return route.fulfill({ status: 202, json: { run_id: id } });
  });
  await page.goto(`/runs/fixture/${id}`);
  await expect(page.getByText("Your action was saved and is waiting to continue.")).toBeVisible();
  await page.getByRole("button", { name: "Recover run" }).click();
  await expect(page.getByRole("heading", { name: "Search in progress" })).toBeVisible();
  await expect(page).toHaveURL(new RegExp(`/runs/fixture/${id}$`));
});

test("cancels a pending run and handles invalid and unknown IDs", async ({ page }) => {
  await start(page, /Engineer · Texas/);
  await page.getByRole("button", { name: "Cancel run" }).click();
  await expect(page.getByRole("heading", { name: "Run cancelled" })).toBeVisible();
  await page.getByRole("button", { name: "Open saved run" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Run ID").fill("invalid");
  await dialog.getByRole("button", { name: "Open run" }).click();
  await expect(dialog.getByText("Enter a valid run ID.")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();
  await expect(page.getByRole("button", { name: "Open saved run" })).toBeFocused();
  await page.goto("/runs/fixture/460570ed-aac3-4e8b-93f3-f2adba266e01");
  await expect(page.getByRole("alert")).toContainText("No saved run matches");
});

test("handles an unavailable connection and an unexpected response", async ({ page }) => {
  const route = "**/api/v1/fixture/runs";
  await page.goto("/");
  await page.getByRole("button", { name: "Start search" }).click();
  await expect(page.getByRole("alert")).toHaveText("Enter a hiring request.");
  await page.getByLabel("Hiring request").fill("Data Analyst, Austin, Texas");
  await page.route(route, (intercept) => intercept.abort());
  await page.getByRole("button", { name: "Start search" }).click();
  await expect(page.getByRole("alert")).toContainText("connection to Market Scout was lost");
  await expect(page.getByRole("link", { name: "Check run status" })).toBeVisible();
  await page.unroute(route);
  await page.route(route, (intercept) => intercept.fulfill({ status: 202, json: { unexpected: true } }));
  await page.getByRole("button", { name: "Start search" }).click();
  await expect(page.getByRole("alert")).toContainText("unexpected response");
});

test("shows pending feedback without losing the submitted request", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: /Data Analyst · Austin/ }).click();
  let release: () => void = () => {};
  const held = new Promise<void>((resolve) => { release = resolve; });
  await page.route("**/api/v1/fixture/runs", async (route) => {
    await held;
    await route.continue();
  });
  try {
    await page.getByRole("button", { name: "Start search" }).click();
    await expect(page.getByRole("button", { name: "Starting search…" })).toBeDisabled();
    await expect(page.getByLabel("Hiring request")).toHaveValue("Data Analyst, Austin, Texas");
  } finally {
    release();
  }
  await expect(page.getByRole("heading", { name: "Brief overview" })).toBeVisible();
});

test("keeps fixture mode usable when live providers need configuration", async ({ page }) => {
  await page.goto("/");
  await checkAccess(page);
  const response = await page.request.get("/api/v1/settings");
  const { live_configured: configured } = await response.json();
  await page.getByRole("radio", { name: "Live providers" }).focus();
  await page.keyboard.press("Space");
  await expect(page.getByRole("radio", { name: "Live providers" })).toBeChecked();
  await expect(page).toHaveURL(/source=live$/);
  if (!configured) {
    await expect(page.getByRole("button", { name: "Start search" })).toBeDisabled();
    await expect(page.getByText(/Adzuna search is unavailable/)).toBeVisible();
    await page.getByText(/Hindi \/ Hinglish/).click();
    await page.getByLabel("Original request").fill("पुणे में डेटा विश्लेषक की नौकरी दिखाओ");
    await page.getByRole("button", { name: "Preview locally" }).click();
    await page.getByRole("button", { name: "Confirm English draft" }).click();
    await expect(page.getByLabel("Hiring request")).toHaveValue("Data Analyst, Pune, India");
    await expect(page.getByLabel(/Review search plan/)).toBeChecked();
  }
  const fixtureSource = page.getByRole("radio", { name: "Synthetic fixture" });
  await fixtureSource.press("Space");
  await expect(fixtureSource).toBeChecked();
  await expect(page.getByRole("button", { name: "Start search" })).toBeEnabled();
});

test("paginates and filters a full evidence table", async ({ page, browserName }) => {
  test.skip(browserName !== "chromium", "The large-table interaction is exercised in Chrome.");
  const id = await start(page, /Data Analyst · Austin/);
  await expect(page.getByRole("heading", { name: "Brief overview" })).toBeVisible();
  await page.route(`**/api/v1/fixture/runs/${id}/evidence/observed_postings`, async (route) => {
    const response = await route.fetch();
    const body = await response.json();
    // Exercise the presentation limit using seeded rows. The workflow tests use saved evidence.
    body.postings = Array.from({ length: 300 }, (_, index) => ({
      ...body.postings[0],
      posting_id: `fixture:test:${String(index + 1).padStart(3, "0")}`,
      employer: index === 299 ? "Last employer" : "Example employer",
    }));
    body.finding.posting_ids = body.postings.map((item: { posting_id: string }) => item.posting_id);
    body.finding.support_count = body.finding.denominator = body.postings.length;
    await route.fulfill({ response, json: body });
  });
  await page.getByRole("tab", { name: "Evidence" }).click();
  const evidence = page.getByRole("region", { name: "Supporting postings table" });
  await expect(evidence.getByRole("row")).toHaveCount(13);
  await expect(page.getByText("300 postings · Page 1 of 25")).toBeVisible();
  await page.getByRole("button", { name: "Next page" }).click();
  await expect(page.getByText("300 postings · Page 2 of 25")).toBeVisible();
  await page.getByRole("searchbox", { name: "Search postings" }).fill("Last employer");
  await expect(evidence.getByText("Last employer")).toBeVisible();
  await expect(page.getByText("1 posting · Page 1 of 1")).toBeVisible();
});
