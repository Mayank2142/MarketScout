import { useMutation, useQuery } from "@tanstack/react-query";
import { ArrowUpRight, BookOpenCheck, MessageCircleQuestion, SendHorizontal } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { z } from "zod/mini";
import { Button } from "../../components/ui/button";
import { Notice } from "../../components/ui/feedback";
import { providerLabel, settingsQuery, errorMessage, runPath, scoutJson } from "../../lib/api";
import { utcDate } from "../../lib/presentation";
import { claimReference, type MarketBrief } from "../report/contracts";
import { path, type Project, type Update } from "./api";
import "../../styles/ask-markets.css";

const citation = z.object({
  reference: claimReference, location: z.string(), role: z.string(), captured: z.string(),
  posting_id: z.nullable(z.string()), evidence_digest: z.nullable(z.string()),
  skill: z.nullable(z.string()), requirement: z.nullable(z.string()),
});
const answer = z.object({
  status: z.enum(["answered", "withheld", "blocked", "unsupported", "clarify", "unavailable"]),
  mode: z.string(), reason: z.nullable(z.string()), fallback: z.nullable(z.string()), caveats: z.array(z.string()),
  claims: z.array(z.object({ text: z.string(), citations: z.array(citation) })),
});
const titles = {
  answered: "Saved evidence", withheld: "Estimate withheld", blocked: "Comparison blocked",
  clarify: "Clarification needed", unsupported: "Outside posting evidence", unavailable: "Evidence unavailable",
};
const prompts = [
  ["Pay", "What is the median salary?"],
  ["Compare", "Compare median pay"],
  ["Skill overlap", "How many ads require both SQL and Python?"],
  ["Examples", "Show Python requirements"],
  ["Recent activity", "How many postings appeared in the last seven days?"],
];

function EvidenceLink({ cite }: { cite: z.infer<typeof citation> }) {
  const { reference, location, role, captured, posting_id } = cite;
  const params = new URLSearchParams({ finding: reference.finding_id, digest: reference.content_digest });
  if (posting_id) params.set("posting", posting_id);
  return <Link className="ask-link" to={runPath(reference.source, reference.run_id) + "?" + params}>
    <BookOpenCheck size={15} aria-hidden />
    <span>{location} · {role} · {utcDate(captured)}{posting_id && " · " + posting_id}</span>
    <ArrowUpRight size={14} aria-hidden />
  </Link>;
}

export function AskMarkets({ item, reports, change, busy }: {
  item: Project; reports: (MarketBrief | undefined)[]; change: (action: Update) => void; busy: boolean;
}) {
  const settings = useQuery({ ...settingsQuery, enabled: item.source === "live" });
  const provider = providerLabel(settings.data?.model_provider);
  const [chosen, choose] = useState(item.markets.length <= 3 ? item.markets.map(m => m.run_id) : []);
  const [question, setQuestion] = useState("");
  const ask = useMutation({
    mutationFn: (text: string) => scoutJson(path(item.id) + "/questions", answer, {
      body: { run_ids: chosen, question: text, use_ai: false },
    }),
    gcTime: 0,
    retry: false,
  });
  const translation = useMutation({
    mutationFn: (text: string) => scoutJson(path(item.id) + "/translate", z.object({ question: z.string() }), {
      body: { question: text },
    }),
    gcTime: 0,
    retry: false,
  });
  const pending = ask.isPending || translation.isPending;
  const result = ask.data;
  const loaded = item.markets.every((m, i) => !chosen.includes(m.run_id) || !!reports[i]);
  const stale = result?.claims.some(claim => claim.citations.some(({ reference: ref }) => {
    const brief = reports.find(b => b?.run_id === ref.run_id);
    return !chosen.includes(ref.run_id) || ref.source !== item.source ||
      brief?.insights.find(f => f.id === ref.finding_id)?.reference?.content_digest !== ref.content_digest;
  }));
  const valid = chosen.length > 0 && loaded && !!question.trim();
  function edit(value: string) {
    ask.reset();
    translation.reset();
    setQuestion(value);
  }
  return <section className="ask-markets" aria-label="Ask my markets">
    <div className="ask-heading">
      <h3><MessageCircleQuestion size={22} aria-hidden />Ask my markets</h3>
      <span>Local · {item.source === "fixture" ? "Synthetic" : "Saved live"} evidence</span>
    </div>
    <p>Select up to three saved briefs. Asking uses local evidence and never starts a search.</p>
    <form onSubmit={e => {
      e.preventDefault();
      if (valid && !pending) {
        translation.reset();
        ask.mutate(question.trim());
      }
    }}>
      <fieldset disabled={pending} className="ask-scopes">
        <legend>Markets to ask · {chosen.length} of 3</legend>
        {item.markets.map((m, i) => {
          const b = reports[i];
          const selected = chosen.includes(m.run_id);
          return <label key={m.run_id} data-active={selected}>
            <input type="checkbox" checked={selected} disabled={!selected && (!b || chosen.length >= 3)}
              onChange={() => {
                ask.reset();
                choose(selected ? chosen.filter(id => id !== m.run_id) : [...chosen, m.run_id]);
              }} />
            <span>#{i + 1} · {b ? b.scope.location : "Waiting for brief"}
              {b && <small>{[b.scope.seniority, b.scope.role, b.scope.work_mode, b.scope.days && b.scope.days + " days",
                utcDate(b.run_notes.as_of_utc)].filter(Boolean).join(" · ")}</small>}</span>
          </label>;
        })}
      </fieldset>
      <div className="ask-prompts">{prompts.map(([label, text]) =>
        <button type="button" key={label} disabled={pending} onClick={() => edit(text)}>{label}</button>)}</div>
      <div className="ask-compose">
        <label className="field">Market question
          <textarea className="control" rows={2} maxLength={700} value={question} disabled={pending}
            placeholder="How many postings require both SQL and Python?" onChange={e => edit(e.target.value)}
            onKeyDown={e => {
              if ((e.ctrlKey || e.metaKey) && e.key === "Enter") {
                e.preventDefault();
                e.currentTarget.form?.requestSubmit();
              }
            }} /></label>
        <Button type="submit" disabled={pending || !valid} variant="primary">
          {ask.isPending ? "Checking evidence…" : ask.isError ? "Retry question" : "Ask markets"}<SendHorizontal size={16} aria-hidden />
        </Button>
      </div>
    </form>
    {item.source === "live" && <div className="ask-translate">
      <Button variant="quiet" disabled={pending || !question.trim()}
        onClick={() => { ask.reset(); translation.mutate(question.trim()); }}>
        {translation.isPending ? "Translating…" : "Translate to English with " + provider}
      </Button>
      <small>Optional. Sends only your question to {provider}. Leave out private details.</small>
      <div aria-live="polite">
        {translation.isError && <Notice error>{provider} translation unavailable. Check your key or quota, or ask directly.</Notice>}
        {translation.data && <>
          <p dir="auto">{translation.data.question}</p>
          <small>Check locations, skills and dates before asking.</small>
          <Button variant="quiet" onClick={() => edit(translation.data.question)}>Use translation</Button>
          <Button variant="quiet" onClick={() => translation.reset()}>Discard</Button>
        </>}
      </div>
    </div>}
    {ask.isError && <Notice error>{errorMessage(ask.error)}</Notice>}
    <div aria-live="polite" aria-busy={pending}>
      {result && loaded && stale && <Notice error>Evidence changed. Ask again.</Notice>}
      {result && loaded && !stale && <div className="surface ask-result">
        <h4>{titles[result.status]} · {result.mode === "structured" ? "Saved calculations" : "Local search"}</h4>
        {result.reason && <p>{result.reason}</p>}
        {result.claims.map((claim, i) => <article key={i}>
          <p>{claim.text}</p>
          {claim.citations.map(c => {
            const { run_id, finding_id, content_digest: digest } = c.reference;
            const market = item.markets.find(m => m.run_id === run_id);
            const pinned = market?.pins[finding_id] === digest;
            const finding = reports.find(b => b?.run_id === run_id)?.insights.find(f => f.id === finding_id);
            if (!finding) return null;
            return <div key={run_id + finding_id}>
              <EvidenceLink cite={c} />
              {finding.posting_ids.length > 0 && <Button variant="quiet" disabled={busy || pinned}
                onClick={() => change({ endpoint: "/pins", values: { run_id, finding_id, digest, pinned: true } })}>
                {pinned ? "Source finding pinned" : "Pin source finding"}
              </Button>}
            </div>;
          })}
        </article>)}
        {result.caveats.map((note, i) => <p className="muted" key={i}>{note}</p>)}
        {result.fallback && <p>{result.fallback}</p>}
        <Button variant="quiet" onClick={() => edit("")}>Clear question and answer</Button>
      </div>}
    </div>
  </section>;
}
