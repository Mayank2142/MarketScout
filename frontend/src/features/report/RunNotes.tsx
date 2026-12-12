import { ChevronDown } from "lucide-react";
import type { MarketBrief } from "./contracts";

const label = (value: string) => value.replaceAll("_", " ");

export function RunNotes({ notes }: { notes: MarketBrief["run_notes"] }) {
  return <div className="notes-layout">
    <section aria-labelledby="coverage-notes">
      <h3 id="coverage-notes">Coverage and limitations</h3>
      <dl className="definition-list">
        <div><dt>Provider</dt><dd>{notes.provider}</dd></div>
        <div><dt>Reporting cutoff (UTC)</dt><dd className="mono">{notes.as_of_utc}</dd></div>
        <div><dt>Pages retrieved</dt><dd className="mono">{notes.retrieved_pages}</dd></div>
        <div><dt>Postings reviewed</dt><dd className="mono">{notes.analysed_ads}</dd></div>
        <div><dt>Relevant postings</dt><dd className="mono">{notes.accepted_ads}</dd></div>
        {notes.search_stop_reason && <div><dt>Search stop reason</dt><dd>{label(notes.search_stop_reason)}</dd></div>}
      </dl>
      <ul className="limitations">{notes.limitations.map((item) => <li key={item}>{item}</li>)}</ul>
    </section>
    <div className="notes-details">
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
