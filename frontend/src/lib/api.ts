import { queryOptions } from "@tanstack/react-query";
import type { ZodMiniType } from "zod/mini";
import { acceptedSchema, errorSchema, preferencesSchema, settingsSchema, type Source } from "./contracts";

const base = import.meta.env.VITE_SCOUT_API_ORIGIN || "";
if (base && (new URL(base).origin !== base || !base.startsWith("https://"))) throw new Error("Invalid API origin");
const root = base + "/api/v1";

export class ApiError extends Error {
  readonly code: string;
  readonly status: number;

  constructor(code: string, status: number) {
    super(code);
    this.code = code;
    this.status = status;
  }
}

const messages: Record<string, string> = {
  review_read_only: "You have read-only access to this decision.",
  review_limit: "Remove an existing member or review link before adding another.",
  memo_required: "Save a private memo before granting access.",
  discovery_unclear: "Check the role and location. Try one city, one catalog role and an optional day window. Enter complex or negative filters directly in English.",
  watch_not_found: "This watch is unavailable. Check the saved briefs or choose another watch.",
  watch_paused: "Resume this watch before adding captures or setting a schedule.",
  schedule_denied: "Only local synthetic searches can be scheduled with explicit consent.",
  schedule_active: "Stop the current schedule before creating another one.",
  alert_not_found: "This alert has changed. Refresh the watch to see the latest alerts.",
  queue_full: "The waiting queue is full. Retry after a search starts. No allowance was spent.",
  source_cooling_down: "Searches are temporarily paused after repeated failures. Retry in 30 seconds.",
  run_cancelled: "This search was cancelled. Start a new search to continue.",
  live_disabled: "An operator stopped live searches. Saved evidence remains available.",
  invalid_batch: "Choose a catalog role and up to three different Indian cities.",
  unsupported_country: "India is disabled for this provider account.",
  uncertain_provider_call: "A provider call has no confirmed result. No automatic retry was made.",
  project_not_found: "This project is unavailable in your workspace.",
  project_changed: "This board changed elsewhere. Reopen it and check the latest version before saving.",
  citation_changed: "The supporting evidence changed. Reopen this brief before pinning.",
  market_limit: "This board holds up to 12 markets. Remove a market to attach another.",
  pin_limit: "Remove a citation first. Each market holds up to 20 pins.",
  project_limit: "This workspace has reached its limit of 100 projects.",
  network: "The connection to Market Scout was lost. Check your connection and try again.",
  timeout: "Market Scout took too long to reply. If you submitted a search, check its status before retrying.",
  unexpected_response: "Market Scout returned an unexpected response. Refresh and try again.",
  live_unavailable: "Adzuna search is unavailable. Check the server credentials and live search settings.",
  translation_disabled: "Translation is disabled in this workspace.",
  openai_unavailable: "OpenAI is locked. Ask the operator to verify free access and data permission.",
  translation_unavailable: "AI translation is unavailable. Try the local glossary or enter the request in English.",
  translation_limit: "The translation allowance is unavailable. Try the local glossary.",
  source_policy_denied: "This report is unavailable under the current source policy.",
  run_not_found: "No saved run matches that ID and data source.",
  signin_required: "Sign in again to open your workspace.",
  google_not_invited: "This Google account is not approved for this workspace. Contact the operator for access.",
  invalid_google_signin: "This Google sign-in could not be verified. Sign in again.",
  google_unavailable: "Google sign-in is temporarily unavailable. Try again or use a workspace key.",
  cookies_blocked: "Your browser blocked the private session. Allow cookies for this site to continue.",
  invalid_access_key: "That access key is invalid or has been revoked.",
  daily_run_limit: "You reached your daily run limit. It resets at midnight UTC.",
  daily_live_limit: "You reached your daily live-run limit. It resets at midnight UTC.",
  shared_live_disabled: "Live providers are disabled in this shared workspace.",
  invalid_input: "Check the request, run ID or clarification answers and try again.",
  invalid_request: "Enter a hiring request of up to 4,000 characters.",
  invalid_answers: "Answer each clarification question to resume.",
  stale_interrupt: "This request for input has already changed. The current run has been reloaded.",
  wrong_interrupt_kind: "Open the current run and respond using the form shown there.",
  invalid_search_plan: "Choose titles from the proposed plan and keep the target within its limit.",
  run_in_progress: "Another action is running for this source. Wait for it to finish and try again.",
  saved_action_pending: "This run has an accepted action waiting to be recovered. Open the run and select Recover run.",
  run_configuration_changed: "Restore the provider and model settings used to start this run.",
  conflicting_request: "This run ID belongs to another request. Start a new search.",
  checkpoint_missing_with_provider_activity: "This run has provider activity but no recoverable checkpoint.",
  brief_not_available: "A brief has not been saved for this run.",
  invalid_saved_brief: "The saved brief could not be read. Open a different run or start a new search.",
  finding_not_found: "The selected finding is not in this brief.",
  jobs_credentials: "Adzuna rejected the configured credentials.",
  jobs_rate_limited: "The jobs provider rate-limited this run.",
  intake_unavailable: "The model could not process the request.",
  analysis_incomplete: "There is insufficient verified evidence to save a brief.",
  storage_unavailable: "Local run storage is unavailable or uses an incompatible layout.",
  action_failed: "The action stopped unexpectedly. Check the run status before retrying.",
};

export function errorMessage(error: unknown) {
  const code = error instanceof ApiError ? error.code : typeof error === "string" ? error : "";
  return Object.hasOwn(messages, code)
    ? messages[code]
    : "The request could not be completed. Check the run and try again.";
}

async function readJson(response: Response): Promise<unknown> {
  try {
    return await response.json();
  } catch (error) {
    if (error instanceof SyntaxError) return null;
    throw error;
  }
}

type FetchOptions = { body?: object; signal?: AbortSignal; method?: "PATCH" | "DELETE" };

export async function fetchScout<T>(
  path: string, read: (response: Response) => Promise<T>, { body, signal, method }: FetchOptions = {},
) {
  const timeout = AbortSignal.timeout(12_000);
  const combined = signal ? AbortSignal.any([signal, timeout]) : timeout;
  const request = body === undefined
    ? { signal: combined }
    : {
        method: method ?? "POST", body: JSON.stringify(body), signal: combined,
        headers: { "Content-Type": "application/json", "X-Scout-Request": "1" },
      };

  try {
    const response = await fetch(root + path, base
      ? { ...request, credentials: "include", redirect: "error" } : request);
    if (!response.ok) {
      const problem = errorSchema.safeParse(await readJson(response));
      const code = problem.data?.error.code ?? "unexpected_response";
      if (code === "signin_required") window.dispatchEvent(new Event("scout:session-ended"));
      throw new ApiError(code, response.status);
    }
    return await read(response);
  } catch (error) {
    if (signal?.aborted || error instanceof ApiError) throw error;
    throw new ApiError(timeout.aborted ? "timeout" : "network", 0);
  }
}

export function scoutJson<T>(path: string, schema: ZodMiniType<T>, options?: FetchOptions) {
  return fetchScout(path, async (response) => {
    const payload = schema.safeParse(await readJson(response));
    if (!payload.success) throw new ApiError("unexpected_response", response.status);
    return payload.data;
  }, options);
}

export const apiRun = (source: Source, id: string) => `/${source}/runs/${encodeURIComponent(id)}`;
export const runPath = (source: Source, id: string) => `/runs/${source}/${encodeURIComponent(id)}`;

export const settingsQuery = queryOptions({
  queryKey: ["settings"],
  queryFn: ({ signal }) => scoutJson("/settings", settingsSchema, { signal }),
  staleTime: 15_000,
});

export type ModelProvider = "gemini" | "openai";

export function providerLabel(provider?: ModelProvider) {
  return provider === "openai" ? "OpenAI" : "Gemini";
}

export function saveProvider(model_provider: ModelProvider) {
  return scoutJson("/settings/provider", settingsSchema, { body: { model_provider } });
}

export const preferencesQuery = queryOptions({
  queryKey: ["preferences"],
  queryFn: ({ signal }) => scoutJson("/settings/preferences", preferencesSchema, { signal }),
});

export function saveCurrencyPreference(preferred_currency: string | null) {
  return scoutJson("/settings/preferences", preferencesSchema, { body: { preferred_currency } });
}

export function startRun(source: Source, id: string, request: string, review_search_plan: boolean) {
  return scoutJson(`/${source}/runs`, acceptedSchema, { body: { run_id: id, request, review_search_plan } });
}
