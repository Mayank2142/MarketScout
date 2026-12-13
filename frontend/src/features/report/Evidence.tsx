import { useDraft } from "../../lib/drafts";
import { useQuery } from "@tanstack/react-query";
import { ArrowUpRight, ChevronLeft, ChevronRight, Search } from "lucide-react";
import { type Ref } from "react";
import { Button } from "../../components/ui/button";
import { Loading, Notice } from "../../components/ui/feedback";
import { errorMessage } from "../../lib/api";
import type { Source } from "../../lib/contracts";
import { evidenceQuery } from "./api";
import type { EvidencePosting, Finding } from "./contracts";
import { safeListing, utcDate } from "../../lib/presentation";
import { defaults, matches } from "./explore";
import { Explain, Patterns, PayCell, Refine } from "./Explorer";

const pageSize = 12;

function EvidenceTable({ postings, scope, posting }: { postings: EvidencePosting[]; scope: string; posting?: string | null }) {
  const [filter, setFilter] = useDraft(scope + ":filter", posting || "");
  const [refine, setRefine] = useDraft(scope + ":refine", defaults);
  const [sort, setSort] = useDraft(scope + ":sort", "recent");
  const [page, setPage] = useDraft(scope + ":page", 1);
  const search = filter.trim().toLocaleLowerCase();
  const results = postings.filter(row => matches(row, refine)).filter(({ title, employer, posting_id }) =>
    [title, employer, posting_id].some((item) => item?.toLocaleLowerCase().includes(search)));
  results.sort((a, b) => sort === "employer"
    ? (a.employer || "").localeCompare(b.employer || "") || a.posting_id.localeCompare(b.posting_id)
    : (b.posted_at || "").localeCompare(a.posted_at || "") || a.posting_id.localeCompare(b.posting_id));
  const pages = Math.max(1, Math.ceil(results.length / pageSize));
  const showPay = postings.some((item) => item.pay);
  const showSkills = postings.some((item) => item.verified_skills);

  return <>
    <div className="data-toolbar">
      <label className="field evidence-search"><span>Search postings</span>
        <span className="input-with-icon">
          <Search size={16} aria-hidden="true" />
          <input className="control" type="search" value={filter} placeholder="Title, employer, or ID"
            onChange={(event) => { setFilter(event.target.value); setPage(1); }} />
        </span>
      </label>
      <label className="field">Sort postings
        <select className="control" value={sort} onChange={(event) => { setSort(event.target.value); setPage(1); }}>
          <option value="recent">Most recent</option><option value="employer">Employer A–Z</option>
        </select>
      </label>
    </div>
    <Refine rows={postings} count={results.length} current={refine}
      change={values => { setRefine(values); setPage(1); }}
      reset={() => { setRefine(defaults); setFilter(""); setPage(1); }} />
    {!results.length ? <p className="empty-row">No postings match your search.</p> : <>
      <div className="table-scroll" tabIndex={0} role="region" aria-label="Supporting postings table">
        <table>
          <thead><tr>
            <th scope="col">Posting</th><th scope="col">Employer</th><th scope="col">Posted</th>
            {showPay && <th scope="col">Annual midpoint</th>}
            {showSkills && <th scope="col">Verified skills</th>}
            <th scope="col">Source</th>
          </tr></thead>
          <tbody>{results.slice((page - 1) * pageSize, page * pageSize).map((item) => {
            const url = safeListing(item.url);
            return <tr key={item.posting_id}>
              <td><strong>{item.title}</strong><span className="table-detail mono">{item.posting_id}</span></td>
              <td>{item.employer || "Unknown"}</td><td className="mono nowrap">{utcDate(item.posted_at)}</td>
              {showPay && <td><PayCell row={item} /></td>}
              {showSkills && <td>{item.verified_skills?.map(({ label, requirement }) =>
                requirement === "mentioned" ? label : `${label} (${requirement})`).join(", ") || "None verified"}</td>}
              <td>{url ? <a className="listing-link" href={url} target="_blank" rel="noopener noreferrer">
                Open listing <ArrowUpRight size={14} aria-hidden="true" />
              </a> : <span className="table-detail">No listing URL</span>}</td>
            </tr>;
          })}</tbody>
        </table>
      </div>
      <div className="pagination">
        <span role="status">{results.length} {results.length === 1 ? "posting" : "postings"} · Page {page} of {pages}</span>
        {pages > 1 && <div className="button-row">
          <Button aria-label="Previous page" disabled={page <= 1} onClick={() => setPage(page - 1)}><ChevronLeft size={16} aria-hidden="true" /></Button>
          <Button aria-label="Next page" disabled={page >= pages} onClick={() => setPage(page + 1)}><ChevronRight size={16} aria-hidden="true" /></Button>
        </div>}
      </div>
    </>}
  </>;
}

function EvidenceDetail({ source, id, finding, median, posting }: {
  source: Source; id: string; finding: Finding; median?: Finding; posting?: string | null;
}) {
  const query = useQuery(evidenceQuery(source, id, finding.id));
  return <>
    <p className="narrow-finding">{finding.statement}</p>
    <p className="evidence-coverage">
      <strong>{finding.support_count} of {finding.denominator}</strong> eligible postings · {finding.confidence} confidence
    </p>
    {finding.caveat && <p className="muted">{finding.caveat}</p>}
    {query.isPending && <Loading label="Loading supporting postings…" />}
    {query.isError && <Notice error>{errorMessage(query.error)} <Button variant="quiet" onClick={() => void query.refetch()}>Retry</Button></Notice>}
    {query.isSuccess && <Explain data={query.data} />}
    {query.isSuccess && finding.id === "observed_postings" && query.data.postings.length > 0 &&
      <Patterns data={query.data} median={median} />}
    {query.isSuccess && (query.data.postings.length
      ? <EvidenceTable scope={source + ":" + id + ":" + finding.id + (posting ? ":" + posting : "")}
          postings={query.data.postings} posting={posting} />
      : <p className="empty-row">This finding has no supporting postings.</p>)}
  </>;
}

export function Evidence({ source, id, findings, selected, onSelect, selectRef, posting }: {
  posting?: string | null;
  source: Source; id: string; findings: Finding[]; selected: string; onSelect: (id: string) => void;
  selectRef: Ref<HTMLSelectElement>;
}) {
  const finding = findings.find((item) => item.id === selected);
  if (!finding) return <p className="empty-row">There are no findings to inspect.</p>;
  return <div className="evidence-content">
    <label className="field finding-select">
      <span>Finding to inspect</span>
      <select className="control" ref={selectRef} value={selected} onChange={(event) => onSelect(event.target.value)}>
        {findings.map((item) => <option key={item.id} value={item.id}>{item.statement}</option>)}
      </select>
    </label>
    {selected !== "observed_postings" && findings.some(f => f.id === "observed_postings") &&
      <Button className="all-evidence" onClick={() => onSelect("observed_postings")}>All postings · pay, employers and skills</Button>}
    <EvidenceDetail source={source} id={id} finding={finding} key={finding.id + (posting ?? "")}
      posting={posting} median={findings.find(f => f.id === "pay_median")} />
  </div>;
}
