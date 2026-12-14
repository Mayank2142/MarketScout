import { useDraft } from "../../lib/drafts";
import { useMutation, useQuery } from "@tanstack/react-query";
import { ArrowRight, Database, Globe2, LoaderCircle } from "lucide-react";
import { useRef, useState } from "react";
import { useForm } from "react-hook-form";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { z } from "zod/mini";
import { Button } from "../../components/ui/button";
import { Notice } from "../../components/ui/feedback";
import { ApiError, errorMessage, runPath, providerLabel, settingsQuery, startRun } from "../../lib/api";
import { offlineTests, workspaceSource, type Source } from "../../lib/contracts";
import { IndiaRoles } from "./IndiaRoles";
import { Discovery } from "./Discovery";

type SearchFields = { request: string; reviewSearchPlan: boolean };
type Draft = SearchFields & { id: string; source: Source };
const requestSchema = z.string().check(z.trim(), z.minLength(1, "Enter a hiring request."), z.maxLength(4000, "Use 4,000 characters or fewer."));

const examples = [
  { label: "Data Analyst · Austin", request: "Data Analyst, Austin, Texas" },
  { label: "Engineer · Texas", request: "Engineer, Texas" },
];

export function SearchForm() {
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const [saved, save, clear] = useDraft("search", { request: "", reviewSearchPlan: false, edited: false });
  const [replacement, replace] = useState("");
  const draft = useRef<Draft>(null);
  const submitting = useRef(false);
  const source = workspaceSource(params.get("source"));
  const settings = useQuery({ ...settingsQuery, enabled: source === "live" });
  const {
    register, setValue, setFocus, setError, clearErrors, handleSubmit, formState: { errors },
  } = useForm<SearchFields>({
    defaultValues: { request: saved.request, reviewSearchPlan: params.get("review") === "1" || saved.reviewSearchPlan },
  });
  const mutation = useMutation({
    mutationFn: ({ source, id, request, reviewSearchPlan }: Draft) => startRun(source, id, request, reviewSearchPlan),
    onSuccess: ({ run_id }, { source }) => { clear(); navigate(runPath(source, run_id)); },
    onSettled: () => { submitting.current = false; },
  });
  const chooseSource = (selected: Source) => {
    setParams(selected === "live" ? { source: selected } : {}, { replace: true, preventScrollReset: true });
    mutation.reset();
  };
  const request = register("request");
  const fillRequest = (value: string, confirmed = false) => {
    if (!confirmed && saved.edited && saved.request.trim() && saved.request !== value) {
      replace(value);
      return;
    }
    replace("");
    save({ ...saved, request: value, edited: false });
    mutation.reset();
    clearErrors("request");
    setValue("request", value);
    setFocus("request");
  };
  const liveUnavailable = source === "live" && settings.data?.live_configured === false;
  const unknownSubmission = mutation.error instanceof ApiError && mutation.error.status === 0;
  const retryDraft = mutation.variables;

  return <section className="search-panel" aria-labelledby="search-title" id="search">
    <div className="search-intro">
      <div className="search-icon" aria-hidden="true"><Database size={21} strokeWidth={1.6} /></div>
      <h2 id="search-title">Start a search</h2>
      <p>{source === "fixture"
        ? "Try Senior Data Analyst, Austin, Texas, remote only, past 14 days."
        : "Include the role and location. Add seniority or a time window if it matters."}</p>
    </div>
    <form className="intake-form" noValidate onSubmit={handleSubmit((values) => {
      if (submitting.current) return;
      const parsed = requestSchema.safeParse(values.request);
      if (!parsed.success) {
        setError("request", { message: parsed.error.issues[0].message }, { shouldFocus: true });
        return;
      }
      const previous = draft.current;
      const active = previous?.source === source && previous.request === parsed.data &&
        previous.reviewSearchPlan === values.reviewSearchPlan
        ? previous
        : { id: crypto.randomUUID(), source, request: parsed.data, reviewSearchPlan: values.reviewSearchPlan };
      draft.current = active;
      submitting.current = true;
      mutation.mutate(active);
    })}>
      <div className="field">
        <label htmlFor="hiring-request">Hiring request</label>
        <textarea className="control request-field" id="hiring-request" rows={2}
          maxLength={4000} placeholder="e.g. Data Analyst, Austin, Texas"
          disabled={mutation.isPending}
          aria-invalid={Boolean(errors.request)}
          aria-describedby={errors.request ? "request-error" : undefined}
          {...request}
          onChange={(event) => {
            clearErrors("request");
            replace("");
            save({ ...saved, request: event.target.value, edited: true });
            request.onChange(event);
          }}
          onKeyDown={(event) => {
            if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) {
              event.preventDefault();
              event.currentTarget.form?.requestSubmit();
            }
          }} />
        {errors.request && <span id="request-error" className="field-error" role="alert">{errors.request.message}</span>}
      </div>
      {replacement && <div className="replace-request" role="group" aria-label="Review replacement">
        <p role="status">Replace your edited request with “{replacement}”?</p>
        <Button disabled={mutation.isPending} onClick={() => fillRequest(replacement, true)}>Replace request</Button>
        <Button onClick={() => replace("")}>Keep my text</Button>
      </div>}
      <IndiaRoles disabled={mutation.isPending} onSelect={fillRequest} />
      {source === "live" && <Discovery disabled={mutation.isPending} onConfirm={text => {
        fillRequest(text, true);
        setValue("reviewSearchPlan", true);
        save({ request: text, reviewSearchPlan: true, edited: false });
      }} />}
      {source === "fixture" && <div className="examples">
        <span>Try an example</span>
        {examples.map((item) => <button key={item.request} className="example-button" type="button"
          disabled={mutation.isPending} onClick={() => fillRequest(item.request)}>{item.label}</button>)}
      </div>}
      <label className="checkbox-row">
        <input type="checkbox" disabled={mutation.isPending} {...register("reviewSearchPlan", { onChange: e => save({ ...saved, reviewSearchPlan: e.target.checked }) })} />
        Review search plan before fetching jobs
      </label>
      <div className="intake-actions">
        <fieldset className="sources" disabled={mutation.isPending}>
          <legend>Data source</legend>
          <div className="source-options">
            {offlineTests && <label className="source-option">
              <input type="radio" className="sr-only" name="source" value="fixture"
                checked={source === "fixture"} onChange={() => chooseSource("fixture")} />
              <Database size={15} aria-hidden="true" /> Synthetic fixture
            </label>}
            <label className="source-option">
              <input type="radio" className="sr-only" name="source" value="live"
                checked={source === "live"} onChange={() => chooseSource("live")} />
              <Globe2 size={15} aria-hidden="true" /> {offlineTests ? "Live providers" : "Adzuna"}
            </label>
          </div>
        </fieldset>
        <Button type="submit" variant="primary" className="start-button" disabled={mutation.isPending || liveUnavailable}>
          {mutation.isPending ? "Starting search…" : "Start search"}
          {mutation.isPending
            ? <LoaderCircle className="spinner" size={17} aria-hidden="true" />
            : <ArrowRight size={18} aria-hidden="true" />}
        </Button>
      </div>
      {source === "live" && !liveUnavailable && settings.data?.execution_mode && (
        <p className="muted" role="status">
          {settings.data.model_review
            ? (settings.data.execution_mode === "assessment" ? "Assessment · " : "") +
              providerLabel(settings.data.model_provider) + " selects Adzuna searches and reviews posting snippets."
            : "Local analysis · Adzuna supplies live jobs. Local rules select searches and review postings."}
        </p>
      )}
      {liveUnavailable && <Notice>{settings.data?.setup_error ?? errorMessage("live_unavailable")}</Notice>}
      {mutation.isError && <Notice error>
        {errorMessage(mutation.error)}
        {unknownSubmission && retryDraft && <Link className="text-link" to={runPath(retryDraft.source, retryDraft.id)}>
          Check run status
        </Link>}
      </Notice>}
    </form>
  </section>;
}
