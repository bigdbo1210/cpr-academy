# CPR Academy — Phase 2 Corrective Implementation and Testing Plan

Prepared December 4, 2026, at the direction of the independent QA review.
Phase 2 does not start until Derrick approves it. No live payments, no new
features, Stripe test mode only.

## 1. The Stripe object `.get()` defect (root cause of the HTTP 500s)

Diagnosis (December 4, 2026): in the webhook handler and the reconcile
path, the code treats Stripe API objects as plain dictionaries and calls
`.get()` on values the Stripe library returns as StripeObject attributes
in some paths and plain data in others. When a signature-verified
checkout.session.completed delivery for ENR-3522CF was processed, the
handler raised AttributeError and returned HTTP 500, so the enrollment
stayed payment pending even though the secret was correct.

Correction:
- Normalize every Stripe object to a plain dictionary at the boundary
  (StripeObject.to_dict() / dict(session)) before any verification logic
  runs, in both the webhook handler and reconcile_pending_payments().
- Add a regression test whose fake Stripe objects mimic real StripeObject
  behavior (attribute access, no .get on nested objects) so this class of
  error is caught locally. The previous harness used plain dicts
  throughout, which is why it passed while production crashed.

## 2. HTTP 500 webhook failures

- With the normalization above, a verified event that fails one of the
  four checks (valid enrollment, status paid, currency USD, exact amount)
  returns 400 and stays retryable (already in commit ce741fc); a verified
  event that passes activates the enrollment and returns 200.
- Every outcome is written to the webhook activity log on the Payments &
  Billing page, so a failure is visible to the instructor instead of
  silent.

## 3. Existing pending payment reconciliation

- ENR-3522CF ($173, BLS Provider, test session
  cs_test_a0xEK8zuAVX73cVYa7k7bZFVbePuQpS7eDCs9PAM7I8zeUqpjh65tO7olS) is
  the known pending record. After the .get() correction deploys, run the
  instructor Reconcile action once; expected result: 1 recovered and
  activated, verified against Stripe's own record of that session.
- No customer is charged again; reconciliation only reads Stripe state.

## 4. Concurrency evaluation and control (QA item 3)

Risk, stated plainly: the store is one JSONB document. Each request loads
the whole document, modifies it in memory, and saves it back as one
atomic upsert. The upsert prevents torn writes, but it does not prevent
a lost update: if two requests load the same version at the same time
(for example a webhook delivery and a student enrolling in the same
second), the second save overwrites the first one's change, and one
record can silently revert.

Likelihood today: low (single small site, low traffic), but the failure
mode is silent, so a control is warranted before production approval.

Control to implement in Phase 2:
- Wrap the load-modify-save cycle for payment-critical paths (webhook,
  reconcile, enrollment creation) in a database transaction that takes
  the store row with SELECT ... FOR UPDATE, so concurrent writers queue
  instead of overwriting each other.
- Add a version counter on the store document; a save whose version no
  longer matches the loaded version retries the cycle instead of
  overwriting.
- Test: two simulated concurrent webhook/enrollment operations against a
  local PostgreSQL; both records must survive.

## 5. Duplicate webhook protection

- Already in place (ce741fc): processed event IDs are recorded and a
  redelivery of the same event is a no-op; activation only fires on
  enrollments still in PENDING_PAYMENT; license assignment is
  one-per-enrollment. Phase 2 test: deliver the same event twice and a
  corrected redelivery after a 400; exactly one activation, one license.

## 6. Browser-based end-to-end testing (Stripe test mode only)

In an isolated test pass, prove in order: registration, course selection,
test checkout with the 4242 card, webhook delivery and signature
verification, status pending → paid, course activation, license
assignment, course completion and certificate issuance — then a restart
and a redeploy, with all records re-read and compared. Also: a failed
payment, a canceled checkout, and a duplicate delivery. Evidence per
step: screenshot, transaction reference, before/after record state,
PASS/FAIL.

## 7. Restoration demonstration — already complete

The restoration demonstration was completed December 4 at $0.00 (local
throwaway PostgreSQL instance; production untouched; results in the
Phase 1 report's final addendum). It is not a Phase 2 item and needs no
further authorization.

## Additional infrastructure costs

**$0.00.** Every Phase 2 item runs on the infrastructure already
approved and in place (Render Starter instance + cpr-academy-db,
$13.30/month): code corrections and tests run locally and deploy to the
existing service; the end-to-end browser test uses Stripe test mode and
the 4242 test card; concurrency tests run against a local PostgreSQL.
No new services, no new databases, no purchases. If any step later
appears to require spending, work stops and the cost is brought to
Derrick first.

## Execution order

1. `.get()` normalization fix + StripeObject-shaped regression tests
   (local), then deploy.
2. Concurrency controls (row locking + version counter) + concurrent
   operations test (local), then deploy.
3. Reconcile ENR-3522CF via the instructor Reconcile action; verify
   against Stripe's record; expected 1 recovered and activated.
4. Duplicate-delivery tests: same event twice, corrected redelivery —
   exactly one activation, one license.
5. Full browser end-to-end in test mode: registration → checkout (4242)
   → webhook → activation → license → completion → certificate →
   restart/redeploy persistence re-read; plus failed payment and
   canceled checkout cases.
6. Results documented with screenshots, logs, and PASS/FAIL per step,
   submitted for independent QA (Gate 4) before any production
   consideration.

## Gate status going in

Gate 1: **PASS — CLOSED** (approved December 4, 2026, on the documented
infrastructure, restoration results, and Derrick's final configuration
confirmation, including the post-restart verification of the saved test
webhook secret). Gates 2–4: not started. Phase 2 implementation does
not begin until Derrick gives final authorization.
