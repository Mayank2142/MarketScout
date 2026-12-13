import { queryOptions } from "@tanstack/react-query";
import { apiRun, scoutJson } from "../../lib/api";
import { acceptedSchema, type Source } from "../../lib/contracts";
import { runViewSchema, type PlanDecision } from "./contracts";

export const runQuery = (source: Source, id: string) => queryOptions({
  queryKey: ["run", source, id],
  queryFn: ({ signal }) => scoutJson(apiRun(source, id), runViewSchema, { signal }),
  gcTime: 0,
  refetchInterval: (query) => query.state.data?.activity.active
    ? Math.min(5000, 650 * 2 ** Math.floor(query.state.dataUpdateCount / 8)) : 30_000,
});

export const runActions = {
  stop: (source: Source, id: string) =>
    scoutJson(apiRun(source, id) + "/stop", acceptedSchema, { body: {} }),
  resume: (source: Source, id: string, interrupt_id: string, answers: Record<string, string>) =>
    scoutJson(apiRun(source, id) + "/resume", acceptedSchema, { body: { interrupt_id, answers } }),
  reviewPlan: (source: Source, id: string, interrupt_id: string, plan: PlanDecision) =>
    scoutJson(apiRun(source, id) + "/plan", acceptedSchema, { body: { interrupt_id, plan } }),
  cancel: (source: Source, id: string, interrupt_id: string) =>
    scoutJson(apiRun(source, id) + "/cancel", acceptedSchema, { body: { interrupt_id } }),
  recover: (source: Source, id: string) =>
    scoutJson(apiRun(source, id) + "/recover", acceptedSchema, { body: {} }),
};
