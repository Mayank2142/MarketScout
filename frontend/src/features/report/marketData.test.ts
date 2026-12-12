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
  median.support_count = 12;
  report.recommendations.salary_band = { low: amount - 100_000, high: amount + 100_000, period: "annual", currency, observations: 12 };
  return report;
}

describe("salary benchmarks and market comparison", () => {
  it("withholds a saved numeric median based on a single ad", () => {
    const pay = payBenchmark(priorReport());
    expect(pay.median?.value).not.toBeNull();
    expect(pay.observations).toBe(1);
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
    ]);
  });
});
