# CPR Academy — Phase 1 Pre-Cutover Backup and Rollback Plan

December 4, 2026. Prepared before the PostgreSQL cutover, per Derrick's
Phase 1 Implementation and Cutover Requirements.

## Backup of all remaining Academy data

The Academy's entire production data store was captured in full by the
read-only evidence capture of December 4, 2026 (8:59–9:02 PM). Every
remaining record is preserved in at least one durable place:

- ENR-SAMPLE set (Sample Student, demo enrollment, demo booking, 2 sample
  licenses): generated deterministically by the application's own
  seed_if_empty() in app.py — preserved in source code, GitHub commit
  ffb9d78 and earlier.
- ENR-3522CF (Derrick's December 4 test enrollment): every field preserved
  in stripe-transaction-register.md in this folder and in the evidence-based
  migration function migrate_enr_3522cf() in app.py (commit ffb9d78).
- All payment facts: preserved in Stripe itself and in
  stripe-transaction-register.md (payment intent IDs, session IDs,
  amounts, delivery history).
- Payment settings: mode "test" and the Stripe secret key come from Render
  environment variables (unaffected by the cutover). The portal-saved
  webhook signing secret (last four wUJD) exists only as a value Derrick
  holds in his Stripe dashboard; it is re-entered by him after the cutover
  (see webhook-secret-entry-instructions.md) and thereafter persists in
  PostgreSQL. Its value has never been transmitted to or through Debo.

No other Academy data exists. No real student records exist.

## Record counts BEFORE cutover (evidence capture, December 4, 2026)

- Students: 2 (Sample Student; derrick dennis)
- Enrollments: 2 (ENR-SAMPLE — skills verified; ENR-3522CF — payment pending)
- Bookings: 1 (sample, December 8, 2026 morning block)
- Licenses: 2 (both sample, both available)
- Instructor dashboard tiles: total enrollments 2; sessions booked 1;
  skills verified 1; awaiting license 0; licenses available 2
- Courses in catalog: 13

Post-cutover counts must match these exactly (students 2, enrollments 2,
bookings 1, licenses 2) with ENR-3522CF present and still PENDING_PAYMENT.

## PostgreSQL connection and structure — verification procedure

The application creates its own structure on first connection
(CREATE TABLE IF NOT EXISTS academy_store: one row, id = 1, doc JSONB).
Verification at cutover, from the deployed environment:
1. Deploy completes and the site loads (proves the app connects — in
   database mode a failed connection fails the page, never silently
   serves an empty store).
2. Instructor dashboard shows the BEFORE counts above (proves the seed
   and the ENR-3522CF migration both landed in PostgreSQL).
3. A further redeploy is triggered and the counts are read again
   (proves persistence — Gate 1's core evidence).

## Rollback procedure (if the migration or cutover fails)

No step of the cutover destroys data, so rollback is safe at every point:
1. Preferred: in Render, remove the DATABASE_URL environment variable from
   the service and redeploy. The application returns to file storage and
   re-seeds the demo set; ENR-3522CF remains preserved in the migration
   code and the transaction register for a later attempt. The PostgreSQL
   database and its contents are untouched.
2. Alternative: in Render's deploy history, roll back to the previous
   deploy (commit ce741fc), which predates the storage change entirely.
3. The database can be deleted later if abandoned; deleting it is a
   separate, deliberate action that will not be taken without Derrick's
   direction. Until then it costs only its plan fee inside the approved
   budget.

## Financial controls

- Approved recurring budget: $13.30/month (Starter instance $7.00 +
  PostgreSQL Basic $6.00 + 1 GB storage $0.30). Nothing beyond this will
  be purchased.
- The separate testing database will NOT be purchased without additional
  authorization.
- Anticipated cost of the isolated testing environment for Gate 2, for
  approval when Gate 2 approaches: a separate test web service plus its
  own PostgreSQL Basic database — $13.30/month while testing runs
  (Starter $7.00 + database $6.30), deletable the day testing closes,
  returning spend to the approved $13.30/month. A free-tier test service
  would cut that to $6.30/month but sleeps when idle, weakening the
  persistence evidence; the paid figure is the recommended one.
