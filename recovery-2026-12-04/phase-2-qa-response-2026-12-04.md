# CPR Academy — Response to Independent QA Review: Phase 2, Step 1

December 4, 2026. QA determination on commit 5e261fd: CONDITIONAL PASS.
Items 3 and 5 are answered here from verified records. Items 1, 2, 4,
and 6 are in corrective development now; browser acceptance testing is
held until QA verifies them, as directed.

## Item 3 — Deployment status clarification

The Step 1 written report described the state at the moment it was
written (local work complete, nothing yet deployed). Deployment and
reconciliation followed in the same authorized Phase 2 sequence, after
that report was filed:

- **Current deployed commit: 5e261fd** — Render manual deploy
  dep-dc9o5ke8bjmc73fq7nk0, deployed December 4, 10:19:45 PM EST,
  service live 10:20:32 PM EST. This is the production Render service
  (cpr-academy.onrender.com) running in **Stripe test mode**.
- **Reconciliation environment:** that same deployed service — the
  instructor Reconcile action on its Payments & Billing page. No other
  environment ran a reconcile.
- **Pre-deployment backup:** no separate manual export was taken
  immediately before this deploy. The December 4, 9:22 PM export is
  held independently in this folder, and Render point-in-time recovery
  (verified operational, 3-day window) covers the deploy timestamp, so
  a restore point for the pre-deploy state exists. Stated plainly
  because QA asked directly; future deploys will take a fresh export
  first as a standing step.
- **Records changed by the deploy + reconcile:** exactly the intended
  ones. ENR-3522CF activated and license SAMP…-001 assigned to it;
  licenses available 2 → 1. No other student, enrollment, booking, or
  license record changed. Configuration unchanged (test mode; secret
  key Pqxc ENVIRONMENT; webhook secret wUJD PORTAL).

## Item 5 — ENR-3522CF reconciliation evidence

- **Verified Stripe test payment:** the enrollment's stored checkout
  session (cs_test_a0xEK8zuAVX73cVYa7k7bZFVbePuQpS7eDCs9PAM7I8zeUqpj…)
  was checked against Stripe's own record by the reconcile path —
  payment confirmed, $173.00, USD.
- **Original enrollment ID preserved:** ENR-3522CF — the same record
  created December 4; nothing was recreated.
- **Payment status updated correctly:** PENDING_PAYMENT → activated;
  the record now reads "HeartCode access code assigned — complete your
  AHA online course."
- **Activation:** performed by one click of the instructor Reconcile
  action at 10:21:52 PM EST; result message: "Reconciled with Stripe:
  1 payment(s) recovered and activated, 0 still pending, 0 could not be
  verified." Logged in the Recent Stripe activity log.
- **No additional charge:** reconciliation only reads Stripe state; no
  checkout, payment, or charge was initiated.
- **No duplicate license assignment:** exactly one license (SAMP…-001,
  a sample license) was assigned; available licenses went from 2 to 1,
  and SAMP…-002 remains available.
- Full detail: phase-2-step-2-results.md in this folder.

## Item 6 — Final Step 1 evidence (corrective round complete)

**New commit: 3535f00** — "Phase 2 Step 1 QA corrections:
duplicate-submission protection, reconcile lock restructure, real
PostgreSQL verification" — pushed to GitHub master on top of 5e261fd.
**Not deployed**; production still runs 5e261fd pending QA verification
of this evidence. $0 spent; no live service touched in this round.

- **Item 1 (duplicate submissions) — PASS.** One student holds at most
  one PENDING_PAYMENT enrollment per course with at most one live
  payable session. Resubmission reuses the enrollment and, if its
  session is still open at Stripe, the same session. Session creation
  carries idempotency key `enroll-<enrollment_id>-<attempt>`; the
  attempt advances only when a known session is superseded, so a lost
  response retries under the same key and Stripe returns the original
  session. Legitimate retries preserved: canceled checkout resumes the
  same open session; an expired session gets a fresh session on the
  same enrollment; a failed payment inside a session reuses it. New
  `dupsubmit` scenario: 9/9 PASS (double-submit → 1 enrollment,
  1 session; cancel → same session; expiry → fresh session, same
  enrollment; webhook activates; still exactly 1 enrollment).
- **Item 2 (PostgreSQL execution) — PASS, 12/12.** The app's actual
  storage code ran against an isolated local PostgreSQL (throwaway
  instance, local socket only, deleted afterward; never the production
  database): connection and seeding through the DB path; FOR UPDATE
  row lock blocks a second writer until commit; concurrent webhook +
  enrollment both land with no lost update; version conflict detected
  and refused; rollback after an injected mid-transaction failure
  leaves the store unchanged (version 7 → 7); retry after conflict
  succeeds; duplicate webhook event in DB mode yields exactly one
  license; DB-mode reconcile recovers once and 0 on the second run.
  Script: tests/test_postgres_local.py.
  *Why the first run did not do this:* the earlier check was accurate
  as far as it went — no PostgreSQL server binaries exist on this
  machine now and the test venv had no psycopg; the Phase 1
  restoration instance and its tooling were deleted after that
  demonstration, as documented. The shortfall was stopping at the
  check: pip access works here, and this round installed psycopg and a
  bundled-PostgreSQL package in minutes and ran the tests. Owned.
- **Item 4 (lock duration) — PASS.** Reconcile restructured: pending
  list snapshotted with a plain load; all Stripe session reads happen
  outside any lock; results applied inside one short transaction that
  revalidates each enrollment is still PENDING_PAYMENT before
  activating; counts computed inside the transaction so a retry cannot
  double-count. New `reconcile_race` scenario: 4/4 PASS — a webhook
  settling the enrollment mid-reconcile results in 0 recovered by
  reconcile, exactly one activation, exactly one license.
- **Full regression — PASS.** File mode: off 5/5, live 10/10,
  testcharge 6/6, reconcile 4/4, stripeobj 8/8, duplicate 7/7,
  concurrent 7/7, dupsubmit 9/9, reconcile_race 4/4 — **60/60 checks**,
  plus the 12/12 PostgreSQL checks above.

**Revised Step 1 determination: PASS on all QA items, submitted for
QA's final approval.** On approval, the next actions are: fresh backup
export, deploy 3535f00, post-deploy configuration re-read, then —
only then — the browser acceptance test.

## Items 1, 2, 4, 6 — as originally answered (superseded by Item 6 above)

- **Item 1 (duplicate submissions):** accepted into Phase 2 scope as a
  payment-integrity defect. Server-side dedupe on student + course for
  pending enrollments, a Stripe idempotency key on session creation,
  and preserved legitimate retries after failed, canceled, or expired
  sessions — in development with tests.
- **Item 2 (PostgreSQL execution testing):** an isolated local
  PostgreSQL run of the storage code — row locking, concurrent webhook
  + enrollment, version conflicts, rollback, retry, lost-update and
  duplicate protection — is being executed, with a factual explanation
  of why the first Step 1 run did not use it.
- **Item 4 (lock duration):** reconcile is being restructured so Stripe
  reads happen outside the database lock, with enrollment state
  revalidated inside a short transaction before committing.
- **Item 6 (final evidence):** updated commit references, PostgreSQL
  results, duplicate-submission results, and a revised PASS/FAIL report
  will be submitted when the corrective round lands.
