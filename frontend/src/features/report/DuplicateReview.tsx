import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { z } from "zod/mini";
import { Button } from "../../components/ui/button";
import { Notice } from "../../components/ui/feedback";
import { errorMessage, scoutJson } from "../../lib/api";

const ad = z.object({
  id: z.string(), title: z.string(), employer: z.nullable(z.string()), location: z.nullable(z.string()),
  posted: z.nullable(z.string()), url: z.nullable(z.string()), currency: z.nullable(z.string()),
  period: z.nullable(z.string()), low: z.nullable(z.number()), high: z.nullable(z.number()),
  predicted: z.nullable(z.boolean()),
});
const results = z.object({ total: z.number(), items: z.array(z.object({ reason: z.string(), first: ad, second: ad })) });

export function DuplicateReview({ id, count }: { id: string; count: number }) {
  const [offset, page] = useState(0);
  const [open, expand] = useState(false);
  const pairs = useQuery({
    enabled: open, queryKey: ["duplicate-postings", id, offset], gcTime: 0,
    queryFn: ({ signal }) => scoutJson("/live/runs/" + id + "/duplicates?offset=" + offset, results, { signal }),
  });
  return <details className="field" onToggle={e => expand(e.currentTarget.open)}>
    <summary>Review similar postings and pay conflicts ({count})</summary>
    <p>Different IDs with similar descriptions remain separate. Repeated IDs and verified URLs count once.
      The first saved observation supplies the figures. Amounts below retain the original period.</p>
    {pairs.error && <Notice error>{errorMessage(pairs.error)}</Notice>}
    {pairs.isLoading && <p>Checking evidence…</p>}
    {pairs.data?.items.map((item, index) => <article key={index}>
      <h3>{item.reason}</h3>
      {[item.first, item.second].map((row, i) => <details key={i}>
        <summary>{row.id} · {row.title} · {row.employer}</summary>
        <p>{row.location} · {row.posted}</p>
        <p>{row.currency} {row.low ?? "?"} – {row.high ?? "?"} · {row.period ?? "period unknown"}
          {row.predicted ? " · predicted" : ""}</p>
        {row.url?.startsWith("https://") && <a href={row.url} rel="noopener noreferrer" target="_blank">Open source posting ↗</a>}
      </details>)}
    </article>)}
    {pairs.data && pairs.data.total > 10 && <div className="button-row">
      <Button disabled={!offset} onClick={() => page(offset - 10)}>Previous pairs</Button>
      <Button disabled={offset + 10 >= pairs.data.total} onClick={() => page(offset + 10)}>Next pairs</Button>
    </div>}
  </details>;
}
