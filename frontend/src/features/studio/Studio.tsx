import { useQuery } from "@tanstack/react-query";
import { FilePenLine, LockKeyhole, Undo2 } from "lucide-react";
import { useState } from "react";
import { z } from "zod/mini";
import { Button } from "../../components/ui/button";
import { Notice } from "../../components/ui/feedback";
import { scoutJson } from "../../lib/api";
import { useDraft } from "../../lib/drafts";
import type { Project } from "../projects/api";
import type { MarketBrief } from "../report/contracts";
import { generate } from "./analysis";
import { Lab } from "./Lab";
import { PrivateCopy } from "./PrivateCopy";
import { blank, example, levels, review, sensitive, type DocumentText, type Fields, type Level,
  type Requirement, type Span, type Suggestion } from "./review";
import "../../styles/studio.css";

const vocabulary = z.object({ skills: z.record(z.string(), z.array(z.string())), cities: z.record(z.string(), z.string()) });
const fieldNames: Record<keyof Fields, string> = { title: "Job title", seniority: "Seniority", location: "Location",
  mode: "Work arrangement", pay: "Pay basis and wording" };
const outputNames = { role_brief: "Role brief", intake: "Recruiter intake questions", memo: "Hiring manager memo" };
type Result = ReturnType<typeof review>;
type Props = { item: Project; reports: (MarketBrief | undefined)[] };
type Edit = { before: string; after: string; note: string };

function Highlights({ text, spans }: { text: string; spans: Span[] }) {
  const sorted = [...spans].sort((a, b) => a.start - b.start || a.end - b.end);
  const nodes = [];
  let cursor = 0;
  for (const s of sorted) {
    if (s.start < cursor) continue;
    nodes.push(text.slice(cursor, s.start), <mark title={s.label} key={s.start}
      data-warning={/Uncertain|Negated/.test(s.label)}>{text.slice(s.start, s.end)}</mark>);
    cursor = s.end;
  }
  return <div className="jd-source">{nodes}{text.slice(cursor)}</div>;
}

function Editor({ item, reports }: Props) {
  const [doc, save, clear] = useDraft<DocumentText>("studio:" + item.id, blank);
  const [result, setResult] = useState<Result>();
  const [history, setHistory] = useState<Edit[]>([]);
  const [dismissed, setDismissed] = useState<number[]>([]);
  const [reviewed, setReviewed] = useState(false);
  const [checked, setChecked] = useState<string[]>([]);
  const [extra, setExtra] = useState("");
  const [selected, select] = useState("");
  const [compare, setCompare] = useState(false);
  const [edited, setEdited] = useState(false);
  const vocab = useQuery({ queryKey: ["studio-vocabulary"],
    queryFn: ({ signal }) => scoutJson("/studio/vocabulary", vocabulary, { signal }), staleTime: Infinity });
  const chosen = reports.find(r => r && r.run_id === (selected || reports.find(Boolean)?.run_id));
  const ready = result && reviewed && result.requirements.every(t => t.level !== "Uncertain" && checked.includes(t.skill));
  const outputs = !!(doc.role_brief || doc.intake || doc.memo);
  function invalidate() {
    setCompare(false);
    setEdited(true);
  }
  function load(next: DocumentText, analyze = false) {
    save(next);
    setResult(analyze && vocab.data ? review(next.text, vocab.data) : undefined);
    setChecked([]); setReviewed(false); setCompare(false); setExtra(""); setDismissed([]);
    setEdited(true);
  }
  function accept(s: Suggestion) {
    const after = doc.text.slice(0, s.start) + s.replacement + doc.text.slice(s.end);
    if (after.length > 12000) return;
    setHistory([...history.slice(-19), { before: doc.text, after, note: s.label + " · " + s.reason }]);
    load({ ...doc, text: after }, true);
  }
  function correct(skill: string, level?: Level) {
    if (!result) return;
    setResult({ ...result, requirements: level ? result.requirements.map(t => t.skill === skill ? { ...t, level } : t)
      : result.requirements.filter(t => t.skill !== skill) });
    setChecked(checked.filter(s => s !== skill));
    setReviewed(false); invalidate();
  }
  function add() {
    if (!result || !extra.trim()) return;
    const form = extra.trim().toLowerCase();
    const skill = Object.entries(vocab.data?.skills ?? {}).find(([name, aliases]) =>
      [name, ...aliases].some(a => a.toLowerCase() === form))?.[0] ?? extra.trim();
    if (result.requirements.some(t => t.skill.toLowerCase() === skill.toLowerCase())) return;
    const term: Requirement = { skill, level: "Uncertain", duration: false };
    setResult({ ...result, requirements: [...result.requirements, term] });
    setExtra(""); setReviewed(false); invalidate();
  }
  return <div className="jd-editor">
    <p><LockKeyhole size={14} aria-hidden /> Session only until you save. The studio reviews text in this browser.
      It never sends descriptions to an AI provider or changes a market brief.</p>
    <label className="field">Job description
      <textarea className="control" rows={7} maxLength={12000} value={doc.text} autoComplete="off" spellCheck={false}
        placeholder="Paste a job title, location, requirements and pay wording…"
        onChange={e => load({ ...doc, text: e.target.value })} />
    </label>
    <div className="board-actions">
      <Button variant="primary" disabled={!vocab.data || !doc.text.trim()} onClick={() => load(doc, true)}>Review description</Button>
      <Button onClick={() => {
        if (doc.text && !window.confirm("Replace your current draft with the example?")) return;
        setHistory([]); load({ ...blank, text: example });
      }}>Use example description</Button>
      <Button variant="quiet" disabled={!doc.text && !outputs} onClick={() => {
        if (!window.confirm("Clear the session draft and edit history? Any saved copy will remain.")) return;
        load(blank); clear(); setHistory([]);
      }}>Clear session draft</Button>
      <small>{doc.text.length.toLocaleString("en-US")} / 12,000</small>
    </div>
    {vocab.isError && <Notice error>Vocabulary unavailable. <Button onClick={() => void vocab.refetch()}>Retry</Button></Notice>}
    {sensitive(Object.values(doc).join("\n")) &&
      <Notice>Possible email, phone number or link detected. Remove sensitive details before saving or sharing.</Notice>}
    {history.length > 0 && <div className="jd-editlog">
      <small>Accepted editorial changes</small>
      {history.map((e, i) => <p key={i}>{e.note}</p>)}
      <Button onClick={() => {
        const last = history[history.length - 1];
        if (last.after !== doc.text && !window.confirm("Undo this suggestion and any later manual text edits?")) return;
        setHistory(history.slice(0, -1)); load({ ...doc, text: last.before }, true);
      }}><Undo2 size={15} />Undo last change</Button>
    </div>}
    {result && <>
      <h4>01 · Review the wording</h4>
      <Highlights text={doc.text} spans={result.spans} />
      <small>Highlighted phrases are detected in the original text. Rose marks uncertain or negated skills.
        Correct the fields below or edit the source and review again.</small>
      {result.warnings.map(w => <Notice key={w}>{w}</Notice>)}
      {result.suggestions.filter(s => !dismissed.includes(s.start)).slice(0, 10).map(s =>
        <section className="jd-diff" key={s.start}>
          <small>Editorial · {s.label}</small>
          <p><del>{doc.text.slice(s.start, s.end)}</del> → <ins>{s.replacement || "Remove repeated line"}</ins></p>
          <p>{s.reason}</p>
          <div className="board-actions">
            <Button disabled={doc.text.length - s.end + s.start + s.replacement.length > 12000}
              onClick={() => accept(s)}>Accept change</Button>
            <Button variant="quiet" onClick={() => setDismissed([...dismissed, s.start])}>Reject change</Button>
          </div>
        </section>)}
      {!!dismissed.length && <Button variant="quiet" onClick={() => setDismissed([])}>Show rejected changes</Button>}
      <h4>02 · Confirm the role</h4>
      <div className="jd-fields">{(Object.keys(fieldNames) as (keyof Fields)[]).map(k =>
        <label className="field" key={k}>{fieldNames[k]}<input className="control" value={result.fields[k]}
          maxLength={500} placeholder="Not specified" onChange={e => {
            setResult({ ...result, fields: { ...result.fields, [k]: e.target.value } });
            setReviewed(false); invalidate();
          }} /></label>)}</div>
      <p>Check each term, including anything the parser missed. A correction changes the working brief only.</p>
      {result.requirements.map(t => <div key={t.skill} className="jd-term">
        <strong>{t.skill}{t.duration && " · duration unverified"}
          {result.spans.some(s => s.label.startsWith(t.skill + " · ") && !s.label.endsWith(" · " + t.level))
            && <small>Check original wording above</small>}</strong>
        <select className="control" aria-label={t.skill + " requirement"} value={t.level}
          onChange={e => correct(t.skill, e.target.value as Level)}>
          {levels.map(level => <option key={level}>{level}</option>)}
        </select>
        <label><input type="checkbox" disabled={t.level === "Uncertain"} checked={checked.includes(t.skill)}
          onChange={e => { setChecked(e.target.checked ? [...checked, t.skill] : checked.filter(s => s !== t.skill)); setCompare(false); }} />
          Confirm {t.skill}</label>
        <Button variant="quiet" onClick={() => correct(t.skill)}>Remove {t.skill}</Button>
      </div>)}
      <div className="board-actions">
        <input aria-label="Missing skill" className="control" placeholder="Add a missing skill" maxLength={80}
          value={extra} onChange={e => setExtra(e.target.value)} />
        <Button disabled={!extra.trim()} onClick={add}>Add skill</Button>
      </div>
      <label className="jd-confirm"><input type="checkbox" checked={reviewed}
        onChange={e => { setReviewed(e.target.checked); setCompare(false); }} />
        I checked the role details and resolved any conflicting requirements.</label>
      <h4>03 · Check the market</h4>
      {reports.some(Boolean) ? <label className="field">Attached market
        <select className="control" value={chosen?.run_id ?? ""} onChange={e => { select(e.target.value); setCompare(false); }}>
          {!chosen && <option value="">Choose a market</option>}
          {reports.map((r, i) => r && <option value={r.run_id} key={r.run_id}>
            #{i + 1} · {r.scope.role} · {r.scope.location} · {r.run_notes.as_of_utc.slice(0, 10)}
          </option>)}
        </select></label> : <p>Attach a saved market brief to compare. You can still create working drafts.</p>}
      {!ready && <small>Confirm every requirement and check the role details to continue.</small>}
      <div className="board-actions">
        <Button variant="primary" disabled={!ready || !chosen} onClick={() => setCompare(true)}>Compare requirements</Button>
        <Button disabled={!ready} onClick={() => {
          if (outputs && !window.confirm("Replace all three editable drafts with the current confirmed details?")) return;
          save({ ...doc, ...generate(result.fields, result.requirements) }); setEdited(false);
        }}>{outputs ? "Regenerate drafts" : "Create working drafts"}</Button>
      </div>
      {ready && compare && chosen && <Lab key={chosen.run_id} item={item} brief={chosen} terms={result.requirements} />}
    </>}
    {outputs && <>
      <h4>04 · Working drafts</h4>
      <p>Editable planning notes. Confirm terms with the hiring manager. Nothing is published or sent.</p>
      {edited && <Notice>These drafts are separate from your current review. Recheck them before using.</Notice>}
      {(Object.keys(outputNames) as (keyof typeof outputNames)[]).map(key =>
        <label key={key} className="field">{outputNames[key]}<textarea rows={6} className="control" maxLength={6000}
          value={doc[key]} onChange={e => save({ ...doc, [key]: e.target.value })} /></label>)}
    </>}
    <PrivateCopy id={item.id} doc={doc} restore={next => { setHistory([]); load(next); }} />
  </div>;
}

export function Studio(props: Props) {
  const [open, setOpen] = useState(false);
  const [mounted, mount] = useState(false);
  return <section className="jd-studio" aria-label="Job description studio">
    <button className="jd-open" aria-expanded={open} onClick={() => { mount(true); setOpen(!open); }}>
      <FilePenLine aria-hidden size={24} />
      <span><strong>Job description studio</strong><small>Review requirements · Test one change · Draft recruiter notes</small></span>
      <span>{open ? "Close" : "Open studio"}</span>
    </button>
    {mounted && <div hidden={!open}><Editor {...props} /></div>}
  </section>;
}
