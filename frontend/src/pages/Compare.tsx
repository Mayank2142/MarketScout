import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, ArrowUpRight } from "lucide-react";
import { Link, useSearchParams } from "react-router-dom";
import { MissingPage } from "../components/RouteError";
import { Button } from "../components/ui/button";
import { Loading, Notice } from "../components/ui/feedback";
import { briefQuery, comparisonQuery } from "../features/report/api";
import type { MarketBrief } from "../features/report/contracts";
import { briefKey, parseBriefKey, type BriefRef } from "../features/report/library";
import { payBenchmark, searchStopLabel, searchWindows } from "../features/report/marketData";
import { errorMessage, runPath } from "../lib/api";
import { int, payLabel, percent, utcDate } from "../lib/presentation";
import "../styles/library.css";

function Snapshot({ report, entry }: { report: MarketBrief; entry: BriefRef }) {
  const pay = payBenchmark(report);
  const disclosure = report.insights.find(({ id }) => id === "pay_disclosure");
  const windows = searchWindows(report);
  return <article className="surface compare-card">
    <div className="compare-scope">
      <div><h2>{report.scope.role}</h2><p>{report.scope.location}</p></div>
      <span className="library-status" data-partial={report.status === "partial"}>{report.status === "partial" ? "Partial" : "Complete"}</span>
    </div>
    <dl className="compare-fields">
      <div><dt>Source</dt><dd>{entry.source === "fixture" ? "Synthetic fixture" : report.run_notes.provider}</dd></div>
      <div><dt>Captured (UTC)</dt><dd>{utcDate(report.run_notes.as_of_utc)}</dd></div>
      <div><dt>Search windows</dt><dd>{windows.length ? windows.join(", ") + " days" : "Unavailable"}</dd></div>
      <div><dt>Search stopped</dt><dd>{searchStopLabel(report)}</dd></div>
      <div><dt>Postings reviewed</dt><dd>{int.format(report.run_notes.analysed_ads)}</dd></div>
      <div><dt>Relevant postings</dt><dd>{int.format(report.run_notes.accepted_ads)}</dd></div>
      <div><dt>Pay disclosure</dt><dd>{disclosure?.value == null ? "Unavailable" : percent.format(disclosure.value)}
        {disclosure && <small>{int.format(disclosure.support_count)} of {int.format(disclosure.denominator)} postings</small>}
      </dd></div>
      <div><dt>Median annual pay</dt><dd>{pay.usable ? payLabel(pay.band?.currency ?? null, pay.median?.value ?? null) : "Insufficient sample"}
        <small>{pay.coverageLabel}</small>
        {pay.directional && <small>Directional estimate</small>}
      </dd></div>
      <div><dt>Top requested skills</dt><dd>{report.recommendations.skills.join(", ") || "Unavailable"}</dd></div>
    </dl>
    <Button asChild><Link to={runPath(entry.source, entry.id)}>Open brief <ArrowUpRight size={15} aria-hidden="true" /></Link></Button>
  </article>;
}

function Comparison({ left, right }: { left: BriefRef; right: BriefRef }) {
  const first = useQuery(briefQuery(left.source, left.id));
  const second = useQuery(briefQuery(right.source, right.id));
  const comparison = useQuery(comparisonQuery(left, right));
  const error = first.error ?? second.error ?? comparison.error;
  if (error) return <Notice error>{errorMessage(error)}
    <Button variant="quiet" onClick={() => { void first.refetch(); void second.refetch(); void comparison.refetch(); }}>Retry</Button>
  </Notice>;
  if (!first.data || !second.data || !comparison.data) return <Loading label="Opening both briefs…" />;

  const result = comparison.data;
  const median = result.median_difference;
  const disclosure = result.disclosure_difference;
  const currency = second.data.recommendations.salary_band?.currency ?? null;
  return <>
    <div className="compare-grid"><Snapshot report={first.data} entry={left} /><Snapshot report={second.data} entry={right} /></div>
    <section className="surface compare-results" aria-labelledby="difference-title">
      <h2 id="difference-title">Comparable differences</h2>
      {result.blockers.length > 0 && <ul>{result.blockers.map((item) => <li key={item}>{item}</li>)}</ul>}
      <dl className="compare-fields">
        <div><dt>Median annual pay</dt><dd>{median === null
          ? <><strong>Unavailable</strong>{result.pay_blockers.map((item) => <small key={item}>{item}</small>)}</>
          : <strong>{median > 0 ? "+" : median < 0 ? "−" : ""}{payLabel(currency, Math.abs(median))} in {second.data.scope.location} versus {first.data.scope.location}</strong>}
        </dd></div>
        <div><dt>Pay disclosure</dt><dd>{disclosure === null
          ? <><strong>Unavailable</strong>{result.disclosure_blockers.map((item) => <small key={item}>{item}</small>)}</>
          : (disclosure * 100).toLocaleString("en-US", { maximumFractionDigits: 1, signDisplay: "exceptZero" }) + " percentage points in the second brief"}</dd></div>
      </dl>
      <p className="muted">Differences describe the observed samples. They can reflect which employers posted and disclosed pay.</p>
    </section>
  </>;
}

export default function Compare() {
  const [params] = useSearchParams();
  const left = parseBriefKey(params.get("left"));
  const right = parseBriefKey(params.get("right"));
  if (!left || !right || briefKey(left) === briefKey(right)) return <MissingPage heading="Select two distinct saved briefs" />;
  return <div className="shell library-page">
    <div className="library-head">
      <div><h1>Compare briefs</h1><p>Review two saved market samples side by side.</p></div>
      <Button asChild><Link to="/library"><ArrowLeft size={16} aria-hidden="true" /> Saved briefs</Link></Button>
    </div>
    <Comparison left={left} right={right} />
  </div>;
}
