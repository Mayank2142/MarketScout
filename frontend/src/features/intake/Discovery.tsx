import { useMutation, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { z } from "zod/mini";
import { Button } from "../../components/ui/button";
import { Notice } from "../../components/ui/feedback";
import { errorMessage, scoutJson } from "../../lib/api";

const config = z.object({ gemini: z.optional(z.boolean()), openai: z.optional(z.boolean()), model_review: z.boolean() });
const preview = z.object({ draft: z.string(), original: z.string(), method: z.string() });

export function Discovery({ disabled, onConfirm }: { disabled: boolean; onConfirm: (draft: string) => void }) {
  const [input, edit] = useState("");
  const settings = useQuery({ queryKey: ["discovery"], queryFn: ({ signal }) => scoutJson("/discovery", config, { signal }) });
  const prepare = useMutation({
    mutationFn: (useAI: boolean) => scoutJson("/live/discovery", preview, {
      body: { question: input.trim(), use_ai: useAI },
    }),
    retry: false,
  });
  const provider = settings.data?.openai ? "OpenAI" : "Gemini";
  const translation = settings.data?.openai || settings.data?.gemini;
  const pending = disabled || prepare.isPending;
  return <div className="field">
    {settings.data && <p>Adzuna · {settings.data.model_review ? provider + "-assisted search and review" :
      "Local title and pay checks. Use an India catalog role or a supported US search."}</p>}
    <details className="india-picker">
      <summary className="india-toggle">Hindi / Hinglish · हिंदी में खोजें</summary>
      <div className="india-options">
        <label className="field">Original request
          <textarea className="control" rows={2} maxLength={700} disabled={pending}
            placeholder="पुणे में डेटा विश्लेषक की नौकरी दिखाओ" value={input}
            onChange={e => { edit(e.target.value); prepare.reset(); }} />
        </label>
        <p>Try “Gurgaon mein finance analyst ki jobs dikhao”. Use one role and location. Omit personal details.</p>
        <div className="button-row">
          <Button disabled={pending || !input.trim()} onClick={() => prepare.mutate(false)}>Preview locally</Button>
          {translation && <Button disabled={pending || !input.trim()}
            onClick={() => prepare.mutate(true)}>Send request to {provider} for translation</Button>}
        </div>
        {translation && <small>Optional {provider} translation sends only the text above and can consume credits.</small>}
        {prepare.isError && <Notice error>{errorMessage(prepare.error)}</Notice>}
        {prepare.data && <div className="field">
          <p>{prepare.data.method} · English draft</p>
          <strong>{prepare.data.draft}</strong>
          <p>Confirm the role, geography and filters. This replaces the hiring request and enables search plan review.</p>
          <Button disabled={pending} onClick={() => { onConfirm(prepare.data.draft); prepare.reset(); }}>
            Confirm English draft
          </Button>
        </div>}
      </div>
    </details>
  </div>;
}
