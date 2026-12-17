# CPR Academy — Phase 2 Complete Test Results for QA

**Date:** December 4, 2026 (evening, America/Kentucky/Louisville)
**Prepared by:** Debo (Chief of Staff), per QA's Final Phase 2 Direction of December 4, 2026
**Build under test:** commit 3535f00, deployed on Render (cpr-academy), Stripe TEST mode throughout. No live payment at any point.
**Companion documents:** phase-2-controlled-tests-results.md · student-auth-audit-2026-12-04.md · course-inventory-and-alignment-findings.md

---

## 1. The ten outstanding payment tests — documented results

### Verified through actual browser testing (production service, test mode)

| # | Scenario | Result | Evidence |
|---|---|---|---|
| 1 | Failed payment | **PASS** | New enrollment ENR-DC1B8D (Phase2 Fail Student). Stripe declined test card 4000000000009995 inline: "Your card has insufficient funds." Enrollment remains "Payment pending," no activation, no entry in the activity log. |
| 2 | Canceled checkout | **PASS** | New enrollment ENR-926628 (Phase2 Cancel Student). Backing out of Stripe Checkout lands on the site's "Checkout Canceled" page: "No payment was taken and your enrollment was not activated." Status: Payment pending. |
| 3 | Duplicate enrollment submission through the browser | **FAIL** | Signed in as the existing student (phase2.test@dennisgroupsolutions.com) whose Heartsaver First Aid enrollment ENR-25E8FB is ACTIVE and online-complete, re-submitting the enrollment form created a SECOND enrollment, ENR-205777 (Payment pending), and presented a fresh $107 Stripe Checkout. No payment was made (checkout canceled — no second charge), but the duplicate record exists and the student now sees two enrollments for the same course. Root cause in §2. |
| 4 | Duplicate reconciliation | **PASS** | Reconcile clicked once on the live service: "Reconciled with Stripe: 0 payment(s) recovered and activated, 3 still pending, 0 could not be verified." ENR-25E8FB unchanged — one activation, one certificate code (DBO-2026-F7B7EA), licenses available still 1. |
| 5 | Restart and redeployment persistence | **PASS** | Manual redeploy dep-dc9okfmk1f9s73fk3r60 (same commit 3535f00), live 10:52:05 PM ET. Before/after identical: enrollments 6→6, awaiting skills 1→1, booked 1→1, verified 1→1, licenses 1→1; ENR-25E8FB intact (Online complete, quiz 100%, cert code intact); three pending enrollments still pending; mode test, key Pqxc (ENVIRONMENT), webhook secret wUJD (PORTAL). Note: total is 6, not the 5 originally expected — the +1 is ENR-205777, created by the Test 3 FAIL before the redeploy; the redeploy itself lost nothing. |

### Verified through controlled webhook / integration testing (local harness, commit 3535f00)

Full detail: phase-2-controlled-tests-results.md — 30/30 checks (26 harness + 4 real-SDK probe).

| # | Scenario | Result | Evidence |
|---|---|---|---|
| 6 | Duplicate webhook delivery | **PASS** | Same event redelivered → 200 "already processed," exactly one activation and one license; atomic seen-check inside the store transaction plus the PENDING_PAYMENT hard guard. |
| 7 | Invalid webhook signature | **PASS** | Real Stripe SDK raises SignatureVerificationError on tampered payload/wrong secret; app answers 400 "invalid signature," changes no state, does not mark the event processed, logs the rejection; a later valid delivery still activates. (Consistent with the five real 400 rejections observed in production on Dec 4 before the secret was corrected.) |
| 8 | Incorrect payment amount | **PASS** | Overpayment (9999¢) and 1-cent underpayment (8299¢) both rejected 400, not marked processed; corrected redelivery of the same event activates. |
| 9 | Delayed payment confirmation | **PASS, with a documented gap** | `completed` with payment_status "unpaid" rejected 400; `async_payment_succeeded` activates identically. **Gap:** `checkout.session.async_payment_failed` has no handler branch — acknowledged 200 and marked processed; the enrollment stays PENDING_PAYMENT with no log entry. Bounded impact (no access granted; the student's retry path is intact), recorded as a known gap for QA's disposition. |
| 10 | Expired checkout | **PASS** (code inspection + harness retry test) | `checkout.session.expired` is not handled in app.py — acknowledged, no state change, enrollment stays PENDING_PAYMENT. On resubmission the same enrollment is reused and a fresh session supersedes the expired one (attempt 2, idempotency key enroll-<id>-2); paying it activates the original enrollment. No duplicate is created on this path. |

**Tally: 9 PASS, 1 FAIL (Test 3), 1 documented gap inside a PASS (Test 9).**

## 2. Test 3 root cause (from the code)

In `enroll()` (app.py, from line 752), `_find_or_create_pending` searches only for an existing enrollment whose status is exactly `PENDING_PAYMENT` for that student + course. If the student's existing enrollment is in any other state — active, online-complete, verified — the lookup finds nothing and a new PENDING_PAYMENT enrollment and a new checkout are created. The duplicate protection added in commit 3535f00 therefore covers double-submission *while a payment is pending* (the case the harness tested) but not re-enrollment *after* activation or completion (the case the browser test exercised). In production terms: a student who has already paid could pay a second time for the same course.

**Proposed correction (submitted for QA approval — not implemented):** before creating a new enrollment, check for any existing non-terminal enrollment for the student + course; if one is active or complete, route the student to it (dashboard / success page) instead of creating a new enrollment or checkout. Add a harness scenario and a browser retest for the completed-enrollment case.

## 3. Student authentication (QA item 4)

Full audit: student-auth-audit-2026-12-04.md. **Classification: CRITICAL security defect requiring correction before launch.** `POST /resume` (app.py:902–912) accepts only an email address and sets the student session — no password, no token, no emailed link, no expiry; nothing is emailed at all, despite the site copy offering "Email me a sign-in link." The session exposes the full student account, including the redeemable HeartCode BLS access code shown in My Courses. The browser tests independently confirmed the behavior: sign-in as the test student required only the email. The instructor login is separate and sound (username + environment password). The owner's directed fix — email + password authentication — is to proceed under a separately approved implementation plan. No code was changed.

## 4. Course content and credential review (QA item 3)

Full inventory: course-inventory-and-alignment-findings.md (read-only; nothing in the catalog was modified). Headlines:

- **9 of 13 courses actively serve Academy coursework that conflicts with the operating model** (11 of 13 carry internal content in the codebase; ACLS and PALS are clean). Six of the nine substitute Academy coursework or an Academy certificate for an AHA course or AHA credential — including Heartsaver Bloodborne Pathogens sold under AHA's course name while delivering Academy modules and an Academy certificate, and the BLS Instructor Course standing in for AHA Instructor Essentials and the Training Center credential process.
- **Verbatim permission:** no published AHA policy grants an instructor or Training Center the right to reproduce AHA course descriptions verbatim on a commercial website; AHA's Copyright Permission Guidelines require prior written permission, exclude commercial use from standard grants, and carve ECC materials out. The authoritative channels are AHA Copyright Permissions (copyright.heart.org), then the owner's aligned Training Center. The findings include a phased alignment plan as a proposal for owner + QA approval.

## 5. State of Phase 2

- Payment integrity core: proven (activation, reconcile, duplicates at the webhook layer, persistence across redeploys).
- Open defects/gaps: (a) Test 3 duplicate re-enrollment after activation — FAIL, correction proposed above; (b) async_payment_failed unhandled — known gap; (c) student authentication — CRITICAL, correction under separate approved plan; (d) course-content alignment — findings and plan submitted, awaiting approval.
- Restrictions honored: test mode only, $0.00 additional spend, no production data loss (all records are test records), no new features, no catalog changes.
- Production approval: **not requested** — Phase 2 remains open pending QA's disposition of the items above.
