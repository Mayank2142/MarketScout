# Public site and Google sign-in

[Open MarketScout](https://marketscout.arket--cout--gent.workers.dev/) · [Shared workspace](shared-workspace.md) · [Provider settings](ai-providers.md)

The public site runs as static assets on a Cloudflare workers.dev subdomain. Its API runs on the existing AWS EC2 host. The reviewer service has its own origin and database. Public pages use aggregates from the published examples. A guest draft stays in the current tab until the visitor explicitly hands it to the sign-in flow.

## Sign in on the public site

1. [Open MarketScout](https://marketscout.arket--cout--gent.workers.dev/) and select **Sign in → Continue with Google**. Choose the Google account the operator approved. You can leave the access key field empty.
2. The workspace opens after the server checks membership. Each Google identity gets a separate library. To open research created with a workspace key, sign in with that key instead.
3. Use **Sign out** to end the session. **Continue as guest** is available to everyone without an invitation or a provider call.

![MarketScout sign-in dialog with Google and workspace key options](screenshots/google-login.png)

If the popup closes before you choose an account, retry from **Sign in**. If the browser blocks the popup, allow popups for this site only. If Google succeeds but MarketScout denies access, check the selected address with the workspace operator. Never send tokens or workspace keys in a support request.

### Hosted verification

On 14 December 2026, an approved account completed Google sign-in on the public domain, reopened the same private workspace after a reload and signed out to the public page. Separate checks covered popup cancellation, workspace-key access, guest downloads and rejection of an invalid login proof. These checks did not start a research run.

## Access and privacy

Member keys remain supported. The optional Google button uses [Firebase Authentication](https://firebase.google.com/docs/auth/web/google-signin). It only appears in a build configured with a Firebase project. The browser loads the public Firebase web settings at sign-in and keeps Firebase authentication in memory. It exchanges a fresh Firebase ID token for a MarketScout session and signs out of the Firebase SDK. No Firebase service account, Google password or OAuth client secret belongs in the frontend.

FastAPI verifies [Google's RS256 signature](https://firebase.google.com/docs/auth/admin/verify-id-tokens), key ID, audience, issuer, timestamps, provider, email verification and membership. Login requires authentication in the past five minutes. The server records a one-use proof digest inside the same transaction as session issuance. A Google account uses a pseudonymous name derived from the project and Firebase UID. The app never merges a Google email with the operator or another workspace. To revoke an existing session immediately, revoke the workspace account as described in the [account guide](shared-workspace.md). Removing an email from the allowlist blocks new logins after restart. Existing sessions can last up to 12 hours.

The original same-origin session uses a Secure, HttpOnly, SameSite=Strict cookie. The separate frontend uses a distinct Secure, HttpOnly, SameSite=None, Partitioned cookie. Only the configured HTTPS frontend can use the credentialed cross-origin API. Requests that modify data also require the origin and X-Scout-Request checks. Browsers blocking partitioned cookies may need the same-origin workspace. The client checks whether the session survived before opening private data.

## Deploy the static frontend

1. Keep the API on a trusted HTTPS address you control. Set `SCOUT_SHARED_ORIGIN` to the API origin and `SCOUT_WEB_ORIGIN` to exactly one frontend origin without a trailing slash. Update both if the EC2 public address changes. Take the static site offline before relinquishing its API address.
2. For Google sign-in use a dedicated **Spark** project with billing unlinked. Register a web app, enable Google in Authentication, select the support email and add the frontend hostname to Authorized domains. Do not enable phone sign-in, paid extensions or an upgrade to Blaze. Record the Firebase web app config as JSON in an untracked deployment folder. The public web configuration must never contain a service key.
3. Set `SCOUT_FIREBASE_PROJECT` to the project ID on the API and `SCOUT_GOOGLE_MEMBERS` to an approved comma-separated email list. Empty denies everyone. A literal `*` allows all verified Google users to compete for the same workspace allowance. Use that only for intentionally open deployments. Restart the API. Keep keys for live data or AI on the server.
4. Build in a fresh checkout. Use the exact production API origin and the same project ID. The script stages a new directory under ignored `output/`. Choose a unique Worker name under your account. For key-only hosting omit both the Firebase build variable and the package option.

```sh
cd frontend
npm ci
npm run fonts
VITE_SCOUT_API_ORIGIN=https://api.example.org VITE_FIREBASE_PROJECT=your-project-id npm run build
cd ..
python ops/cloudflare/package_site.py --name your-site --api https://api.example.org --firebase /private/firebase-web.json
wrangler deploy --config output/publish-your-site/wrangler.json
```

5. Verify the frontend and backend origins, Google popup and callback, denied accounts, separate account libraries, sign-out, failed login, blocked cookies and reload. Test the browser on the actual domain. The automated JWT tests use temporary local keys and the UI tests mock popup responses. They cannot prove that a real Google project is configured.
6. To disable Google, remove the API project setting, revoke existing Google sessions if needed and redeploy a key-only build. Keep the server data and backups private.

## Costs

Cloudflare serves [static assets](https://developers.cloudflare.com/workers/static-assets/billing-and-limitations/) without a Worker script or paid routing. Stay on [Firebase Spark](https://firebase.google.com/docs/projects/billing/firebase-pricing-plans) and the [AWS Free plan](https://aws.amazon.com/free/free-tier-faqs/). EC2, disk and IPv4 usage consume credits. The account can be suspended when credits or time run out. Export important work in advance. API request quotas limit use, but cannot prevent a third-party account from incurring charges after someone changes its billing settings.
