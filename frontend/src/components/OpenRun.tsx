import { ArrowUpRight, FolderOpen } from "lucide-react";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { useNavigate } from "react-router-dom";
import { runPath } from "../lib/api";
import { normalizeRunId, offlineTests, type Source } from "../lib/contracts";
import { Button } from "./ui/button";
import { Dialog, DialogContent, DialogDescription, DialogTitle, DialogTrigger } from "./ui/dialog";

type OpenFields = { id: string; source: Source };

export function OpenRun({ source }: { source: Source }) {
  const [open, setOpen] = useState(false);
  const navigate = useNavigate();
  const { register, handleSubmit, setError, reset, formState: { errors } } = useForm<OpenFields>({
    defaultValues: { source, id: "" },
  });

  return (
    <Dialog open={open} onOpenChange={(next) => {
      if (next) reset({ source, id: "" });
      setOpen(next);
    }}>
      <DialogTrigger asChild>
        <Button className="open-run-trigger" aria-label="Open saved run">
          <FolderOpen size={16} aria-hidden="true" />
          <span>Open saved run</span>
        </Button>
      </DialogTrigger>
      <DialogContent>
        <DialogTitle className="dialog-title">Open a saved run</DialogTitle>
        <DialogDescription className="muted dialog-description">
          Enter the run ID and the data source used for the search.
        </DialogDescription>
        <form className="stack" onSubmit={handleSubmit(({ id, source: selected }) => {
          const value = normalizeRunId(id);
          if (!value) {
            setError("id", { message: "Enter a valid run ID." }, { shouldFocus: true });
            return;
          }
          setOpen(false);
          navigate(runPath(selected, value));
        })}>
          <div className="field">
            <label htmlFor="saved-run-id">Run ID</label>
            <input className="control mono" id="saved-run-id" autoComplete="off"
              maxLength={64} spellCheck={false} aria-invalid={Boolean(errors.id)}
              aria-describedby={errors.id ? "saved-run-error" : undefined} {...register("id")} />
            {errors.id && <span id="saved-run-error" className="field-error">{errors.id.message}</span>}
          </div>
          <label className="field" htmlFor="saved-run-source">
            <span>Data source</span>
            <select className="control" id="saved-run-source" {...register("source")}>
              {offlineTests && <option value="fixture">Synthetic fixture</option>}
              <option value="live">Live providers</option>
            </select>
          </label>
          <Button variant="primary" type="submit">Open run <ArrowUpRight size={17} aria-hidden="true" /></Button>
        </form>
      </DialogContent>
    </Dialog>
  );
}
