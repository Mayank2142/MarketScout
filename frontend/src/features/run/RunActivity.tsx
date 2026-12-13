import { ChevronDown, FileText, ListChecks, Radio, ScanSearch, type LucideIcon } from "lucide-react";
import { MotionConfig, motion } from "motion/react";
import type { RunView } from "./contracts";
import { int, progressLabel } from "../../lib/presentation";

const steps: { label: string; Icon: LucideIcon; stages: string[] }[] = [
  { label: "Scope", Icon: ScanSearch, stages: ["intake", "prepare_questions", "clarify_interrupt", "waiting_input", "merge_answers", "resume", "prepare_search_plan", "search_plan_interrupt", "apply_search_plan"] },
  { label: "Collect evidence", Icon: ListChecks, stages: ["plan_search", "prepare_search", "select_search", "fetch_page", "review_postings", "review_batch", "advance_search", "broaden_search"] },
  { label: "Build brief", Icon: FileText, stages: ["ready_for_analysis", "save_market_brief", "brief_saved"] },
];

export function ActiveRun({ activity }: { activity: RunView["activity"] }) {
  const event = activity.events.at(-1);
  const progress = event && progressLabel(event);
  const current = steps.findIndex(({ stages }) => event && stages.includes(event.stage));
  const title = activity.state === "queued" ? "Waiting in queue"
    : activity.state === "cancelling" || activity.operation === "cancel" ? "Cancelling run"
    : activity.operation === "recover" ? "Recovering run" : "Search in progress";

  return <MotionConfig reducedMotion="user" transition={{ duration: 0.25, ease: "easeOut" }}>
    <motion.section className="progress-panel" initial={{ opacity: 0.85 }} animate={{ opacity: 1 }}
      aria-labelledby="progress-title">
      <div className="activity-icon"><Radio size={22} aria-hidden="true" /></div>
      <div className="progress-copy">
        <h2 id="progress-title">{title}</h2>
        <p role="status" className="muted">{progress || "Preparing the run…"}</p>
        {activity.operation !== "cancel" && <ol className="run-stages" aria-label="Search stages">
          {steps.map(({ label, Icon }, index) => <li key={label} className="run-stage"
            aria-current={index === current ? "step" : undefined} data-state={index < current ? "passed" : undefined}>
            <Icon size={15} aria-hidden="true" /><span>{label}</span>
          </li>)}
        </ol>}
        <ul className="progress-counts">
          <li><b>{int.format(event?.pages ?? 0)}</b> pages</li>
          <li><b>{int.format(event?.reviewed_ads ?? 0)}</b> reviewed</li>
          <li><b>{int.format(event?.accepted_ads ?? 0)}</b> relevant</li>
        </ul>
      </div>
    </motion.section>
  </MotionConfig>;
}

export function RunActivity({ activity }: { activity: RunView["activity"] }) {
  if (!activity.events.length) return null;
  return <details className="run-activity">
    <summary>Run activity <ChevronDown size={16} aria-hidden="true" /></summary>
    <ol>
      {activity.events.map((event, index) => <li key={index}>{progressLabel(event)}</li>)}
    </ol>
  </details>;
}
