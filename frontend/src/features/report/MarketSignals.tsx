import { Activity, ArrowUpRight, BadgeDollarSign, ListChecks } from "lucide-react";
import type { CSSProperties } from "react";
import { int, percent } from "../../lib/presentation";
import type { Finding } from "./contracts";

const signals = [
  { id: "recent_7d", tone: "demand", label: "Recent activity", sample: "dated postings in the last 7 days", Icon: Activity },
  { id: "pay_disclosure", tone: "pay", label: "Pay disclosure", sample: "relevant postings disclosed pay", Icon: BadgeDollarSign },
  { id: "skill_1", tone: "skills", label: "Top skill coverage", sample: "snippets mention the top verified skill", Icon: ListChecks },
] as const;

export function MarketSignals({ findings, onInspect }: { findings: Finding[]; onInspect: (id: string) => void }) {
  return <section className="market-signals" aria-labelledby="signals-title">
    <h3 id="signals-title">Evidence coverage</h3>
    <div className="signal-grid">
      {signals.map(({ id, tone, label, sample, Icon }) => {
        const item = findings.find((finding) => finding.id === id);
        const ratio = item?.denominator ? Math.min(1, item.support_count / item.denominator) : null;
        return <button className="signal-tile" data-tone={tone} type="button" key={id}
          disabled={!item} onClick={() => onInspect(id)}>
          <span className="signal-label"><Icon size={17} aria-hidden="true" />{label}
            {item && <ArrowUpRight className="signal-arrow" size={15} aria-hidden="true" />}
          </span>
          <strong>{ratio === null ? "Unavailable" : percent.format(ratio)}</strong>
          <span className="signal-rail" aria-hidden="true" style={{ "--signal-share": ratio ?? 0 } as CSSProperties}><span /></span>
          <span className="signal-detail">{item && ratio !== null
            ? int.format(item.support_count) + " of " + int.format(item.denominator) + " " + sample
            : "Insufficient evidence in this brief"}</span>
        </button>;
      })}
    </div>
  </section>;
}
