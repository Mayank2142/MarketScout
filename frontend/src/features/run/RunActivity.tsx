import { ChevronDown, Radio } from "lucide-react";
import { MotionConfig, motion } from "motion/react";
import type { RunView } from "./contracts";
import { int, progressLabel } from "../../lib/presentation";

export function ActiveRun({ activity }: { activity: RunView["activity"] }) {
  const event = activity.events.at(-1);
  const progress = event && progressLabel(event);
  const title = activity.operation === "cancel" ? "Cancelling run"
    : activity.operation === "recover" ? "Recovering run" : "Search in progress";

  return <MotionConfig reducedMotion="user" transition={{ duration: 0.25, ease: "easeOut" }}>
    <motion.section className="progress-panel" initial={{ opacity: 0.85 }} animate={{ opacity: 1 }}
      aria-labelledby="progress-title">
      <div className="activity-icon"><Radio size={22} aria-hidden="true" /></div>
      <div>
        <h2 id="progress-title">{title}</h2>
        <p role="status" className="muted">{progress || "Preparing the run…"}</p>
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
