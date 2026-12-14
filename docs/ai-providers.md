# Choose an AI provider

Open **Settings → AI provider**, choose Gemini or OpenAI and select **Save provider**. Gemini is the default for each new account. The saved choice applies to the next search, new batch, AI question and translation. A run already accepted keeps its provider across retries, approval, clarification and recovery. Changing this setting leaves the report currency and existing briefs intact. The CLI continues to default to Gemini.

Adzuna remains the sole live jobs provider. The same evidence checks, approvals and call budgets apply to both AI providers. Each model request uses just one provider. A failure never sends the same input to a different AI vendor. The brief assistant can still offer its saved local findings. A report records the selected model and execution mode.

## Billing and data controls

An API key identifies a project. It does not prove that the project has free usage. OpenAI's [key limits](https://help.openai.com/en/articles/9186755-managing-projects-in-the-api-platform) and [prepaid balances](https://help.openai.com/en/articles/8264644-how-can-i-set-up-prepaid-billing) can be exceeded during enforcement delays. A zero balance does not supply any tokens. ChatGPT subscriptions do not cover API calls. Keep Gemini on a [project without paid billing](https://ai.google.dev/gemini-api/docs/billing). Never add a payment method for this deployment.

The OpenAI option starts locked. An operator must verify a usable non-billable entitlement for the exact project, model and key, with no auto-recharge or paid liability. Separately verify permission to send job snippets and saved evidence to OpenAI. If either condition cannot be established, leave OpenAI locked. The app checks a time-limited operator attestation locally. It cannot detect a subsequent change to the upstream billing account. Disable the provider before any billing or permissions change.

## Private EC2 workspace

An operator with SSH access can stage a key privately. First drain the queue. Run the following in an interactive SSH session on the host.

```bash
sudo python3 /opt/marketscout/configure_openai.py stage
```

The command prompts without echo and writes a root-only file outside the app and repository. Staging replaces any previous OpenAI authorization and leaves OpenAI disabled. Never paste credentials into a browser form, chat, issue or command line. Skip staging if there is no usable entitlement.

After all requirements above are verified, the operator may use the same command with `enable` and supply an expiry date within 30 days, no later than the entitlement ends. The helper records the declaration and restarts the service. Use `disable` to remove the staged key and attestation. These commands restart the service, so wait for jobs to finish. Recheck Settings afterwards. The app checks the key fingerprint and UTC expiry before each OpenAI dispatch. A rotated key requires fresh verification. If a paused run loses authorization, it cannot switch to Gemini. Start a separate Gemini run or restore the original allowed provider.

## Local development

Keep secrets only in an ignored local `.env`. Use `.env.example` for field names. Without `OPENAI_API_KEY`, a matching lowercase SHA-256 hex digest in `SCOUT_OPENAI_FREE_KEY_SHA256`, a future timezone-aware ISO timestamp in `SCOUT_OPENAI_FREE_UNTIL`, and both data-transfer permissions, OpenAI cannot dispatch. The digest is an operator attestation tied to this key, not proof of the account balance. The default model is `gpt-4.1-mini`. Ensure the chosen model supports Chat Completions, strict structured output and tools, and is covered by the verified entitlement. Use the offline tests when no such entitlement exists.

## API and checks

- `GET /api/v1/settings` reports `model_provider`, `openai_available`, live readiness and the analysis mode. No credentials are returned.
- `POST /api/v1/settings/provider` takes only `{"model_provider":"gemini"}` or `{"model_provider":"openai"}`. Login, origin and request-header checks apply. A blocked selection returns 403 without changing the current choice.
- Run `python -m pytest -q tests/test_model_provider.py tests/test_gemini.py` and `npm test` in the frontend directory for offline coverage. The OpenAI tests use an intercepted HTTP transport. They make no billable calls.
