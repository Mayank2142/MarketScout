import { useDraft } from "../../lib/drafts";
import { ArrowRight, CircleHelp } from "lucide-react";
import { useForm } from "react-hook-form";
import { Button } from "../../components/ui/button";
import type { RunSnapshot } from "./contracts";

export function Clarification({ run, busy, onResume, onCancel }: {
  run: RunSnapshot;
  busy: boolean;
  onResume: (answers: Record<string, string>) => void;
  onCancel: () => void;
}) {
  const [saved, save] = useDraft("answers:" + run.run_id + run.interrupt_id, run.pending_questions.map(() => ""));
  const { register, handleSubmit, formState: { errors } } = useForm<{ answers: string[] }>({
    defaultValues: { answers: saved },
  });

  return <section className="surface state-panel" aria-labelledby="clarify-title">
    <div className="state-intro">
      <div className="search-icon"><CircleHelp size={21} aria-hidden="true" /></div>
      <h2 id="clarify-title">Clarify your request</h2>
      <p>The search begins after you answer these questions.</p>
    </div>
    <form className="stack" noValidate onSubmit={handleSubmit(({ answers }) => onResume(Object.fromEntries(
      run.pending_questions.map(({ id }, index) => [id, answers[index].trim()]),
    )))}>
      {run.pending_questions.map(({ id, text }, index) => {
        const error = errors.answers?.[index];
        return <div key={id} className="field">
          <label htmlFor={`question-${index}`}>{text}</label>
          <input id={`question-${index}`} className="control" maxLength={1000}
            aria-invalid={Boolean(error)} aria-describedby={error ? `question-error-${index}` : undefined}
            disabled={busy} {...register(`answers.${index}`, {
              onChange: e => save(saved.map((value, i) => i === index ? e.target.value : value)),
              validate: (value) => Boolean(value.trim()) || "Enter an answer.",
            })} />
          {error && <span className="field-error" id={`question-error-${index}`}>{error.message}</span>}
        </div>;
      })}
      <div className="button-row">
        <Button variant="primary" type="submit" disabled={busy}>Resume search <ArrowRight size={17} aria-hidden="true" /></Button>
        <Button disabled={busy} onClick={onCancel}>Cancel run</Button>
      </div>
    </form>
  </section>;
}
