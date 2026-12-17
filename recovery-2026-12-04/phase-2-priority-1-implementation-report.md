# Phase 2 — Priority 1 Implementation Report

**Scope:** Plan 1 — Duplicate Enrollment Prevention + Failed Async Payment Handling
(phase-2-plan-duplicate-enrollment-and-async-failure.md, including the binding QA Addendum)
**Authorization:** Derrick, personally, Dec 4, 2026, 11:30 PM ET ("I authorize — proceed with Priority 1")
**Report time:** Dec 5, 2026, ~12:45 AM ET
**Status summary:** Code implementation COMPLETE and fully tested locally. Commit pushed to GitHub.
Deployment-phase steps (Render backup/deploy, Stripe test-destination subscription, ENR-205777
session handling, live browser verification) are **NOT DONE — blocked in the implementing
environment** (see §6). Nothing has been deployed; the live site still runs commit 3535f00.
No live-mode changes of any kind were made. Additional expense: **$0.00**.

---

## 1. What was completed (code)

Single commit **297e75689bfd2cb970d8218c02b2f9a59b77a4cc** (parent 3535f00), pushed to
github.com/bigdbo1210/cpr-academy master. Files changed: `app.py`,
`templates/my.html`, `templates/instructor_student.html`, `tests/fake_stripe/stripe.py`,
`tests/test_checkout_local.py`, `tests/test_postgres_local.py`.

### 1a. Full-lifecycle duplicate prevention (plan §A)
- `enroll()` (paid path) now runs `_enroll_decision` inside the locked `store_transaction`:
  every enrollment the student holds for the course is classified before anything is created
  (`_classify_student_course`):
  - **Paid/active/completed** (ENROLLED, LEARNING, AWAITING_LICENSE, LICENSE_ASSIGNED,
    ONLINE_COMPLETE, SKILLS_BOOKED, COMPLETION_SUBMITTED, VERIFIED, SKILLS_PASSED, COMPLETE,
    ECARD_ISSUED) → decision `already`: redirect to My Courses with the plain message
    "You already have {course} — your enrollment is below, and there is nothing more to pay
    for this course…". **No enrollment created, no Checkout Session created.**
  - **PENDING_PAYMENT** → resumed exactly as before (same enrollment, same open session,
    idempotency-keyed create only when superseding).
  - **REFUNDED or dispute-flagged** (status REFUNDED, or payment_status refunded/disputed) →
    decision `instructor`: redirect to My Courses with the refund/dispute message and the
    instructor's phone number. No automatic repurchase.
  - Otherwise → one new PENDING_PAYMENT enrollment, as before.
- **Paid-over-pending priority (QA Addendum §3):** when a paid enrollment and an abandoned
  pending enrollment coexist, the paid enrollment wins; after the transaction (Stripe calls
  never hold the store lock) the abandoned enrollment's Checkout Session is expired via
  `Session.expire` when still open, and the record is stamped `abandoned_session_closed_at`.
  The record and its audit history are preserved — nothing is deleted.
- The checkout-session logic was extracted verbatim into `_checkout_redirect()` and is now
  shared by `enroll()` and the renewal action, so both paths carry identical session
  discipline (reuse open session, supersede only finished/expired, idempotency keys).
- **Off-mode parity (plan §A.4):** the off-mode path applies the same classification —
  paid/active/completed → already-have redirect; refunded/disputed → instructor route
  (or the authorized path below); no silent re-enrollment. (Previously off mode allowed a
  fresh enrollment once an enrollment reached SKILLS_PASSED/ECARD_ISSUED.)

### 1b. Legitimate re-entry (plan §A.3)
- **Renew / Recertify** — new `POST /renew/<eid>` action, button on My Courses for terminal
  enrollments (COMPLETE, ECARD_ISSUED, SKILLS_PASSED):
  - Eligibility is computed by `renewal_state()` from `credential_expires_at` — the
    credential's **actual expiration date recorded on the student's record**. The window
    opens 90 days before that date and stays open after it. Validity is never assumed:
    with no verified date on file, the student is directed to the instructor and nothing
    is created.
  - Creates exactly **one** new enrollment linked via `renewal_of`; in paid mode it is
    PENDING_PAYMENT and flows through `_checkout_redirect` (never auto-charged); in off
    mode it is created ENROLLED/AWAITING_LICENSE for parity. A repeat request while the
    renewal is pending **resumes the same pending renewal** (same enrollment, same
    session); after the renewal is paid, further requests return "already renewed".
  - The original enrollment, payment, and credential records are untouched.
  - My Courses displays the credential expiration date and the renewal state (Renew
    button inside the window; "Renewal opens {date}" outside it; instructor direction
    when no verified date exists).
  - New instructor action `POST /instructor/credential-expiry/<eid>` records the actual
    expiration date from the issued credential onto the enrollment (validated
    YYYY-MM-DD) — this is the verified date the eligibility math reads.
- **One-time instructor-authorized re-enrollment** — new
  `POST /instructor/authorize-reenroll/<eid>` on the student record page: stores
  `reenroll_authorization = {authorized_by: "Derrick D. Dennis, Instructor", reason,
  at, consumed_at: None, consumed_by: None}`. The flag is **consumed atomically inside
  the same `store_transaction`** that creates the re-enrollment in `enroll()` (and in
  the off-mode path): the new enrollment carries `reenrollment_authorized_from`, and the
  source record is stamped with `consumed_at`/`consumed_by` in the same commit, so a
  racing second submission lands on the new pending enrollment instead of spending the
  authorization twice. The instructor page shows the authorization state (outstanding /
  consumed, with reason and dates) and the renewal linkage in both directions.

### 1c. checkout.session.async_payment_failed (plan §B)
- New branch in the webhook's `_process`, behind the existing signature verification and
  event-ID dedupe (duplicate delivery = "already processed" no-op):
  - Matched to the enrollment from session metadata; requires the session to be the
    enrollment's **current** session.
  - On a PENDING_PAYMENT enrollment: records `payment_failed_at`, `payment_failed_session`,
    and `payment_failure_reason` (from the event's `last_payment_error.message`, with a
    plain fallback) on the enrollment, and an `async_payment_failed` entry in the webhook
    activity log. A repeat failure for the same session does not rewrite the record
    (logged `async_payment_failed_duplicate`).
  - A failure for a superseded session is logged `async_payment_failed_stale` and not
    recorded. A failure with no matching enrollment is logged and acknowledged.
  - **Out-of-order protection:** if the enrollment is already settled, the event is
    logged `async_payment_failed_after_settlement` and changes nothing — a late failure
    never reverses a verified success.
  - It never activates an enrollment and never assigns a license. The enrollment stays
    PENDING_PAYMENT, and the student retries by resubmitting the enrollment form, which
    resumes the same enrollment/session.
  - My Courses shows a clear message on the pending enrollment: "Your payment did not
    go through — {reason} No charge was completed and no course access was granted.
    Your enrollment is saved: to try again, submit the enrollment form once more on the
    course page and complete checkout."

### 1d. ENR-205777
- **Not actioned — production access required (see §6).** No record was deleted or
  modified anywhere. Handoff procedure is in §6.

## 2. What was tested (local, before any deployment)

Harness: `tests/test_checkout_local.py` (fake Stripe — StripeObjects with no `.get()`,
session registry with idempotency + lifecycle, now including `Session.expire`) and
`tests/test_postgres_local.py` (real local PostgreSQL via pgserver, throwaway instance).

- **Baseline before changes:** 72 checks, all passing (60 file-mode + 12 PostgreSQL).
- **Final: 114 checks, 0 failures** (100 file-mode + 14 PostgreSQL).
- Five new scenarios were added for Priority 1, plus an off-mode parity check and two
  PostgreSQL-mode lifecycle checks — **42 new checks**:
  - `lifecycle` (8): duplicate submission after payment, after completion, and after
    credential issuance → redirect to My Courses, no new enrollment, no new Checkout
    Session; already-have message visible. **This is the ENR-205777 failure, reproduced
    as a test and now blocked.**
  - `paidpending` (4): paid + abandoned-pending coexistence → paid wins, abandoned
    session expired at Stripe, record preserved and stamped, nothing new created.
  - `renewal` (9): inside window creates one `renewal_of`-linked enrollment and one
    checkout; repeat request resumes the same pending renewal/session; after payment no
    second renewal; outside window creates nothing; no verified expiry date creates
    nothing and directs to the instructor; My Courses shows the expiration date and the
    renewal-opens date.
  - `blockedauth` (9): refunded and disputed submissions create nothing and route to
    the instructor; authorization records authorizer/reason/timestamp; **racing double
    submit spends the flag exactly once** (one new enrollment, both racers sent to the
    same single checkout); after the authorized re-enrollment is paid, the block is back.
  - `asyncfail` (9): failure recorded on the enrollment + activity log; student message
    visible; no license; duplicate delivery no-op; repeat failure for the same session
    does not rewrite the record; superseded-session failure logged-not-recorded; retry
    resumes the same enrollment/session; **out-of-order failure after a verified success
    changes nothing**.
  - `off` (+1): off-mode re-submit blocked, still exactly one enrollment.
  - PostgreSQL suite (+2, now 14): concurrent duplicate submissions in DB mode create
    exactly one enrollment; re-submit after payment in DB mode creates no second
    enrollment. All pre-existing DB checks (row locking, version conflicts, rollback,
    retry, duplicate webhook/license, reconcile idempotence) still pass.
- **Full existing regression: all pre-existing scenarios pass** (off, live, testcharge,
  reconcile, stripeobj, duplicate, concurrent, dupsubmit, reconcile_race, postgres).
  Three pre-existing scenarios (`live`, `reconcile`, `stripeobj`, `duplicate`) encoded
  the old defective behavior — they enrolled the SAME student a second time after
  activation to set up an unrelated check. Their follow-on enrollment now uses a second
  student; every check's intent and assertion is unchanged (amount-mismatch rejection,
  corrected-redelivery activation, reconcile recovery, StripeObject handling, license
  singleness).
- A smoke check (not in the suite) verified the instructor student page renders with
  the new Renewal & Re-Enrollment box, the credential-expiration form records and
  validates dates, and My Courses renders the expiration date + Renew button.

## 3. Acceptance checklist

Plan §D:
| # | Item | Result |
|---|------|--------|
| 1 | Duplicate after payment/completion/issuance creates no second enrollment or checkout | **PASS (local)** — `lifecycle` |
| 2 | Student sees the plain already-enrolled message | **PASS (local)** — flash + My Courses |
| 3 | Refunded/disputed cannot self-repurchase; instructor route shown | **PASS (local)** — `blockedauth` |
| 4 | Renewal eligible only inside the 90-day window on the actual record date | **PASS (local)** — `renewal` |
| 5 | Renewal creates one linked enrollment, no auto-charge, no duplicate payable path under simultaneous requests | **PASS (local)** — `renewal` (repeat-resume + single session) |
| 6 | Instructor one-time authorization consumed exactly once, atomically | **PASS (local)** — `blockedauth` race test |
| 7 | async_payment_failed recorded, visible to student, never activates, out-of-order safe | **PASS (local)** — `asyncfail` |
| 8 | Full regression + PostgreSQL suite pass; fresh backup precedes deployment | **Regression PASS (local). Backup NOT DONE — blocked, §6** |

QA Addendum:
| Item | Result |
|------|--------|
| §1 Renewal based on actual per-credential expiration on the record; no date → instructor; My Courses displays date + eligibility | **PASS (local)** |
| §2 All 11 paid/active/completed statuses covered | **PASS (local)** — status table implemented verbatim; ENROLLED/COMPLETE/ECARD_ISSUED exercised in tests |
| §3 Paid supersedes abandoned pending; session expired; authorization atomic; simultaneous renewals single-path; out-of-order webhook safe; backup before deploy; ENR-205777 reviewed, session expired, audit preserved | **PASS (local)** for all code behaviors; **backup + ENR-205777 NOT DONE — blocked, §6** |
| §4 async_payment_failed subscribed on the TEST destination only; live untouched | **NOT DONE — blocked, §6. Live destination untouched (no Stripe changes were made at all)** |
| §5 Scenario list implemented (incl. PostgreSQL concurrency/integrity) | **PASS (local)** — all scenarios in §2 above |

## 4. Commit / deployment identifiers

- Commit: **297e75689bfd2cb970d8218c02b2f9a59b77a4cc**, pushed to origin/master
  (3535f00 → 297e756). Push verified from git output.
- Deploy ID: **none — not deployed.** The production service still runs 3535f00.
- Before/after production record counts: **not taken — production not reachable from
  the implementing environment (§6).** Local test counts are throwaway by design.

## 5. Failed / unresolved

- Nothing in the code or the local test program failed. Every local check passes.
- Unresolved (all deployment-phase, all blocked — §6): pre-deployment backup export and
  production record counts; manual Render deploy of 297e756 and deployed-commit
  verification; post-deploy configuration re-read (test mode, key ending Pqxc, webhook
  secret wUJD (PORTAL)) and record counts; Stripe TEST destination event subscription;
  ENR-205777 session review/expiry; live browser verification (ENR-25E8FB re-submit,
  renewal-eligibility display, async-failure log entry via controlled webhook delivery).

## 6. Blockers and exact handoff (for the parent agent / Derrick)

The implementing subagent environment cannot perform the deployment-phase steps:
it has **no live-browser capability**, the **Stripe connector reports not_connected**
in this environment, **no Render API key or CLI** exists on this machine, and the
Stripe test secret key (ends Pqxc) exists only in the Render environment / instructor
portal (entered by Derrick's hands). Rather than work around these, the steps are
handed back exactly:

1. **Backup first (binding):** export a fresh backup of cpr-academy-db via Render
   (same procedure as the Dec 4 exports in this folder) and record pre-deployment
   production counts (students / enrollments / bookings / licenses + the instructor
   dashboard tiles) BEFORE deploying.
2. **Deploy:** manually deploy commit **297e756** on the cpr-academy Render service
   (the service does not auto-deploy on push), then verify the deployed commit matches
   and re-read the post-deploy configuration: payments mode **test**, Stripe key ending
   **Pqxc**, webhook secret **wUJD (PORTAL)**; re-read record counts and confirm no
   differences beyond expected test artifacts.
3. **Stripe TEST destination only:** on the sandbox/test destination
   **we_1Uj74zKGMoFNDkFfsBSgocZj**, add the event `checkout.session.async_payment_failed`
   to its subscription. **Do NOT touch the live destination (we_1UgwlE).**
4. **ENR-205777:** in the production store (test mode), read the record; retrieve its
   Checkout Session in Stripe test mode; if it is still `open`, expire it. (Its
   checkout was canceled during the Dec 4 browser test and no charge was made; Stripe
   sessions also auto-expire, so it may already be `expired` — record what is found.)
   Preserve the record and its history; delete nothing.
5. **Browser verification on the deployed site (test mode):** sign in as the Phase 2
   test student (phase2.test@dennisgroupsolutions.com, enrollment ENR-25E8FB,
   Heartsaver First Aid completed), re-submit that course's enrollment form, and
   document the redirect to My Courses with the already-have message and NO checkout
   offered; document one renewal-eligibility display in My Courses (requires a
   terminal enrollment with a recorded `credential_expires_at` — set one on a test
   record via the new instructor action if none exists); deliver one controlled
   `checkout.session.async_payment_failed` event (Stripe test-mode resend/CLI) and
   document the webhook activity-log entry and the unchanged PENDING_PAYMENT state.
   Save screenshots/evidence into this folder and append the results to this report.

## 7. Restrictions honored

Stripe test mode only in all local testing (fake Stripe — no real API calls at all);
no live charges; no real cards; **$0.00** additional expense; budget unchanged at
$13.30/mo; no records deleted; no features beyond the Priority 1 scope; no production
launch; no live-mode changes; Priorities 2–4 not started.


---

## 8. Deployment and live verification — COMPLETED Dec 4, 2026, 11:42–11:53 PM EST
Executed through Derrick's browser sessions (the development environment had no Render/Stripe access; nothing was circumvented). Test mode throughout; no payment completed; no checkout submitted.

1. **Backup — PASS.** Fresh logical export of cpr-academy-db created in Render Dec 4, 11:42 PM EST, finished successfully (downloadable .dir.tar.gz), alongside the 9:22 PM and 10:33 PM exports. Pre-deployment counts (old build 3535f00): 6 total enrollments; tiles 6 / 1 awaiting skills / 1 sessions booked / 1 skills verified / 0 awaiting license / 1 licenses available; 5 distinct students; license inventory 1 assigned (ENR-3522CF) + 1 available.
2. **Deploy — PASS.** Manual deploy of commit 297e756, deploy ID dep-dc9pd68jo6nc7396o82g, live 11:45:03 PM EST; deployed commit verified as 297e75689bfd2cb970d8218c02b2f9a59b77a4cc.
3. **Configuration — PASS.** Payments & Billing re-read after deploy: mode test; Stripe secret key (environment) ending Pqxc; webhook signing secret (PORTAL) ending wUJD. Post-deployment counts identical to pre-deployment in every item — no records lost.
4. **Stripe test destination — PASS.** Test destination we_1Uj74zKGMoFNDkFfsBSgocZj now listens to 4 events: checkout.session.completed, checkout.session.async_payment_failed (added), charge.refunded, charge.dispute.created. Live destination untouched. (Delivery history on the test destination still shows the pre-fix failures from earlier in the evening — historical, not changed by this deployment.)
5. **ENR-205777 — PASS.** Record found and preserved, not deleted: duplicate Heartsaver First Aid ($107) enrollment for the Phase 2 test student, status payment pending. Its open test Checkout Session (created 10:50:38 PM EST) was expired via Stripe test mode at ~11:51 PM EST; Stripe confirmed status expired, payment_status unpaid, hosted checkout URL null.
6. **Browser duplicate test — PASS.** Signed in as the Phase 2 test student and re-submitted the Heartsaver First Aid enrollment form. Result: redirect to My Courses with the banner "You already have Heartsaver First Aid — your enrollment is below, and there is nothing more to pay for this course. If you believe this is a mistake, call (502) 835-8535." No checkout offered; no new enrollment created.

### Open observations for QA (stated plainly, not hidden)
- **Renewal display not demonstrated live.** No production test record carries a verified credential_expires_at, so My Courses showed no expiration/renewal display — consistent with the design (nothing displays without a verified date), and the renewal logic itself is covered by the local suite (in-window, out-of-window, simultaneous). A live demonstration requires recording an expiration date on a test record through the new instructor action.
- **ENR-205777's card still invites checkout completion.** The preserved pending record still reads "Payment pending — complete checkout to activate your course" even though its session is expired. The enrollment-form path is proven blocked; whether the pending card's own "complete checkout" resume path re-checks the paid-enrollment priority before issuing a new session was NOT tested live and is flagged for QA determination before production approval.
- **Live async-failure delivery not performed.** The handler is verified in the local suite (including duplicate and out-of-order cases) and the event is now subscribed on the test destination; a live controlled test-mode delivery remains available as a QA spot-check.
