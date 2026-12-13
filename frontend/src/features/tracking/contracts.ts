import { z } from "zod/mini";
import { runIdSchema, sourceSchema, scopeSchema } from "../../lib/contracts";

const text = z.nullable(z.string());
const number = z.nullable(z.number());
const watch = {
  id: runIdSchema, source: sourceSchema, signature: z.string(), scope: scopeSchema, currency: text,
  provider: z.string(), version: z.string(), windows: z.array(z.number()),
  paused: z.boolean(), muted: z.boolean(), threshold: number, can_schedule: z.boolean(),
  next_slot: text, expires: text, remaining: z.number(), zone: text, note: text,
};
const point = z.object({
  run: z.nullable(runIdSchema), at: z.string(), reason: text, start: z.optional(text),
  stop: z.optional(text), size: z.optional(number), pay: z.optional(number), median: z.optional(number),
  snippets: z.optional(z.number()),
  checks: z.optional(z.array(z.string())),
  overlap: z.optional(z.boolean()), shared: z.optional(number), new_ids: z.optional(number),
  possible_reposts: z.optional(number), skills: z.optional(z.record(z.string(), z.number())),
});
const alert = z.object({
  token: z.string(), message: z.string(), rule: z.string(), reviewed: z.boolean(), run: runIdSchema,
});
export const watches = z.array(z.object(watch));
export const detail = z.object({
  ...watch, qualifying: z.number(), weekly: z.number(), points: z.array(point), alerts: z.array(alert),
});
export type Watch = z.infer<typeof detail>;
export type Point = z.infer<typeof point>;
