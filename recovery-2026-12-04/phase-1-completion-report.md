# CPR Academy — Phase 1 Completion Report (Gate 1)

December 4, 2026. Prepared by Debo for independent review by ChatGPT and
final determination by Derrick. All findings are from the deployed
environment (cpr-academy.onrender.com and the Render dashboard), read
December 4, 2026 between 9:10 PM and 9:23 PM EST.

## Implementation reference

- GitHub commit: ffb9d78 (full: ffb9d78d4904852a7113f7b705035da8b70e3b85),
  repository bigdbo1210/cpr-academy, on top of ce741fc.
- What the commit does: the Academy store is held in PostgreSQL when
  DATABASE_URL is set — one JSONB document in a single-row table, written
  as one atomic upsert; database read failures raise an error instead of
  ever serving an empty store; file storage remains only for local/test
  use when no database is configured. Includes the evidence-based,
  one-time migration of enrollment ENR-3522CF (executed at cutover; the
  migration flag has since been removed).
- Deploys evidencing this report: dep-dc9n62u8bjmc73fn3r1g (compute plan,
  live 9:13 PM), dep-dc9n76bm8hqs7392boe0 (environment link, live 9:15 PM),
  dep-dc9n8hu8bjmc73fnajj0 (manual redeploy, live 9:18 PM),
  dep-dc9n9h6k1f9s73ffkibg (restart after flag removal, live 9:20 PM).

## Requirement-by-requirement determination

### 1. Infrastructure
- PostgreSQL provisioned and connected: PASS. Database cpr-academy-db
  (Basic, PostgreSQL 18, Oregon, 1 GB) created December 4, 9:10 PM,
  status Available; DATABASE_URL linked to the web service through
  Render's internal datastore flow; the database shows storage in use
  (9.92% of 1 GB) and holds the Academy's records (see persistence
  evidence below — records survived two disk-wiping deploys, which is
  only possible with database storage).
- Always-on hosting: PASS. The service runs on the Starter instance
  (0.5 CPU, 512 MB), shown in the service header across all readings;
  paid instances do not sleep.
- Final recurring cost: PASS. $13.30/month exactly — database $6.00 +
  storage $0.30 + instance $7.00 — confirmed on Render's own pages. No
  payment method was requested during setup; no purchase beyond the
  approved configuration was made.

### 2. Data integrity
- Record counts before migration (evidence capture, December 4, 8:59 PM):
  students 2, enrollments 2, bookings 1, licenses 2; dashboard tiles
  2 / 0 / 1 / 1 / 0 / 2; catalog 13 courses.
- Record counts after migration (three readings, 9:17 PM, 9:19 PM,
  9:21 PM): identical in every item. ENR-3522CF present, student
  derrick dennis, BLS Provider (Blended), $173, status payment pending —
  its true state. ENR-SAMPLE present and unchanged. Determination: PASS.
- PostgreSQL is the authoritative source: PASS. With DATABASE_URL set,
  all reads and writes go to the database; two full redeploys (which
  erase the local disk) changed nothing.
- No silent fallback: PASS by code design in commit ffb9d78 — a failed
  database connection raises an error; the application cannot quietly
  serve an empty store. Not destructively tested (deliberately breaking
  the production database connection was not attempted).

### 3. Persistence and recovery
- Persistence across redeployment: PASS. Manual redeploy at 9:17 PM;
  the reading after it matches the reading before it in every item.
- Persistence across restart: PASS. The migration-flag removal restarted
  the service at 9:19 PM; the third reading matches the first two.
- Automated backups: PARTIAL, with evidence. A complete logical backup
  export of cpr-academy-db was created December 4, 9:22 PM and completed
  successfully; the file is downloadable from Render and retained at
  least 7 days — the backup mechanism is verified working. Point-in-time
  recovery is provisioned (restore from any timestamp in the past 3
  days) but was still in its initialization period at the last reading
  (9:23 PM; Render's notice allows longer than its typical 10 minutes),
  so the restore control was not yet enabled. A confirmation re-read is
  the only remaining step for this line.
- Independent backup: PASS. The recovery file set (transaction register,
  data-loss assessment, backup manifest, this report) is held outside
  Render, and the logical export is independently downloadable.
- Recovery procedures: documented (pre-cutover-backup-and-rollback.md).
  The rollback path was not executed — no failure occurred to trigger
  it. A live restore demonstration (restoring into a temporary second
  database, billed by the second at a cost of cents, outside the
  approved $13.30) was NOT performed and awaits Derrick's decision.

### 4. Security
- Database credentials protected: PASS. DATABASE_URL exists only in
  Render's environment configuration, set through Render's own linking
  flow; its value was never displayed, copied, logged, or committed.
  Commit ffb9d78 contains no credentials (the migration code carries
  Stripe transaction references, which are not credentials).
- Stripe exclusively in test mode: PASS. The Payments & Billing mode
  read "test" in all three readings; the secret key in effect is the
  test key (environment, last four Pqxc).
- Webhook signing secret: NOT currently in effect — action item for
  Derrick. The portal-saved secret (last four wUJD) lived in the old
  file store and did not carry into PostgreSQL; and the environment
  variable intended as its fallback is misspelled in Render —
  STRIP_WEBHOOK_SECRET (missing the E) — so the application cannot read
  it (its value was never displayed). Step-by-step entry instructions
  are delivered with this report (and saved as
  webhook-secret-entry-instructions.md). Derrick's single portal paste
  of the test secret resolves it permanently, because portal settings
  are stored in PostgreSQL and override environment values. Recommended
  cleanup, awaiting Derrick's word: delete the misspelled variable.

### 5. Outstanding defects (unchanged, Phase 2 scope)
- The Stripe-object .get() defect in the webhook and reconcile paths
  (app.py, diagnosed December 4): signature-verified deliveries crash
  with HTTP 500. ENR-3522CF therefore remains payment pending. This is
  the Phase 2 correction, together with rebuilding the local test
  harness to reproduce real Stripe-object behavior. No payment workflow
  testing has been performed in Phase 1, per instructions.
- The misspelled STRIP_WEBHOOK_SECRET environment variable (above).

## Consolidated addendum — preliminary verification checklist (December 4, 2026, 9:26 PM review)

Requested line by line; each item answered from the deployed environment or
the committed code, nothing inferred.

- Automated backups operational + restoration procedure documented: **PASS
  with one timing note.** A complete logical backup export was created
  December 4, 9:22 PM and finished successfully (Render, retained at least
  7 days); the restoration procedure is documented in
  pre-cutover-backup-and-rollback.md. Point-in-time recovery (3-day
  window) is provisioned but was still initializing at the last reading;
  a confirmation re-read is outstanding. A live restore into a temporary
  database was not performed — it costs a few cents outside the approved
  $13.30 and awaits Derrick's decision.
- Matching pre- and post-migration record counts: **PASS.** Before:
  students 2, enrollments 2, bookings 1, licenses 2, catalog 13 courses.
  After (three readings, 9:17 / 9:19 / 9:21 PM): identical in every item,
  including ENR-3522CF at $173 in its true payment-pending state.
- PostgreSQL is the authoritative storage source: **PASS.** With
  DATABASE_URL set, all reads and writes go to the database; two
  disk-wiping redeploys changed no record.
- Secure instructions for entering the Stripe test webhook signing secret:
  **PASS (delivered).** Six steps delivered with this report and saved as
  webhook-secret-entry-instructions.md; the secret is never transmitted
  through chat; expected confirmation is the portal tile showing last
  four wUJD with source (PORTAL).
- Webhook configuration intact after a restart, without a payment:
  **PASS as to configuration state.** All three readings — including
  after a manual redeploy and after a full restart — show the same
  configuration: mode test, test secret key (environment, last four
  Pqxc), webhook secret "Not set." The restart changed nothing. The
  secret itself is not yet entered; that remains Derrick's one paste
  (above), and it will persist permanently because portal settings are
  now stored in PostgreSQL.
- Final monthly expense $13.30: **PASS.** Database $6.00 + storage $0.30
  + instance $7.00, confirmed on Render's own pages; no payment method
  was requested; nothing beyond the approved configuration was purchased.
- GitHub commit references and verification evidence: **PASS.** Commits
  ffb9d78 (storage) on ce741fc (Stripe sync hardening); deploys
  dep-dc9n62u8bjmc73fn3r1g, dep-dc9n76bm8hqs7392boe0,
  dep-dc9n8hu8bjmc73fnajj0, dep-dc9n9h6k1f9s73ffkibg; three live readings
  9:17 / 9:19 / 9:21 PM; backup export completed 9:22 PM.
- ADDITIONAL REQUIREMENT — a temporary database connection failure cannot
  silently redirect records into temporary storage or overwrite existing
  records: **PASS by code verification** (commit ffb9d78, app.py storage
  section). With DATABASE_URL set: (1) load_store() calls the database
  read directly and a connection failure raises — the code comment states
  the rule and there is no except path that substitutes the file store;
  (2) save_store() writes only to the database and returns — the file
  write below it is unreachable while DATABASE_URL is set, and a failed
  database write raises instead of writing anywhere else; (3) every save
  is a single atomic upsert of the one store row (INSERT ... ON CONFLICT
  DO UPDATE), so a partial or torn write cannot occur; (4) seed_if_empty()
  reads through the same load path and no-ops when records exist, so a
  failed connection stops startup with an error rather than seeding over
  data. The one state that returns an empty store is a database that
  answers successfully with no store row yet — a first-boot empty
  database, which by definition holds no records to overwrite. This was
  verified by reading the committed code, not by deliberately breaking
  the production connection.

## Addendum — QA conditional-pass items closed (December 4, 2026, 9:29–9:33 PM)

Verified in the Render dashboard and the live site after the independent
QA review returned its conditional pass:

- Point-in-time recovery: **OPERATIONAL.** The database Recovery page no
  longer shows "initializing"; it offers restore from any timestamp in
  the past 3 days, the Restore button is enabled, and the restore dialog
  pre-filled the latest available time as December 4, 2026, 9:22 PM EST.
  This closes the one PARTIAL line in section 3 above.
- Independent backup now holds an actual database export: **PASS.** The
  logical export created December 4, 9:22 PM was downloaded from Render
  and stored in this recovery folder as
  cpr-academy-db-export-2026-12-04.tar.gz (1,841 bytes; a PostgreSQL
  directory-format dump — toc.dat plus the store table data file —
  verified by listing the archive contents).
- Misspelled environment variable: **CORRECTED.** STRIP_WEBHOOK_SECRET
  was deleted from the cpr-academy service; no other variable was
  touched and no values were displayed. The deletion triggered deploy
  dep-dc9neu7lk1mc73fshghg (live 9:32 PM, commit ffb9d78), and the site
  was verified up afterward with the full 13-course catalog. The
  configuration state therefore survived another restart unchanged. The
  webhook secret itself remains "Not set" until Derrick's portal paste
  (instructions delivered; expected tile confirmation wUJD / PORTAL).
- Concurrency evaluation and the Phase 2 corrective plan (the .get()
  defect, HTTP 500 handling, reconciliation of ENR-3522CF, concurrency
  control, duplicate protection, browser end-to-end testing) are written
  in phase-2-plan.md in this folder, including the restoration
  demonstration estimate (about $0.25 or less, awaiting Derrick's
  authorization).

## Final addendum — restoration demonstrated (December 4, 2026, ~9:36–9:40 PM)

The QA review asked for a restoration demonstration into an isolated,
temporary database. It was performed the same evening at zero cost,
without touching Render or the production database: the December 4,
9:22 PM export held in this folder was restored with pg_restore
(PostgreSQL 18.6) into a throwaway local PostgreSQL instance created for
this test only, then the instance was stopped and deleted.

- First restore pass reported only two errors, both ownership
  assignments to the Render-side role cpr_academy_db_user, which does
  not exist outside Render. After creating that role locally, the
  restore completed with no errors.
- Verified from the restored database itself: students=2,
  enrollments=2, bookings=1, licenses=2 — identical to the production
  counts before and after migration. ENR-3522CF restored in its true
  state (PENDING_PAYMENT, $173.00 expected) and ENR-SAMPLE as
  SKILLS_PASSED; both licenses restored as available; the sample booking
  intact.
- Production was not modified, disconnected, or overwritten at any
  point. Actual cost: $0.00 — the estimated $0.25 Render temporary
  database was not needed and was not purchased.
- Remaining Phase 1 items after this addendum: (1) Derrick's secure
  entry of the Stripe test webhook signing secret in the portal;
  (2) verification that the saved secret persists across a restart,
  which can only be run after that entry; (3) this report then stands
  as the final consolidated Phase 1 report for Derrick's determination.

Restoration results, in the QA review's requested form:

- Students: 2
- Enrollments: 2
- Bookings: 1
- Licenses: 2
- Courses: 13 (the live catalog, verified on the site after the
  restoration test; the course catalog is defined in the application
  code, commit ffb9d78, not in the database document)
- Production database affected: No
- Temporary database removed: Yes
- Additional expense: $0.00

## Final configuration — webhook secret entered (December 4, 2026, ~9:47 PM)

Derrick entered the Stripe TEST webhook signing secret himself, guided
step by step: Stripe sandbox (test) view → Workbench → Webhooks →
endpoint we_1Uj74zKGMoFNDkFfsBSgocZj (destination
https://cpr-academy.onrender.com/webhooks/stripe, Active, listening to
checkout.session.completed, charge.refunded, charge.dispute.created) →
revealed and copied the signing secret → Academy instructor portal,
Payments & Billing → pasted into the Webhook signing secret field, mode
left on "Test — Stripe test keys," secret-key field left blank → Save
payment settings ("Payment settings saved").

Derrick confirmed from his own screen: the WEBHOOK SIGNING SECRET tile
reads last four **wUJD** with source **(PORTAL)**, and the mode reads
Test — Stripe test keys. The secret's value never passed through chat
or through Debo. The final step — restart the service and re-read the
portal to prove the saved secret and all records persist — was started
immediately after his confirmation; its readings are appended below
when they land.

## Final verification — secret persistence across restart (December 4, 2026, 10:02–10:05 PM)

Performed after Derrick saved the test webhook signing secret. No
payment, enrollment, or checkout was initiated, and no setting was
changed.

- BEFORE the restart (portal read ~10:03 PM): Payments mode "test"
  ("Test — Stripe test keys"); Stripe secret key last four Pqxc, source
  ENVIRONMENT; webhook signing secret last four **wUJD**, source
  **PORTAL**. Dashboard: 2 enrollments, 1 session booked, 1 skills
  verified, 2 licenses available, 0 awaiting skills, 0 awaiting license.
  ENR-3522CF listed in its true state — payment pending, BLS Provider
  (Blended), $173, enrolled December 4, 2026.
- RESTART: Manual Deploy of the same commit ffb9d78 — deploy
  dep-dc9nu297lnhs7397cf2g, deployed 10:03:37 PM, service live
  10:04:15 PM.
- AFTER the restart (portal re-read ~10:05 PM): every value identical —
  mode "test," key Pqxc (ENVIRONMENT), webhook secret wUJD (PORTAL);
  dashboard counts unchanged; ENR-3522CF unchanged.

The portal-saved signing secret persists across a restart, the Academy
remains in Stripe test mode, and all student records, enrollments,
bookings, licenses, and course content are intact.

## Gate 1 determination

**Gate 1: PASS — CLOSED.** Approved December 4, 2026, by independent QA
on the documented infrastructure, restoration results, and Derrick's
final configuration confirmation. All requirements satisfied, nothing
outstanding.
Permanent storage is operational and evidenced: PostgreSQL provisioning
and always-on hosting at exactly the approved $13.30/month; migration
with matching pre- and post-migration counts; records surviving a
redeployment and multiple restarts; point-in-time recovery confirmed
operational (3-day window); a backup export created, downloaded, held
independently, and proven restorable in a live restoration
demonstration at $0.00 additional cost with production untouched;
credentials protected throughout; the misspelled environment variable
deleted; the test webhook signing secret entered by Derrick and proven
to persist across a restart; and the Academy confirmed in Stripe test
mode at every reading. Every item carried in earlier drafts of this
determination has since been resolved in the addendums above.

Phase 2 has not been started. It begins only on Derrick's authorization,
under the plan in phase-2-plan.md.
