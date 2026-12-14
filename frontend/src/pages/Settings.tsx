import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { z } from "zod/mini";
import { SharedOnly } from "../components/SessionGate";
import { LockKeyhole } from "lucide-react";
import { useState } from "react";
import { Button } from "../components/ui/button";
import { Loading, Notice } from "../components/ui/feedback";
import { scoutJson, errorMessage, preferencesQuery, saveCurrencyPreference, settingsQuery, saveProvider, providerLabel, type ModelProvider } from "../lib/api";

function ProviderSettings() {
  const client = useQueryClient();
  const settings = useQuery(settingsQuery);
  const [draft, setDraft] = useState<ModelProvider>();
  const saved = settings.data?.model_provider ?? "gemini";
  const selected = draft ?? saved;
  const update = useMutation({
    mutationFn: saveProvider,
    retry: false,
    onSuccess: (data) => {
      client.setQueryData(settingsQuery.queryKey, data);
      void client.invalidateQueries({ queryKey: ["discovery"] });
      setDraft(undefined);
    },
    onError: () => { void settings.refetch(); },
  });
  if (settings.isPending) return <Loading label="Loading AI providers…" />;
  if (!settings.data) return <Notice error>
    Could not load AI providers. <Button variant="quiet" onClick={() => void settings.refetch()}>Retry</Button>
  </Notice>;
  const locked = !settings.data.openai_available;
  return <form className="stack" onSubmit={event => {
    event.preventDefault();
    if (!update.isPending && selected !== saved && !(locked && selected === "openai")) update.mutate(selected);
  }}>
    <div className="field">
      <label htmlFor="model-provider">AI provider</label>
      <select className="control" id="model-provider" value={selected} disabled={update.isPending}
        aria-describedby="provider-help" onChange={event => {
          update.reset();
          setDraft(event.target.value === "openai" ? "openai" : "gemini");
        }}>
        <option value="gemini">Google Gemini (default)</option>
        <option value="openai" disabled={locked}>OpenAI{locked ? " (unavailable)" : ""}</option>
      </select>
      <small id="provider-help" className="muted">Applies to new searches, AI questions and translations.
        Paused searches keep their original provider.</small>
    </div>
    {locked && <div className="provider-lock">
      <LockKeyhole aria-hidden="true" size={16} />
      <p><strong>OpenAI is locked</strong>Requires verified free API access and permission to share job data.
        A key alone won’t enable requests.</p>
    </div>}
    <div className="button-row">
      <Button type="submit" variant="primary"
        disabled={selected === saved || update.isPending || (locked && selected === "openai")}>
        {update.isPending ? "Saving…" : "Save provider"}
      </Button>
      {update.isSuccess && <span role="status">{providerLabel(saved)} saved.</span>}
    </div>
    {update.isError && <Notice error>{errorMessage(update.error)}</Notice>}
  </form>;
}

const operationsSchema = z.object({
  ready: z.boolean(),
  provider_work_disabled: z.boolean(),
  queued: z.number(),
  workspace_calls_today_utc: z.object({ jobs: z.optional(z.number()), model: z.optional(z.number()) }),
});

function OperatorDashboard() {
  const metrics = useQuery({
    queryKey: ["operations"],
    queryFn: ({ signal }) => scoutJson("/operations", operationsSchema, { signal }),
    retry: false,
  });
  // Only the server-designated operator can read these aggregate counters.
  if (!metrics.data) return null;
  const { ready, queued, provider_work_disabled, workspace_calls_today_utc: usage } = metrics.data;
  return <section aria-label="Operator dashboard" className="stack">
    <div className="settings-divider" aria-hidden="true" />
    <h2>Workspace usage</h2>
    <p>{ready ? "Ready" : "Unavailable"} · {queued} queued{provider_work_disabled && " · Provider calls paused"}</p>
    <p>Today (UTC) · {usage.jobs ?? 0} Adzuna attempts · {usage.model ?? 0} AI attempts</p>
    <small className="muted">Counts include retries across all members. Check provider accounts for remaining credits.</small>
    <Button variant="quiet" disabled={metrics.isFetching} onClick={() => void metrics.refetch()}>Refresh usage</Button>
  </section>;
}

export default function SettingsPage() {
  const client = useQueryClient();
  const preferences = useQuery(preferencesQuery);
  const [draft, setDraft] = useState<string>();
  const saved = preferences.data?.preferred_currency ?? "";
  const selected = draft ?? saved;
  const update = useMutation({
    mutationFn: saveCurrencyPreference,
    onSuccess: (response) => {
      client.setQueryData(preferencesQuery.queryKey, response);
      setDraft(undefined);
    },
  });

  return <div className="shell session-page">
    <section className="surface session-card provider-settings" aria-labelledby="settings-title">
      <h1 id="settings-title">Settings</h1>
      <ProviderSettings />
      <div className="settings-divider" aria-hidden="true" />
      {preferences.isPending && <Loading label="Loading preferences…" />}
      {preferences.isError && <Notice error>
        {errorMessage(preferences.error)}
        <Button variant="quiet" onClick={() => void preferences.refetch()}>Retry</Button>
      </Notice>}
      {preferences.data && <form className="stack" onSubmit={(event) => {
        event.preventDefault();
        if (selected !== saved && !update.isPending) update.mutate(selected || null);
      }}>
        <div className="field">
          <label htmlFor="report-currency">Default report currency</label>
          <select id="report-currency" className="control" value={selected} disabled={update.isPending}
            onChange={(event) => { update.reset(); setDraft(event.target.value); }}>
            <option value="">Use the posting evidence</option>
            {preferences.data.supported_currencies.map((currency) => <option key={currency}>{currency}</option>)}
          </select>
          <small className="muted">A currency named in a search takes precedence.</small>
        </div>
        <div className="button-row">
          <Button type="submit" variant="primary" disabled={selected === saved || update.isPending}>
            {update.isPending ? "Saving…" : "Save preference"}
          </Button>
          {update.isSuccess && <span role="status">Preference saved.</span>}
        </div>
        {update.isError && <Notice error>{errorMessage(update.error)}</Notice>}
      </form>}
      <SharedOnly><OperatorDashboard /></SharedOnly>
    </section>
  </div>;
}
