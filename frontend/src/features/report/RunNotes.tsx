import { ChevronDown } from "lucide-react";
import type { SearchPlan } from "../../lib/contracts";
import type { MarketBrief } from "./contracts";

const label = (value: string) => value.replaceAll("_", " ");

function PlanSummary({ plan }: { plan: SearchPlan }) {
  const queries = plan.rounds.flat();
  const titles = [...new Set(queries.map((query) => query.title))];
  return <>{plan.target_ads} relevant postings · up to {Math.max(...queries.map((query) => query.days))} days · {titles.join(", ")}</>;
}

export function RunNotes({ notes, currency }: { notes: MarketBrief["run_notes"]; currency: string | null }) {
  const coverage = notes.search_coverage;
  const outcome = coverage?.shortfall ?? coverage?.stop_label ?? (notes.search_stop_reason && label(notes.search_stop_reason));
  return <div className="notes-layout">
    <section aria-labelledby="coverage-notes">
      <h3 id="coverage-notes">Coverage and limitations</h3>
      <dl className="definition-list">
        <div><dt>Provider</dt><dd>{notes.provider}</dd></div>
        {notes.versions?.execution_mode && <>
          <div><dt>Analysis</dt><dd>{(notes.versions.execution_mode === "gemini" || notes.versions.execution_mode === "openai") ?
            notes.versions.model ?? (notes.versions.execution_mode === "openai" ? "OpenAI" : "Gemini") : notes.versions.execution_mode === "local" ? "Local rules" : "Offline test"}</dd></div>
          <div><dt>Provider attempts</dt><dd>{notes.usage.jobs_calls ?? 0} jobs · {notes.usage.model_calls ?? 0} model</dd></div>
          {(notes.versions.execution_mode === "gemini" || notes.versions.execution_mode === "openai") && <>
            <div><dt>Successful model selections</dt><dd>{notes.counts.model_selections ?? "Unknown"}</dd></div>
            <div><dt>Successful review responses</dt><dd>{notes.counts.model_review_calls_ok ?? "Unknown"}</dd></div>
          </>}
        </>}
        <div><dt>Reporting cutoff (UTC)</dt><dd className="mono">{notes.as_of_utc}</dd></div>
        <div><dt>Pages retrieved</dt><dd className="mono">{notes.retrieved_pages}</dd></div>
        {notes.counts.approved_queries != null && <div>
          <dt>Approved queries</dt>
          <dd>{notes.counts.retrieved_queries} of {notes.counts.approved_queries} retrieved, {notes.counts.exhausted_queries} exhausted</dd>
        </div>}
        <div><dt>Postings reviewed</dt><dd className="mono">{notes.analysed_ads}</dd></div>
        <div><dt>Relevant postings</dt><dd className="mono">{notes.accepted_ads}</dd></div>
        {coverage && <>
          <div><dt>Relevant-posting target</dt><dd className="mono">{coverage.target_ads ?? "Unavailable"}</dd></div>
          <div><dt>Expansion rounds attempted</dt><dd className="mono">{coverage.expansion_rounds ?? "Unavailable"}</dd></div>
          <div><dt>Initial search window</dt><dd>{coverage.initial_window_days} days</dd></div>
          {coverage.widest_retrieved_window_days !== null && <div>
            <dt>Widest retrieved window</dt><dd>{coverage.widest_retrieved_window_days} days</dd>
          </div>}
        </>}
        {outcome && <div><dt>Search outcome</dt><dd>{outcome}</dd></div>}
        {notes.filter_sources && Object.entries(notes.filter_sources).map(([name, origin]) =>
          <div key={name}><dt>{name.replaceAll("_", " ")} source</dt><dd>{origin}{notes.filter_evidence?.[name] && <> · “{notes.filter_evidence[name]}”</>}</dd></div>)}
        {Object.entries(notes.filter_adjustments ?? {}).map(([key, reason]) =>
          <div key={key + "-check"}><dt>{key.replaceAll("_", " ")} check</dt><dd>{reason}</dd></div>)}
        {notes.currency_source && currency && <div><dt>Report currency</dt>
          <dd>{currency} ({notes.currency_source === "preference" ? "saved preference" : "request"})</dd>
        </div>}
      </dl>
      <ul className="limitations">{notes.limitations.map((item) => <li key={item}>{item}</li>)}</ul>
    </section>
    <div className="notes-details">
      {notes.versions && <details className="note-detail">
        <summary>Evidence versions <ChevronDown size={15} aria-hidden="true" /></summary>
        <dl className="definition-list">
          {notes.revision && <div><dt>Recheck rules</dt>
            <dd className="mono">{notes.revision.rules_version.slice(0, 12)}</dd></div>}
          <div><dt>Data policy</dt><dd>{notes.versions.data_policy}</dd></div>
          <div><dt>Formula set</dt><dd>{notes.versions.formula}</dd></div>
          <div><dt>Title catalog</dt><dd className="mono">{notes.versions.catalog.slice(0, 12)}</dd></div>
          <div><dt>Normalization</dt><dd className="mono">{notes.versions.normalization.slice(0, 12)}</dd></div>
        </dl>
        <p>Full version identifiers are in the JSON export.</p>
        {notes.versions.unknown_before_resume.length > 0 && <p>Some versions were first recorded at resume.</p>}
      </details>}
      {notes.search_plan && <details className="note-detail">
        <summary>Search-plan approval <ChevronDown size={15} aria-hidden="true" /></summary>
        <dl className="definition-list">
          <div><dt>Proposed</dt><dd><PlanSummary plan={notes.search_plan.proposed} /></dd></div>
          <div><dt>Approved</dt><dd><PlanSummary plan={notes.search_plan.approved} /></dd></div>
          {notes.scope_revisions?.map(({ before, after }, index) => <div key={index}>
            <dt>Scope revision {index + 1}</dt>
            <dd>{before.role} · {before.location} → {after.role} · {after.location}</dd>
          </div>)}
        </dl>
      </details>}
      {notes.exchanges.length > 0 && <section>
        <h3>Clarification</h3>
        {notes.exchanges.map((item) => <dl className="exchanges" key={item.interrupt_id}>
          {item.questions.map((question, index) => <div key={index}><dt>{question}</dt><dd>{item.answers[index]}</dd></div>)}
        </dl>)}
      </section>}
      <details className="note-detail">
        <summary>Search receipts <ChevronDown size={15} aria-hidden="true" /></summary>
        {notes.searches.length > 0 ? <ul>{notes.searches.map(({ query, page, returned_rows, retrieved_utc }, index) =>
          <li key={index}>{query.title} · {query.location} · {query.days} days · page {page} · {returned_rows} rows
            <span>{retrieved_utc}</span>
          </li>)}</ul> : <p>No search receipts.</p>}
      </details>
      <details className="note-detail">
        <summary>Counts and API usage <ChevronDown size={15} aria-hidden="true" /></summary>
        <dl className="definition-list">
          {[...Object.entries(notes.counts), ...Object.entries(notes.usage)].map(([key, value]) =>
            <div key={key}><dt>{label(key)}</dt><dd className="mono">{value}</dd></div>)}
        </dl>
      </details>
    </div>
  </div>;
}
