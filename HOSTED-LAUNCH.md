# Visit Relay: managed PostgreSQL hosting preparation

This branch adds an actual PostgreSQL-backed WSGI API alongside the existing local SQLite app, with the latest approved Visit Relay design. It is **a staging/pilot build, not a fully production-ready commercial SaaS**. No paid accounts were provisioned and no public deployment is claimed. The app should not accept real client records until the launch gates below are signed off. Do not import your live local SQLite database as part of the initial setup.

## Buy / create only what you need

Use a commercially permitted Vercel plan for the Flask frontend and backend, and a managed PostgreSQL subscription such as Supabase or Neon. Pick a supported region near the Vercel function region. One **production database** contains distinct owner/business, session, customer, attendance, appointment, loyalty, consent and reminder tables; the app always authenticates a workspace before serving it and filters by business ID. Separate databases for different business categories or login are unnecessary. Use a *separate database project* for demos and previews (not the production database). Existing authentication uses salted PBKDF2 and server-side hashed session tokens; Supabase Auth, verified email, account recovery and MFA are recommended before public owner signup. A standalone managed auth provider can coexist with PostgreSQL later.

Official docs:
- https://vercel.com/docs/frameworks/backend/flask
- https://vercel.com/docs/cron-jobs
- https://vercel.com/docs/environment-variables
- https://vercel.com/docs/plans/hobby
- https://supabase.com/docs/guides/database/connecting-to-postgres
- https://neon.com/docs/connect/connect-from-any-app

## A. Prepare a new database

1. Create an empty, private PostgreSQL database/project. Disable public data APIs for this schema (do not expose the dedicated `visitrelay` schema in Supabase's Data API). Enable backups, TLS, monitoring, and least-privilege application credentials. Do not expose a privileged database credential to browsers.
2. Clone this hosted-readiness branch on a trusted computer. Use Python 3.12+ and a virtual environment; `pip install -r requirements.txt`. Set `DATABASE_URL` in a temporary trusted shell, using the provider's direct migration connection with TLS (prefer `sslmode=verify-full` where supported, `sslmode=require` minimum). Do not commit it.
3. Set `VISITRELAY_MODE=production` for the production workspace (or `demo` **only** for the separately created demo database), then run `python postgres_store.py`. This installs the dedicated non-public schema under a transaction and records an immutable deployment-mode marker. It is safe to rerun for the same initial schema/mode; future schema evolution needs versioned migrations. No existing customer database is imported.
4. Use the provider's serverless-compatible pooled URL for the runtime. Disable psycopg prepared statements (already configured), use TLS, and configure limits. Ideally use separate migration owner and runtime role: runtime needs USAGE on schema visitrelay, SELECT/INSERT/UPDATE/DELETE on its tables, USAGE/SELECT on sequences, and no DDL, other schemas or administrative privileges. Grant through the database administrator. No data API should expose these tables. Ensure the DB owner has not granted its dedicated schema/tables to unauthenticated roles.

## B. Vercel staging setup

Import the correct Visit-Relay repo and choose the hosted-readiness branch. Use repository root, Flask (auto-detected app.py), default build settings; requirements.txt installs dependencies. No SQLite file or scheduler daemon is used. Set the branch for the staging project without altering your current local/main branch. Vercel Hobby is personal/non-commercial; use an appropriate commercial plan for a business product. Keep staging protected with Vercel Authentication/access controls and create **no public real customer account** yet.

Set these as sensitive/server-only variables in the Vercel project (see .env.example; generate independent random 32+ character secrets with a secure generator; never commit real values):

| Name | Value |
| --- | --- |
| DATABASE_URL | TLS-protected managed runtime PostgreSQL connection URL |
| VISITRELAY_MODE | production (or demo only in a distinct demo project) |
| VISITRELAY_ORIGIN | exact canonical HTTPS project domain, e.g. https://your-staging-project.vercel.app |
| VISITRELAY_RATE_SECRET | random 32+ character secret used for hashing rate-limit identifiers |
| CRON_SECRET | independent random 32+ character secret, protects scheduled HTTP endpoint |
| VISITRELAY_SIGNUP_ENABLED | 0 by default; only enable for controlled testing with fictional data and after auth review |

After deployment, verify `/health` returns status ok, PostgreSQL storage and outbound disabled; site/logo/styles load; account creation/login works only in controlled staging; cookie is Secure; CSRF and cross-origin checks reject invalid requests; different accounts cannot access each other's records; database state survives redeployment. Confirm actual Vercel runtime, domain, IP header behavior and cron authentication before production. A custom domain can be attached later, but update VISITRELAY_ORIGIN as well and confirm the cron request uses the intended host. Vercel automatically invokes the cron endpoint every 15 minutes on eligible plans with CRON_SECRET. The endpoint queues reminders, not sends them. It processes bounded tenant batches using a durable database cursor; monitor backlog and move to a durable queue before growth. For now all PostgreSQL request transactions use a shared advisory lock for consistency across function invocations; load-test and refine per-tenant locking before significant traffic.

## C. Separate hosted sales demo

Create a different PostgreSQL project/database and separate Vercel project, set `VISITRELAY_MODE=demo`. Run `python seed_hosted_demo.py` using that empty dedicated demo database's connection string. The script internally generates fresh synthetic SQLite data in a temporary directory, checks nine reserved demo account emails, fictional NANP contacts, no sent messages and exact counts, and copies only that synthetic data to the marked demo DB. It refuses production mode, nonempty databases and mode mismatches. It never reads a supplied customer database. Keep the demo project protected when possible; the published README credentials are intentionally for synthetic data only. Hosted demo signup/mutations and all outbound actions are blocked; dashboard viewing, login and logout are supported. Production and demo URLs should differ.

All nine logins appear in [demo/DEMO-README.md](demo/DEMO-README.md). Use those credentials only in the demo project. Do not create them in production.

## D. Launch gates before real paying clients

- Replace or harden the current self-managed identity flow with verified email, secure recovery/reset, MFA option, session rotation on account events, operator roles/audit logs and abuse protection. Signup defaults to disabled until controlled testing.
- Test managed provider TLS, permissions, backups and a restoration; exercise real multi-tenant request concurrency and failure paths. Application-level business-ID isolation and composite foreign keys are implemented, but PostgreSQL RLS policies/independent tenant security audit are not complete. Add defense-in-depth, load-test, and avoid exposing schema via a data API.
- Choose correct privacy notices, retention/delete/export policies, customer consent processes, legal terms, data residency and applicable privacy/compliance controls. Clinics remain administrative-only; never collect health information or biometric templates. Obtain explicit authorization before importing existing local real customers. Do not upload the SQLite file; build a reviewed, dry-run transfer by allowlisted tables and reconcile counts after backup.
- WhatsApp: each owner authorizes their WhatsApp Business account/number via official onboarding, with approved templates and customer opt-in. The existing local single-business token adapter is **not** suitable for multi-tenant hosted delivery. Hosted send/manual-composer endpoints are disabled by design. Implement verified business binding, encrypted per-tenant credentials/secrets, inbound webhook signature checks, approved template mapping, delivery receipts and idempotent durable dispatch before enabling real sending. Never store Meta tokens in repository or browser. Never send a message to a nonconsenting recipient.
- Fingerprint machines: do not collect fingerprints. First obtain the vendor's actual attendance export/API spec. Map vendor member IDs to workspace customer IDs; verify timestamp zone, deduplicate, reject unknown IDs and incomplete days, then import only ID and check-in time. Today the hosted app accepts manual attendance; automatic vendor CSV/API connection remains to be implemented and tested with the specific device. Hosted missed-session reminders are generated for yesterday only, exclude scheduled non-workout days, off/present records, members before joining/consent and expired memberships. Owners should finish importing all attendance before scanning. Late corrections cancel applicable unsent reminders.
- Run browser tests on the actual protected staging URL and a managed database; monitor errors, scheduler batches, auth and provider send outcomes. Obtain independent security review before opening commercial signup, and test the payment/billing plan separately.

## E. Tests

Existing local SQLite regression suites remain available: `python -B test_integration.py`, `python -B test_independent_security.py`, and `node --check web/app.js`. Hosted tests use a disposable loopback PostgreSQL server with VISITRELAY_TEST=1 (this bypasses TLS only for explicit loopback tests outside Vercel), no existing visitrelay schema, no external send. `python -B test_hosted.py` verifies real PostgreSQL storage, secure session flags, workspace isolation, yesterday-only reminders, cancellations, loyalty/calendar, cron auth and durable login rates. In a separate disposable demo PostgreSQL database, set mode demo and run `python seed_hosted_demo.py` then `python -B test_hosted_demo.py` to verify every seeded login and the mode isolation guard. Never point these tests at a hosted/real database. No live hosted Vercel verification has occurred yet.


## Backup / restore acceptance gate (managed PostgreSQL)

Before any real signup or customer import, configure encrypted daily provider snapshots/PITR with retention appropriate to the business and restricted administrator access. Confirm the provider subscription actually includes backups; free-tier storage or an uptime monitor does not supply them. Do not store dumps in GitHub, browser storage, or public buckets.

To test recovery, restore a provider snapshot into a separate, private database with a new runtime credential, no production traffic or cron and no outbound provider credentials. Keep the original database and URL unchanged. Check the database's deployment-mode marker, schema/constraints, tenant counts and representative fictional records; revoke restored sessions (an authorized administrator runs `DELETE FROM visitrelay.sessions;` only in the isolated restore database). Run the same tenant-isolation, authentication and outbox-deduplication checks using synthetic data in a disposable staging environment. Record the latest successful restore date, elapsed recovery time and the snapshot timestamp. Never repoint the live site until the owner reviews a tested migration/recovery plan; historical pending/in-flight reminders must be reconciled to avoid repeat sends. A managed database subscription, daily job, and restore rehearsal remain operator setup tasks, not automatically configured by these code changes.

The browser request wrapper bounds API calls (60 seconds) and does not automatically retry mutations. A timeout or uncertain server response does not prove that a database write failed; check the dashboard before manually repeating a potentially non-idempotent operation. The hosted branch retains its existing hashed account/IP rate limits, secure cookies, CSRF protections, PostgreSQL query indexes, duplicate-reminder protection and no hosted outbound WhatsApp actions. Add infrastructure only after measuring real usage. The current hosted architecture serializes transactions for correctness; pagination, tenant-specific database locks, password migration to managed auth or Argon2id, and a managed backup drill remain production-hardening gates rather than claims of completion.
