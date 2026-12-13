import { useDraft } from "../../lib/drafts";
import { ArrowRight, ListChecks } from "lucide-react";
import { Button } from "../../components/ui/button";
import type { SearchPlan } from "../../lib/contracts";
import type { PlanDecision } from "./contracts";

export function SearchPlanReview({ draftKey, plan, busy, onDecision, onCancel }: {
  draftKey: string;
  plan: SearchPlan;
  busy: boolean;
  onDecision: (decision: PlanDecision) => void;
  onCancel: () => void;
}) {
  const queries = plan.rounds.flat();
  const primary = plan.scope.role;
  const alternatives = [...new Set(queries.map((query) => query.title))].filter((title) => title !== primary);
  const initial = queries[0].days;
  const widest = Math.max(...queries.map((query) => query.days));
  const [included, setIncluded] = useDraft(draftKey + ":included", alternatives);
  const [target, setTarget] = useDraft(draftKey + ":target", String(plan.target_ads));
  const [widen, setWiden] = useDraft(draftKey + ":widen", true);
  const [editingScope, setEditingScope] = useDraft(draftKey + ":edit", false);
  const [role, setRole] = useDraft(draftKey + ":role", primary);
  const [location, setLocation] = useDraft(draftKey + ":location", plan.scope.location);
  const changedRole = role.trim() !== primary ? role.trim() : undefined;
  const changedLocation = location.trim() !== plan.scope.location ? location.trim() : undefined;
  const validEdit = Boolean(role.trim() && location.trim() && (changedRole || changedLocation));
  const count = Number(target);
  const validTarget = Number.isInteger(count) && count > 0 && count <= plan.target_ads;

  return <section className="surface state-panel" aria-labelledby="search-plan-heading">
    <div className="state-intro">
      <div className="search-icon"><ListChecks size={21} aria-hidden="true" /></div>
      <h2 id="search-plan-heading">Review search plan</h2>
      <p>Approve the plan to start retrieving postings.</p>
      <dl className="plan-scope definition-list">
        <div><dt>Hiring role</dt><dd>{primary}</dd></div>
        <div><dt>Location</dt><dd>{plan.scope.location} · {plan.scope.country.toUpperCase()}</dd></div>
        <div><dt>Seniority</dt><dd>{plan.scope.seniority ?? "Any"}</dd></div>
        <div><dt>Work arrangement</dt><dd>{plan.scope.work_mode ?? "Any"}</dd></div>
        <div><dt>Initial window</dt><dd>{initial} days before search begins</dd></div>
        <div><dt>Report currency</dt><dd>{plan.scope.currency ?? "Use the posting evidence"}</dd></div>
      </dl>
    </div>
    {editingScope ? <form className="stack" onSubmit={(event) => {
      event.preventDefault();
      if (validEdit) onDecision({ action: "edit_scope", role: changedRole, location: changedLocation });
    }}>
      <div className="field">
        <label htmlFor="revised-role">Hiring role</label>
        <input id="revised-role" className="control" value={role} required maxLength={500}
          disabled={busy} onChange={(event) => setRole(event.target.value)} />
      </div>
      <div className="field">
        <label htmlFor="revised-location">Hiring location</label>
        <input id="revised-location" className="control" value={location} required maxLength={500}
          disabled={busy} onChange={(event) => setLocation(event.target.value)} />
      </div>
      <div className="button-row">
        <Button type="submit" variant="primary" disabled={busy || !validEdit}>Rebuild search plan</Button>
        <Button disabled={busy} onClick={() => setEditingScope(false)}>Back to plan</Button>
      </div>
    </form> : <form className="stack" onSubmit={(event) => {
      event.preventDefault();
      if (validTarget) onDecision({
        action: "approve", target_ads: count, alternate_titles: included, allow_window_expansion: widen,
      });
    }}>
      <fieldset className="plan-titles" disabled={busy}>
        <legend>Search titles</legend>
        <p>{primary} <span className="muted">(primary)</span></p>
        {alternatives.map((title) => <label key={title} className="checkbox-row">
          <input type="checkbox" checked={included.includes(title)} onChange={(event) => {
            const checked = event.target.checked;
            setIncluded(checked ? [...included, title] : included.filter((item) => item !== title));
          }} />{title}
        </label>)}
      </fieldset>
      <div className="field">
        <label htmlFor="posting-target">Relevant-posting target</label>
        <input id="posting-target" className="control" type="number" inputMode="numeric" required
          min={1} max={plan.target_ads} step={1} value={target} disabled={busy}
          onChange={(event) => setTarget(event.target.value)} />
      </div>
      {widest > initial && <label className="checkbox-row">
        <input type="checkbox" checked={widen} disabled={busy}
          onChange={(event) => setWiden(event.target.checked)} />
        Allow the window to widen to {widest} days
      </label>}
      <div className="button-row">
        <Button variant="primary" type="submit" disabled={busy || !validTarget}>Approve and search <ArrowRight size={17} aria-hidden="true" /></Button>
        <Button disabled={busy} onClick={() => setEditingScope(true)}>Change role or location</Button>
        <Button disabled={busy} onClick={onCancel}>Cancel run</Button>
      </div>
    </form>}
  </section>;
}
