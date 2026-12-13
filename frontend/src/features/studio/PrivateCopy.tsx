import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { z } from "zod/mini";
import { Button } from "../../components/ui/button";
import { Notice } from "../../components/ui/feedback";
import { scoutJson } from "../../lib/api";
import { path } from "../projects/api";
import type { DocumentText } from "./review";

const stored = z.nullable(z.object({
  document: z.object({ text: z.string(), role_brief: z.string(), memo: z.string(), intake: z.string() }),
  version: z.string(), expires: z.number(),
}));

export function PrivateCopy({ id, doc, restore }: { id: string; doc: DocumentText; restore: (d: DocumentText) => void }) {
  const url = path(id) + "/studio";
  const [days, setDays] = useState(7);
  const cache = useQueryClient();
  const queryKey = ["studio-copy", id];
  const read = useQuery({ queryKey, queryFn: ({ signal }) => scoutJson(url, stored, { signal }),
    gcTime: 0, staleTime: Infinity, retry: false });
  const version = read.data?.version;
  const oversized = [doc.role_brief, doc.intake, doc.memo].some(value => value.length > 6000);
  const action = useMutation({
    mutationFn: (remove: boolean) => remove
      ? scoutJson(url + "/" + version, stored, { method: "DELETE", body: {} })
      : scoutJson(url, stored, { body: { version: version ?? null, days, document: doc } }),
    retry: false, gcTime: 0,
    onSuccess: result => cache.setQueryData(queryKey, result),
  });
  return <section className="jd-storage">
    <h4>Private copy</h4>
    <p>Save the current description and editable drafts to this account. Review choices and undo history stay in memory.
      Copies expire automatically. Remove sensitive information before saving.</p>
    {read.isSuccess && !read.isFetching && <div className="board-actions">
      <label>Keep for <select className="control" value={days} onChange={e => setDays(Number(e.target.value))}>
        <option value={7}>7 days</option><option value={30}>30 days</option>
      </select></label>
      <Button disabled={!doc.text.trim() || action.isPending || oversized} onClick={() => {
        if (!version || window.confirm("Replace this project's saved description and working drafts?")) action.mutate(false);
      }}>{version ? "Replace private copy" : "Save private copy"}</Button>
      {read.data && <>
        <Button disabled={action.isPending} onClick={async () => {
          if (doc.text.trim() && !window.confirm("Replace your working draft with the private copy?")) return;
          const current = await read.refetch();
          if (current.isSuccess && current.data) restore(current.data.document);
        }}>Restore private copy</Button>
        <Button disabled={action.isPending} onClick={() => {
          if (window.confirm("Delete the stored copy? Your in-session draft will remain.")) action.mutate(true);
        }}>Delete private copy</Button>
        <small>Expires {new Date(read.data.expires * 1000).toLocaleString()}</small>
      </>}
    </div>}
    {oversized && <Notice error>Shorten each generated draft to 6,000 characters before saving.</Notice>}
    {action.isSuccess && <p role="status">{action.data ? "Private copy saved." : "Private copy deleted."}</p>}
    {(read.isError || action.isError) && <Notice error>Private copy unavailable or changed. Refresh before trying again.
      <Button onClick={() => { action.reset(); void read.refetch(); }}>Refresh private copy</Button></Notice>}
  </section>;
}
