import { useState } from "react";
import { Link } from "react-router-dom";
import { runPath } from "../../lib/api";
import { int, payLabel, utcDate } from "../../lib/presentation";
import type { Point, Watch } from "./contracts";

export function History({ watch }: { watch: Watch }) {
  const [metric, choose] = useState("size");
  const skills = [...new Set(watch.points.flatMap(p => Object.keys(p.skills ?? {})))].sort();
  function value(point: Point) {
    if (point.reason || !point.size) return null;
    if (metric === "size") return point.size;
    if (metric === "pay") return point.median ?? null;
    if (metric === "coverage") return point.pay == null ? null : 100 * point.pay / point.size;
    return point.snippets ? 100 * (point.skills?.[metric.slice(6)] ?? 0) / point.snippets : null;
  }
  function format(n: number) {
    if (metric === "pay") return payLabel(watch.currency, n);
    return metric === "size" ? int.format(n) : n.toFixed(1) + "%";
  }
  const valid = watch.points.map(value).filter(n => n !== null);
  const peak = metric === "size" || metric === "pay" ? Math.max(1, ...valid) : 100;
  return <>
    <section className="wt-box wt-plot" aria-label="Observed series">
      <div className="wt-row"><div><span className="wt-tag">Observed samples</span>
        <h3>{watch.qualifying} qualifying {watch.qualifying === 1 ? "capture" : "captures"}</h3></div>
        <label className="field">Chart measure
          <select className="control" value={metric} onChange={e => choose(e.target.value)}>
            <option value="size">Relevant postings</option><option value="coverage">Comparable pay coverage</option>
            <option value="pay">Supported annual median</option>
            {skills.map(s => <option key={s} value={"skill:" + s}>Required · {s}</option>)}
          </select></label></div>
      {valid.length < 3 ? <div className="wt-progress">
        <div aria-hidden>{[0, 1, 2].map(i => <i key={i} data-filled={i < valid.length} />)}</div>
        <p>{valid.length} of 3 qualifying dates for this measure. Add saved briefs from different UTC days.
          Each needs complete query coverage and at least 15 relevant postings.
          {metric === "pay" && " Pay also requires 15 comparable salaries, 50% coverage and at least medium confidence."}
          {metric.startsWith("skill:") && " Skills require 15 reviewed snippets."}</p>
      </div> : <ol className="wt-bars" aria-label="Historical observations">
        {watch.points.map((p, i) => {
          const n = value(p);
          return <li key={i}>
            <span>{utcDate(p.at)}</span>
            {n === null ? <em>{p.reason || "Insufficient evidence"}</em> : <>
              <div className="wt-track"><i style={{ width: (100 * n / peak) + "%" }} /></div>
              <b>{format(n)}</b></>}
          </li>;
        })}
      </ol>}
      <p>{metric.startsWith("skill:") && "Percent of reviewed snippets explicitly requiring this skill. "}
        Rolling windows can include the same postings. Counts describe the sample. They do not measure hiring growth or filled jobs.</p>
    </section>
    <section className="wt-box surface">
      <h3>Capture history</h3>
      <p>Weekly quality checks · {watch.weekly} consecutive qualifying weeks. From week six,
        each sample is checked against the previous five to eight weeks for unusual volume, pay coverage
        and supported medians. Flags are prompts to investigate. Forecasts are disabled.</p>
      <p>Newest first · UTC. New IDs are relative to earlier qualifying samples. Similar employer, title and location suggest a possible repost.</p>
      <ol className="wt-history">{[...watch.points].reverse().map((p, i) => <li key={i} data-gap={!!p.reason}>
        <div className="wt-row">
          <strong>{p.start && utcDate(p.start) + " → "}{utcDate(p.at)}</strong>
          {p.run && <Link className="text-link" to={runPath(watch.source, p.run)}>Open brief ↗</Link>}</div>
        {p.reason && <strong className="wt-gap">{p.reason}</strong>}
        {p.checks?.map(message => <strong className="wt-gap" key={message}>{message}</strong>)}
        {p.size != null && <p>{p.size} relevant · {p.pay} comparable pay observations
          {p.median != null && " · " + payLabel(watch.currency, p.median) + " median"}</p>}
        {p.shared != null && <p>{p.overlap ? "Overlapping windows" : "Separate windows"} · {p.shared} IDs shared with prior sample
          {" · "}{p.new_ids} newly observed IDs, including {p.possible_reposts} possible reposts</p>}
        {p.stop && <small>Search stop · {p.stop.replaceAll("_", " ")}</small>}
      </li>)}</ol>
    </section>
  </>;
}
