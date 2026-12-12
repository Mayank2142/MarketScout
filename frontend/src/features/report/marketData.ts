import type { Source } from "../../lib/contracts";
import { utcDate } from "../../lib/presentation";
import type { MarketBrief } from "./contracts";

export const MIN_PAY_OBSERVATIONS = 5;

export function payBenchmark(report: MarketBrief) {
  const median = report.insights.find((item) => item.id === "pay_median");
  const band = report.recommendations.salary_band;
  const observations = median?.support_count ?? report.run_notes.counts.comparable_pay_ads ?? 0;
  return {
    observations,
    usable: band !== null && band.observations >= MIN_PAY_OBSERVATIONS
      && observations >= MIN_PAY_OBSERVATIONS && median?.value !== null && median?.value !== undefined,
    median, band,
  };
}

const normalized = (value: string | null) => (value ?? "").normalize("NFKC").trim().replace(/\s+/g, " ").toLowerCase();
export const searchWindows = (report: MarketBrief) =>
  [...new Set(report.run_notes.searches.map(({ query }) => query.days))].sort((a, b) => a - b);

export function compareReports(left: MarketBrief, leftSource: Source, right: MarketBrief, rightSource: Source) {
  const blockers: string[] = [];
  const leftDate = utcDate(left.run_notes.as_of_utc);
  const a = searchWindows(left), b = searchWindows(right);
  if (leftSource !== rightSource || left.run_notes.fixture !== right.run_notes.fixture
    || normalized(left.run_notes.provider) !== normalized(right.run_notes.provider)) blockers.push("Different data sources");
  if ((["role", "seniority", "work_mode"] as const).some((key) => normalized(left.scope[key]) !== normalized(right.scope[key]))) {
    blockers.push("Different role, seniority, or work-mode filters");
  }
  if (!a.length || !b.length || a.join(",") !== b.join(",") || left.scope.days !== right.scope.days) {
    blockers.push("Different or unavailable search windows");
  }
  if (leftDate === "Unknown" || leftDate !== utcDate(right.run_notes.as_of_utc)) blockers.push("Different or unavailable capture dates");
  if (left.status === "partial" || right.status === "partial") blockers.push("Incomplete search or review coverage");

  const lp = payBenchmark(left), rp = payBenchmark(right);
  const payBlockers = [...blockers];
  if (lp.band && rp.band && lp.band.currency !== rp.band.currency) payBlockers.push("Different pay currencies");
  if (!lp.usable || !rp.usable) payBlockers.push("Insufficient comparable pay observations");
  if (lp.median && rp.median && lp.median.formula_version !== rp.median.formula_version) {
    payBlockers.push("Different pay calculation versions");
  }
  const leftPay = lp.median?.value, rightPay = rp.median?.value;
  const medianDifference = !payBlockers.length && leftPay != null && rightPay != null ? rightPay - leftPay : null;
  const disclosure = [left, right].map((report) => report.insights.find(({ id }) => id === "pay_disclosure"));
  const [first, second] = disclosure;
  const disclosureDifference = !blockers.length && first?.value != null && second?.value != null
    && first.formula_version === second.formula_version ? second.value - first.value : null;
  return { blockers, payBlockers, medianDifference, disclosureDifference, disclosure };
}
