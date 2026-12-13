import { useMutation, useQuery } from "@tanstack/react-query";
import { ArrowLeft, ArrowUpRight, FileText, Printer } from "lucide-react";
import { useRef, useState } from "react";
import { flushSync } from "react-dom";
import { Link, useSearchParams } from "react-router-dom";
import { z } from "zod/mini";
import { MissingPage } from "../components/RouteError";
import { Button } from "../components/ui/button";
import { Loading, Notice } from "../components/ui/feedback";
import { comparisonSchema } from "../features/report/contracts";
import { briefKey, parseBriefKey, type BriefRef } from "../features/report/library";
import { errorMessage, fetchScout, runPath, scoutJson } from "../lib/api";
import { scopeSchema, sourceSchema } from "../lib/contracts";
import { useDraft } from "../lib/drafts";
import { payLabel, percent, utcDate } from "../lib/presentation";
import "../styles/library.css";
import "../styles/decision.css";

const market = z.object({
  scope: scopeSchema, source: sourceSchema, provider: z.string(), as_of_utc: z.string(), coverage: z.string(),
  status: z.string(), reviewed: z.number(), windows: z.array(z.number()), skills: z.array(z.string()),
  pay: z.object({ status: z.string(), observations: z.number(), eligible: z.number() }),
  median: z.nullable(z.number()), currency: z.nullable(z.string()),
  disclosure: z.nullable(z.number()), disclosed: z.nullable(z.number()),
  conclusion: z.string(), uncertainties: z.array(z.string()),
  evidence: z.array(z.object({
    label: z.string(), digest: z.string().check(z.regex(/^[0-9a-f]{64}$/)),
    path: z.string().check(z.regex(/^\/runs\/(fixture|live)\/[\da-f-]+\?finding=[\w-]+&digest=[a-f0-9]{64}$/)),
  })),
});
const decision = z.object({
  question: z.string(), notes: z.string(), follow_up: z.string(), markets: z.array(market),
  pairs: z.array(z.object({
    left: z.number(), right: z.number(), result: comparisonSchema, pay_label: z.string(), disclosure_label: z.string(),
  })),
});
type Memo = z.infer<typeof decision>;

function Snapshot({ report, entry, index }: { report: Memo["markets"][number]; entry: BriefRef; index: number }) {
  const { pay, scope } = report;
  return <article className="surface compare-card">
    <div className="compare-scope"><div>
      <h2>{index + 1} · {scope.location}</h2><p>{scope.role} · {scope.country.toUpperCase()}</p>
      <p>{scope.seniority ?? "Any seniority"} · {scope.work_mode ?? "Any work mode"}</p>
    </div><span className="library-status" data-partial={report.status !== "complete"}>{report.status}</span></div>
    <dl className="compare-fields">
      <div><dt>Source</dt><dd>{entry.source === "fixture" ? "Synthetic fixture" : report.provider === "Adzuna"
        ? <a className="text-link" href="https://www.adzuna.co.uk/">The Adzuna API</a> : report.provider}</dd></div>
      <div><dt>Captured (UTC)</dt><dd>{utcDate(report.as_of_utc)}</dd></div>
      <div><dt>Search windows</dt><dd>{report.windows.length ? report.windows.join(", ") + " days" : "Unavailable"}</dd></div>
      <div><dt>Search stopped</dt><dd>{report.coverage}</dd></div>
      <div><dt>Postings reviewed</dt><dd>{report.reviewed}</dd></div>
      <div><dt>Relevant postings</dt><dd>{pay.eligible}</dd></div>
      <div><dt>Pay disclosure</dt><dd>{report.disclosure === null ? "Unavailable" : percent.format(report.disclosure)}
        {report.disclosed !== null && <small>{report.disclosed} of {pay.eligible} postings</small>}</dd></div>
      <div><dt>Median annual pay</dt><dd>{report.median === null ? "Insufficient sample" : payLabel(report.currency, report.median)}
        <small>{pay.observations} of {pay.eligible} comparable · {pay.status}</small></dd></div>
      <div><dt>Top requested skills</dt><dd>{report.skills.join(", ") || "Unavailable"}</dd></div>
    </dl>
    <p>{report.conclusion}</p>
    <ul className="memo-concerns">{report.uncertainties.map((item, i) => <li key={i}>{item}</li>)}</ul>
    <div className="memo-links">{report.evidence.map(item =>
      <Link key={item.path} className="text-link" to={item.path}>{item.label}</Link>)}</div>
    <Button asChild><Link to={runPath(entry.source, entry.id)}>Open brief <ArrowUpRight size={15} aria-hidden /></Link></Button>
  </article>;
}

function Results({ data, entries }: { data: Memo; entries: BriefRef[] }) {
  return <>
    <div className="compare-grid">{data.markets.map((m, i) =>
      <Snapshot key={i} report={m} entry={entries[i]} index={i} />)}</div>
    <section className="surface compare-results" aria-label="Comparable differences">
      <h2>Comparable differences</h2>
      <p>Each line subtracts the earlier selection from the later one. Posting counts measure neither unique openings nor candidate supply.</p>
      {data.pairs.map(({ left, right, result, pay_label, disclosure_label }) =>
        <article className="pair-result" key={left + ":" + right}>
          <h3>#{right + 1} {data.markets[right].scope.location} minus #{left + 1} {data.markets[left].scope.location}</h3>
          <ul>{[...result.blockers, ...result.pay_blockers.map(r => "Pay · " + r),
            ...result.disclosure_blockers.map(r => "Disclosure · " + r)].map(reason => <li key={reason}>{reason}</li>)}</ul>
          <dl className="compare-fields">
            <div><dt>Median annual pay</dt><dd>{pay_label}</dd></div>
            <div><dt>Pay disclosure</dt><dd>{disclosure_label}</dd></div>
          </dl>
        </article>)}
      <h3>Recommended follow-up</h3><p>{data.follow_up}</p>
    </section>
  </>;
}

function Comparison({ entries }: { entries: BriefRef[] }) {
  const key = entries.map(briefKey).join("|");
  const [question, setQuestion] = useDraft("question:" + key, "");
  const [notes, setNotes] = useDraft("notes:" + key, "");
  const [print, setPrint] = useState<Memo | null>(null);
  const filePicker = useRef<HTMLInputElement>(null);
  const restore = useMutation({
    gcTime: 0,
    mutationFn: async (file: File) => {
      if (file.size > 1024 * 1024) throw new Error("oversize");
      const saved = decision.parse(JSON.parse(await file.text()));
      if (saved.question.length > 500 || saved.notes.length > 4000) throw new Error("oversize");
      // Never send file contents to the server or trust imported evidence or links.
      const fresh = await scoutJson("/decision/preview", decision, { body: { markets: entries } });
      const evidence = (memo: Memo) => JSON.stringify([memo.markets, memo.pairs, memo.follow_up]);
      if (evidence(saved) !== evidence(fresh)) throw new Error("different evidence");
      return { question: saved.question, notes: saved.notes };
    },
  });
  const query = useQuery({
    queryKey: ["decision", key], gcTime: 0, refetchInterval: 30_000,
    queryFn: ({ signal }) => scoutJson("/decision/preview", decision, { signal, body: { markets: entries } }),
  });
  const download = useMutation({
    gcTime: 0,
    mutationFn: async (kind: "md" | "json" | "print") => {
      const body = { markets: entries, question, notes };
      if (kind === "print") {
        const memo = await scoutJson("/decision/print", decision, { body });
        flushSync(() => setPrint(memo));
        try { window.print(); } finally { setPrint(null); }
        return;
      }
      const blob = await fetchScout("/decision/" + kind, r => r.blob(), { body });
      const link = document.createElement("a");
      link.download = "market-decision." + kind;
      link.href = URL.createObjectURL(blob);
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.setTimeout(() => URL.revokeObjectURL(link.href), 10000);
    },
  });
  if (query.isError) return <Notice error>{errorMessage(query.error)}
    <Button onClick={() => query.refetch()}>Retry</Button></Notice>;
  if (!query.data) return <Loading label="Checking saved briefs and comparison rules…" />;
  const data = print ?? query.data;
  return <div className="decision-board" data-print={Boolean(print)}>
    <section className="surface memo-editor">
      <h2><FileText size={21} aria-hidden /> Decision memo</h2>
      <p>Based on saved evidence. Your question and notes provide context and do not change the calculations.</p>
      <p>Save a private copy with Memo JSON. Reopen it here with the same briefs in the same order. Keep the file private.</p>
      <label className="field">Decision question
        <input className="control" disabled={restore.isPending} maxLength={500} placeholder={data.question} value={question}
          onChange={e => setQuestion(e.target.value)} /></label>
      <label className="field">Human notes
        <textarea className="control" disabled={restore.isPending} maxLength={4000} rows={2} value={notes} onChange={e => setNotes(e.target.value)} /></label>
      <div className="board-actions">
        <Button variant="primary" disabled={download.isPending} onClick={() => download.mutate("md")}>Memo Markdown</Button>
        <Button disabled={download.isPending} onClick={() => download.mutate("json")}>Memo JSON</Button>
        <input hidden type="file" ref={filePicker} accept=".json,application/json" aria-label="Saved memo file"
          onChange={e => {
            const file = e.currentTarget.files?.[0];
            e.currentTarget.value = "";
            if (file) restore.mutate(file, { onSuccess: value => {
              setQuestion(value.question);
              setNotes(value.notes);
            } });
          }} />
        <Button disabled={restore.isPending} onClick={() => {
          if ((!question && !notes) || window.confirm("Replace your current question and notes with the saved copy?")) {
            filePicker.current?.click();
          }
        }}>Reopen saved memo</Button>
        <Button disabled={download.isPending} onClick={() => download.mutate("print")}><Printer size={16} aria-hidden />Print memo</Button>
      </div>
      {download.isPending && <p role="status">Checking export access…</p>}
      {restore.isPending && <p role="status">Checking saved evidence…</p>}
      {restore.isSuccess && <p role="status">Restored question and notes from the matching memo.</p>}
      {restore.isError && <Notice error>Could not restore this memo. Check the JSON file, brief order, access and evidence versions. Your draft is unchanged.</Notice>}
      {download.isError && <Notice error>{errorMessage(download.error)}</Notice>}
    </section>
    {print && <section><h2>{print.question}</h2><p>Human notes · {print.notes || "None"}</p></section>}
    <Results data={data} entries={entries} />
  </div>;
}

export default function Compare() {
  const [params] = useSearchParams();
  const refs = [params.get("left"), params.get("right")];
  if (params.has("third")) refs.push(params.get("third"));
  const entries = refs.map(parseBriefKey).filter((x): x is BriefRef => !!x);
  if (new Set(entries.map(briefKey)).size !== refs.length) return <MissingPage heading="Select two or three distinct saved briefs" />;
  return <div className="shell library-page decision-page">
    <div className="library-head">
      <div><h1>Compare briefs</h1><p>Market evidence in selection order</p></div>
      <Button asChild><Link to="/library"><ArrowLeft size={16} aria-hidden /> Saved briefs</Link></Button>
    </div>
    <Comparison entries={entries} key={entries.map(briefKey).join("|")} />
  </div>;
}
