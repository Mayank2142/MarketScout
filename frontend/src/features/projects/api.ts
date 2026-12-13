import { queryOptions } from "@tanstack/react-query";
import { z } from "zod/mini";
import { scoutJson } from "../../lib/api";
import { runIdSchema, sourceSchema } from "../../lib/contracts";

const market = z.object({ run_id: runIdSchema, pins: z.record(z.string(), z.string()) });
const project = z.object({
  id: runIdSchema, name: z.string(), role: z.string(), goal: z.string(), notes: z.string(),
  revision: z.number(), archived: z.boolean(), source: sourceSchema, markets: z.array(market),
});
export type Project = z.infer<typeof project>;
export type Details = Pick<Project, "name" | "role" | "goal" | "notes" | "source">;
export const path = (id: string) => "/projects/" + encodeURIComponent(id);
export const projects = queryOptions({
  queryKey: ["projects"],
  queryFn: ({ signal }) => scoutJson("/projects", z.array(project), { signal }),
  gcTime: 0,
});
export const boardQuery = (id: string) => queryOptions({
  queryKey: ["project", id],
  queryFn: ({ signal }) => scoutJson(path(id), project, { signal }),
  gcTime: 0,
});
export const createProject = (body: Details) => scoutJson("/projects", project, { body });
export const opened = (id: string) => scoutJson(path(id) + "/open", project, { body: {} });
export type Update = { endpoint?: string; method?: "PATCH" | "DELETE"; values?: object };
export const updateProject = (item: Project, { endpoint = "", method, values }: Update) =>
  scoutJson(path(item.id) + endpoint, project, { method, body: { ...values, revision: item.revision } });
export const attach = (run_id: string): Update => ({ endpoint: "/runs", values: { run_id } });
export const mode = (item: Project) => item.source === "fixture" ? "Synthetic" : "Live";
