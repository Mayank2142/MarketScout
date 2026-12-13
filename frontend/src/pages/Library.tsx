import { useDraft } from "../lib/drafts";
import { useInfiniteQuery } from "@tanstack/react-query";
import { ArrowUpRight, GitCompareArrows, Search, X } from "lucide-react";
import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Button } from "../components/ui/button";
import { Loading, Notice } from "../components/ui/feedback";
import { briefKey, comparePath, listBriefs, type BriefRef, type LibraryItem, type LibraryView } from "../features/report/library";
import { errorMessage, runPath } from "../lib/api";
import { offlineTests, workspaceSource } from "../lib/contracts";
import { int, utcDate } from "../lib/presentation";
import "../styles/library.css";

type Selection = BriefRef & { label: string };

function LibraryRow({ item, refInfo, selected, full, onPick }: {
  item: LibraryItem; refInfo: BriefRef; selected: boolean; full: boolean; onPick: (selection: Selection) => void;
}) {
  const date = utcDate(item.as_of_utc ?? item.created_utc);
  const needsInput = item.status === "waiting_input";
  return <li className="library-row">
    <div className="library-row-title">
      <Link className="brief-link" to={runPath(refInfo.source, refInfo.id)}>
        <strong>{item.role}</strong><ArrowUpRight size={16} aria-hidden="true" />
      </Link>
      {item.location && <p>{item.location}</p>}
    </div>
    <p className="library-row-meta">
      <span>{date}</span>
      {item.accepted_ads !== null && <span>{int.format(item.accepted_ads)} relevant postings</span>}
      <span className="library-status" data-partial={item.status !== "complete"}>
        {needsInput ? "Needs input" : item.status === "complete" ? "Complete" : "Partial"}
      </span>
    </p>
    {!needsInput && <label className="compare-pick">
      <input type="checkbox" checked={selected} disabled={full && !selected}
        aria-label={"Compare " + item.role + " in " + item.location + ", captured " + date}
        onChange={() => onPick({ ...refInfo, label: item.role + " · " + item.location })} /> Compare
    </label>}
  </li>;
}

export default function Library() {
  const [params, setParams] = useSearchParams();
  const source = workspaceSource(params.get("source"));
  const view: LibraryView = params.get("view") === "needs_input" ? "needs_input" : "briefs";
  const needsInput = view === "needs_input";
  const [draft, setDraft] = useDraft("library-draft", "");
  const [query, setQuery] = useDraft("library-search", "");
  const [selected, setSelected] = useState<Selection[]>([]);
  const library = useInfiniteQuery({
    queryKey: ["library", source, view, query],
    gcTime: 0,
    refetchInterval: 30_000,
    queryFn: ({ pageParam, signal }) => listBriefs(source, view, query, pageParam, signal),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor ?? undefined,
  });
  const rows = library.data?.pages.flatMap((page) => page.items) ?? [];
  const changeView = (next: LibraryView) => {
    if (next === view) return;
    setDraft("");
    setQuery("");
    setParams({ source, view: next });
  };
  const toggle = (item: Selection) => setSelected((current) => {
    if (current.some((entry) => briefKey(entry) === briefKey(item))) return current.filter((entry) => briefKey(entry) !== briefKey(item));
    return current.length < 3 ? [...current, item] : current;
  });

  return <div className="shell library-page">
    <div className="library-head">
      <div><h1>Saved briefs</h1><p>Select two or three briefs in comparison order to build a decision memo.</p></div>
      <Button asChild><Link to={"/watches?source=" + source}>Watchlists</Link></Button>
      <Button asChild><Link to="/">New search <ArrowUpRight size={16} aria-hidden="true" /></Link></Button>
    </div>
    <section className="surface library-panel" aria-label="Brief library">
      <div className="library-tools">
        <div className="library-views" role="group" aria-label="Library view">
          <Button variant={needsInput ? "quiet" : "primary"} aria-pressed={!needsInput} onClick={() => changeView("briefs")}>
            Reports
          </Button>
          <Button variant={needsInput ? "primary" : "quiet"} aria-pressed={needsInput} onClick={() => changeView("needs_input")}>
            Needs input
          </Button>
        </div>
        <form className="library-filters" onSubmit={(event) => { event.preventDefault(); setQuery(draft.trim()); }}>
          <label className="field">{needsInput ? "Find a paused run" : "Find a brief"}
            <input className="control" type="search" maxLength={100} placeholder="Role, location, or run ID"
              value={draft} onChange={(event) => setDraft(event.target.value)} />
          </label>
          <label className="field">Data source
            <select className="control" value={source} onChange={(event) => setParams({ source: event.target.value, view })}>
              {offlineTests && <option value="fixture">Synthetic fixture</option>}<option value="live">Live providers</option>
            </select>
          </label>
          <Button type="submit"><Search size={16} aria-hidden="true" /> Search</Button>
        </form>
        {!needsInput && selected.length > 0 && <div className="compare-selection">
          <ul aria-label="Selected briefs">{selected.map((item) => <li key={briefKey(item)}>
            <button type="button" onClick={() => toggle(item)} aria-label={"Remove " + item.label}>
              {item.label} <X size={15} aria-hidden="true" />
            </button>
          </li>)}</ul>
          {selected.length >= 2
            ? <Button asChild variant="primary"><Link to={comparePath([selected[0], selected[1], selected[2]])}>
              <GitCompareArrows size={17} aria-hidden="true" /> Compare briefs
            </Link></Button>
            : <span className="muted" role="status">Select one more brief.</span>}
        </div>}
      </div>
      {library.isPending && <Loading label={needsInput ? "Loading paused runs…" : "Loading saved briefs…"} />}
      {library.isError && <Notice error>{errorMessage(library.error)}
        <Button variant="quiet" onClick={() => void library.refetch()}>Retry</Button>
      </Notice>}
      {library.isSuccess && rows.length === 0 && <div className="library-empty">
        <h2>{needsInput ? "No paused runs found" : query ? "No matching briefs" : "No briefs saved for this source"}</h2>
        <p className="muted">{query ? "Try another role, location, or run ID."
          : needsInput ? "Open a paused run here to answer its clarification questions." : "Completed and partial reports appear here."}</p>
      </div>}
      {rows.length > 0 && <ul aria-label={needsInput ? "Matching runs" : "Matching briefs"} className="library-list">
        {rows.map((item) => <LibraryRow key={item.run_id} item={item} refInfo={{ source, id: item.run_id }}
          full={selected.length === 3} onPick={toggle}
          selected={selected.some((entry) => entry.source === source && entry.id === item.run_id)} />)}
      </ul>}
      {library.hasNextPage && <div className="library-more">
        <Button disabled={library.isFetchingNextPage} onClick={() => void library.fetchNextPage()}>
          {library.isFetchingNextPage ? "Loading…" : needsInput ? "Load more runs" : "Load more briefs"}
        </Button>
      </div>}
    </section>
  </div>;
}
