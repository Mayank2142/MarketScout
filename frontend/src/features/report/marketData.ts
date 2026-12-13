import { int, percent } from "../../lib/presentation";
import type { MarketBrief } from "./contracts";

export const MIN_PAY_OBSERVATIONS = 5;

export function payBenchmark(report: MarketBrief) {
  const { status, observations, eligible } = report.pay_benchmark;
  const coverage = eligible > 0 && observations <= eligible ? observations / eligible : null;
  const usable = status !== "insufficient" && observations >= MIN_PAY_OBSERVATIONS && observations <= eligible;
  return {
    usable,
    directional: usable && status === "directional",
    median: report.insights.find((item) => item.id === "pay_median"),
    band: usable ? report.recommendations.salary_band : null,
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
  return report.run_notes.search_coverage?.stop_label
    ?? (reason === null ? "Unavailable" : stopLabels.get(reason) ?? reason.replaceAll("_", " "));
}

export const searchWindows = (report: MarketBrief) =>
  [...new Set(report.run_notes.searches.map(({ query }) => query.days))].sort((a, b) => a - b);
