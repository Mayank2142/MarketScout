import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { PayCell } from "./Explorer";
import type { EvidencePosting } from "./contracts";

it.each([6, 10, 12, undefined])("shows only the verified monthly multiplier (%s)", months => {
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
