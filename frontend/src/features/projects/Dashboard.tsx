import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowUpRight, FolderPlus, Pin } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { Button } from "../../components/ui/button";
import { Notice } from "../../components/ui/feedback";
import { errorMessage, runPath, startRun } from "../../lib/api";
import { sourceSchema } from "../../lib/contracts";
import { briefQuery } from "../report/api";
import { listBriefs } from "../report/library";
import { runQuery } from "../run/api";
import { attach, createProject, mode, path, projects, updateProject, type Project } from "./api";

function Example() {
  const navigate = useNavigate();
  const client = useQueryClient();
  const cancel = useRef<AbortController | null>(null);
  const [progress, setProgress] = useState("");
  const saved = useRef<{ item?: Project; ids: string[] }>({ ids: [] });
  useEffect(() => () => cancel.current?.abort(), []);
  const example = useMutation({
    mutationFn: async () => {
      const controller = new AbortController();
      cancel.current = controller;
      const { signal } = controller;
      const state = saved.current;
      setProgress("Creating example project…");
      state.item ??= await createProject({
        name: "Example · India analytics", role: "Data Analyst", goal: "Explore skill requests in two cities.",
        notes: "Synthetic example. These postings do not represent the real market.", source: "fixture",
      });
      for (const [i, city] of ["Bengaluru", "Mumbai"].entries()) {
        signal.throwIfAborted();
        const id = state.ids[i] ??= crypto.randomUUID();
        if (state.item.markets.some(m => m.run_id === id)) continue;
        setProgress("Preparing " + city + " fixture…");
        await startRun("fixture", id, "Data Analyst, " + city + ", India, INR", false);
        const end = Date.now() + 60000;
        while (true) {
          signal.throwIfAborted();
          const view = await client.fetchQuery(runQuery("fixture", id));
          if (!view.activity.active) {
            if (!view.run?.brief_available) throw new Error("Fixture failed");
            break;
          }
          if (Date.now() > end) throw new Error("Fixture timeout");
          await new Promise(resolve => setTimeout(resolve, 500));
        }
        signal.throwIfAborted();
        state.item = await updateProject(state.item, attach(id));
      }
      return state.item;
    },
    onSuccess: item => { if (!cancel.current?.signal.aborted) navigate(path(item.id)); },
    onSettled: () => void client.invalidateQueries({ queryKey: projects.queryKey }),
  });
  return <div className="example-project">
    <div><strong>India analytics · Synthetic example</strong>
      <p>Two fixture runs, zero provider credits. Accepted runs remain in your library.</p></div>
    {example.isPending ? <><span role="status">{progress}</span>
      <Button onClick={() => cancel.current?.abort()}>Stop setup</Button></> :
      <Button onClick={() => example.mutate()}>{example.isError ? "Retry setup" : "Load example project"}</Button>}
    {example.isError && <Notice error>{cancel.current?.signal.aborted ? "Setup stopped." : errorMessage(example.error)}</Notice>}
  </div>;
}

function Shortcut({ item, id }: { item: Project; id: string }) {
  const brief = useQuery(briefQuery(item.source, id));
  if (!brief.data || brief.isError) return null;
  return <Link to={path(item.id) + "?market=" + id}>
    <Pin size={14} aria-hidden /> {brief.data.scope.location} · {item.name} ({mode(item)})
  </Link>;
}

export function Dashboard() {
  const [params] = useSearchParams();
  const source = sourceSchema.safeParse(params.get("source")).data ?? "fixture";
  const boards = useQuery(projects);
  const waiting = useQuery({
    queryKey: ["waiting", source],
    queryFn: ({ signal }) => listBriefs(source, "needs_input", "", null, signal),
    gcTime: 0,
  });
  const active = boards.data?.filter(item => !item.archived) ?? [];
  const markets = active.flatMap(item => item.markets.map(m => ({ item, id: m.run_id }))).slice(0, 4);
  return <section className="dashboard" aria-label="Project shortcuts">
    <div className="board-row"><h2>Research desk</h2>
      <div className="button-row">
        <Button asChild><Link to={"/watches?source=" + source}>Watchlists</Link></Button>
        <Button asChild><Link to={"/projects?source=" + source}><FolderPlus size={16} aria-hidden />Projects</Link></Button>
      </div></div>
    <div className="desk-grid">
      <article><h3>Recent projects</h3>
        {boards.isPending ? "Checking projects…" : boards.isError ? errorMessage(boards.error) :
          active.length ? active.slice(0, 3).map((item, index) => <Link key={item.id} to={path(item.id)}>
            {index === 0 && "Resume · "}{item.name} <ArrowUpRight size={15} aria-hidden /></Link>) : "Create your first project or try the example."}
      </article>
      <article><h3>Pinned markets</h3>
        {markets.length ? markets.map(({ item, id }) => <Shortcut key={item.id + id} item={item} id={id} />) :
          "Attach a saved brief to pin a market here."}
      </article>
      <article><h3>Needs input · {source === "fixture" ? "Synthetic" : "Live"}</h3>
        {waiting.isPending ? "Checking paused runs…" : waiting.isError ? errorMessage(waiting.error) :
          waiting.data.items.length ? waiting.data.items.slice(0, 2).map(run =>
            <Link key={run.run_id} to={runPath(source, run.run_id)}>Resume {run.role} {run.location}</Link>) : "No paused searches."}
        <Link to={"/library?view=needs_input&source=" + source}>View paused runs →</Link>
      </article>
    </div>
    <Example />
  </section>;
}
