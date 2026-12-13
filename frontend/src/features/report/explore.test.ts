import { describe, expect, it } from "vitest";
import type { EvidencePosting } from "./contracts";
import { defaults, distribution, exactPay, matches, overlap } from "./explore";

const sql = { label: "SQL", requirement: "required" as const, quote: null };
const python = { label: "Python", requirement: "mentioned" as const, quote: null };
const row: EvidencePosting = {
  posting_id: "a", employer: "Acme", employer_key: "acme", title: "Analyst", posted_at: "2026-01-02T01:00:00+05:30",
  verified_skills: [sql, sql, python], url: null,
  pay: { currency: "INR", annual_midpoint: null, source: "text", assumed_full_time_hours: null,
    disclosed: true, comparable: false, exclusion_reason: "one_sided", period: "annual", components: [], quote: null },
};

describe("evidence explorer", () => {
  it("matches skill and requirement on the same mention and uses inclusive UTC dates", () => {
    expect(matches(row, { ...defaults, skill: "Python", requirement: "required" })).toBe(false);
    const filters = { ...defaults, employer: "acme", skill: "SQL", requirement: "required", from: "2026-01-01",
      to: "2026-01-01", disclosed: "yes", comparable: "no", reason: "one_sided" };
    expect(matches(row, filters)).toBe(true);
    expect(matches({ ...row, posted_at: null }, filters)).toBe(false);
    expect(matches(row, { ...filters, comparable: "yes" })).toBe(false);
    expect(matches(row, { ...filters, to: "2025-12-31" })).toBe(false);
  });
  it("counts a posting once per canonical skill and keeps mentions out of explicit requests", () => {
    const both = { ...row, posting_id: "b", verified_skills: [sql, { ...python, requirement: "preferred" as const }] };
    expect(overlap([row, both], "requested")).toEqual([{ label: "SQL", counts: [2, 1] }, { label: "Python", counts: [1, 1] }]);
    expect(overlap([row, both], "mentioned")).toEqual([{ label: "Python", counts: [1] }]);
  });
  it("retains unknown employers without counting them as a dominant company", () => {
    expect(distribution([row, { ...row, employer: null, employer_key: null }])).toEqual([
      { key: "acme", label: "Acme", count: 1, concentrated: true },
      { key: "Unknown", label: "Unknown", count: 1, concentrated: false },
    ]);
  });
  it("keeps exact INR beside lakh notation and never converts currencies", () => {
    expect(exactPay(1234567, "INR")).toBe("INR 12,34,567 · ₹12.346 lakh");
    expect(exactPay(12500000, "INR")).toBe("INR 1,25,00,000 · ₹1.25 crore");
    expect(exactPay(1234567, "USD")).toBe("USD 1,234,567");
    expect(exactPay(null, "INR")).toBe("Unavailable");
  });
});
