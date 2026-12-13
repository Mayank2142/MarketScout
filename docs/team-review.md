# Decision rooms and operational recovery

## Private first

Open **Projects → a project → Decision room**. Write a separate, manually redacted decision memo. Each nonempty line becomes a numbered section. Only enter conclusions cleared for the intended audience. The application never imports project names, notes, studio drafts, raw postings, private findings or run identifiers into the memo. It cannot determine whether a user pasted prohibited information. Apply the same restriction to comments.

| Access | Scope |
| --- | --- |
| Owner | Author or replace the memo, assign roles, issue or revoke links, comment, change status and see the most recent 100 activity events. |
| Editor | See this version, cite a numbered section in a comment, reopen, request changes or approve. The original project and source records remain private. |
| Viewer | Read the current memo and its discussion. |
| Named review link | Read the current memo and status only, after signing in to the named account. No discussion or member list. |

On a shared HTTPS workspace enable `SCOUT_ENABLE_SHARING=1` and restart. Use the existing [account CLI](shared-workspace.md) to provision distinct accounts. Enter the recipient's account name in **Memo access** and select a role or **Read-only link**. New members find the memo under **Projects → Shared with you**. Anyone added can see existing discussion on this version. An editor has decision authority, so choose viewer for observers.

Links expire in 1–168 hours, default 24. Copy the URL when issued. The fragment carries 32 random bytes encoded as a URL-safe token. The app sends the token in a same-origin POST after authentication, removes the fragment from the address bar, and retains the secret in memory for that view. Reopen the original link to refresh. The server stores only its SHA-256 digest. Keep request bodies and credentials out of application and proxy logs. Do not forward a link as a substitute for an account.

Use **Remove access** to remove membership and all links for that recipient. Changing a member's role also cancels their links. A link alone never restricts other authority the recipient already holds. Replacing a memo or archiving a project clears the audience. Key rotation invalidates old grants and links. Reissue grants explicitly. Server checks apply on every request. Open views poll every ten seconds while active. Previously read or copied content cannot be recalled. Disabling the sharing flag suspends access without deleting memberships. Remove them before re-enabling if needed.

## API and operating modes

All routes below use `/api/v1`. The POST routes require the existing origin, JSON and `X-Scout-Request` checks. Revision conflicts return 409. A foreign project returns 404.

| Route | Result |
| --- | --- |
| `GET /reviews` | Current account's incoming memo memberships |
| `GET /reviews/{project}` | Owner or current member projection |
| `POST /reviews/{project}` | Versioned publish, member, comment, decide, issue or revoke action |
| `POST /reviews/open` | Named, expiring read-only projection |
| `GET /health` and `GET /ready` | Liveness and local storage readiness only |
| `GET /operations` | Loopback operator or the shared account named by `SCOUT_OPERATOR` |

Set the profile in the server process environment **before import**. Use a different private volume per environment. The example files are process environment templates, not automatically loaded deployment files.

- [Development](../ops/development.env.example) is loopback only. Local memos and decisions work without collaboration.
- [Reviewer](../ops/reviewer.compose.yml) and [staging](../ops/staging.env.example) require a shared HTTPS origin, disabled dotenv loading and no provider credentials. They support manual memo reviews. Job retrieval is disabled. Synthetic jobs remain confined to offline pytest.
- [Live](../ops/live.env.example) requires explicitly authorized shared use. The template starts with provider calls blocked and sharing off. Confirm permission, configure secrets server-side, set enforceable spending limits, then lift the live stop only when ready. An operator flag cannot enforce a hosting provider's billing limit.

The readiness probe checks available storage, the journal and the project database. It makes no provider call. Operations reports API request and server error counts since restart, HTTP 429 responses, stale citation rejections, oldest queued age, workflow states, journal attempts, daily shared attempts and free disk space. Retrieval rebuilds indexes on demand from permitted records. It has no persistent indexing queue. Monitor the probes and counters externally on a host with suitable access controls. Use a single Uvicorn worker and disable access logging for sensitive paths.

## Backup and recovery

Stop all writers including the CLI, drain the queue and stop the web worker. Keep an independent current removal ledger and protect it and the backup as private data. Use separate filesystem permissions, encryption and retention controls. The application worker lock does not coordinate external database tools.

```sh
uv run --locked python -m scout.recovery backup data/workspace/shared /private/backup-01
uv run --locked python -m scout.recovery restore /private/backup-01 /private/recovery/shared --removals /private/removals.json
```

The ledger requires arrays of UUIDs for `runs`, `projects`, `drafts` (project IDs) and `watches`. Use empty lists only after confirming no applicable removals. Checksums detect accidental damage. Store the manifest with trusted backups. Restore always uses a fresh destination. A failed restore leaves a startup block. Never serve the snapshot itself.

SQLite backup copies the account, workflow, quota, preference, project and evidence database set under quiescence. The restore checks database integrity, invalidates sessions, disables all accounts, removes all links and memberships, pauses watches, applies ledger entries and writes `STOP_LIVE`. Run entries revoke logical access and detach references. They do not physically purge all underlying evidence and checkpoints. Reconcile erasure obligations and any further changes since the snapshot before reopening access. Keep revoked accounts disabled. Rotate keys individually for approved accounts in the recovery root, check quotas, export parity, preference retention and pending runs, then review the live stop. Restart with the verified configuration. Reinvite only current reviewers. No automated backup schedule or recovery SLA is implied.

## Local acceptance exercise

```sh
uv run --locked pytest -q tests/test_collaboration.py tests/test_operations.py
uv run --locked python scripts/check_shared_pilot.py --caddy PATH_TO_CADDY --run-dir tmp/new-pilot --output output/pilot.json
```

The second command runs an offline pytest backend with credentials cleared and Caddy on localhost. Use a fresh directory. Five accounts submitted 20 simulated requests in four bursts. All completed, 16 queued behind another request and no duplicate jobs calls were observed. Queue p95 was 5.23 seconds. The end-to-end p95 was 9.53 seconds. The database backup and restore step took 0.28 seconds for this small set. The separate local process preserved export bytes and quotas, resumed a clarification through plan review, and denied prior sessions. The test also checked expired links, cross-account evidence access, account revocation and workspace quota exhaustion.

This measures a local exercise with simulated delays. An independent host restore, external uptime, real provider behavior, monitoring delivery and verified no-overage hosting remain unproven. No public service is enabled by this change.
