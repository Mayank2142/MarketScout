import type { Finding } from "../features/report/contracts";
import type { RunProgress } from "../features/run/contracts";

export const int = new Intl.NumberFormat("en-US");
export const percent = new Intl.NumberFormat("en-US", { style: "percent", maximumFractionDigits: 0 });

export function payLabel(currency: string | null, amount: number | null) {
  if (amount === null || !currency) return "Unavailable";
  const formatter = currency === "INR" ? new Intl.NumberFormat("en-IN") : int;
  return currency + " " + formatter.format(Math.round(amount));
}

export function utcDate(value: string | null) {
  if (!value) return "Unknown";
  const date = new Date(value);
  return Number.isNaN(date.valueOf()) ? "Unknown" : date.toISOString().slice(0, 10);
}

const stages: Record<string, string> = {
  intake: "Interpreting the hiring request",
  prepare_questions: "Preparing clarification questions",
  clarify_interrupt: "Waiting for clarification",
  waiting_input: "Waiting for input",
  prepare_search_plan: "Preparing the search plan",
  search_plan_interrupt: "Waiting for search-plan approval",
  apply_search_plan: "Applying the approved search plan",
  merge_answers: "Applying answers",
  resume: "Resuming search",
  plan_search: "Planning the search",
  prepare_search: "Preparing approved queries",
  select_search: "Selecting a query",
  fetch_page: "Saving posting evidence",
  review_postings: "Reviewing posting relevance",
  review_batch: "Reviewing a batch of postings",
  ready_for_analysis: "Calculating market measures",
  brief_saved: "Brief saved",
  search_failed: "Search stopped",
};

export function progressLabel(event: RunProgress) {
  return [
    stages[event.stage] ?? event.stage.replaceAll("_", " "),
    event.search_round !== null ? `Round ${event.search_round + 1}` : "",
    event.pages ? `${event.pages} pages · ${event.reviewed_ads} reviewed · ${event.accepted_ads} relevant` : "",
  ].filter(Boolean).join(" · ");
}

export function findingGroup({ id }: Finding) {
  if (id.startsWith("pay_")) return "Pay";
  if (id.startsWith("skill_") || id.startsWith("requested_skill_")) return "Skills";
  return id === "title_recommendation" ? "Recommendations" : "Demand";
}

export function safeListing(value: string | null) {
  if (!value) return undefined;
  try {
    const url = new URL(value);
    if (["https:", "http:"].includes(url.protocol) && !url.username && !url.password) return url.href;
  } catch {
    return undefined;
  }
  return undefined;
}
