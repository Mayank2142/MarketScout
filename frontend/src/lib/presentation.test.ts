import { describe, expect, it } from "vitest";
import { normalizeRunId } from "./contracts";
import { payLabel, progressLabel, safeListing, utcDate } from "./presentation";

describe("run links", () => {
  it("normalizes old and canonical UUID formats", () => {
    const id = "460570ed-aac3-4e8b-93f3-f2adba266e01";
    expect(normalizeRunId(id)).toBe(id);
    expect(normalizeRunId(id.replaceAll("-", "").toUpperCase())).toBe(id);
    expect(normalizeRunId(`{${id}}`)).toBe(id);
    expect(normalizeRunId("/not-a-run")).toBeUndefined();
  });
});

describe("brief values", () => {
  it("shows invalid dates and missing salary as unavailable", () => {
    expect(utcDate("invalid")).toBe("Unknown");
    expect(utcDate("2026-11-01T00:00:00+05:30")).toBe("2026-10-31");
    expect(payLabel("USD", null)).toBe("Unavailable");
    expect(payLabel("USD", 65000)).toBe("USD 65,000");
  });
  it("accepts web source links and rejects unsafe schemes and credentials", () => {
    expect(safeListing("https://www.adzuna.com/details/13")).toBe("https://www.adzuna.com/details/13");
    expect(safeListing("javascript:void(0)")).toBeUndefined();
    expect(safeListing("https://user:password@example.org/")).toBeUndefined();
    expect(safeListing("/relative")).toBeUndefined();
  });
  it("reflects graph stage, round, and counts", () => {
    expect(progressLabel({
      run_id: "460570ed-aac3-4e8b-93f3-f2adba266e01",
      stage: "fetch_page", search_round: 0, pages: 2, reviewed_ads: 6, accepted_ads: 4,
    })).toBe("Saving posting evidence · Round 1 · 2 pages · 6 reviewed · 4 relevant");
  });
});
