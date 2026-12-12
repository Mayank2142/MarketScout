import { queryOptions } from "@tanstack/react-query";
import { apiRun, fetchScout, scoutJson } from "../../lib/api";
import type { Source } from "../../lib/contracts";
import { comparisonSchema, evidenceSchema, marketBriefSchema, questionAnswerSchema } from "./contracts";
import { briefKey, type BriefRef } from "./library";

export const briefQuery = (source: Source, id: string) => queryOptions({
  queryKey: ["brief", source, id],
  queryFn: ({ signal }) => scoutJson(apiRun(source, id) + "/brief", marketBriefSchema, { signal }),
  staleTime: Infinity,
});

export const comparisonQuery = (left: BriefRef, right: BriefRef) => queryOptions({
  queryKey: ["comparison", briefKey(left), briefKey(right)],
  queryFn: ({ signal }) => scoutJson("/compare?" + new URLSearchParams({
    left_source: left.source, left_id: left.id, right_source: right.source, right_id: right.id,
  }), comparisonSchema, { signal }),
  staleTime: Infinity,
});

export const evidenceQuery = (source: Source, id: string, findingId: string) => queryOptions({
  queryKey: ["evidence", source, id, findingId],
  queryFn: ({ signal }) => scoutJson(
    apiRun(source, id) + "/evidence/" + encodeURIComponent(findingId), evidenceSchema, { signal },
  ),
  staleTime: Infinity,
});

export function downloadBrief(source: Source, id: string, format: "md" | "json") {
  return fetchScout(apiRun(source, id) + "/export/" + format, (response) => response.blob());
}

export function askBrief(source: Source, id: string, question: string, useAi: boolean) {
  return scoutJson(apiRun(source, id) + "/questions", questionAnswerSchema, { body: { question, use_ai: useAi } });
}
