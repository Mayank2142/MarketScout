import { useDraft } from "../../lib/drafts";
import { Link, useSearchParams } from "react-router-dom";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Activity, ArrowDownToLine, BadgeDollarSign, BriefcaseBusiness, ChartNoAxesCombined, ClipboardList, FileJson, FileText } from "lucide-react";
import { lazy, Suspense, useRef } from "react";
import { Button } from "../../components/ui/button";
import { Loading, Notice } from "../../components/ui/feedback";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "../../components/ui/tabs";
import { errorMessage } from "../../lib/api";
import { DuplicateReview } from "./DuplicateReview";
import type { Source } from "../../lib/contracts";
import { int, payLabel, percent } from "../../lib/presentation";
import { BriefQuestions } from "./BriefQuestions";
import { Evidence } from "./Evidence";
import { Findings } from "./Findings";
import { MarketSignals } from "./MarketSignals";
import { RunNotes } from "./RunNotes";
import { briefQuery, downloadBrief } from "./api";
import type { MarketBrief } from "./contracts";
import { MIN_PAY_OBSERVATIONS, payBenchmark } from "./marketData";

const SkillChart = lazy(() => import("./SkillChart"));
const Signals = lazy(() => import("./Signals"));

function Exports({ source, id }: { source: Source; id: string }) {
  const download = useMutation({
    mutationFn: async (format: "md" | "json") => {
      const blob = await downloadBrief(source, id, format);
      const href = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.download = `talent-brief-${id}.${format}`;
      link.href = href;
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.setTimeout(() => URL.revokeObjectURL(href), 10_000);
    },
  });

  return <div className="exports">
    <div className="button-row" aria-label="Download brief">
      <Button disabled={download.isPending} onClick={() => download.mutate("md")}><ArrowDownToLine size={15} aria-hidden="true" /> Markdown</Button>
      <Button disabled={download.isPending} onClick={() => download.mutate("json")}><FileJson size={15} aria-hidden="true" /> JSON</Button>
      <Button asChild><Link to={"/watches?source=" + source + "&run=" + id}>Track market</Link></Button>
    </div>
    {download.isError && <Notice error>{errorMessage(download.error)}</Notice>}
  </div>;
}

function Overview({ report, onInspect }: { report: MarketBrief; onInspect: (id: string) => void }) {
  const disclosure = report.insights.find((item) => item.id === "pay_disclosure");
  const ratio = disclosure?.value;
  const pay = report.recommendations;
  const benchmark = payBenchmark(report);
  const outlook = report.hiring_outlook;
  const band = benchmark.usable ? benchmark.band : null;
  const skills = report.insights.filter((item) => item.id.startsWith("skill_"));
  const titleEvidence = pay.title_finding_id
    ? report.insights.find((item) => item.id === pay.title_finding_id) : null;
  const qualification = outlook.qualification
    ?? `${outlook.assessed ? "" : "Provisional · "}${outlook.confidence} confidence`;

  return <>
    <dl className="metrics">
      <div>
        <dt><BriefcaseBusiness size={18} aria-hidden="true" />Relevant postings</dt>
        <dd className="metric-value">{int.format(report.run_notes.accepted_ads)}</dd>
        <dd className="metric-support">{int.format(report.run_notes.analysed_ads)} postings reviewed</dd>
      </div>
      <div>
        <dt><FileText size={18} aria-hidden="true" />Pay disclosure</dt>
        <dd className="metric-value">{ratio === null || ratio === undefined ? "Unavailable" : percent.format(ratio)}</dd>
        <dd className="metric-support">{disclosure?.support_count ?? 0} verified disclosures</dd>
      </div>
      <div>
        <dt><BadgeDollarSign size={18} aria-hidden="true" />Median annual pay</dt>
        <dd className="metric-value" data-sparse={!benchmark.usable}>
          {benchmark.usable ? payLabel(band?.currency ?? null, benchmark.median?.value ?? null) : "Insufficient sample"}
        </dd>
        <dd className="metric-support">{benchmark.coverageLabel}</dd>
        <dd className="metric-support">{benchmark.directional ? "Directional estimate" : benchmark.usable
          ? benchmark.median?.confidence + " confidence" : MIN_PAY_OBSERVATIONS + " comparable postings needed"}</dd>
      </div>
    </dl>
    <div className="insight-overview">
      <section className="pay-overview" aria-labelledby="pay-title">
        <div className="section-label"><ChartNoAxesCombined size={17} aria-hidden="true" /><h3 id="pay-title">Recommendations</h3></div>
        <p className="suggested-title">Suggested title <strong>{pay.title}</strong></p>
        {titleEvidence
          ? <Button variant="quiet" className="title-evidence" onClick={() => onInspect(titleEvidence.id)}>
            Title evidence · {int.format(titleEvidence.support_count)} of {int.format(titleEvidence.denominator)} postings
          </Button>
          : <p className="title-evidence muted">Uses the approved hiring role.</p>}
        {band && <div>
          <div className="qualifier">{benchmark.directional ? "Directional advertised pay band" : "Advertised annual pay band"} · middle 50%</div>
          <div className="range-values" aria-label="Advertised annual pay range">
            <b>{payLabel(band.currency, band.low)}</b><span aria-hidden="true">–</span><b>{payLabel(band.currency, band.high)}</b>
          </div>
          <div className="pay-range-track" aria-hidden="true" />
          <p className="muted">{band.observations} comparable advertised pay observations</p>
        </div>}
        <p className="salary-note">{pay.salary_note}</p>
        {(pay.version === "v2" || pay.skills_note) && <div className="recommended-skills">
          <span className="qualifier">Requested skills to lead with</span>
          {pay.skills.length ? <ul>{pay.skills.map((skill, index) => {
            const evidenceId = pay.skill_finding_ids?.[index];
            const support = report.insights.find(item => item.id === evidenceId)?.support_count;
            return <li key={skill}>{evidenceId
              ? <button type="button" aria-label={`View ${skill} request evidence`} onClick={() => onInspect(evidenceId)}>{skill}{support !== undefined && ` · ${support} ${support === 1 ? "posting" : "postings"}`}</button>
              : skill}</li>;
          })}</ul> : <p className="muted">{pay.skills_note ?? "No explicit skill requests were verified in the available snippets."}</p>}
          {pay.skills.length > 0 && pay.skills_note && <p className="muted">{pay.skills_note}</p>}
        </div>}
      </section>
      <section className="outlook-overview" aria-labelledby="outlook-title">
        <div className="section-label"><Activity size={17} aria-hidden="true" /><h3 id="outlook-title">Hiring outlook</h3></div>
        <div className="outlook-value">{outlook.label}</div>
        <p>{outlook.reason}</p>
        <span className="confidence">{qualification}</span>
        {skills.length > 0 && <div className="top-skills">
          <h4>Most cited skills</h4>
          <Suspense fallback={<Loading label="Loading skills chart…" />}><SkillChart skills={skills} /></Suspense>
        </div>}
      </section>
    </div>
  </>;
}

function BriefBody({ report, source }: { report: MarketBrief; source: Source }) {
  const [params, setParams] = useSearchParams();
  const target = report.insights.find(f => f.id === params.get("finding"));
  const cited = params.get("digest");
  const posting = params.get("posting");
  const [tab, saveTab] = useDraft("tab:" + source + report.run_id, "findings");
  const [saved, saveFinding] = useDraft("finding:" + source + report.run_id, report.insights[0]?.id ?? "");
  const active = target ? "evidence" : tab;
  const selected = target?.id ?? saved;
  function setActive(value: string) {
    if (target) setParams({}, { replace: true, preventScrollReset: true });
    saveTab(value);
  }
  function setSelected(value: string) {
    setActive("evidence");
    saveFinding(value);
  }
  const evidenceSelect = useRef<HTMLSelectElement>(null);
  const inspect = (id: string) => {
    setSelected(id);
    setActive("evidence");
    window.requestAnimationFrame(() => evidenceSelect.current?.focus());
  };

  if (cited && (target?.reference?.content_digest !== cited || (posting && !target.posting_ids.includes(posting)))) {
    return <Notice error>This citation changed or is unavailable. Return to the project and ask again.</Notice>;
  }
  return <article className="surface report">
    <div className="report-summary">
      <div>
        <h2>Brief overview</h2>
        <p>{report.summary}</p>
        {report.run_notes.source_attribution && <p className="brief-source">
          Source <a href={report.run_notes.source_attribution.url} target="_blank" rel="noopener noreferrer">{report.run_notes.source_attribution.label}</a>
        </p>}
      </div>
      <Exports id={report.run_id} source={source} />
    </div>
    {report.run_notes.archive_notice && <p className="zero-note">{report.run_notes.archive_notice}</p>}
    {report.run_notes.revision && <div className="zero-note">
      <strong>Verified revision {report.run_notes.revision.number}</strong>
      <p>Pay and skills rechecked on {report.run_notes.revision.verified_utc.slice(0, 10)} UTC
        {" "}from revision {report.run_notes.revision.parent}. The original postings are unchanged.</p>
      <a href={window.location.href}>Reload latest brief</a>
    </div>}
    <Overview report={report} onInspect={inspect} />
    {source === "live" && report.run_notes.counts.pairs_for_review > 0 &&
      <DuplicateReview id={report.run_id} count={report.run_notes.counts.pairs_for_review} />}
    <MarketSignals findings={report.insights} onInspect={inspect} />
    <BriefQuestions report={report} source={source} onInspect={inspect} />
    <Tabs value={active} onValueChange={setActive}>
      <TabsList aria-label="Brief data">
        <TabsTrigger value="findings">Findings</TabsTrigger>
        <TabsTrigger value="evidence">Evidence</TabsTrigger>
        <TabsTrigger value="notes">Run notes</TabsTrigger>
        <TabsTrigger value="signals">Signal lab</TabsTrigger>
      </TabsList>
      <TabsContent value="findings">
        <Findings findings={report.insights} onInspect={inspect} />
      </TabsContent>
      <TabsContent value="evidence">
        <Evidence source={source} id={report.run_id} findings={report.insights} selected={selected} posting={target && cited ? posting : null}
          onSelect={setSelected} selectRef={evidenceSelect} />
      </TabsContent>
      <TabsContent value="notes"><RunNotes notes={report.run_notes} currency={report.scope.currency} /></TabsContent>
      <TabsContent value="signals">
        <Suspense fallback={<Loading label="Opening signal lab…" />}>
          <Signals source={source} id={report.run_id} key={report.run_id} />
        </Suspense>
      </TabsContent>
    </Tabs>
  </article>;
}

export default function Report({ source, id }: { source: Source; id: string }) {
  const query = useQuery(briefQuery(source, id));
  if (query.isPending) return <Loading label="Opening saved brief…" />;
  if (query.isError) return <Notice error>{errorMessage(query.error)} <Button variant="quiet" onClick={() => void query.refetch()}>Retry</Button></Notice>;
  return <>
    {query.data.status === "partial" && <Notice>Partial result. Some retrieval or review steps were incomplete.</Notice>}
    {query.data.run_notes.accepted_ads === 0 && <div className="zero-note">
      <ClipboardList size={17} aria-hidden="true" /> The completed search found no relevant postings in its observed sample.
    </div>}
    <BriefBody key={query.data.run_notes.revision?.number ?? 0} report={query.data} source={source} />
  </>;
}
