import { describe, expect, it } from "vitest";
import archivedBrief from "../../../../samples/clear/brief.json";
import { marketBriefSchema } from "./contracts";
import { payBenchmark } from "./marketData";

describe("annual pay presentation", () => {
  it("shows coverage while withholding the archived one-ad median", () => {
    const report = marketBriefSchema.parse(archivedBrief);
    expect(payBenchmark(report)).toMatchObject({
      usable: false, directional: false,
      coverageLabel: "1 of 50 relevant postings with comparable pay (2%)",
    });
    expect(report.insights.find(({ id }) => id === "pay_median")?.value).toBeNull();
  });

  it("preserves the server's directional label", () => {
    const report = marketBriefSchema.parse(archivedBrief);
    report.pay_benchmark = { status: "directional", eligible: 50, observations: 8 };
    expect(payBenchmark(report)).toMatchObject({ usable: true, directional: true });
  });
});
