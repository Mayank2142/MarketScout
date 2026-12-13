import { useQueries } from "@tanstack/react-query";
import { CircleCheck, Pin, TriangleAlert } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, useLocation, useSearchParams } from "react-router-dom";
import { Instrument } from "../../components/three/Instrument";
import { Button } from "../../components/ui/button";
import { Loading, Notice } from "../../components/ui/feedback";
import { errorMessage, runPath } from "../../lib/api";
import { useDraft } from "../../lib/drafts";
import { utcDate } from "../../lib/presentation";
import { briefQuery } from "../report/api";
import type { MarketBrief } from "../report/contracts";
import { Evidence } from "../report/Evidence";
import { comparePath } from "../report/library";
import { searchStopLabel } from "../report/marketData";
import { Studio } from "../studio/Studio";
import type { Project, Update } from "./api";
import { AskMarkets } from "./AskMarkets";

type Controls = { item: Project; busy: boolean; change: (action: Update) => void };

function Card({ report, inspect }: { report: MarketBrief; inspect: (finding: string) => void }) {
  const { scope, pay_benchmark: pay, recommendations: rec, run_notes: notes } = report;
  const source = notes.source_attribution;
  return <>
    <span className="project-kicker">{scope.role} · {utcDate(notes.as_of_utc)}</span>
    <h3><button onClick={() => inspect("observed_postings")}>{scope.location}</button></h3>
    <dl>
      <div><dt>Reviewed</dt><dd>{notes.analysed_ads}</dd></div>
      <div><dt>Relevant</dt><dd>{notes.accepted_ads}</dd></div>
      <div><dt>Comparable pay</dt><dd>{pay.observations} / {pay.eligible}</dd></div>
    </dl>
    <p className="pay-state" data-quality={pay.status}>{pay.status === "supported" ?
      <CircleCheck size={16} aria-hidden /> : <TriangleAlert size={16} aria-hidden />}
      {pay.status === "insufficient" ? "Insufficient sample" : pay.status === "directional" ? "Directional pay" : "Supported pay"}</p>
    <p>Top requests</p>
    <div className="board-actions">{rec.skills.slice(0, 3).map((skill, i) => {
      const id = rec.skill_finding_ids?.[i];
      return id ? <button className="skill-chip" key={skill} onClick={() => inspect(id)}>{skill}</button> : <span key={skill}>{skill}</span>;
    })}{!rec.skills.length && "None verified"}</div>
    <small>{report.status === "partial" ? "Partial review" : "Complete review"} · {searchStopLabel(report)}</small>
    {source && <a className="text-link" href={source.url} target="_blank" rel="noopener noreferrer">{source.label}</a>}
  </>;
}

export function Board({ item, change, busy }: Controls) {
  const [params, setParams] = useSearchParams();
  const { hash } = useLocation();
  const [last, remember] = useDraft("market:" + item.id, "");
  const [choices, save] = useDraft<Record<string, string>>("findings:" + item.id, {});
  const [remove, setRemove] = useState("");
  const [missing, setMissing] = useState("");
  const select = useRef<HTMLSelectElement>(null);
  const [focus, setFocus] = useState(hash === "#postings");
  const results = useQueries({ queries: item.markets.map(m => briefQuery(item.source, m.run_id)) });
  const index = Math.max(0, item.markets.findIndex(m => m.run_id === (params.get("market") ?? last)));
  const { run_id: id, pins } = item.markets[index];
  const report = results[index].isError ? undefined : results[index].data;
  const finding = report?.insights.find(f => f.id === choices[id]) ?? report?.insights[0];
  const digest = finding?.reference?.content_digest;
  const pinned = Boolean(finding && digest && pins[finding.id] === digest);
  useEffect(() => {
    if (focus && select.current) {
      select.current.focus();
      select.current.scrollIntoView({ block: "center" });
      setFocus(false);
    }
  }, [focus, report]);
  const choose = (run: string, target?: string, jump = true) => {
    setMissing("");
    remember(run);
    setParams({ market: run }, { replace: true, preventScrollReset: true });
    if (target) save({ ...choices, [run]: target });
    setFocus(jump);
    setRemove("");
  };
  return <>
    <Studio item={item} reports={results.map(r => r.isSuccess ? r.data : undefined)} />
    <AskMarkets key={item.markets.map(m => m.run_id).join(":")} item={item}
      reports={results.map(r => r.isSuccess ? r.data : undefined)} change={change} busy={busy} />
    <div className="market-switch">
      <label className="field">Selected market
        <select className="control" value={id} onChange={e => choose(e.target.value, undefined, false)}>
          {item.markets.map((m, i) => <option key={m.run_id} value={m.run_id}>
            {i + 1} · {results[i].isError ? "Unavailable" : results[i].data?.scope.location ?? m.run_id.slice(0, 8)}
          </option>)}
        </select>
      </label>
      {item.markets.length > 1 && <Button asChild><Link to={comparePath([
        { source: item.source, id }, { source: item.source, id: item.markets[(index + 1) % item.markets.length].run_id },
      ])}>Compare with #{(index + 1) % item.markets.length + 1}</Link></Button>}
    </div>
    {item.markets.length >= 3 && <div className="board-actions">
      <Button asChild><Link to={comparePath([
        { source: item.source, id },
        { source: item.source, id: item.markets[(index + 1) % item.markets.length].run_id },
        { source: item.source, id: item.markets[(index + 2) % item.markets.length].run_id },
      ])}>Compare selected market and next two</Link></Button>
      <Link to={"/library?source=" + item.source}>Choose any three in the library →</Link>
    </div>}
    <ul className="market-grid" aria-label="Saved markets">
      {item.markets.map(({ run_id: run }, i) => {
        const result = results[i];
        return <li className="market-card surface" key={run} data-selected={i === index}>
          <span className="market-number">#{i + 1}{i === index && " · Selected"}</span>
          {result.isPending ? <Loading label="Opening market…" /> : result.isError ?
            <Notice error>{errorMessage(result.error)} <Button onClick={() => result.refetch()}>Retry</Button></Notice> :
            <Card report={result.data} inspect={target => choose(run, target)} />}
          <div className="board-actions">
            <Button asChild><Link to={runPath(item.source, run)}>Open brief</Link></Button>
            <Button variant="quiet" onClick={() => setRemove(run)}>Remove</Button>
          </div>
          {remove === run && <div>
            <p>Remove this market and its pins from the project? The saved brief stays in your library.</p>
            <div className="board-actions"><Button disabled={busy}
              onClick={() => change({ endpoint: "/runs/" + run, method: "DELETE" })}>Remove from project</Button>
              <Button onClick={() => setRemove("")}>Cancel</Button></div>
          </div>}
        </li>;
      })}
    </ul>
    {report && <section className="project-lens" aria-label="Explore market evidence">
      <div>
        <span className="project-kicker">Evidence explorer</span>
        <h2>{report.scope.location}</h2>
        <p>Choose a city or skill on the market card to see its supporting postings below.</p>
        <div className="board-actions lens-actions" aria-label="Evidence shortcuts" role="group">
          <Button onClick={() => choose(id, "observed_postings")}>{report.scope.location}</Button>
          {report.recommendations.skills.slice(0, 3).map((skill, i) => {
            const target = report.recommendations.skill_finding_ids?.[i];
            return target && <Button key={skill} onClick={() => choose(id, target)}>{skill}</Button>;
          })}
        </div>
        {missing && <p role="status">{missing}</p>}
        <h3>Pinned citations</h3>
        {!Object.keys(pins).length && <p>No citations pinned for this market.</p>}
        {Object.entries(pins).map(([key, fingerprint]) => {
          const f = report.insights.find(entry => entry.id === key && entry.reference?.content_digest === fingerprint);
          return f ? <button key={key} className="citation" onClick={() => choose(id, key)}>{f.statement}</button> :
            <p key={key}>Citation changed or unavailable.</p>;
        })}
      </div>
      <Instrument key={id} onLayer={layer => {
        const target = layer === "pay" ? "pay_median" : layer === "skills" ?
          report.recommendations.skill_finding_ids?.[0] ?? "skill_1" : "observed_postings";
        if (report.insights.some(f => f.id === target)) choose(id, target);
        else setMissing("There is no saved " + layer + " finding for this market.");
      }} />
    </section>}
    {report && <section id="postings" className="surface project-panel" aria-label="Project evidence">
      <div className="board-row"><h2>Supporting postings</h2>
        {finding && digest && finding.posting_ids.length > 0 && <Button disabled={busy} aria-pressed={pinned}
          onClick={() => change({ endpoint: "/pins", values: { run_id: id, finding_id: finding.id, digest, pinned: !pinned } })}>
          <Pin size={15} aria-hidden />{pinned ? "Unpin citation" : "Pin citation"}</Button>}
      </div>
      <Evidence key={id} source={item.source} id={id} findings={report.insights} selected={finding?.id ?? ""}
        onSelect={target => save({ ...choices, [id]: target })} selectRef={select} />
    </section>}
  </>;
}
