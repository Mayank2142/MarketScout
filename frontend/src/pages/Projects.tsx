import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Archive, ArrowUpRight, Plus, Undo2 } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { z } from "zod/mini";
import { Button } from "../components/ui/button";
import { Loading, Notice } from "../components/ui/feedback";
import { Board } from "../features/projects/Board";
import { attach, boardQuery, createProject, mode, opened, path, projects, updateProject,
  type Details, type Project, type Update } from "../features/projects/api";
import { listBriefs } from "../features/report/library";
import { Studio } from "../features/studio/Studio";
import { errorMessage, scoutJson } from "../lib/api";
import { offlineTests, workspaceSource } from "../lib/contracts";
import { useDraft } from "../lib/drafts";
import { utcDate } from "../lib/presentation";
import "../styles/report.css";

function Editor({ item, busy, submit }: { item?: Project; busy: boolean; submit: (details: Details, clear: () => void) => void }) {
  const [params] = useSearchParams();
  const [draft, edit, clear] = useDraft<Details | null>("editor:" + (item?.id ?? "new"), null);
  const values: Details = draft ?? (item ? {
    name: item.name, goal: item.goal, role: item.role, notes: item.notes, source: item.source,
  } : { name: "", role: "", goal: "", notes: "", source: workspaceSource(params.get("source")) });
  return <form className="project-form" onSubmit={e => {
    e.preventDefault();
    if (values.name.trim() && !busy) submit(values, clear);
  }}>
    <label className="field">Project name<input className="control" required maxLength={100}
      placeholder="e.g. Data hiring in India" value={values.name} onChange={e => edit({ ...values, name: e.target.value })} /></label>
    <label className="field">Role (optional)<input className="control" maxLength={120}
      value={values.role} onChange={e => edit({ ...values, role: e.target.value })} /></label>
    {!item && <label className="field">Project source<select className="control" value={values.source}
      onChange={e => edit({ ...values, source: workspaceSource(e.target.value) })}>
      {offlineTests && <option value="fixture">Synthetic fixtures</option>}<option value="live">Live briefs</option>
    </select></label>}
    <label className="field">Goal (optional)<input className="control" maxLength={500}
      value={values.goal} onChange={e => edit({ ...values, goal: e.target.value })} /></label>
    <label className="field wide">Private notes · visible to this account
      <textarea className="control" rows={3} maxLength={5000} value={values.notes}
        onChange={e => edit({ ...values, notes: e.target.value })} /></label>
    <div className="board-actions wide">
      <Button type="submit" variant="primary" disabled={busy || !values.name.trim()}>
        {busy ? "Saving…" : item ? "Save changes" : "Create project"}</Button>
      {draft && <Button onClick={clear}>Discard edits</Button>}
    </div>
  </form>;
}

function Directory() {
  const inbox = useQuery({
    queryKey: ["review-inbox"], gcTime: 0, refetchOnWindowFocus: true,
    queryFn: ({ signal }) => scoutJson("/reviews", z.array(z.object({
      id: z.string(), heading: z.string(), role: z.string(),
    })), { signal }),
  });
  const navigate = useNavigate();
  const list = useQuery(projects);
  const create = useMutation({ mutationFn: createProject, onSuccess: p => navigate(path(p.id)) });
  return <>
    <div className="board-heading"><span className="project-kicker">Research desk</span><h1>Projects</h1>
      <p>Group saved markets, compare briefs and keep evidence close.</p></div>
    {inbox.data && !inbox.isError && inbox.data.length > 0 && <section className="project-group">
      <h2>Shared with you</h2>
      <div className="desk-grid">{inbox.data.map(m => <article key={m.id}>
        <h3><Link to={"/review/" + m.id}>{m.heading} <ArrowUpRight size={16} aria-hidden /></Link></h3>
        <p>Decision memo · {m.role}</p></article>)}</div>
    </section>}
    <section className="surface project-panel"><h2>New project</h2>
      <Editor submit={(values, clear) => create.mutate(values, { onSuccess: clear })} busy={create.isPending} />
      {create.isError && <Notice error>{errorMessage(create.error)}</Notice>}
    </section>
    {list.isError && <Notice error>{errorMessage(list.error)}</Notice>}
    {list.isPending && <Loading label="Opening projects…" />}
    {[false, true].map(archived => {
      const items = list.data?.filter(item => item.archived === archived);
      return items?.length ? <section key={String(archived)} className="project-group">
        <h2>{archived ? "Archived" : "Your projects"}</h2>
        <div className="desk-grid">{items.map(p => <article key={p.id}>
          <h3><Link to={path(p.id)}>{p.name} <ArrowUpRight size={16} aria-hidden /></Link></h3>
          <p>{mode(p)} · {p.markets.length} markets</p><p>{p.goal}</p>
        </article>)}</div>
      </section> : null;
    })}
  </>;
}

function Attach({ item, busy, change }: { item: Project; busy: boolean; change: (action: Update) => void }) {
  const [query, setQuery] = useDraft("attach:" + item.id, "");
  const list = useInfiniteQuery({
    queryKey: ["attach", item.source, query], gcTime: 0,
    queryFn: ({ signal, pageParam }) => listBriefs(item.source, "briefs", query, pageParam, signal),
    initialPageParam: null as string | null, getNextPageParam: page => page.next_cursor ?? undefined,
  });
  const rows = list.data?.pages.flatMap(page => page.items) ?? [];
  return <div className="attach-list">
    <label className="field">Find a saved brief<input className="control" type="search" value={query}
      onChange={e => setQuery(e.target.value)} placeholder="Filter by role or location" /></label>
    {list.isPending && <Loading label="Finding saved briefs…" />}
    {list.isError && <Notice error>{errorMessage(list.error)} <Button onClick={() => list.refetch()}>Retry</Button></Notice>}
    {list.isSuccess && !rows.length && <p>No matching {mode(item).toLowerCase()} briefs. <Link className="text-link"
      to={"/?source=" + item.source}>Start a search</Link></p>}
    {rows.map(row => {
      const added = item.markets.some(m => m.run_id === row.run_id);
      return <div className="board-row" key={row.run_id}>
        <span>{row.role} · {row.location}<small>{utcDate(row.as_of_utc ?? row.created_utc)} · {row.run_id.slice(0, 8)}</small></span>
        <Button disabled={busy || added} aria-label={(added ? "Attached " : "Attach ") + row.location + " " + row.run_id.slice(0, 8)}
          onClick={() => change(attach(row.run_id))}>{added ? "Attached" : <><Plus size={14} aria-hidden />Attach</>}</Button>
      </div>;
    })}
    {list.hasNextPage && <Button disabled={list.isFetchingNextPage} onClick={() => list.fetchNextPage()}>More briefs</Button>}
  </div>;
}

function ProjectPage({ id }: { id: string }) {
  const client = useQueryClient();
  const current = useQuery(boardQuery(id));
  const [attaching, setAttaching] = useState(false);
  const update = useMutation({
    mutationFn: (action: Update) => updateProject(current.data!, action),
    onSuccess: item => {
      client.setQueryData(boardQuery(id).queryKey, item);
      void client.invalidateQueries({ queryKey: projects.queryKey });
    },
  });
  useEffect(() => {
    if (current.isSuccess) void opened(id).catch(() => undefined);
  }, [current.isSuccess, id]);
  if (current.isPending) return <Loading label="Opening board…" />;
  if (current.isError) return <Notice error>{errorMessage(current.error)} <Link to="/projects">All projects</Link></Notice>;
  const item = current.data;
  return <>
    <div className="board-heading">
      <div className="board-row">
        <Link to="/projects" className="project-kicker">← All projects</Link>
        {!item.archived && <Button asChild><Link to={"/review/" + item.id}>Decision room</Link></Button>}
        <Button disabled={update.isPending} onClick={() => update.mutate({ method: "PATCH", values: { archived: !item.archived } })}>
          {item.archived ? <><Undo2 size={16} aria-hidden />Restore project</> : <><Archive size={16} aria-hidden />Archive project</>}
        </Button>
      </div>
      <h1>{item.name}</h1>
      <p>{mode(item)} · {item.role || "All roles"} · {item.markets.length} / 12 markets {item.archived && "· Archived"}</p>
      {item.goal && <p>{item.goal}</p>}
    </div>
    <details className="surface project-panel"><summary>Edit project &amp; private notes</summary>
      <Editor item={item} busy={update.isPending} submit={({ name, role, goal, notes }, clear) =>
        update.mutate({ method: "PATCH", values: { name, role, goal, notes } }, { onSuccess: clear })} />
    </details>
    {update.isError && <Notice error>{errorMessage(update.error)} <Button onClick={() => {
      update.reset(); void current.refetch();
    }}>Reload board</Button></Notice>}
    {update.isPending && <p role="status">Updating board…</p>}
    <div className="board-row"><h2>Market board</h2>
      <Button variant="primary" aria-expanded={attaching} onClick={() => setAttaching(!attaching)}>
        {attaching ? "Close brief picker" : "Attach saved brief"}</Button></div>
    {attaching && <section className="surface project-panel"><Attach item={item} busy={update.isPending} change={update.mutate} /></section>}
    {item.markets.length ? <Board item={item} busy={update.isPending} change={update.mutate} /> :
      <><Studio item={item} reports={[]} />
      <p className="muted">Attach a saved {mode(item).toLowerCase()} brief to pin your first market. No provider calls are made.</p></>}
  </>;
}

export default function Projects() {
  const { projectId } = useParams();
  return <div className="shell projects-page">{projectId ? <ProjectPage id={projectId} key={projectId} /> : <Directory />}</div>;
}
