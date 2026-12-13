import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, ChevronRight, CircleCheck, Copy, Database, Globe2, RotateCcw } from "lucide-react";
import { lazy, Suspense, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { MissingPage } from "../components/RouteError";
import { Button } from "../components/ui/button";
import { Loading, Notice } from "../components/ui/feedback";
import { Clarification } from "../features/run/Clarification";
import { ActiveRun, RunActivity } from "../features/run/RunActivity";
import { SearchPlanReview } from "../features/run/SearchPlanReview";
import { runActions, runQuery } from "../features/run/api";
import type { PlanDecision, RunSnapshot } from "../features/run/contracts";
import { errorMessage } from "../lib/api";
import { normalizeRunId, sourceSchema, type Source } from "../lib/contracts";
import "@fontsource-variable/geist-mono/wght.css";
import "../styles/report.css";

const Report = lazy(() => import("../features/report/Report"));
type Action = { kind: "recover" } | { kind: "cancel"; interrupt: string } |
  { kind: "resume"; interrupt: string; answers: Record<string, string> } |
  { kind: "resume"; interrupt: string; plan: PlanDecision };

function RunId({ id }: { id: string }) {
  const [message, setMessage] = useState("");
  return <div className="run-id">
    <span className="run-id-label">Run ID</span>
    <code>{id}</code>
    <button className="icon-button" aria-label="Copy run ID" type="button" onClick={async () => {
      try {
        await navigator.clipboard.writeText(id);
        setMessage("Copied");
      } catch {
        setMessage("Select the run ID to copy it.");
      }
    }}><Copy size={15} aria-hidden="true" /></button>
    <span aria-live="polite" className="copy-result">{message}</span>
  </div>;
}

function Recovery({ accepted, readOnly, busy, onRecover }: {
  accepted: boolean; readOnly: boolean; busy: boolean; onRecover: () => void;
}) {
  return <section className="surface blank-state">
    <h2>Interrupted run</h2>
    <p>{accepted ? "Your action was saved and is waiting to continue." : "Continue the run from its saved checkpoint."}</p>
    <Button variant="primary" onClick={onRecover} disabled={busy || readOnly}>
      Recover run <RotateCcw size={16} aria-hidden="true" />
    </Button>
  </section>;
}

function Inactive({ run }: { run: RunSnapshot }) {
  if (run.status === "waiting_input") return null;
  if (run.status === "cancelled") return <section className="surface blank-state">
    <h2>Run cancelled</h2>
    <p>The run is saved. Start a new search to create a brief.</p>
    <Button asChild><Link to="/"><ArrowLeft size={16} aria-hidden="true" /> New search</Link></Button>
  </section>;
  if (run.status === "needs_input") return <section className="surface blank-state">
    <h2>More detail needed</h2>
    <p>Start a new search with the specific role and location.</p>
    <ul>{run.unresolved_questions.map((item) => <li key={item}>{item}</li>)}</ul>
    <Button asChild><Link to="/">New search</Link></Button>
  </section>;
  if (run.status === "failed") return <section className="surface blank-state">
    <h2>Search stopped</h2>
    <Notice error>{errorMessage(run.error_code || "brief_not_available")}</Notice>
    <Button asChild><Link to="/">New search</Link></Button>
  </section>;
  return <section className="surface blank-state"><h2>No brief saved</h2><p>Start a new search to generate a report.</p></section>;
}

function RunDetail({ source, id }: { source: Source; id: string }) {
  const client = useQueryClient();
  const query = useQuery(runQuery(source, id));
  const stop = useMutation({
    mutationFn: () => runActions.stop(source, id),
    onSettled: () => client.invalidateQueries({ queryKey: runQuery(source, id).queryKey }),
  });
  const submitted = useRef(false);
  const mutation = useMutation({
    mutationFn: (action: Action) => {
      if (action.kind === "recover") return runActions.recover(source, id);
      if (action.kind === "cancel") return runActions.cancel(source, id, action.interrupt);
      if ("plan" in action) return runActions.reviewPlan(source, id, action.interrupt, action.plan);
      return runActions.resume(source, id, action.interrupt, action.answers);
    },
    onSuccess: (_, action) => {
      client.setQueryData(runQuery(source, id).queryKey, (old) => old && ({
        ...old, activity: { ...old.activity, active: true, operation: action.kind, error_code: null },
      }));
    },
    onSettled: async () => {
      await client.invalidateQueries({ queryKey: runQuery(source, id).queryKey });
      submitted.current = false;
    },
  });
  const act = (action: Action) => {
    if (submitted.current) return;
    submitted.current = true;
    mutation.mutate(action);
  };

  const view = query.isError ? undefined : query.data;
  const run = view?.run;
  const isActive = view?.activity.active ?? false;
  const recoverable = !isActive && !view?.activity.uncertain_calls &&
    Boolean(view?.activity.recoverable || run?.status === "running");
  const isReport = Boolean(run?.brief_available && !isActive);
  const interrupt = run?.interrupt_id;
  const scope = run?.scope;
  const busy = isActive || mutation.isPending;
  const heading = isReport ? scope?.role ?? "Market brief"
    : run?.status === "waiting_input" ? "Search setup" : "Market search";

  return <div className="shell run-page">
    <div className="run-heading">
      <div className="run-heading-top">
        <div className="breadcrumbs">
          <Link to="/">Workspace</Link><ChevronRight size={14} aria-hidden="true" />
          <span>{isReport ? "Market brief" : "Run"}</span>
        </div>
        <Link to={source === "live" ? "/?source=live" : "/"} className="new-search"><ArrowLeft size={15} aria-hidden="true" /> New search</Link>
      </div>
      <div className="run-title-line">
        <div>
          {isReport && <p className="eyebrow">Market brief</p>}
          <h1>{heading}</h1>
          {scope && <p className="run-location">{scope.location}{scope.seniority ? ` · ${scope.seniority}` : ""}{scope.work_mode ? ` · ${scope.work_mode}` : ""}</p>}
        </div>
        <div className="run-tags">
          <span className="source-tag">
            {source === "fixture" ? <Database size={15} aria-hidden="true" /> : <Globe2 size={15} aria-hidden="true" />}
            {source === "fixture" ? "Synthetic fixture" : "Live providers"}
          </span>
          {isReport && run?.status === "complete" && <span className="status-tag"><CircleCheck size={15} aria-hidden="true" /> Complete</span>}
          {isReport && run?.status === "partial" && <span className="status-tag status-partial">Partial result</span>}
        </div>
      </div>
      <RunId id={id} />
    </div>
    {query.isPending && <Loading label="Opening run…" />}
    {query.isError && <Notice error>
      {errorMessage(query.error)}
      <Button variant="quiet" onClick={() => void query.refetch()}>Retry</Button>
    </Notice>}
    {mutation.error && <Notice error>{errorMessage(mutation.error)}</Notice>}
    {view?.activity.error_code && <Notice error>{errorMessage(view.activity.error_code)}</Notice>}
    {view?.read_only && <div className="read-only-note"><Notice>Live providers are currently unavailable. Saved run details can still be viewed.</Notice></div>}
    {isActive && view && <ActiveRun activity={view.activity} />}
    {isActive && view?.activity.state !== "cancelling" && <Button disabled={stop.isPending}
      onClick={() => stop.mutate()}>Stop this search</Button>}
    {stop.error && isActive && <Notice error>{errorMessage(stop.error)}</Notice>}
    {!!view?.activity.uncertain_calls && <Notice error>Provider outcome unknown. Reserved attempts remain charged.
      Check the provider history before starting another search.</Notice>}
    {recoverable && <Recovery accepted={Boolean(view?.activity.recoverable)} readOnly={Boolean(view?.read_only)}
      busy={busy} onRecover={() => act({ kind: "recover" })} />}
    {!isActive && !recoverable && run?.status === "waiting_input" && interrupt && (
      run.pending_plan ? <SearchPlanReview key={interrupt} draftKey={run.run_id + interrupt} plan={run.pending_plan}
        busy={busy || Boolean(view?.read_only)} onDecision={(plan) => act({ kind: "resume", interrupt, plan })}
        onCancel={() => act({ kind: "cancel", interrupt })} />
        : <Clarification key={interrupt} run={run} busy={busy || Boolean(view?.read_only)}
          onResume={(answers) => act({ kind: "resume", interrupt, answers })}
          onCancel={() => act({ kind: "cancel", interrupt })} />
    )}
    {isReport && <Suspense fallback={<Loading label="Loading market brief…" />}><Report source={source} id={id} /></Suspense>}
    {!busy && run && !isReport && !recoverable && <Inactive run={run} />}
    {view && <RunActivity activity={view.activity} />}
  </div>;
}

export default function RunPage() {
  const { source, id } = useParams();
  const mode = sourceSchema.safeParse(source);
  const run = normalizeRunId(id ?? "");
  if (!mode.success || !run) return <MissingPage heading="Invalid run link" />;
  return <RunDetail key={`${mode.data}:${run}`} source={mode.data} id={run} />;
}
