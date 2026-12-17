# CPR Academy — Phase 2 Status Report for QA

**Date:** December 4, 2026 (evening, America/Kentucky/Louisville)
**Prepared by:** Debo (Chief of Staff), for QA review (Chad), at the direction of Derrick Durand Dennis Sr.
**Scope of this report:** Evidence that the Academy is back up, established on persistent infrastructure, and working end to end in Stripe TEST mode. Every claim below is tied to a first-party reading taken tonight. States are reported as completed / tested / passed / failed / unresolved, per the phase protocol.

---

## 1. Where things stand

- **Phase 1, Gate 1 (Data Integrity): PASS — CLOSED.** The Academy runs on managed PostgreSQL (cpr-academy-db) with a Starter always-on instance, $13.30/month, authorized by the owner personally. No silent fallback to file storage: with a database configured, a read failure raises rather than degrading. Backups verified: logical export taken December 4, 9:22 PM ET and held independently off-platform; point-in-time recovery operational (any timestamp in the past 3 days). A restoration demonstration was completed at $0.00 into a throwaway local instance — production untouched — and the restored counts matched production exactly.
- **Phase 2, Step 1 (corrective development): QA determination PASS.** 72 of 72 checks (60 file-mode scenarios + 12 real-PostgreSQL execution tests). The three original defects — the Stripe-object `.get()` failure, missing concurrency controls, and duplicate-activation exposure — were reproduced against the old code with a faithful StripeObject harness and closed in the new code.
- **Production build tonight:** commit **3535f00** (the QA-approved corrective build), deployed and verified live. Test mode only throughout. No live payment has ever been taken on this build chain.

## 2. Pre-deployment sequence — completed tonight, in order

Executed December 4, 10:33–10:36 PM ET, browser-verified on the owner's own Chrome:

1. **Fresh backup:** a new logical export of cpr-academy-db was created in Render (Recovery → Export), completed, download available, alongside the 9:22 PM export. Nothing was restored.
2. **Pre-deploy record counts (instructor dashboard):** Total enrollments 2 · Sessions booked 1 · Skills verified 1 · Licenses available 1 · Awaiting skills 0 · Awaiting license 0. ENR-3522CF (BLS Provider Blended, $173) active, status "HeartCode access code assigned," sample license SAMP…-001 assigned. Payments page: mode **test**; Stripe secret key last four **Pqxc** (source ENVIRONMENT); webhook signing secret last four **wUJD** (source PORTAL).
3. **Deploy:** manual deploy **dep-dc9ocpbm8hqs739622pg**, commit 3535f007f5ec6ae5119f77f77ddba93d4dd38e2b, live 10:35:39 PM ET. Deployed commit matches the QA-approved build exactly.
4. **Post-deploy verification:** every reading identical to pre-deploy — counts, enrollment status, license assignment, payment tiles, webhook configuration. No differences at any step. No setting was changed or restored; no payment, enrollment, or checkout was initiated during the sequence.

Earlier the same evening, the reconcile path was exercised once on the production service: ENR-3522CF was recovered and activated from Stripe's own record (session cs_test_a0xEK8zuAVX73cVYa7k7bZFVbePuQpS7eDCs9PAM7I8zeUqpjh65tO7olS) with exactly one license assigned and no other record changed.

## 3. Browser student journey — completed tonight (test mode)

Executed December 4, 10:37–10:41 PM ET. New test student "Phase2 Test Student" (phase2.test@dennisgroupsolutions.com). Only the authorized Stripe test card 4242 was used; no real payment is possible in test mode.

| Step | Result |
|---|---|
| Registration | Account created by the enrollment form (name + email + AHA disclosure, Policy 2026-10-21-v1). Sign-in is email-link only; no password exists anywhere in the flow. |
| Course selection | Heartsaver First Aid, $107, course page as published. |
| Enrollment + checkout | Enrollment created; Stripe Checkout in Sandbox mode, line item "Heartsaver First Aid (Online)" $107.00, total $107.00 USD. Session cs_test_a0X43IVPUNK89nnniP2IlfEkUoMi9PRdPiDlwjDfUQcr7uuw4IlJd7PDMn. |
| Payment | Test card accepted; returned to /billing/success — "Thank You — Payment Received by Stripe." |
| Webhook activation | **Automatic, seconds after payment, no manual action.** Instructor activity log: "activated — ENR-25E8FB activated by checkout.session.completed (event evt_1Uj9oLKGMoFNDkFfVXHSspZn)." This is the first clean webhook activation on the corrected build — the exact path that failed all evening on the old code. |
| Student dashboard | "Enrolled — ready to learn," Start Learning available immediately. |
| Course progression | All 5 modules completed in sequence; each unlocked the next. |
| Assessment | 15 multiple-choice questions; passed at **100%** (80% required). |
| Completion state | "Online complete — book your hands-on skills session." Final instructor counts: enrollments 3 · awaiting skills 1 · sessions booked 1 · skills verified 1 · licenses available 1. Existing enrollments were read only, never modified. |
| Certificate | Code **DBO-2026-F7B7EA** generated, **not issued** — issuance is gated on in-person instructor skills verification, which is a real-world step outside the online test. Reported as unresolved-by-design, not as a pass. |

## 4. Findings QA should weigh

1. **Copy/flow mismatch (product-level, not a code defect):** the First Aid course page markets the course as "entirely online — the online course is the complete course," yet the post-payment flow requires an in-person skills session and instructor verification before any certificate is issued. A student reading the sales page would not expect the in-person gate.
2. **Quiz header inconsistency:** the assessment page states "Five questions. You need 80% (4 of 5) to pass" but presents 15 questions.
3. **Success page carries no reference:** /billing/success shows no enrollment ID, amount, or Stripe reference.
4. **Sign-in is email-link only** (no password). The owner has separately directed email + password sign-in as future work; it is not part of Phase 2.

## 5. Owner direction recorded tonight (context for QA)

The owner clarified the Academy's operating model on December 4: as an AHA-certified instructor he does not run competing self-issued courses or certificates. The site's role is a **payment-and-intake dashboard** — the student pays and submits their information; the owner then pays the American Heart Association, enrolls the student in AHA Training Central, and sends the AHA link through the dashboard. Course descriptions on the site are to be AHA's wording **verbatim**; prices are the owner's online prices as already set; the only in-person element is the skills session. This direction is recorded, not yet built, and is flagged here because it reframes Findings 1–2: the built-in course/certificate layer predates this clarification. No reshape work has been authorized or started.

## 6. What remains open in Phase 2

- Negative-path browser checks against the new build: failed payment, canceled checkout, duplicate delivery, and a restart/redeploy persistence re-read with the test enrollment in place.
- Gate 2 / Gate 3 / Gate 4 determinations rest with QA on this evidence.
- Restrictions honored throughout: Stripe test mode exclusively, no live payments, no production data loss, $0.00 additional spend, no new features, no production launch without the owner's final approval.

**Bottom line for QA:** the Academy is back up on persistent infrastructure, the approved build is the build running, payments activate enrollments automatically by webhook as designed, and the remaining questions are product-direction questions the owner has now answered at the model level — not integrity defects.
