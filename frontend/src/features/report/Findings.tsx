import { ArrowUpRight } from "lucide-react";
import { useState } from "react";
import { Button } from "../../components/ui/button";
import type { Finding } from "./contracts";
import { findingGroup, int } from "../../lib/presentation";

export function Findings({ findings, onInspect }: { findings: Finding[]; onInspect: (id: string) => void }) {
  const [filter, setFilter] = useState("All");
  const [sorted, setSorted] = useState(false);
  const visible = findings.filter((finding) => filter === "All" || findingGroup(finding) === filter);
  if (sorted) visible.sort((a, b) => b.support_count - a.support_count || a.statement.localeCompare(b.statement));

  return <>
    <div className="data-toolbar">
      <h3>Measured findings <span className="subtle-count">{visible.length}</span></h3>
      <label className="inline-field">Category
        <select className="control" value={filter} onChange={(event) => setFilter(event.target.value)}>
          {["All", "Demand", "Pay", "Skills", "Recommendations"].map((item) => <option key={item}>{item}</option>)}
        </select>
      </label>
    </div>
    {visible.length ? <div className="table-scroll" tabIndex={0} role="region" aria-label="Measured findings table">
      <table>
        <thead><tr>
          <th scope="col">Finding</th>
          <th scope="col">Confidence</th>
          <th scope="col" aria-sort={sorted ? "descending" : "none"}>
            <button type="button" className="table-sort" onClick={() => setSorted(!sorted)}>Support {sorted ? "↓" : "↕"}</button>
          </th>
          <th scope="col">Evidence</th>
        </tr></thead>
        <tbody>{visible.map((finding) => <tr key={finding.id}>
          <td><strong>{finding.statement}</strong><span className="table-detail">{finding.window}</span>
            {finding.caveat && <span className="table-detail">{finding.caveat}</span>}</td>
          <td><span className="confidence">{finding.confidence}</span></td>
          <td className="mono nowrap">{int.format(finding.support_count)} / {int.format(finding.denominator)}</td>
          <td><Button className="table-action" variant="quiet" onClick={() => onInspect(finding.id)}
            aria-label={`View evidence: ${finding.statement}`}>View <ArrowUpRight size={15} aria-hidden="true" /></Button></td>
        </tr>)}</tbody>
      </table>
    </div> : <p className="muted empty-row">No measured findings in this category.</p>}
  </>;
}
