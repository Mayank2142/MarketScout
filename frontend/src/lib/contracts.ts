import { z } from "zod/mini";

export const sourceSchema = z.enum(["fixture", "live"]);
export type Source = z.infer<typeof sourceSchema>;
export const offlineTests = typeof document !== "undefined" && !!document.querySelector('meta[name="offline-test"]');
export const workspaceSource = (raw?: string | null): Source =>
  offlineTests && raw !== "live" ? "fixture" : "live";
export const runIdSchema = z.guid();

export function normalizeRunId(raw: string) {
  const compact = raw.trim().replace(/^urn:uuid:/i, "").replace(/^\{(.+)\}$/, "$1").toLowerCase();
  const formatted = compact.replace(/^([\da-f]{8})([\da-f]{4})([\da-f]{4})([\da-f]{4})([\da-f]{12})$/, "$1-$2-$3-$4-$5");
  return runIdSchema.safeParse(formatted).data;
}

export const countsSchema = z.record(z.string(), z.number());
export const scopeSchema = z.object({
  role: z.string(), location: z.string(), country: z.string(), days: z.nullable(z.number()),
  seniority: z.nullable(z.string()), work_mode: z.nullable(z.string()), currency: z.nullable(z.string()),
});
export const searchQuerySchema = z.object({
  title: z.string(), location: z.string(), country: z.string(), days: z.number(),
});
export const searchPlanSchema = z.object({
  scope: scopeSchema, target_ads: z.number(), rounds: z.array(z.array(searchQuerySchema)),
});
export type SearchPlan = z.infer<typeof searchPlanSchema>;
export const settingsSchema = z.object({
  live_configured: z.boolean(),
  model_provider: z.optional(z.enum(["gemini", "openai"])),
  openai_available: z.optional(z.boolean()),
  execution_mode: z.optional(z.enum(["local", "gemini", "openai", "assessment"])),
  model_review: z.optional(z.boolean()),
  setup_error: z.optional(z.string()),
});
export const preferencesSchema = z.object({
  preferred_currency: z.nullable(z.string()),
  supported_currencies: z.array(z.string()),
});
export const acceptedSchema = z.object({ run_id: runIdSchema });
export const errorSchema = z.object({ error: z.object({ code: z.string() }) });
