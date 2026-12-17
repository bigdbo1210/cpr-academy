# CPR Academy — Permanent Storage Decision Brief: Managed PostgreSQL

December 4, 2026. Prepared for Derrick's purchase approval under the
Development and Quality Assurance Protocol (Gate 1 — Data Integrity).
Prices are Render's published rates, checked December 4, 2026 against
render.com/pricing summaries from multiple sources read the same day.
No purchase has been made. No deployment has been made.

## Recommendation

Render managed PostgreSQL, Basic plan, over a persistent disk — for
long-term reliability, scalability, managed backups, and removal of the
single-file store whose concurrent writes are a live suspect in the
December 4 Internal Server Error.

## Exact monthly recurring cost

- PostgreSQL Basic (0.1 CPU, 256 MB RAM): $6.00/month
- Database storage, first 1 GB at $0.30/GB/month: $0.30/month
- **Database total: $6.30/month**
- Web service: no change required for the database itself. The Academy
  service's current plan was confirmed on December 4, 2026: it is on the
  FREE instance ($0/month) today. If Derrick also wants the site always-on
  with no free-tier spin-down, the Starter web instance is $7.00/month,
  making the combined total $13.30/month. The database alone — the Gate 1
  requirement — is $6.30/month of new spend.
- Optional, testing phase only: a second Basic database for the isolated
  test environment, $6.30/month, deletable when Gate 2/3 testing closes,
  returning the total to $6.30/month.

## Required Render hosting plan

No workspace upgrade is required. The Hobby workspace ($0) supports paid
PostgreSQL. The free PostgreSQL tier is NOT acceptable: free databases
expire after 30 days. The Basic paid plan is the minimum durable option.

## Database storage capacity

Start at 1 GB. The Academy's entire current data store is a single small
JSON document; 1 GB is years of headroom for enrollments, students,
licenses, and certificates. Storage expands at $0.30/GB/month in 5 GB
steps after the first gigabyte and can be increased without downtime
(it cannot be decreased).

## Automated backups and retention

Included in the paid plan price — no separate backup charge:
- Point-in-time recovery (PITR): restore to any moment within a 3-day
  window on the Hobby workspace (7 days on Pro).
- Logical backups, downloadable from the Render dashboard.
Additional storage charges apply only if the database grows past its
allocated storage, at $0.30/GB/month. No other add-on charges apply to
this database at our size.

## Data migration strategy

The application stores everything as one JSON document. The migration
changes only the storage layer: on first boot against the new database,
the application writes its store into a PostgreSQL table (a single row
holding the document, updated atomically on each save), which also ends
the file-corruption risk from simultaneous writes.
Existing production data is limited to the current seeded records plus
Derrick's December 4 test enrollment. Before the switch, the current
store is captured in full (evidence capture in progress), then loaded as
the database's initial content and verified record-for-record after the
switch. No record is created, altered, or deleted by the migration.
The switch itself is a single deployment with the database connection
set, and Gate 3 then proves records survive a further redeploy.

## Separation of production and testing databases

Two physically separate databases: one production, one test. The isolated
test environment (Gate 2) connects only to the test database and uses
Stripe test mode exclusively. Production data is never touched by testing.

## Disaster recovery and restoration

1. Render PITR: restore the database to any point in the retention window.
2. Render logical backups: download and re-import from the dashboard.
3. Our own second copy: a scheduled export of the Academy store kept in
   the project workspace, independent of Render.
Restoration procedure: create or restore the database from backup, point
the service's DATABASE_URL at it, redeploy. Because the data lives outside
the application container, an application failure cannot take the records
with it.

## Credentials

The database connection string (DATABASE_URL) will live only in Render's
environment variables for the service. It will never appear in code, in
GitHub, in chat, or in any report — the same rule already in force for
Stripe keys. Values are entered by Derrick or through Render's own
"connect database" linking, which injects the credential without exposing it.

## Status under the protocol

- Completed: storage evaluation, pricing verification, migration and
  recovery plan (this brief).
- Tested: nothing in this brief — no purchase, no deployment, no testing
  has occurred.
- Passed: not applicable yet.
- Failed: nothing.
- Unresolved: the December 4 Internal Server Error is DIAGNOSED (evidence
  capture, December 4, 2026): the code called .get() on a Stripe Session
  object, which the current Stripe library rejects — app.py line 934
  (webhook) and line 839 (reconcile). The fix is identified and will be
  implemented and locally tested without deploying, pending Gate 1.
  The Academy service's Render plan is confirmed: Free ($0/month).
- Authorization required: Derrick's approval of $6.30/month for the
  production database (plus $6.30/month for the test database during
  Gate 2/3 testing, and $7.00/month only if he elects the always-on
  Starter web instance or is not already on a paid one).
