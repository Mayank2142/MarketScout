import { describe, expect, it } from "vitest";
import archivedBrief from "../../../../samples/clear/brief.json";
import { marketBriefSchema } from "./contracts";
import { compareReports, payBenchmark } from "./marketData";

function priorReport() {
  return marketBriefSchema.parse(archivedBrief);
}

function qualified(currency = "INR", amount = 900_000) {
  const report = priorReport();
  const median = report.insights.find(({ id }) => id === "pay_median")!;
  median.value = amount;
  median.support_count = 30;
  median.confidence = "Medium";
  report.run_notes.search_stop_reason = "approved_scope_exhausted";
  report.recommendations.salary_band = { low: amount - 100_000, high: amount + 100_000, period: "annual", currency, observations: 30 };
  return report;
}

describe("salary benchmarks and market comparison", () => {
  it("withholds a saved numeric median based on a single ad", () => {
    const pay = payBenchmark(priorReport());
    expect(pay.median?.value).not.toBeNull();
    expect(pay.coverageLabel).toBe("1 of 50 relevant postings with comparable pay (2%)");
    expect(pay.usable).toBe(false);
  });

  it("computes a comparable pay delta and suppresses currency differences", () => {
    const left = qualified();
    const right = qualified("INR", 925_000);
    right.scope.location = "Pune";
    expect(compareReports(left, "live", right, "live").medianDifference).toBe(25_000);
    right.recommendations.salary_band!.currency = "USD";
    expect(compareReports(left, "live", right, "live")).toMatchObject({
      medianDifference: null, payBlockers: ["Different pay currencies"],
    });
  });

  it("withholds differences for partial or mismatched reports", () => {
    const left = qualified();
    const right = qualified();
    right.status = "partial";
    right.run_notes.searches[0].query.days = 90;
    const result = compareReports(left, "live", right, "fixture");
    expect(result.medianDifference).toBeNull();
    expect(result.disclosureDifference).toBeNull();
    expect(result.blockers).toEqual([
      "Different data sources", "Different or unavailable search windows", "Incomplete search or review coverage",
      "Different executed title variants or variant windows",
    ]);
  });

  it("withholds differences on the same date and window if a search hit its target or ran other variants", () => {
    const left = qualified();
    const right = qualified();
    right.run_notes.search_stop_reason = "accepted_target";
    right.run_notes.searches[0].query.title = "Different job title";
    const result = compareReports(left, "live", right, "live");
    expect(result).toMatchObject({ medianDifference: null, disclosureDifference: null });
    expect(result.blockers).toEqual([
      "Both searches must exhaust their approved scope before comparing differences",
      "Different executed title variants or variant windows",
    ]);
  });

  it("labels low-coverage, small, or partial pay estimates directional and withholds their median deltas", () => {
    const left = qualified();
    const right = qualified();
    right.run_notes.accepted_ads = 80;
    expect(payBenchmark(right)).toMatchObject({ usable: true, directional: true });
    expect(compareReports(left, "live", right, "live").medianDifference).toBeNull();
    right.run_notes.accepted_ads = 30;
    right.status = "partial";
    expect(payBenchmark(right).directional).toBe(true);
    right.status = "complete";
    right.recommendations.salary_band!.observations = 8;
    right.insights.find(({ id }) => id === "pay_median")!.support_count = 8;
    expect(payBenchmark(right).directional).toBe(true);
  });
});
