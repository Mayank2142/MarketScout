import { useMutation, useQuery } from "@tanstack/react-query";
import { ChevronDown, ListOrdered } from "lucide-react";
import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { z } from "zod/mini";
import { Button } from "../../components/ui/button";
import { Notice } from "../../components/ui/feedback";
import { errorMessage, runPath, scoutJson, settingsQuery } from "../../lib/api";
import { runIdSchema, searchPlanSchema, workspaceSource, type Source } from "../../lib/contracts";
import { useDraft } from "../../lib/drafts";
import { comparePath } from "../report/library";
import { runActions } from "./api";
import "../../styles/queue.css";

const caps = z.object({ jobs: z.number(), model: z.number() });
const allowance = z.object({
  slots: z.number(), runs: z.nullable(z.number()), jobs: z.nullable(z.number()), model: z.nullable(z.number()),
});
const child = { id: runIdSchema, plan: searchPlanSchema };
const status = { state: z.string(), error: z.nullable(z.string()), uncertain: z.number(), jobs: z.number(), model: z.number() };
const base = { id: runIdSchema, maximum: caps, per_city: caps, digest: z.string() };
const preview = z.object({ ...base, children: z.array(z.object(child)), allowance });
const queue = z.object({
  batches: z.array(z.object({ ...base, remaining: caps, children: z.array(z.object({ ...child, ...status })) })),
  runs: z.array(z.object({ ...status, run_id: runIdSchema })), allowance,
});
const catalog = z.object({ groups: z.record(z.string(), z.array(z.string())), locations: z.array(z.string()) });
const accepted = z.object({ id: runIdSchema, runs: z.array(runIdSchema) });
const active = (s: string) => ["queued", "running", "cancelling"].includes(s);
const label: Record<string, string> = {
  waiting_input: "Needs input", queued: "Queued", running: "Running", cancelled: "Cancelled",
  cancelling: "Cancelling", failed: "Failed", complete: "Complete", partial: "Partial", needs_input: "More detail needed",
};
type Status = z.infer<typeof queue>["runs"][number];

function Row({ source, name, run, refresh }: {
  source: Source; name: string; run: Status; refresh: () => void;
}) {
  const stop = useMutation({ mutationFn: () => runActions.stop(source, run.run_id), onSettled: refresh });
  return <li className="mq-row">
    <Link to={runPath(source, run.run_id)}>{name} ↗</Link>
    <span data-state={run.state}>{label[run.state] ?? run.state}</span>
    <small>{run.jobs} jobs · {run.model} model attempts</small>
    {["queued", "running"].includes(run.state) &&
      <Button variant="quiet" disabled={stop.isPending} onClick={() => stop.mutate()}>Stop {name}</Button>}
    {run.state === "failed" && <small>{run.error ? errorMessage(run.error) : "Search failed. No estimate available."}</small>}
    {!!run.uncertain && <small>Unconfirmed calls · {run.uncertain} charged pending review</small>}
    {stop.error && active(run.state) && <Notice error>{errorMessage(stop.error)}</Notice>}
  </li>;
}

function QueuePanel({ source }: { source: Source }) {
  const live = source === "live";
  const root = "/" + source;
  const settings = useQuery({ ...settingsQuery, enabled: live });
  const choices = useQuery({
    queryKey: ["batch-catalog"], staleTime: Infinity,
    queryFn: ({ signal }) => scoutJson("/india-catalog", catalog, { signal }),
  });
  const history = useQuery({
    queryKey: ["queue", source], gcTime: 0, retry: false,
    queryFn: ({ signal }) => scoutJson(root + "/queue", queue, { signal }),
    refetchInterval: q => {
      const data = q.state.data;
      const working = data?.runs.some(r => active(r.state)) ||
        data?.batches.some(b => b.children.some(r => active(r.state)));
      return working ? Math.min(5000, 1000 * 2 ** Math.floor(q.state.dataUpdateCount / 6)) : 20000;
    },
  });
  const refresh = () => { void history.refetch(); };
  const [draft, save] = useDraft("batch:" + source, {
    batch_id: crypto.randomUUID(), role: "Data Analyst", days: 30, cities: ["Bengaluru", "Pune", "Mumbai"],
  });
  const prepare = useMutation({
    mutationFn: () => scoutJson(root + "/batches/preview", preview, { body: draft }), retry: false,
  });
  const plan = prepare.data;
  const start = useMutation({
    mutationFn: () => scoutJson(root + "/batches", accepted, {
      body: { ...draft, digest: plan!.digest, approved: true },
    }),
    retry: false,
    onSuccess: () => {
      save({ ...draft, batch_id: crypto.randomUUID() });
      prepare.reset();
      refresh();
    },
    onError: refresh,
  });
  function change(patch: Partial<typeof draft>) {
    save({ ...draft, ...patch, batch_id: crypto.randomUUID() });
    prepare.reset(); start.reset();
  }
  const busy = prepare.isPending || start.isPending;
  const roles = [...new Set(Object.values(choices.data?.groups ?? {}).flat())].sort();
  const cities = choices.data?.locations.filter(city => city !== "India") ?? [];
  const budget = history.data?.allowance ?? plan?.allowance;
  return <div className="mq-panel">
    <p>Choose a catalog role and up to three Indian cities. Each city gets an independent brief.
      {live ? " Live searches can use Adzuna and AI provider quotas." : " Synthetic searches use no provider credits."}</p>
    {(choices.isError || history.isError) && <Notice error>Could not load the queue or catalog.
      <Button onClick={() => { refresh(); void choices.refetch(); }}>Retry</Button></Notice>}
    {budget && <div className="mq-budgets">
      <span>{budget.slots} waiting slots available</span>
      {budget.runs !== null && <span>{budget.runs} starts left today</span>}
      {budget.jobs !== null && <span>Workspace today · {budget.jobs} jobs / {budget.model} model attempts left</span>}
    </div>}
    <fieldset disabled={busy || !choices.data}>
      <legend className="sr-only">City search settings</legend>
      <label className="field">Batch role
        <select className="control" value={draft.role} onChange={e => change({ role: e.target.value })}>
          {roles.map(role => <option key={role}>{role}</option>)}
        </select>
      </label>
      <label className="field">Posting window
        <select className="control" value={draft.days} onChange={e => change({ days: Number(e.target.value) })}>
          {[7, 14, 30, 60, 90].map(n => <option key={n} value={n}>{n} days</option>)}
        </select>
      </label>
      {[0, 1, 2].map(i => <label className="field" key={i}>City {i+1}
        <select className="control" value={draft.cities[i] ?? ""} onChange={e => {
          const next = [...draft.cities];
          next[i] = e.target.value;
          change({ cities: next.filter(Boolean) });
        }}>
          {i > 0 && <option value="">None</option>}
          {cities.map(city => <option disabled={draft.cities.includes(city) && draft.cities[i] !== city} key={city}>{city}</option>)}
        </select>
      </label>)}
    </fieldset>
    <Button disabled={!choices.data || busy} onClick={() => { start.reset(); prepare.mutate(); }}>Preview city searches</Button>
    {prepare.error && <Notice error>{errorMessage(prepare.error)}</Notice>}
    {plan && <div className="mq-plan">
      <h3>Review {plan.children.length} {live ? "live" : "synthetic"} {plan.children.length === 1 ? "search" : "searches"}</h3>
      <div className="mq-cities">{plan.children.map(({ id, plan: p }) =>
        <article key={id}>
          <strong>{p.scope.location}, India</strong>
          <p>{p.scope.role} · INR · {p.scope.days} days</p>
          <small>Title variants · {[...new Set(p.rounds.flat().map(q => q.title))].filter(t => t !== p.scope.role).join(", ") || "None"}</small>
          <small>Target {p.target_ads} postings · Up to {plan.per_city.jobs} jobs / {plan.per_city.model} model attempts</small>
        </article>)}</div>
      <p>Combined cap · {plan.maximum.jobs} jobs and {plan.maximum.model} model attempts. Each city has a fixed share.
        Workspace limits can stop a city earlier.</p>
      {live && !settings.data?.live_configured && <Notice>Adzuna execution is unavailable. Check server credentials and live search settings.</Notice>}
      <Button variant="primary" disabled={busy || (live && !settings.data?.live_configured)}
        onClick={() => start.mutate()}>{start.isPending ? "Submitting…" : start.isError ? "Retry approved searches" :
          live ? "Approve live searches" : "Run synthetic searches"}</Button>
    </div>}
    {start.isError && <Notice error>{errorMessage(start.error)} Retry with this preview to reuse the same request ID.</Notice>}
    {start.isSuccess && <p role="status">Searches accepted. Open each city below for progress and evidence.</p>}
    <div className="mq-heading"><h3>Recent searches</h3><Button variant="quiet" onClick={refresh}>Refresh queue</Button></div>
    {history.data?.batches.map(batch => {
      const completed = batch.children.filter(c => ["complete", "partial"].includes(c.state));
      return <article className="mq-group" key={batch.id}>
        <h4>{batch.children[0].plan.scope.role} · {batch.children[0].plan.scope.days} days · #{batch.id.slice(0, 8)}</h4>
        <small>Batch allowance left · {batch.remaining.jobs} jobs / {batch.remaining.model} model attempts</small>
        <ul>{batch.children.map(c => <Row key={c.id} name={c.plan.scope.location} source={source}
          run={{ ...c, run_id: c.id }} refresh={refresh} />)}</ul>
        {completed.length >= 2 && <Link className="text-link" to={comparePath([
          { source, id: completed[0].id }, { source, id: completed[1].id },
          completed[2] ? { source, id: completed[2].id } : undefined,
        ])}>
          Compare available briefs ↗</Link>}
      </article>;
    })}
    {!!history.data?.runs.length && <ul>{history.data.runs.map(run =>
      <Row key={run.run_id} run={run} source={source} name={"Run " + run.run_id.slice(0, 8)} refresh={refresh} />)}</ul>}
    {history.data && !history.data.batches.length && !history.data.runs.length && <p>No batches or outstanding searches.</p>}
  </div>;
}

export function MarketQueue() {
  const [open, toggle] = useState(false);
  const [params] = useSearchParams();
  const source = workspaceSource(params.get("source"));
  return <section className="mq" aria-label="City searches">
    <button className="mq-toggle" aria-expanded={open} onClick={() => toggle(!open)}>
      <ListOrdered aria-hidden /><span><strong>Search multiple cities</strong>
        <small>{source === "live" ? "Live providers" : "Synthetic fixture"} · India · View search queue</small></span>
      <ChevronDown aria-hidden />
    </button>
    {open && <QueuePanel key={source} source={source} />}
  </section>;
}
