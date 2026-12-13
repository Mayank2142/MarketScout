import { z } from "zod/mini";
import { countsSchema, runIdSchema, scopeSchema, searchPlanSchema } from "../../lib/contracts";

const snapshot = z.object({
  run_id: runIdSchema,
  status: z.enum(["running", "waiting_input", "needs_input", "cancelled", "ready_to_search", "ready_for_analysis", "failed", "complete", "partial"]),
  stage: z.string(),
  scope: z.nullable(scopeSchema),
  clarification_round: z.number(),
  pending_questions: z.array(z.object({ id: z.string(), text: z.string() })),
  pending_plan: z.optional(z.nullable(searchPlanSchema)),
  unresolved_questions: z.array(z.string()),
  interrupt_id: z.nullable(z.string()),
  as_of_utc: z.nullable(z.string()),
  error_code: z.nullable(z.string()),
  progress_counts: countsSchema,
  search_stop_reason: z.nullable(z.string()),
  search_incomplete: z.boolean(),
  brief_available: z.boolean(),
});
const progress = z.object({
  run_id: runIdSchema, stage: z.string(), search_round: z.nullable(z.number()),
  pages: z.number(), reviewed_ads: z.number(), accepted_ads: z.number(),
});
export const runViewSchema = z.object({
  run: z.nullable(snapshot),
  read_only: z.boolean(),
  activity: z.object({
    state: z.optional(z.nullable(z.string())),
    uncertain_calls: z.optional(z.number()),
    active: z.boolean(),
    recoverable: z.optional(z.boolean()),
    operation: z.nullable(z.enum(["start", "resume", "cancel", "recover"])),
    events: z.array(progress),
    error_code: z.nullable(z.string()),
  }),
});

export type RunSnapshot = z.infer<typeof snapshot>;
export type RunView = z.infer<typeof runViewSchema>;
export type RunProgress = z.infer<typeof progress>;
export type PlanDecision =
  | { action: "approve"; target_ads: number; alternate_titles: string[]; allow_window_expansion: boolean }
  | { action: "edit_scope"; role?: string; location?: string };
