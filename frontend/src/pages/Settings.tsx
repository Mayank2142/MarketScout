import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Button } from "../components/ui/button";
import { Loading, Notice } from "../components/ui/feedback";
import { errorMessage, preferencesQuery, saveCurrencyPreference } from "../lib/api";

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
    <section className="surface session-card" aria-labelledby="settings-title">
      <h1 id="settings-title">Settings</h1>
      <p className="muted">Set a default report currency for new searches. A currency named in a request takes precedence.</p>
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
        </div>
        <div className="button-row">
          <Button type="submit" variant="primary" disabled={selected === saved || update.isPending}>
            {update.isPending ? "Saving…" : "Save preference"}
          </Button>
          {update.isSuccess && <span role="status">Preference saved.</span>}
        </div>
        {update.isError && <Notice error>{errorMessage(update.error)}</Notice>}
      </form>}
    </section>
  </div>;
}
