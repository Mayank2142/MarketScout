import { scoutJson } from "../../lib/api";
import { normalizeRunId, runIdSchema, sourceSchema, type Source } from "../../lib/contracts";
import { z } from "zod/mini";

const item = z.object({
  run_id: runIdSchema, created_utc: z.string(), as_of_utc: z.nullable(z.string()), role: z.string(),
  location: z.string(), status: z.enum(["complete", "partial", "waiting_input"]), accepted_ads: z.nullable(z.number()),
});
const libraryPage = z.object({ items: z.array(item), next_cursor: z.nullable(z.string()) });
export type LibraryItem = z.infer<typeof item>;
export type BriefRef = { source: Source; id: string };
export type LibraryView = "briefs" | "needs_input";

export function listBriefs(source: Source, view: LibraryView, query: string, before: string | null, signal: AbortSignal) {
  const params = new URLSearchParams({ q: query, view });
  if (before) params.set("before", before);
  return scoutJson("/" + source + "/library?" + params.toString(), libraryPage, { signal });
}

export const briefKey = ({ source, id }: BriefRef) => source + ":" + id;

export function parseBriefKey(value: string | null): BriefRef | undefined {
  const [mode, raw, excess] = value?.split(":") ?? [];
  const source = sourceSchema.safeParse(mode);
  const id = raw && normalizeRunId(raw);
  return source.success && id && !excess ? { source: source.data, id } : undefined;
}

export function comparePath([left, right, third]: readonly [BriefRef, BriefRef, BriefRef?]) {
  const params = new URLSearchParams({ left: briefKey(left), right: briefKey(right) });
  if (third) params.set("third", briefKey(third));
  return "/compare?" + params.toString();
}
