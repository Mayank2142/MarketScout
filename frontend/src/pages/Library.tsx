import { useInfiniteQuery } from "@tanstack/react-query";
import { ArrowUpRight, GitCompareArrows, Search, X } from "lucide-react";
import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Button } from "../components/ui/button";
import { Loading, Notice } from "../components/ui/feedback";
import { briefKey, comparePath, listBriefs, type BriefRef, type LibraryItem } from "../features/report/library";
import { errorMessage, runPath } from "../lib/api";
import { sourceSchema } from "../lib/contracts";
import { int, utcDate } from "../lib/presentation";
import "../styles/library.css";

type Selection = BriefRef & { label: string };

function LibraryRow({ item, refInfo, selected, full, onPick }: {
  item: LibraryItem; refInfo: BriefRef; selected: boolean; full: boolean; onPick: (selection: Selection) => void;
}) {
  return <li className="library-row">
    <div className="library-row-title">
      <Link className="brief-link" to={runPath(refInfo.source, refInfo.id)}>
        <strong>{item.role}</strong><ArrowUpRight size={16} aria-hidden="true" />
      </Link>
      <p>{item.location}</p>
    </div>
    <p className="library-row-meta">
      <span>{utcDate(item.as_of_utc)}</span>
      <span>{int.format(item.accepted_ads)} relevant postings</span>
      <span className="library-status" data-partial={item.status === "partial"}>{item.status === "complete" ? "Complete" : "Partial"}</span>
    </p>
    <label className="compare-pick">
      <input type="checkbox" checked={selected} disabled={full && !selected}
        aria-label={"Compare " + item.role + " in " + item.location + ", captured " + utcDate(item.as_of_utc)}
        onChange={() => onPick({ ...refInfo, label: item.role + " · " + item.location })} /> Compare
    </label>
  </li>;
}

export default function Library() {
  const [params, setParams] = useSearchParams();
  const source = sourceSchema.safeParse(params.get("source")).data ?? "fixture";
  const [draft, setDraft] = useState("");
  const [query, setQuery] = useState("");
  const [selected, setSelected] = useState<Selection[]>([]);
  const library = useInfiniteQuery({
    queryKey: ["library", source, query],
    queryFn: ({ pageParam, signal }) => listBriefs(source, query, pageParam, signal),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor ?? undefined,
  });
  const rows = library.data?.pages.flatMap((page) => page.items) ?? [];
  const toggle = (item: Selection) => setSelected((current) => {
    if (current.some((entry) => briefKey(entry) === briefKey(item))) return current.filter((entry) => briefKey(entry) !== briefKey(item));
    return current.length < 2 ? [...current, item] : current;
  });

  return <div className="shell library-page">
    <div className="library-head">
      <div><h1>Saved briefs</h1><p>Find a past report or select two briefs to compare their evidence.</p></div>
      <Button asChild><Link to="/">New search <ArrowUpRight size={16} aria-hidden="true" /></Link></Button>
    </div>
    <section className="surface library-panel" aria-label="Brief library">
      <div className="library-tools">
        <form className="library-filters" onSubmit={(event) => { event.preventDefault(); setQuery(draft.trim()); }}>
          <label className="field">Find a brief
            <input className="control" type="search" maxLength={100} placeholder="Role, location, or run ID"
              value={draft} onChange={(event) => setDraft(event.target.value)} />
          </label>
          <label className="field">Data source
            <select className="control" value={source} onChange={(event) => setParams({ source: event.target.value })}>
              <option value="fixture">Synthetic fixture</option><option value="live">Live providers</option>
            </select>
          </label>
          <Button type="submit"><Search size={16} aria-hidden="true" /> Search</Button>
        </form>
        {selected.length > 0 && <div className="compare-selection">
          <ul aria-label="Selected briefs">{selected.map((item) => <li key={briefKey(item)}>
            <button type="button" onClick={() => toggle(item)} aria-label={"Remove " + item.label}>
              {item.label} <X size={15} aria-hidden="true" />
            </button>
          </li>)}</ul>
          {selected.length === 2
            ? <Button asChild variant="primary"><Link to={comparePath([selected[0], selected[1]])}>
              <GitCompareArrows size={17} aria-hidden="true" /> Compare briefs
            </Link></Button>
            : <span className="muted" role="status">Select one more brief.</span>}
        </div>}
      </div>
      {library.isPending && <Loading label="Loading saved briefs…" />}
      {library.isError && <Notice error>{errorMessage(library.error)}
        <Button variant="quiet" onClick={() => void library.refetch()}>Retry</Button>
      </Notice>}
      {library.isSuccess && rows.length === 0 && <div className="library-empty">
        <h2>{query ? "No matching briefs" : "No briefs saved for this source"}</h2>
        <p className="muted">{query ? "Try another role, location, or run ID." : "Completed and partial reports appear here."}</p>
      </div>}
      {rows.length > 0 && <ul aria-label="Matching briefs" className="library-list">
        {rows.map((item) => <LibraryRow key={item.run_id} item={item} refInfo={{ source, id: item.run_id }}
          full={selected.length === 2} onPick={toggle}
          selected={selected.some((entry) => entry.source === source && entry.id === item.run_id)} />)}
      </ul>}
      {library.hasNextPage && <div className="library-more">
        <Button disabled={library.isFetchingNextPage} onClick={() => void library.fetchNextPage()}>
          {library.isFetchingNextPage ? "Loading…" : "Load more briefs"}
        </Button>
      </div>}
    </section>
  </div>;
}
