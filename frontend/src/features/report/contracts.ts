import { z } from "zod/mini";
import { countsSchema, runIdSchema, scopeSchema, searchPlanSchema, searchQuerySchema } from "../../lib/contracts";

const detail = z.record(z.string(), z.unknown());
const confidence = z.enum(["High", "Medium", "Low"]);
export const claimReference = z.object({
  source: z.enum(["fixture", "live"]), run_id: runIdSchema, finding_id: z.string(),
  posting_id: z.nullable(z.string()), formula_version: z.string(),
  content_digest: z.string().check(z.regex(/^[a-f0-9]{64}$/)),
});

const finding = z.object({
  reference: z.optional(z.nullable(claimReference)),
  id: z.string(), statement: z.string(), confidence, support_count: z.number(),
  denominator: z.number(), posting_ids: z.array(z.string()), value: z.nullable(z.number()),
  unit: z.string(), window: z.string(), caveat: z.nullable(z.string()), formula_version: z.string(),
});
const searchReceipt = z.object({
  query: searchQuerySchema,
  page: z.number(), returned_rows: z.number(), provider_total: z.nullable(z.number()),
  invalid_rows: z.number(), duplicate_source_rows: z.number(), retrieved_utc: z.string(),
});
const searchCoverage = z.object({
  target_ads: z.nullable(z.number()), expansion_rounds: z.nullable(z.number()),
  initial_window_days: z.number(), widest_retrieved_window_days: z.nullable(z.number()),
  stop_label: z.nullable(z.string()), shortfall: z.nullable(z.string()),
});
export const marketBriefSchema = z.object({
  schema_version: z.literal("1"),
  run_id: runIdSchema,
  status: z.enum(["complete", "partial"]),
  scope: scopeSchema,
  summary: z.string(),
  pay_benchmark: z.object({
    status: z.enum(["insufficient", "directional", "supported"]),
    observations: z.number(), eligible: z.number(),
  }),
  insights: z.array(finding),
  recommendations: z.object({
    skills_note: z.nullish(z.string()),
    title: z.string(), salary_note: z.string(), skills: z.array(z.string()),
    version: z.optional(z.enum(["v1", "v2"])),
    title_finding_id: z.optional(z.nullable(z.string())), skill_finding_ids: z.optional(z.array(z.string())),
    salary_band: z.nullable(z.object({
      low: z.number(), high: z.number(), currency: z.string(), period: z.literal("annual"),
      observations: z.number(),
    })),
  }),
  hiring_outlook: z.object({
    label: z.enum(["Favourable", "Competitive", "Hard to fill"]), assessed: z.boolean(),
    confidence, reason: z.string(), rule_version: z.string(), inputs: detail,
    qualification: z.optional(z.nullable(z.string())),
  }),
  run_notes: z.object({
    revision: z.nullish(z.object({
      run_id: z.string(), number: z.number(), parent: z.number(), verified_utc: z.string(), rules_version: z.string(),
    })),
    filter_sources: z.optional(z.record(z.string(), z.string())),
    constraint_status: z.optional(z.record(z.string(), z.string())),
    filter_adjustments: z.optional(z.record(z.string(), z.string())),
    filter_evidence: z.optional(z.record(z.string(), z.string())),
    archive_notice: z.nullish(z.string()),
    versions: z.optional(z.object({
      execution_mode: z.nullish(z.enum(["local", "gemini", "openai", "fixture"])), model: z.nullish(z.string()),
      catalog: z.string(), normalization: z.string(), data_policy: z.string(), formula: z.string(),
      prompts: z.nullable(z.record(z.string(), z.string())), unknown_before_resume: z.array(z.string()),
    })),
    provider: z.string(), as_of_utc: z.string(), retrieved_pages: z.number(), accepted_ads: z.number(),
    analysed_ads: z.number(), searches: z.array(searchReceipt),
    exchanges: z.array(z.object({
      interrupt_id: z.string(), questions: z.array(z.string()), answers: z.array(z.string()),
    })),
    counts: countsSchema, limitations: z.array(z.string()), usage: countsSchema, fixture: z.boolean(),
    search_stop_reason: z.nullable(z.string()),
    search_coverage: z.optional(z.nullable(searchCoverage)),
    search_plan: z.optional(z.nullable(z.object({ proposed: searchPlanSchema, approved: searchPlanSchema }))),
    scope_revisions: z.optional(z.array(z.object({
      before: scopeSchema, after: scopeSchema, after_clarifications: z.number(),
    }))),
    currency_source: z.optional(z.nullable(z.enum(["request", "preference"]))),
    source_attribution: z.optional(z.nullable(z.object({
      label: z.literal("The Adzuna API"), url: z.literal("https://www.adzuna.co.uk/"),
    }))),
  }),
});

export const comparisonSchema = z.object({
  blockers: z.array(z.string()), pay_blockers: z.array(z.string()), disclosure_blockers: z.array(z.string()),
  median_difference: z.nullable(z.number()), disclosure_difference: z.nullable(z.number()),
});

const posting = z.object({
  reference: z.optional(claimReference),
  employer_key: z.nullable(z.string()),
  posting_id: z.string(), title: z.string(), employer: z.nullable(z.string()),
  posted_at: z.nullable(z.string()), url: z.nullable(z.string()),
  pay: z.nullable(z.object({
    period: z.nullable(z.string()), comparable: z.boolean(), components: z.array(z.string()), quote: z.nullable(z.string()),
    disclosed: z.boolean(), currency: z.nullable(z.string()), annual_midpoint: z.nullable(z.number()),
    source: z.nullable(z.string()), assumed_full_time_hours: z.nullable(z.number()),
    weekly_hours: z.optional(z.nullable(z.number())), paid_weeks: z.optional(z.nullable(z.number())),
    paid_months: z.optional(z.nullable(z.int().check(z.gte(1), z.lte(12)))),
    exclusion_reason: z.nullable(z.string()),
  })),
  verified_skills: z.nullable(z.array(z.object({
    quote: z.nullable(z.string()),
    label: z.string(), requirement: z.enum(["required", "preferred", "mentioned"]),
  }))),
});
export const evidenceSchema = z.object({
  run_id: runIdSchema, finding, postings: z.array(posting), currency: z.nullable(z.string()),
  captured: z.string(), relevant: z.number(), duplicate_rows: z.nullable(z.number()),
});
export type EvidenceSet = z.infer<typeof evidenceSchema>;
export const questionAnswerSchema = z.object({
  finding_ids: z.array(z.string()).check(z.maxLength(3)),
  mode: z.enum(["saved", "ai"]),
  fallback: z.nullable(z.enum(["unavailable", "busy", "limit"])),
});

export type Finding = z.infer<typeof finding>;
export type EvidencePosting = z.infer<typeof posting>;
export type MarketBrief = z.infer<typeof marketBriefSchema>;
