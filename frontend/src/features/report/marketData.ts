import type { Source } from "../../lib/contracts";
import { int, percent, utcDate } from "../../lib/presentation";
import type { MarketBrief } from "./contracts";

export const MIN_PAY_OBSERVATIONS = 5;
const MIN_COMPARISON_OBSERVATIONS = 15;
const MIN_COMPARABLE_PAY_COVERAGE = 0.5;

export function payBenchmark(report: MarketBrief) {
  const median = report.insights.find((item) => item.id === "pay_median");
  const band = report.recommendations.salary_band;
  const observations = median?.support_count ?? report.run_notes.counts.comparable_pay_ads ?? 0;
  const eligible = report.run_notes.accepted_ads;
  const coverage = eligible > 0 && observations <= eligible ? observations / eligible : null;
  const usable = band !== null && band.observations === observations
    && observations >= MIN_PAY_OBSERVATIONS && coverage !== null && median?.value != null;
  const directional = usable && (report.status === "partial" || median.confidence === "Low"
    || observations < MIN_COMPARISON_OBSERVATIONS || coverage < MIN_COMPARABLE_PAY_COVERAGE);
  return {
    usable, directional, median, band,
    coverageLabel: `${int.format(observations)} of ${int.format(eligible)} relevant postings with comparable pay`
      + (coverage === null ? "" : ` (${percent.format(coverage)})`),
  };
}

const stopLabels = new Map([
  ["approved_scope_exhausted", "Approved search scope exhausted"],
  ["accepted_target", "Relevant-posting target reached"],
  ["candidate_target", "Candidate target reached"],
  ["page_budget_exhausted", "Page limit reached"],
  ["analysis_budget_unavailable", "Review allowance reached"],
  ["jobs_budget_exhausted", "Jobs call allowance reached"],
  ["model_budget_exhausted", "Model call allowance reached"],
  ["jobs_rate_limited", "Jobs provider rate-limited the search"],
  ["tool_selection_unavailable", "Query selection unavailable"],
]);

export function searchStopLabel(report: MarketBrief) {
  const reason = report.run_notes.search_stop_reason;
  return reason === null ? "Unavailable" : stopLabels.get(reason) ?? reason.replaceAll("_", " ");
}

const normalized = (value: string | null) => (value ?? "").normalize("NFKC").trim().replace(/\s+/g, " ").toLowerCase();
export const searchWindows = (report: MarketBrief) =>
  [...new Set(report.run_notes.searches.map(({ query }) => query.days))].sort((a, b) => a - b);
const searchedVariants = (report: MarketBrief) => JSON.stringify(
  [...new Set(report.run_notes.searches.map(({ query }) => JSON.stringify([normalized(query.title), query.days])))].sort(),
);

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
  if (left.run_notes.search_stop_reason !== "approved_scope_exhausted"
    || right.run_notes.search_stop_reason !== "approved_scope_exhausted") {
    blockers.push("Both searches must exhaust their approved scope before comparing differences");
  }
  if (searchedVariants(left) !== searchedVariants(right)) blockers.push("Different executed title variants or variant windows");

  const lp = payBenchmark(left), rp = payBenchmark(right);
  const payBlockers = [...blockers];
  if (lp.band && rp.band && lp.band.currency !== rp.band.currency) payBlockers.push("Different pay currencies");
  if (!lp.usable || !rp.usable) payBlockers.push("Insufficient comparable pay observations");
  if (lp.directional || rp.directional) {
    payBlockers.push("Median differences require complete, medium- or high-confidence samples with at least 15 comparable postings and 50% coverage in each brief");
  }
  if (lp.median && rp.median && lp.median.formula_version !== rp.median.formula_version) {
    payBlockers.push("Different pay calculation versions");
  }
  const leftPay = lp.median?.value, rightPay = rp.median?.value;
  const medianDifference = !payBlockers.length && leftPay != null && rightPay != null ? rightPay - leftPay : null;
  const first = left.insights.find(({ id }) => id === "pay_disclosure");
  const second = right.insights.find(({ id }) => id === "pay_disclosure");
  const disclosureBlockers: string[] = [];
  if (!first || !second || first.value == null || second.value == null
    || first.denominator < MIN_COMPARISON_OBSERVATIONS || second.denominator < MIN_COMPARISON_OBSERVATIONS) {
    disclosureBlockers.push("Disclosure differences require at least 15 eligible postings in each brief");
  }
  if (first && second && first.formula_version !== second.formula_version) disclosureBlockers.push("Different disclosure calculation versions");
  const disclosureDifference = !blockers.length && !disclosureBlockers.length && first?.value != null && second?.value != null
    ? second.value - first.value : null;
  return { blockers, payBlockers, disclosureBlockers, medianDifference, disclosureDifference };
}
