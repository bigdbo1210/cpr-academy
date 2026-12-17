# CPR Academy — Phase 2: What Was Just Completed (QA Corrective Round)

Written December 4, 2026, at Derrick's request — a plain record of the
Phase 2 work most recently finished.

## The work just finished

Independent QA reviewed the first Phase 2 build (commit 5e261fd) and
gave it a conditional pass with four requirements. All four are now
complete in a new build:

**Commit 3535f00** — "Phase 2 Step 1 QA corrections:
duplicate-submission protection, reconcile lock restructure, real
PostgreSQL verification." Pushed to GitHub (bigdbo1210/cpr-academy,
master), on top of 5e261fd. **Not deployed** — production still runs
5e261fd until QA gives final Step 1 approval. Nothing was deployed in
this round, no live service or dashboard was touched, no payment of
any kind was run, and $0 was spent.

### 1. Duplicate enrollment submissions — fixed

A payment-integrity defect QA moved into Phase 2 scope: in paid modes,
every form submission created a new pending enrollment. Now:

- One student holds at most one payment-pending enrollment per course,
  and that enrollment has at most one live payable checkout session.
- Submitting again reuses the existing enrollment; if its checkout
  session is still open at Stripe, the student returns to that same
  session instead of getting a second one.
- Every session creation carries a Stripe idempotency key
  (`enroll-<enrollment_id>-<attempt>`), so a retried creation returns
  the original session rather than a second payable session. The
  attempt number advances only when a known session is replaced.
- Legitimate retries still work: cancel a checkout and resubmitting
  resumes the same open session; let a session expire and a fresh
  session opens on the same enrollment; a failed payment inside a
  session reuses that session.
- Test result: the new `dupsubmit` scenario passes 9/9 — double-submit
  produces exactly 1 enrollment and 1 session, and the enrollment still
  ends as exactly one record after activation.

### 2. Reconcile lock duration — fixed

Reconcile used to hold the database row lock while waiting on Stripe.
It now snapshots the pending list first, makes all Stripe calls
outside any lock, and applies results inside one short transaction
that rechecks each enrollment is still payment-pending before
activating it. A new race test passes 4/4: if a webhook settles the
same enrollment while reconcile is mid-flight, reconcile recovers 0,
and the enrollment is activated exactly once with exactly one license.

### 3. PostgreSQL execution testing — done for real

QA required the concurrency evidence against an actual PostgreSQL,
not file mode. The app's own storage code ran against an isolated
local PostgreSQL instance (throwaway, local only, deleted afterward;
the production database was never connected to). **12 of 12 checks
passed:** connecting and seeding through the database path; the row
lock genuinely blocking a second writer until the first commits;
concurrent webhook and enrollment operations both landing with no lost
update; a version conflict detected and refused; a transaction rolling
back cleanly after an injected failure (record absent, version
unchanged); retry after a conflict succeeding; a duplicate webhook
event in database mode producing exactly one license; and database-mode
reconcile recovering an enrollment once and zero times on a second run.

Why the first Step 1 run did not do this, stated plainly: the Phase 1
restoration instance and its tooling had been deleted after that
demonstration, so no PostgreSQL binaries or driver were present when
the first run checked. That part was accurate — the shortfall was
stopping at the check instead of installing what was needed. This
round installed the driver and a bundled PostgreSQL and ran the tests.

### 4. Full regression — all passing

60 of 60 checks across nine scenarios (off, live, testcharge,
reconcile, stripeobj, duplicate, concurrent, dupsubmit,
reconcile_race), plus the 12 of 12 PostgreSQL checks above.

## Where Phase 2 stands

- Step 1 corrective development: complete, including this QA round.
- Step 2 (deploy + ENR-3522CF reconciliation): complete — the $173
  test enrollment is activated with exactly one license, no new charge.
- Step 3 (browser acceptance testing): not started — held until QA
  verifies the evidence above, per QA's direction.
- Next actions on QA's final Step 1 approval: fresh backup export,
  deploy commit 3535f00, configuration re-read, then the browser
  acceptance test.
