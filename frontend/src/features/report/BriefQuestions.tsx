import { useDraft } from "../../lib/drafts";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Activity, ArrowRight, ArrowUpRight, BadgeDollarSign, ListChecks } from "lucide-react";
import { useId, useRef, useState, type FormEvent } from "react";
import { Button } from "../../components/ui/button";
import { Loading, Notice } from "../../components/ui/feedback";
import { providerLabel, settingsQuery, ApiError, errorMessage } from "../../lib/api";
import type { Source } from "../../lib/contracts";
import { int } from "../../lib/presentation";
import { askBrief } from "./api";
import type { Finding, MarketBrief } from "./contracts";
import { MIN_PAY_OBSERVATIONS, payBenchmark } from "./marketData";

const questions = [
  { id: "observed_postings", label: "How much demand was observed?", Icon: Activity, empty: "This brief has no saved posting count." },
  { id: "pay_median", label: "What was the typical advertised pay?", Icon: BadgeDollarSign, empty: "This brief has no saved median pay finding." },
  { id: "skill_1", label: "Which skill was cited most?", Icon: ListChecks, empty: "This brief has no verified skill mentions." },
] as const;

const fallbackMessages = {
  unavailable: "AI selection is unavailable or disabled. Showing results from the saved brief.",
  busy: "Another AI question is in progress. Showing results from the saved brief.",
  limit: "The AI question limit was reached. Questions can still use the saved brief.",
};
const payDistribution = new Set(["pay_median", "pay_q1", "pay_q3"]);

function AnswerFinding({ finding, multiple, directional, onInspect }: {
  finding: Finding; multiple: boolean; directional: boolean; onInspect: (id: string) => void;
}) {
  const action = finding.posting_ids.length ? "View supporting postings" : "View finding details";
  return <div className="brief-answer-body">
    <p className="brief-answer-statement">{finding.statement}</p>
    <p className="brief-answer-support">
      {int.format(finding.support_count)} of {int.format(finding.denominator)} eligible postings · {finding.confidence} confidence
      {directional && " · Directional estimate"}
    </p>
    <p className="brief-answer-note">{finding.window}</p>
    {finding.caveat && <p className="brief-answer-note">{finding.caveat}</p>}
    <Button className="brief-answer-link" variant="quiet" onClick={() => onInspect(finding.id)}
      aria-label={multiple ? `${action} for ${finding.statement}` : undefined}>
      {action} <ArrowUpRight size={16} aria-hidden="true" />
    </Button>
  </div>;
}

export function BriefQuestions({ report, source, onInspect }: {
  report: MarketBrief; source: Source; onInspect: (id: string) => void;
}) {
  const settings = useQuery({ ...settingsQuery, enabled: source === "live" });
  const provider = providerLabel(settings.data?.model_provider);
  const title = useId();
  const input = useId();
  const submitted = useRef(false);
  const [preset, setPreset] = useState<(typeof questions)[number] | null>(questions[0]);
  const [draft, setDraft] = useDraft("question:" + source + report.run_id, "");
  const [useAi, setUseAi] = useState(false);
  const canUseAi = source === "live" && !report.run_notes.fixture;
  const request = useMutation({
    mutationFn: ({ question, assisted }: { question: string; assisted: boolean }) => askBrief(source, report.run_id, question, assisted),
    gcTime: 0,
    onSettled: () => { submitted.current = false; },
  });
  const submitQuestion = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const question = draft.trim();
    if (!question || submitted.current) return;
    submitted.current = true;
    setPreset(null);
    request.mutate({ question, assisted: canUseAi && useAi });
  };
  const result = preset ? undefined : request.data;
  const findingIds = preset ? [preset.id] : result?.finding_ids ?? [];
  const pay = payBenchmark(report);
  const answers = findingIds.flatMap((id) => {
    if (!pay.usable && payDistribution.has(id)) return [];
    return report.insights.find((item) => item.id === id) ?? [];
  });
  const empty = preset?.id === "pay_median" && !pay.usable
    ? `${pay.coverageLabel}. An annual benchmark requires at least ${MIN_PAY_OBSERVATIONS} comparable postings.`
    : preset?.empty ?? "The saved brief has insufficient evidence to answer this question.";
  const error = request.error instanceof ApiError && request.error.code === "timeout"
    ? "The question took too long. Try again or choose a suggested question." : errorMessage(request.error);

  return <section className="brief-questions" aria-labelledby={title}>
    <div>
      <h3 id={title}>Ask this brief</h3>
      <div className="brief-question-list" role="group" aria-label="Questions about the saved brief">
        {questions.map((item) => <Button className="brief-question" key={item.id} variant="quiet"
          aria-pressed={preset?.id === item.id} onClick={() => setPreset(item)}>
          <item.Icon size={17} aria-hidden="true" /> {item.label}
        </Button>)}
      </div>
      <form className="brief-question-form" onSubmit={submitQuestion}>
        <label htmlFor={input}>Your question</label>
        <div className="brief-question-input">
          <input id={input} type="text" autoComplete="off" required maxLength={700} value={draft}
            placeholder="e.g. How many postings disclosed pay?" onChange={(event) => setDraft(event.target.value)} />
          <Button type="submit" className="brief-question-submit" disabled={request.isPending || !draft.trim()}>
            Ask <ArrowRight size={15} aria-hidden="true" />
          </Button>
        </div>
        {canUseAi && <label className="brief-ai-toggle">
          <input type="checkbox" checked={useAi} onChange={(event) => setUseAi(event.target.checked)} />
          <span>Let {provider} find relevant evidence. Sends your question and saved findings to {provider}.</span>
        </label>}
      </form>
    </div>
    <div className="brief-answer" aria-busy={!preset && request.isPending}>
      {!preset && request.variables && <p className="brief-asked">{request.variables.question}</p>}
      {!preset && request.isPending && <Loading label="Checking the saved brief…" />}
      {!preset && request.isError && <Notice error>{error}</Notice>}
      {(preset || result) && <>
        <div className="brief-answer-meta" role="status" aria-atomic="true">
          <p>{result?.mode === "ai" ? "AI-selected evidence" : "From the saved brief"}
            {answers.length > 0 && <span className="sr-only">{answers.length === 1
              ? `. ${answers[0].statement}` : `. ${answers.length} findings.`}</span>}
          </p>
          {result?.fallback && <p>{fallbackMessages[result.fallback]}</p>}
          {!answers.length && <p className="brief-answer-statement">
            {empty}
          </p>}
        </div>
        {answers.map((finding) => <AnswerFinding key={finding.id} finding={finding} multiple={answers.length > 1}
          directional={pay.directional && payDistribution.has(finding.id)} onInspect={onInspect} />)}
      </>}
    </div>
  </section>;
}
