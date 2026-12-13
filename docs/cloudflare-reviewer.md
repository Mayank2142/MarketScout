# Hosted decision rooms

[Open MarketScout](https://marketscout-review.arket--cout--gent.workers.dev/) · [Open the independent labeling form](https://marketscout-review.arket--cout--gent.workers.dev/labels/)

The published service reuses the React decision room and provides its authenticated API through a Cloudflare Worker with D1 storage. It runs independently of the local workstation. This deployment has no search, language-model, job ingestion or live-report endpoints. The local Python workflow remains the research environment. Never upload a private SQLite database or raw job ads to the Worker.

## Usage and cost

The dashboard showed **Workers Free, $0** before provisioning. No paid plan, subscription, storage add-on, custom domain or payment change was enabled. Workers Free allows 100,000 dynamic requests per day with a 10 ms CPU allowance per request. D1 Free limits include five million rows read and 100,000 rows written per day, plus five GB across the account. Exhaustion can interrupt service. A future account upgrade could change the billing behavior. Leave the account on Free. Check [Workers pricing](https://developers.cloudflare.com/workers/platform/pricing/) and [D1 limits and billing](https://developers.cloudflare.com/d1/platform/pricing/) before changing the configuration.

## Access and limits

Each participant signs in with a separate random access key. A room creator owns that room. Add another account under **Memo access** as a viewer or editor. A named link grants read-only access to the named signed-in account until expiration or revocation. Everyone can create their own private rooms. Access keys and review tokens are stored as hashes. Sessions use secure, HTTP-only, strict same-site cookies and expire after four hours. Sharing requires a checked acknowledgment. Replacement resets access and starts a new discussion. There is a limit of 20 rooms per account, 20 members and 20 active links per room. Replace the memo to start a fresh discussion after 160 events.

Only share cleared conclusions. The standalone labeling tool reads a locally selected review pack. It has no upload API. It saves progress and final labels to local files. Keep those files private and return final labels through an agreed channel. The form cannot determine who reviewed the work.

## Rebuild and deploy

Use the locked frontend dependencies, Python 3.11, Node 22.19 or later and Wrangler 4.173.1. Authenticate with the operating system keyring and check the account and Free plan in the dashboard. Use a new database only for the first deployment. For upgrades, use the existing ID and a fresh staging directory. Never commit runtime configuration, SQL exports or key files.

```sh
cd frontend
npm ci
npm run fonts
npx vite build --config vite.reviewer.ts
cd ..
# First installation only
wrangler d1 create marketscout-review
python ops/cloudflare/package_reviewer.py DATABASE_UUID reviewbuild
wrangler d1 execute marketscout-review --remote --config tmp/reviewbuild/wrangler.json --file ops/cloudflare/schema.sql
wrangler deploy --config tmp/reviewbuild/wrangler.json
```

The packager copies only the web assets, blank form, deployment configuration and server source. To provision new identities, run `python ops/cloudflare/provision.py output/new-keys accountname`, then import only `output/new-keys/provision.sql` using the D1 command above. Deliver the matching text file privately. A duplicate account name fails instead of overwriting another account. To disable a compromised account, remove that account row and its sessions in D1. Reissue with a fresh stamp and remove old grants. Do not reuse an account name for a different person because room ownership is tied to that name.

## Recovery and verification

1. Stop edits and export the D1 database to a protected directory with `wrangler d1 export marketscout-review --remote --output output/reviewer-backup.sql`. Protect the snapshot and the temporary export URL as secrets.
2. Create a separate D1 recovery database. Apply the export there before routing traffic. Delete all sessions. Clear all grants and links and increment revisions with the query below. Reconcile post-backup deletions, disable withdrawn accounts and rotate all active keys before reopening access.
3. Compare counts, owners, versioned content and access-denial checks with the source. Keep the old binding until verification succeeds. Switch the database ID in a freshly staged build and deploy. To roll back, restore the previously verified binding and Worker together.
4. Verify `/api/v1/ready`, sign-in, viewer restrictions, private room listings and revocation. Remove only the disposable rehearsal database after verification.

```sql
DELETE FROM sessions;
UPDATE rooms SET body=json_set(body,'$.members',json('[]'),'$.links',json('[]')),revision=revision+1;
```

On 13 December 2026 the external rehearsal used three disposable identities. Chrome verified authenticated access and revocation at the public HTTPS address. API checks covered stale updates, cross-account rejection, named links, origin enforcement, denied jobs endpoints and sign-out. A separate remote D1 restore retained one test memo and three accounts with zero sessions, memberships or links. The temporary database and test identities were removed. All three permanent accounts then signed in and signed out. This was a point-in-time test. No uptime guarantee or scheduled backup service is implied.
