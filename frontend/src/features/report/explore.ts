import { utcDate } from "../../lib/presentation";
import type { EvidencePosting } from "./contracts";

export const defaults = {
  employer: "", skill: "", requirement: "", from: "", to: "", disclosed: "", comparable: "", reason: "",
};
export type Filters = typeof defaults;
export type Level = "requested" | "required" | "preferred" | "mentioned";
const exclusionLabels = new Map([
  ["unverified_paid_months", "Paid months could not be verified"],
  ["unverified_paid_weeks", "Paid weeks could not be verified"],
  ["unverified_weekly_hours", "Weekly hours could not be verified"],
  ["inclusive_package", "Package does not isolate base pay"],
  ["unverified_pay_market", "Rate may apply to a different location"],
  ["conflicting_pay_claims", "Multiple possible pay rates"],
  ["unverified_currency_or_period", "Currency or pay period is unclear"],
]);

export const reasonName = (key: string) => exclusionLabels.get(key) ?? key.replaceAll("_", " ");
export const employer = (p: EvidencePosting) => p.employer_key || "Unknown";
export const unique = (values: string[]) => [...new Set(values.filter(Boolean))].sort();

export function matches(row: EvidencePosting, filters: Filters) {
  const date = utcDate(row.posted_at);
  const pay = row.pay;
  const { skill, requirement, from, to, disclosed, comparable, reason } = filters;
  if (filters.employer && employer(row) !== filters.employer) return false;
  if ((from || to) && (date === "Unknown" || (from && date < from) || (to && date > to))) return false;
  if (disclosed && (!pay || pay.disclosed !== (disclosed === "yes"))) return false;
  if (comparable && (!pay || pay.comparable !== (comparable === "yes"))) return false;
  if (reason && reason !== pay?.exclusion_reason) return false;
  return (!skill && !requirement) || !!row.verified_skills?.some(s =>
    (!skill || s.label === skill) && (!requirement || s.requirement === requirement));
}

export function overlap(rows: EvidencePosting[], level: Level) {
  const skills = new Map<string, Set<string>>();
  for (const row of rows) {
    for (const item of row.verified_skills ?? []) {
      if (level === "requested" ? item.requirement === "mentioned" : item.requirement !== level) continue;
      const ids = skills.get(item.label) ?? new Set<string>();
      ids.add(row.posting_id);
      skills.set(item.label, ids);
    }
  }
  const top = [...skills].sort(([a, one], [b, two]) => two.size - one.size || a.localeCompare(b)).slice(0, 10);
  return top.map(([label, ids]) => ({
    label, counts: top.map(([, others]) => [...ids].filter(id => others.has(id)).length),
  }));
}

export function distribution(rows: EvidencePosting[]) {
  const groups = new Map<string, { label: string; count: number }>();
  for (const row of rows) {
    const key = employer(row);
    const group = groups.get(key) ?? { label: row.employer_key ? row.employer || key : "Unknown", count: 0 };
    group.count++;
    groups.set(key, group);
  }
  const known = rows.length - (groups.get("Unknown")?.count ?? 0);
  return [...groups].map(([key, { label, count }]) => ({
    key, label, count, concentrated: key !== "Unknown" && count * 2 > known,
  })).sort((a, b) => b.count - a.count || a.label.localeCompare(b.label));
}

export function exactPay(amount: number | null, currency: string | null) {
  if (amount === null || !currency) return "Unavailable";
  const value = amount.toLocaleString(currency === "INR" ? "en-IN" : "en-US", { maximumFractionDigits: 8 });
  const crore = amount >= 10000000;
  const short = (amount / (crore ? 10000000 : 100000)).toLocaleString("en-IN", { maximumFractionDigits: 3 });
  return currency + " " + value + (currency === "INR" ? " · ₹" + short + (crore ? " crore" : " lakh") : "");
}
