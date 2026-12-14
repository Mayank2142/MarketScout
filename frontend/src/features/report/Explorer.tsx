import { useState } from "react";
import { Button } from "../../components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogTitle, DialogTrigger } from "../../components/ui/dialog";
import { percent, safeListing, utcDate } from "../../lib/presentation";
import type { EvidencePosting, EvidenceSet, Finding } from "./contracts";
import { distribution, employer, exactPay, overlap, reasonName, unique, type Filters, type Level } from "./explore";
import "../../styles/explorer.css";

export function Refine({ rows, current, change, reset, count }: {
  rows: EvidencePosting[]; current: Filters; change: (x: Filters) => void; reset: () => void; count: number;
}) {
  const dropdown = (title: string, key: keyof Filters, values: string[]) =>
    <label className="field">{title}
      <select className="control" value={current[key]} onChange={e => change({ ...current, [key]: e.target.value })}>
        <option value="">All</option>
        {values.map(v => <option value={v} key={v}>{key === "reason" ? reasonName(v) : v}</option>)}
      </select>
    </label>;
  return <div className="refine">
    <details>
      <summary>Filter evidence · <span role="status">{count} of {rows.length} supporting postings</span></summary>
      <div className="filter-grid">
        {dropdown("Employer", "employer", unique(rows.map(employer)))}
        {dropdown("Verified skill", "skill", unique(rows.flatMap(row => row.verified_skills?.map(s => s.label) ?? [])))}
        {dropdown("Requirement level", "requirement", ["required", "preferred", "mentioned"])}
        {(["from", "to"] as const).map(key => <label key={key} className="field">Posted {key} (UTC)
          <input className="control" type="date" value={current[key]} onChange={e => change({ ...current, [key]: e.target.value })} />
        </label>)}
        {dropdown("Disclosed pay", "disclosed", ["yes", "no"])}
        {dropdown("Comparable pay", "comparable", ["yes", "no"])}
        {dropdown("Pay exclusion reason", "reason", unique(rows.map(row => row.pay?.exclusion_reason ?? "")))}
        <Button onClick={reset}>Clear filters</Button>
      </div>
      {current.from && current.to && current.from > current.to && <p role="alert">The end date must be on or after the start date.</p>}
      <p>Filters affect only the posting list. Published figures and sample sizes stay fixed.</p>
    </details>
  </div>;
}

function definition(id: string) {
  if (id === "pay_disclosure") return "Verified pay disclosures divided by relevant postings. A one-sided offer can count here.";
  if (id.startsWith("pay_")) return "The " + (id === "pay_median" ? "50th" : id === "pay_q1" ? "25th" : "75th") +
    " percentile of sorted annual base-pay midpoints in one currency. Linear interpolation uses rank (n − 1) × percentile. At least five comparable postings are required.";
  if (id.startsWith("recent_")) return "Dated postings inside the specified lookback window ending at capture.";
  if (id.startsWith("employer_")) return "Postings attributed to this employer among postings with a known employer.";
  if (id.startsWith("requested_skill_")) return "Postings with a verified required or preferred skill, counted once per posting with usable text.";
  if (id.startsWith("skill_")) return "Postings mentioning the skill, counted once per posting with usable text. A mention alone does not imply a requirement.";
  if (id.startsWith("title_")) return "Relevant postings supporting the representative title variant.";
  return "Relevant postings after source and URL deduplication. These counts do not measure unique openings or candidate supply.";
}

export function Explain({ data }: { data: EvidenceSet }) {
  const { finding: f, postings } = data;
  const [index, setIndex] = useState(0);
  const row = postings[index] ?? postings[0];
  const url = row && safeListing(row.url);
  const skill = row?.verified_skills?.find(s => f.statement.toLowerCase().includes(s.label.toLowerCase()));
  const quote = f.id.startsWith("pay_") ? row?.pay?.quote : f.id.includes("skill_") ? skill?.quote : null;
  const payMetric = ["pay_median", "pay_q1", "pay_q3"].includes(f.id);
  return <Dialog>
    <DialogTrigger asChild><Button className="why-button">Why this figure?</Button></DialogTrigger>
    <DialogContent className="figure-drawer">
      <DialogTitle className="dialog-title">Why this figure?</DialogTitle>
      <DialogDescription className="dialog-description">{f.statement}</DialogDescription>
      <p>{definition(f.id)}</p>
      <dl className="explorer-facts">
        <div><dt>Relevant postings</dt><dd>{data.relevant}</dd></div>
        <div><dt>Eligible denominator</dt><dd>{f.denominator}</dd></div>
        <div><dt>Outside denominator</dt><dd>{Math.max(0, data.relevant - f.denominator)}</dd></div>
        <div><dt>Supporting postings</dt><dd>{f.support_count}</dd></div>
        <div><dt>{payMetric ? "Excluded from percentile" : "Eligible without support"}</dt>
          <dd>{Math.max(0, f.denominator - f.support_count)}</dd></div>
        <div><dt>Calculation version</dt><dd>{f.formula_version}</dd></div>
        <div><dt>Captured (UTC)</dt><dd>{utcDate(data.captured)}</dd></div>
        <div><dt>Duplicate rows removed</dt><dd>{data.duplicate_rows ?? "Unknown"}</dd></div>
      </dl>
      <p>Repeated provider IDs and canonical listing URLs are counted once. Different listings may describe the same opening.</p>
      {f.caveat && <p>{f.caveat}</p>}
      {row ? <>
        <label className="field">Source posting
          <select className="control" value={index} onChange={e => setIndex(Number(e.target.value))}>
            {postings.map((p, i) => <option key={p.posting_id} value={i}>{i + 1}. {p.title} · {p.employer || "Unknown"}</option>)}
          </select>
        </label>
        <p>{row.posting_id} · {utcDate(row.posted_at)}</p>
        {quote ? <blockquote>“{quote}”</blockquote> : <p>No permitted supporting quotation is available for this figure.</p>}
        {url && <a className="text-link" href={url} target="_blank" rel="noopener noreferrer">Open source posting</a>}
      </> : <p>No supporting posting was saved.</p>}
    </DialogContent>
  </Dialog>;
}

export function PayCell({ row }: { row: EvidencePosting }) {
  const pay = row.pay;
  if (!pay) return <>Unavailable</>;
  return <>
    {exactPay(pay.annual_midpoint, pay.currency)}
    <span className="table-detail">Original period · {pay.period ?? "unverified"}
      {pay.period === "monthly" && pay.annual_midpoint !== null && pay.paid_months != null && ` × ${pay.paid_months}`}
      {pay.period === "hourly" && pay.annual_midpoint !== null &&
        (pay.assumed_full_time_hours ? " · assumed 2,080 h/year" : pay.weekly_hours && pay.paid_weeks
          ? ` · ${pay.weekly_hours} h/week × ${pay.paid_weeks} weeks` : " · hourly rate")}</span>
    <span className="table-detail">{pay.comparable ? "Comparable base pay" : reasonName(pay.exclusion_reason ?? "Excluded")}</span>
    {pay.components.length > 0 && <span className="table-detail">Separate mentions · {pay.components.join(", ")}</span>}
  </>;
}

export function Patterns({ data, median }: { data: EvidenceSet; median?: Finding }) {
  const [level, setLevel] = useState<Level>("requested");
  const rows = data.postings;
  const employers = distribution(rows);
  const matrix = overlap(rows, level);
  const excluded = new Map<string, number>();
  for (const row of rows) {
    const reason = row.pay?.exclusion_reason;
    if (reason) excluded.set(reason, (excluded.get(reason) ?? 0) + 1);
  }
  const count = rows.filter(row => row.pay?.comparable).length;
  const components = unique(rows.flatMap(row => row.pay?.components ?? []));
  return <div className="evidence-patterns">
    <details><summary>Compensation explorer</summary>
      <p>Reporting currency · {data.currency ?? "Unverified"}. No exchange rates applied.</p>
      <p>Comparable base pay · {count} of {rows.length} ({percent.format(count / rows.length)})</p>
      <p>Annual median · {median?.value == null ? "Insufficient sample" : exactPay(median.value, data.currency)}</p>
      {median?.caveat && <p>{median.caveat}</p>}
      <dl className="explorer-facts">{[...excluded].map(([reason, n]) =>
        <div key={reason}><dt>{reasonName(reason)}</dt><dd>{n}</dd></div>)}</dl>
      <p>CTC, total compensation, stock and bonuses are separate from base pay. No component amounts are inferred.</p>
      {components.map(label => <p key={label}>{label} mentions · {rows.filter(r => r.pay?.components.includes(label)).length} postings</p>)}
    </details>
    <details><summary>Employer distribution</summary>
      <p>All {rows.length} relevant postings. Unknown employers stay separate. Concentration means over half of known-employer postings.</p>
      {rows.filter(row => row.employer_key).length < 15 && <p>Thin evidence · fewer than 15 postings with known employers.</p>}
      <div className="table-scroll" tabIndex={0} role="region" aria-label="Employer distribution table"><table>
        <thead><tr><th scope="col">Employer</th><th scope="col">Postings</th><th scope="col">Share of all</th></tr></thead>
        <tbody>{employers.map(item => <tr key={item.key}><th scope="row">{item.label}{item.concentrated && " · Concentrated"}</th>
          <td>{item.count}</td><td>{percent.format(item.count / rows.length)}</td></tr>)}</tbody>
      </table></div>
    </details>
    <details><summary>Skill overlap matrix</summary>
      <label className="field">Evidence level
        <select className="control" value={level} onChange={e => setLevel(e.target.value as Level)}>
          <option value="requested">Required or preferred</option><option value="required">Required</option>
          <option value="preferred">Preferred</option><option value="mentioned">Mention only</option>
        </select>
      </label>
      <p>Top ten skills by posting count. Cells count postings with both skills once. The diagonal shows single-skill totals.
        Counts below five are thin evidence.</p>
      {!matrix.length ? <p>No verified skills at this level.</p> :
        <div className="table-scroll" tabIndex={0} role="region" aria-label="Skill overlap table"><table>
          <thead><tr><th scope="col">Skill</th>{matrix.map(m => <th key={m.label} scope="col">{m.label}</th>)}</tr></thead>
          <tbody>{matrix.map(m => <tr key={m.label}><th scope="row">{m.label}</th>
            {m.counts.map((n, i) => <td key={i} data-thin={n < 5}>{n}{n < 5 && " · thin"}</td>)}</tr>)}</tbody>
        </table></div>}
    </details>
    <small>Full saved sample · Filters below do not recalculate these measures. Postings are neither unique openings nor candidate supply.</small>
  </div>;
}
