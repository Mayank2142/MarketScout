import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { PayCell } from "./Explorer";
import type { EvidencePosting } from "./contracts";

it.each([3, 6, 10, 12, undefined])("shows only the verified monthly multiplier (%s)", months => {
  const row: EvidencePosting = {
    posting_id: "a", employer: null, employer_key: null, title: "Analyst", posted_at: null,
    verified_skills: [], url: null,
    pay: {
      currency: "USD", annual_midpoint: 48000, source: "text", assumed_full_time_hours: null,
      disclosed: true, comparable: true, exclusion_reason: null, period: "monthly",
      paid_months: months, components: [], quote: null,
    },
  };
  render(<PayCell row={row} />);
  expect(screen.getByText(/Original period/).textContent).toBe(
    "Original period · monthly" + (months === undefined ? "" : " × " + months),
  );
});

it.each([
  ["inclusive_package", "Package does not isolate base pay"],
  ["unverified_pay_market", "Rate may apply to a different location"],
  ["unverified_paid_months", "Paid months could not be verified"],
])("explains exclusion of %s without inventing a multiplier", (reason, label) => {
  render(<PayCell row={{
    posting_id: "b", employer: null, employer_key: null, title: "Analyst", posted_at: null,
    verified_skills: [], url: null,
    pay: {
      currency: "USD", annual_midpoint: null, source: "text", assumed_full_time_hours: null,
      disclosed: true, comparable: false, exclusion_reason: reason, period: "monthly",
      paid_months: null, components: [], quote: null,
    },
  }} />);
  expect(screen.getByText(label)).toBeDefined();
  expect(screen.getByText(/Original period/).textContent).toMatch(/monthly$/);
  expect(screen.queryByText("Comparable base pay")).toBeNull();
});
