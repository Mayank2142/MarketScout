import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { z } from "zod/mini";
import { Button } from "../components/ui/button";
import { Notice } from "../components/ui/feedback";
import { listBriefs } from "../features/report/library";
import { detail, watches, type Watch } from "../features/tracking/contracts";
import { History } from "../features/tracking/History";
import { errorMessage, runPath, scoutJson } from "../lib/api";
import { offlineTests, runIdSchema, workspaceSource, type Source } from "../lib/contracts";
import { utcDate } from "../lib/presentation";
import "../styles/watches.css";

type Change = { suffix?: string; body?: object; method?: "DELETE" | "PATCH" };
const success = z.object({ ok: z.boolean() });
const url = (id: string) => "/watches/" + id;

function Schedule({ watch, send, busy }: { watch: Watch; send: (change: Change) => void; busy: boolean }) {
  const [weeks, setWeeks] = useState(4);
  const local = (date: string) => new Date(date).toLocaleString("en-GB", { timeZone: watch.zone ?? "UTC" });
  if (!watch.can_schedule) return <p>Manual tracking only. Link a saved Adzuna brief to add a new observation.</p>;
  return <div className="wt-schedule">
    {watch.note && <p>{watch.note}</p>}
    {watch.next_slot && watch.expires ? <>
      <h4>Weekly · {watch.zone}</h4>
      <p>Next {local(watch.next_slot)} · Expires {local(watch.expires)} · {watch.remaining} slots left</p>
      <Button disabled={busy} onClick={() => send({ suffix: "/schedule", method: "DELETE" })}>Stop schedule</Button>
    </> : !watch.paused && <details><summary>Schedule synthetic captures</summary>
      <form className="wt-form" onSubmit={e => {
        e.preventDefault();
        const fields = new FormData(e.currentTarget);
        send({ suffix: "/schedule", body: { zone: fields.get("zone"), first: fields.get("first"), weeks, consent: true } });
      }}>
        <label className="field">First run within 31 days<input className="control" name="first" type="datetime-local" required /></label>
        <label className="field">Time zone<select className="control" name="zone">
          <option>Asia/Kolkata</option><option>UTC</option></select></label>
        <label className="field">Weekly runs (1–12)<input className="control" type="number" min={1} max={12} required
          value={weeks || ""} onChange={e => setWeeks(Number(e.target.value))} /></label>
        <p>Requires the local server. Slots expire after 15 minutes. Missed runs are skipped.
          Maximum {weeks} synthetic runs and zero live provider credits.</p>
        <label><input type="checkbox" required /> I approve this weekly fixture schedule.</label>
        <Button type="submit" disabled={busy}>Start schedule</Button>
      </form>
    </details>}
  </div>;
}

function WatchDetail({ watch }: { watch: Watch }) {
  const client = useQueryClient();
  const navigate = useNavigate();
  const [threshold, setThreshold] = useState(watch.threshold?.toString() ?? "");
  const [confirm, setConfirm] = useState(false);
  const edit = useMutation({
    mutationFn: ({ suffix = "", body = {}, method }: Change) =>
      scoutJson(url(watch.id) + suffix, success, { body, method }),
    onSuccess: async (_, change) => {
      if (change.method === "DELETE" && !change.suffix) navigate("/watches", { replace: true });
      await client.invalidateQueries({ queryKey: ["watches"] });
    },
  });
  const update = (changes: object) => edit.mutate({ method: "PATCH", body: {
    paused: watch.paused, muted: watch.muted, threshold: watch.threshold, ...changes,
  } });
  const busy = edit.isPending;
  const notes = watch.alerts.filter(item => !item.reviewed);
  return <div className="wt-stack">
    <header className="wt-heading">
      <span className="wt-tag">{watch.source === "fixture" ? "Synthetic" : "Live evidence"} · {watch.provider} · {watch.signature}</span>
      <h2>{watch.scope.role} · {watch.scope.location}</h2>
      <p>{[watch.scope.seniority, watch.scope.work_mode, watch.currency, watch.windows.join(" / ") + " days",
        "Formula " + watch.version].filter(Boolean).join(" · ")}</p>
    </header>
    <History watch={watch} />
    <section className="surface wt-box wt-alerts">
      <div className="wt-row"><h3>Alerts · {notes.length} unread</h3>
        <Button disabled={busy} onClick={() => update({ muted: !watch.muted })}>{watch.muted ? "Unmute" : "Mute"} alerts</Button></div>
      {watch.paused || watch.muted ? <p>Alerts are hidden for this watch.</p> : !notes.length ? <p>No unread alerts.</p> :
        notes.map(item => <div className="wt-alert" key={item.token}>
          <p>{item.message} <Link className="text-link" to={runPath(watch.source, item.run)}>View source ↗</Link></p>
          <Button disabled={busy} onClick={() => edit.mutate({ suffix: "/review", body: { token: item.token } })}>Mark reviewed</Button>
        </div>)}
      <form className="wt-form" onSubmit={e => {
        e.preventDefault(); update({ threshold: threshold ? Number(threshold) : null });
      }}>
        <p>New qualifying captures and 14-day stale alerts are automatic. Set a threshold for improved pay coverage
          in percentage points and for the share requiring a skill across three consecutive samples. Leave blank to disable both.</p>
        <label className="field">Change threshold (5–100)<input type="number" className="control" min={5} max={100}
          value={threshold} placeholder="Off" onChange={e => setThreshold(e.target.value)} /></label>
        <Button disabled={busy} type="submit">Save threshold</Button>
      </form>
    </section>
    <section className="surface wt-box wt-stack">
      <h3>Tracking controls</h3>
      <Schedule watch={watch} send={edit.mutate} busy={busy} />
      <p>Pausing stops future scheduled slots. Removing a watch leaves the original briefs intact.</p>
      <div className="wt-row">
        <Button disabled={busy} onClick={() => update({ paused: !watch.paused })}>{watch.paused ? "Resume" : "Pause"} watch</Button>
        {confirm ? <><Button onClick={() => setConfirm(false)}>Keep watch</Button>
          <Button disabled={busy} onClick={() => edit.mutate({ method: "DELETE" })}>Confirm removal</Button></> :
          <Button variant="quiet" onClick={() => setConfirm(true)}>Remove watch</Button>}
      </div>
    </section>
    {edit.isError && <Notice error>{errorMessage(edit.error)}</Notice>}
    {edit.isSuccess && <p role="status">Watch updated.</p>}
  </div>;
}

function AddBrief({ source, prefill }: { source: Source; prefill: string }) {
  const [mode, setMode] = useState<Source>(source);
  const [q, setQuery] = useState(prefill);
  const client = useQueryClient();
  const navigate = useNavigate();
  const library = useInfiniteQuery({
    queryKey: ["tracking-briefs", mode, q], gcTime: 0,
    initialPageParam: null as string | null,
    queryFn: ({ pageParam, signal }) => listBriefs(mode, "briefs", q, pageParam, signal),
    getNextPageParam: page => page.next_cursor,
  });
  const add = useMutation({
    mutationFn: (id: string) => scoutJson("/watches", z.object({ id: runIdSchema }),
      { body: { source: mode, run_id: id } }),
    onSuccess: async result => {
      await client.invalidateQueries({ queryKey: ["watches"] });
      navigate(url(result.id) + "?source=" + mode);
    },
  });
  const rows = library.data?.pages.flatMap(p => p.items) ?? [];
  return <details className="surface wt-box" open={!!prefill}>
    <summary>Add a saved brief</summary>
    <p>Matching searches join one history. A different filter, provider or method starts a separate watch. No external calls.</p>
    <div className="wt-form">
      <label className="field">Data source<select className="control" value={mode}
        onChange={e => { setMode(e.target.value as Source); setQuery(""); }}>
        {offlineTests && <option value="fixture">Synthetic</option>}<option value="live">Live briefs</option></select></label>
      <label className="field">Find a brief<input className="control" type="search" value={q} maxLength={100}
        placeholder="Role, city, run ID" onChange={e => setQuery(e.target.value)} /></label>
    </div>
    {library.isPending && <p>Checking saved briefs…</p>}
    {library.isSuccess && !rows.length && <p>No matching briefs. <Link className="text-link" to={"/?source=" + mode}>Start a search ↗</Link></p>}
    {rows.map(row => <div className="wt-pick" key={row.run_id}>
      <Link to={runPath(mode, row.run_id)}>{row.role} · {row.location}<small>{utcDate(row.as_of_utc)} · {row.status} · #{row.run_id.slice(0, 6)}</small></Link>
      <Button disabled={add.isPending} onClick={() => add.mutate(row.run_id)}>Track</Button>
    </div>)}
    {library.hasNextPage && <Button onClick={() => void library.fetchNextPage()}>More briefs</Button>}
    {(library.error || add.error) && <Notice error>{errorMessage(library.error || add.error)}</Notice>}
    {add.isSuccess && <p role="status">Brief linked. Each run counts once.</p>}
  </details>;
}

export default function Watches() {
  const { watchId } = useParams();
  const [params] = useSearchParams();
  const list = useQuery({ queryKey: ["watches"], gcTime: 0,
    queryFn: ({ signal }) => scoutJson("/watches", watches, { signal }) });
  const current = watchId || list.data?.[0]?.id;
  const history = useQuery({
    queryKey: ["watches", current], enabled: !!current && runIdSchema.safeParse(current).success,
    gcTime: 0, retry: false, refetchInterval: 60000,
    queryFn: ({ signal }) => scoutJson(url(current!) + "/captures", detail, { signal }),
  });
  const prefill = params.get("run") ?? "";
  return <div className="shell wt">
    <div className="wt-row"><div><span className="wt-tag">Research desk / Private</span><h1>Watchlists</h1></div>
      <Button asChild><Link to="/library">Saved briefs ↗</Link></Button></div>
    <div className="wt-layout">
      <aside className="wt-stack">
        <AddBrief key={prefill} source={workspaceSource(params.get("source"))} prefill={prefill} />
        <nav aria-label="Tracked markets">{list.data?.map(w => <Link key={w.id}
          to={url(w.id) + "?source=" + w.source} aria-current={w.id === current ? "page" : undefined}>
          <strong>{w.scope.role} · {w.scope.location}</strong>
          <small>{w.source} · {w.windows.join("/")} days · {w.paused ? "Paused" : w.signature}</small>
        </Link>)}</nav>
      </aside>
      {list.error || history.error ? <Notice error>{errorMessage(list.error || history.error)}</Notice> :
        current && !runIdSchema.safeParse(current).success ? <Notice error>Invalid watch ID.</Notice> :
        history.data ? <WatchDetail key={history.data.id} watch={history.data} /> :
        current || list.isPending ? <p>Loading watchlist…</p> :
        <div className="wt-box wt-plot"><h2>Follow a hiring market</h2>
          <p>Add a saved brief to start a timeline. Return with the same search on another day to track posting counts, pay evidence and required skills.</p>
          <p>Three qualifying dates unlock charts. Failed or incomplete captures stay visible as gaps.</p></div>}
    </div>
  </div>;
}
