# Implementation Plan 1 — Duplicate Enrollment Prevention + Failed Async Payment Handling
Prepared Dec 4, 2026, for QA review and Derrick's final authorization. PLANS ONLY — nothing implemented, deployed, or charged. Stripe test mode exclusively when testing begins.

## A. Duplicate enrollment prevention

### Current state (verified in app.py, commit 3535f00)
- `enroll()` (paid path, ~line 776–807) reuses an existing enrollment ONLY when a `PENDING_PAYMENT` enrollment exists for the same student + course. One pending enrollment and one live payable Checkout Session per attempt is already enforced, with Stripe idempotency keys (`enroll-<enrollment_id>-<attempt>`).
- The gap, proven by the Dec 4 browser test: once an enrollment leaves PENDING_PAYMENT (ENROLLED, LEARNING, AWAITING_LICENSE, LICENSE_ASSIGNED, ONLINE_COMPLETE, SKILLS_BOOKED, COMPLETION_SUBMITTED, VERIFIED, SKILLS_PASSED, COMPLETE, ECARD_ISSUED), the check finds nothing and a fresh enrollment + fresh payable checkout is created. A student who already paid and completed First Aid was offered a second $107 checkout. No second charge occurred (test canceled), but the path exists.

### Design
1. **Full-lifecycle duplicate check, server-side, inside the existing store transaction.** Before creating any enrollment or Checkout Session in paid mode, look up ALL enrollments for (student_id, course_id) and branch:
   - `PENDING_PAYMENT` → existing behavior: resume/reuse that enrollment and its live session (unchanged).
   - Any paid/active/completed status (ENROLLED, LEARNING, AWAITING_LICENSE, LICENSE_ASSIGNED, ONLINE_COMPLETE, SKILLS_BOOKED, COMPLETION_SUBMITTED, VERIFIED, SKILLS_PASSED, COMPLETE, ECARD_ISSUED) → **do not create anything.** Redirect to My Courses with a plain message: "You already have this course — here is your enrollment." No Checkout Session is created, so no payable path exists.
   - `REFUNDED` → do not auto-sell again; direct the student to contact the instructor (a refund may be disputed or intentional; instructor decides).
2. **Legitimate re-entry is preserved by explicit paths, never by silent duplication:**
   - *Renewals / recertifications* (eCards are valid two years): an enrollment in a terminal state (COMPLETE, ECARD_ISSUED, SKILLS_PASSED) older than a defined window may be re-purchased ONLY through an explicit "Renew / Recertify" action on My Courses, which creates a clearly-marked new enrollment linked to the prior one (`renewal_of` field). Default window proposal: renewal opens 90 days before the credential's two-year expiry; outside the window, the redirect in (1) applies. **Decision for Derrick: confirm the 90-day window or name another.**
   - *Instructor-authorized re-enrollment:* an instructor action on the enrollment record ("Authorize re-enrollment") sets a one-time flag the enroll path honors once, then clears. Covers corrections, employer re-buys, and edge cases without weakening the default block.
3. **Race safety:** the check and the create happen in the same version-checked `store_transaction` used by the Phase 2 concurrency controls, so two simultaneous submissions cannot both pass the check. Browser button behavior is unchanged (server-side protection is the control; no reliance on disabling the button).
4. **Off-mode parity:** the free/off enrollment path (~line 884) already skips SKILLS_PASSED / ECARD_ISSUED; align it to the same status table so both paths behave identically.

### Data changes
- One optional field on new renewal enrollments: `renewal_of` (prior enrollment ID). No migration of existing records; absent field = not a renewal. Existing records untouched.

## B. Failed asynchronous payment handling

### Current state
- Webhook handles `checkout.session.completed` and `checkout.session.async_payment_succeeded` (line ~1288). There is **no handler for `checkout.session.async_payment_failed`** — the gap found in the Dec 4 controlled tests. A delayed payment that ultimately fails leaves the enrollment at PENDING_PAYMENT with no log entry. No access is granted (safe), but the failure is invisible.

### Design
1. Add `checkout.session.async_payment_failed` to the webhook handler: verify signature (existing path), resolve the enrollment from metadata, and — only if the enrollment is still PENDING_PAYMENT — record the failure in the webhook activity log and on the enrollment (`payment_failed_at`, `payment_failure_reason` from the session object, converted with the same `.to_dict()` discipline as the Phase 2 fix). Status stays PENDING_PAYMENT so the student can retry checkout on the same enrollment (existing attempt/session logic already supports this); **never activate, never assign a license.**
2. Subscribe the event on both Stripe endpoints (test and live destinations) — a dashboard configuration step at deploy time, done by Debo in test, and by Derrick's hands for live when the live flip is separately authorized.
3. Idempotency: a duplicate async-failure delivery for an already-recorded failure is a no-op (event-ID dedupe already in place); an async-failure arriving after a successful activation is logged as informational and changes nothing.

## Testing (all Stripe test mode; no real charges)
- Local harness: extend the fake-Stripe suite — duplicate submission against an ACTIVE enrollment, a COMPLETE enrollment, and an ECARD_ISSUED enrollment (no new enrollment, no session created); REFUNDED redirect; renewal-window and instructor-flag paths create exactly one linked enrollment; async-failure event → logged, still pending, no license; duplicate async-failure → no-op.
- Local PostgreSQL suite: concurrent double-submit in database mode produces exactly one enrollment.
- Browser verification (the acceptance standard): sign in as the Dec 4 test student who completed First Aid, re-submit the enrollment form, and document that the result is the redirect to the existing enrollment with **no checkout offered**; run one async-failure scenario via controlled webhook delivery and screenshot the activity log entry.
- Full regression: the existing 60+ checks must pass unchanged.

## Deployment and rollback
- Fresh PostgreSQL backup export + record counts before deploy (standing Phase 2 rule).
- Single commit, manually deployed on Render (Render does not auto-deploy this service), deployed commit verified against GitHub.
- Rollback: redeploy the prior commit (3535f00); the only data change is one optional field, so rollback needs no data restoration.

## Cost
$0.00 additional. Monthly infrastructure remains $13.30.

## Open decisions for Derrick / QA
1. Renewal window: 90 days before two-year expiry (proposed) or another rule. → **QA approved 90 days with safeguards (see Addendum). Awaiting Derrick's final authorization.**
2. REFUNDED handling: instructor-contact redirect (proposed) vs. allowing repurchase. → **QA approved instructor-contact. Awaiting Derrick's final authorization.**

---

# Addendum — QA Required Safeguards (Independent QA Review, Dec 4, 2026)
Determination: APPROVED WITH REQUIRED SAFEGUARDS, subject to Derrick's final authorization. The following are binding on the implementation and override the plan where they differ.

## 1. Renewal and recertification
- The 90-day window is calculated from the **actual credential expiration date** on the student's record — validity periods are per-course/per-credential, never assumed uniform.
- My Courses displays the credential expiration date and renewal eligibility when verified information is available.
- The prior enrollment, its payment history, and credential records are preserved untouched; the renewal enrollment links to the original (`renewal_of`).
- Renewal is never auto-charged; it always requires the student's own action through checkout.

## 2. Refunded and disputed payments
- No automatic repurchase after a refund or dispute (the webhook already handles charge.refunded / charge.dispute.created — the enroll path must treat both REFUNDED and dispute-flagged enrollments the same way).
- Re-enrollment requires instructor authorization, recorded on the record with authorizer, reason, and timestamp.

## 3. Full-lifecycle duplicate protection — additions
- **Priority rule:** an existing paid enrollment takes priority over an abandoned pending enrollment for the same student + course. Where both exist, the student is directed to the paid enrollment; the abandoned pending enrollment is left in place (audit history preserved) and its Checkout Session is expired if still open, so it can never activate later.
- Simultaneous renewal requests cannot generate duplicate payable sessions (same transaction + idempotency discipline as enrollment).
- One-time instructor authorization is **consumed atomically** inside the same store transaction that creates the re-enrollment — a race cannot spend it twice.
- An abandoned Checkout Session must not be able to produce an unintended second activation: activation remains PENDING_PAYMENT-only, and expiring abandoned sessions (above) removes the path entirely.
- **ENR-205777** (the duplicate test enrollment created by the Dec 4 browser test): review it, preserve its audit history, and safely expire its Checkout Session if still open. **No record is deleted.**

## 4. Failed asynchronous payments — additions
- Signature verification and enrollment/session matching use the existing verified webhook path (no separate, weaker route).
- The failure, its timestamp, and the session it belongs to are recorded; the student sees a clear payment-failure message on My Courses / the enrollment (not silence).
- Retry path preserved on the same enrollment.
- **Out-of-order protection:** an async-failure event that arrives after a verified successful payment for the same enrollment changes nothing — it is logged as informational only. A failure can never reverse a success.
- Webhook event subscription for `checkout.session.async_payment_failed` is configured and tested on the **sandbox (test) destination only**. The live destination is not touched until production authorization.

## 5. Regression and browser acceptance — added scenarios
Duplicate after successful payment; duplicate after course completion; duplicate after credential issuance; paid enrollment coexisting with an abandoned pending duplicate; renewal inside the window; renewal outside the window; simultaneous renewal requests; refunded handling; disputed handling; one-time instructor-authorized re-enrollment (including a race attempt); failed async payment; duplicate webhook delivery; out-of-order webhook events; PostgreSQL concurrency and transaction integrity. All existing regression checks must continue to pass.

## 6. Deployment and rollback — addition
- Rollback caveat, stated plainly: rolling back to commit 3535f00 would reopen the payable duplicate path this plan closes (the old code has no full-lifecycle check). If a rollback is ever required, it is paired with the standing safeguard that the Academy remains in test mode with no production launch, and the rollback report must name the reopened defect explicitly. Rollback never deletes or alters records created under the new build (the only data change is the optional `renewal_of` field and authorization/failure metadata, all ignored by the old code).
