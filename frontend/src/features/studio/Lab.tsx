import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";
import { Notice } from "../../components/ui/feedback";
import { runPath, scoutJson } from "../../lib/api";
import { utcDate } from "../../lib/presentation";
import { path, type Project } from "../projects/api";
import type { MarketBrief } from "../report/contracts";
import { cohortSchema, count, evidence } from "./analysis";
import type { Requirement } from "./review";

export function Lab({ item, brief, terms }: { item: Project; brief: MarketBrief; terms: Requirement[] }) {
  const { scope, run_id: id, run_notes: notes } = brief;
  const [choice, setChoice] = useState("");
  const observed = brief.insights.find(f => f.id === "observed_postings");
  const digest = observed?.reference?.content_digest;
  const query = useQuery({
    queryKey: ["studio", item.id, item.revision, id, digest],
    queryFn: ({ signal }) => scoutJson(path(item.id) + "/studio/markets/" + id, cohortSchema, { signal }),
    gcTime: 0, retry: false,
  });
  if (query.isPending || query.isFetching) return <p role="status">Checking the attached market…</p>;
  if (query.isError || !digest || query.data.digest !== digest || query.data.observations.length !== notes.accepted_ads)
    return <Notice error>The attached evidence is unavailable or has changed. Reload the board.</Notice>;
  const rows = query.data.observations;
  const groups = evidence(rows, terms);
  const required = terms.filter(t => t.level === "Required").map(t => t.skill);
  const action = choice || (required.length ? "skill:" + required[0] : "mode:remote");
  const newMarket = action === "city" || (action.startsWith("mode:") && !!scope.work_mode);
  const before = count(rows, required, null);
  const after = count(rows, required.filter(s => "skill:" + s !== action), action.startsWith("mode:") ? action.slice(5) : null);
  const link = runPath(item.source, id) + "?finding=observed_postings&digest=" + digest;
  return <div className="jd-lab">
    <h4>Evidence in {scope.location}</h4>
    <p>{scope.role} · {scope.seniority || "All levels"} · {scope.work_mode || "All arrangements"} · {utcDate(notes.as_of_utc)}
      {" · "}{notes.fixture ? "Synthetic" : "Saved live"} · {brief.status === "partial" ? "Partial review" : "Complete review"}</p>
    <Link className="text-link" to={link}>{rows.filter(r => r.text).length} of {rows.length} postings with usable text ↗</Link>
    <p>Skill wording only. Title, years of experience, pay and location in the draft do not filter these postings.
      An uncommon requirement can still be essential. A missing mention proves nothing about necessity.</p>
    <div className="jd-groups">
      {["Explicit requests", "Incidental mentions", "Too little evidence"].map(group => {
        const list = groups.filter(g => g.group === group);
        return <section key={group}><h5>{group} · {list.length}</h5>
          {!list.length && <small>None in this group</small>}
          {list.map(g => <div key={g.skill} className="jd-item">
            <strong>{g.skill}</strong><small>Draft · {g.level}</small>
            <p>{g.required} required · {g.preferred} preferred · {g.mentioned} incidental</p>
            {(!!g.negated || !!g.conflict) && <p>{g.negated} negated · {g.conflict} conflicting</p>}
            {g.level === "Negated" && g.positive > 0 && <small>Draft excludes this requirement. Other employers request it.</small>}
            {g.duration && <small>Experience duration unavailable</small>}
            {g.first && <Link className="text-link" to={link + "&posting=" + encodeURIComponent(g.first)}>View an example ↗</Link>}
          </div>)}
        </section>;
      })}
    </div>
    <h4>What-if lab</h4>
    <label className="field">Test one change
      <select className="control" value={action} onChange={event => setChoice(event.target.value)}>
        {required.map(s => <option key={s} value={"skill:" + s}>Make {s} preferred</option>)}
        {["remote", "hybrid", "onsite"].filter(m => scope.work_mode !== m).map(m =>
          <option key={m} value={"mode:" + m}>Test {m} work</option>)}
        <option value="city">Test another city</option>
      </select>
    </label>
    {newMarket ? <p>This market was not captured in this search. Select another attached market or start a reviewed search.</p> :
      <><p>{action.startsWith("skill:") ? "A preferred skill no longer gates the match. The remaining essentials must be explicitly required." :
        "The new work arrangement must be verified in the saved posting."}</p>
      <div className="jd-counts">{[before, after].map((v, i) =>
        <section key={i}><small>{i ? "After" : "Before"} · observed postings</small>
          <strong>{v.known ? v.matches + " / " + v.known : "Unavailable"}</strong>
          <p>{v.known} of {v.total} have verified filter values · {v.missing} unknown</p>
        </section>)}</div>
      <small>Denominators can differ. Missing, conflicting and incidental evidence is excluded. These counts describe this sample only.</small></>}
    <Link className="text-link" to={"/?source=" + item.source + "&review=1#search"}>Start a search with plan review →</Link>
  </div>;
}
