# CPR Academy — Phase 2 Controlled Integration Test Results

**Date:** December 4, 2026 (evening, America/Kentucky/Louisville)
**Code under test:** commit **3535f00** (the build running in production) — local working tree verified clean at that commit before the runs.
**Method:** local harness only — `tests/test_phase2_controlled.py` (new, written for this QA round) and `tests/test_realsig_probe.py`, run with the project venv (`.venv-test`) against the fake-Stripe rig used by the existing suite (fake `stripe` module first on `sys.path`, throwaway data file, no network, no real keys of either mode). `ACADEMY_PAYMENTS=live` in these commands is the harness's payments-enabled switch; every Stripe interaction is with the local test double, exactly as in the previously accepted suite.
**Scope of this document:** the five controlled/webhook-side scenarios from QA's December 4 direction. Browser-side scenarios (failed payment, canceled checkout, duplicate enrollment submission through the browser, duplicate reconciliation, restart/redeployment persistence) are tracked separately; two of them have harness coverage cross-referenced in §6.

**Headline: 30 of 30 checks PASS (26 in the controlled scenarios + 4 in the real-SDK probe). No failures. Two behaviors are documented as-is where the code intentionally — or by omission — does nothing: `checkout.session.async_payment_failed` and `checkout.session.expired` have no handler branch (see §4 and §5).**

---

## 1. Duplicate webhook delivery — PASS (5/5)

**Method:** harness scenario `dupwebhook` (BLS Provider Blended, $173, license-assignment path). The same `checkout.session.completed` event (`evt_p2_dup`) is delivered twice, then a second, different event for the same settled enrollment.

```
PASS - dupwebhook: pending enrollment expects 17300
PASS - dupwebhook: first delivery 200, activated, exactly one license status=LICENSE_ASSIGNED licenses=1
PASS - dupwebhook: same event redelivered -> 200 'already processed' got 200 b'already processed'
PASS - dupwebhook: redelivery changed nothing (status, license, count) events=1
PASS - dupwebhook: second event on settled enrollment assigns no 2nd license
RESULT: ALL PASS
```

**Why it holds (code):** the seen-check, activation, and event-id record commit atomically inside `store_transaction` (app.py:1277–1328); a redelivery lands on the `'already processed'` branch (app.py:1284–1285). Independently, `_activate_paid_enrollment` hard-guards on `PENDING_PAYMENT` (app.py:1164–1165), so even a different event for a settled enrollment cannot assign a second license.

## 2. Invalid webhook signature — PASS (5/5 app handling + 4/4 real-SDK probe)

**Method, two layers, stated honestly:** the harness's fake `construct_event` does not verify signatures (by design — it parses the body), so the rejection itself is proven against the **real installed Stripe SDK**, and the app's handling of that rejection is proven in the harness by patching `construct_event` to raise the way the real SDK does.

Layer A — the real library call app.py makes (app.py:1264, `stripe.Webhook.construct_event`), run against stripe **17.1.0** from `.venv-test` with locally computed HMAC-SHA256 signature headers, fully offline (`tests/test_realsig_probe.py`):

```
--- probe: real stripe SDK 17.1.0 (.../site-packages/stripe/__init__.py) ---
PASS - realsig: valid signature returns the event
PASS - realsig: tampered payload raises SignatureVerificationError
PASS - realsig: wrong secret raises SignatureVerificationError
PASS - realsig: garbage signature header raises SignatureVerificationError
RESULT: ALL PASS
```

Layer B — app behavior when `construct_event` raises (`badsig` scenario):

```
PASS - badsig: rejected delivery answers HTTP 400 'invalid signature' got 400 b'invalid signature'
PASS - badsig: no state change (still PENDING_PAYMENT / pending) status=PENDING_PAYMENT pay=pending
PASS - badsig: event NOT marked processed
PASS - badsig: rejection recorded in the webhook activity log kinds=['invalid_signature']
PASS - badsig: subsequent valid delivery activates normally
RESULT: ALL PASS
```

**Code:** app.py:1267–1275 — any exception from `construct_event` logs an `invalid_signature` entry and returns `"invalid signature", 400` before any state is touched; the event id is never recorded as processed, so a genuine delivery afterwards still activates (verified by the last check). Production corroboration from December 4: Stripe's own delivery log showed this exact path answering HTTP 400 to mis-signed deliveries earlier that evening.

## 3. Incorrect payment amount — PASS (5/5)

**Method:** harness scenario `badamount` (BLS Skills Check-Off, expected 8300). Overpayment and a one-cent underpayment are both delivered, then a corrected redelivery of the first event id.

```
PASS - badamount: pending enrollment expects 8300
PASS - badamount: overpayment (9999) rejected 400, no activation got 400 status=PENDING_PAYMENT
PASS - badamount: rejected event NOT marked processed
PASS - badamount: underpayment by 1 cent (8299) also rejected 400 got 400
PASS - badamount: corrected redelivery of same event id activates status=ENROLLED pay=paid
RESULT: ALL PASS
```

**Code:** `_activation_blocker` (app.py:1136–1153) requires `amount_total` to equal the enrollment's `expected_amount_cents` exactly; on any mismatch the webhook returns 400 and deliberately does **not** mark the event processed (app.py:1296–1302), so Stripe keeps retrying and a corrected redelivery of the same event id still activates. The match is exact in both directions — overpayment is rejected just as underpayment is.

## 4. Delayed payment confirmation — PASS (5/5), with one documented no-op

**Method:** harness scenario `async`. Delayed-payment methods (e.g. bank debit) fire `checkout.session.completed` first with `payment_status: "unpaid"`, then `checkout.session.async_payment_succeeded` when the money lands — or `async_payment_failed` when it doesn't.

```
PASS - async: completed-with-unpaid rejected 400, stays pending got 400 status=PENDING_PAYMENT
PASS - async: unpaid event NOT marked processed
PASS - async: async_payment_succeeded activates identically status=ENROLLED pay=paid
PASS - async: async_payment_failed acknowledged 200, NO state change (handler has no branch for it — enrollment stays pending) got 200 status=PENDING_PAYMENT
PASS - async: async_payment_failed event IS marked processed
RESULT: ALL PASS
```

**Findings, stated plainly:**
- `checkout.session.async_payment_succeeded` is handled **identically** to `checkout.session.completed` — same verification, same activation (app.py:1288).
- A `completed` event with `payment_status != "paid"` is rejected by `_activation_blocker` (400, not marked processed) — an unpaid session can never activate an enrollment.
- **`checkout.session.async_payment_failed` has no handler branch** (it appears nowhere in app.py). The delivery is acknowledged (200) and the event id is marked processed, and the enrollment simply **stays PENDING_PAYMENT** — no status change, no log entry, no student-facing update. The practical consequence is bounded: the student has not paid, holds no access (`payment_blocked` gates learning/booking), and can retry checkout on the same enrollment through the normal resubmit path (§5). But QA should record the behavior as a known gap: a failed async payment is indistinguishable in the store from a payment still in flight.

## 5. Expired checkout — PASS (6/6), verified by harness test + code inspection

**Method:** harness scenario `expired`, plus code inspection for the event-handling question.

```
PASS - expired: enrollment pending with session attached
PASS - expired: expired event acknowledged 200, enrollment unchanged got 200 status=PENDING_PAYMENT
PASS - expired: retry reuses the SAME enrollment (no duplicate) enrollments=1
PASS - expired: fresh session superseded the expired one (attempt 2) attempt=2 sessions=2
PASS - expired: retry redirects to the fresh session
PASS - expired: payment on the fresh session activates the enrollment status=ENROLLED pay=paid
RESULT: ALL PASS
```

**Answers to QA's three questions:**
- **Is `checkout.session.expired` handled?** No — the string appears nowhere in app.py; the webhook handler (app.py:1288–1316) has branches only for `checkout.session.completed`, `checkout.session.async_payment_succeeded`, `charge.refunded`, and `charge.dispute.created`. An `expired` delivery is acknowledged (200), recorded in `stripe_events`, and changes nothing. *(Code inspection, corroborated by the harness check above.)*
- **Does the enrollment stay PENDING_PAYMENT?** Yes — status and payment_status are untouched by expiry, on both the event path and the session state.
- **Can the student retry and get a fresh session on the SAME enrollment?** Yes — verified in the harness. When the enrollment form is resubmitted, `_find_or_create_pending` (app.py:799–822) reuses the existing PENDING_PAYMENT enrollment; the prior session is retrieved, found `expired` (not `open`/`complete`), and superseded: a fresh `Session.create` runs on the same enrollment with `checkout_attempt` advanced to 2 and idempotency key `enroll-<enrollment_id>-2` (app.py:847–877). Paying the fresh session activates the original enrollment. No duplicate enrollment is created at any point.

**Verification label for this scenario, per QA's instruction:** *verified by code inspection + harness retry test* — the expiry-event behavior by both, the retry-after-expiry behavior by harness test against the session registry (the fake's `test_set` moves the session to `expired`, mirroring Stripe's session lifecycle).

## 6. Cross-reference — pre-existing harness scenarios re-run on 3535f00

Re-run tonight as corroboration (full output in the run logs; tails shown):

- `duplicate` (existing suite): **ALL PASS** — same-event redelivery no-op, second event no second license, corrected redelivery after a 400 activates with exactly one license, exactly two licenses across two enrollments.
- `dupsubmit` (existing suite): **ALL PASS** — double-submit creates one enrollment and one session, canceled checkout resumes the same session, expired session superseded on the same enrollment, webhook on the fresh session activates, still exactly one enrollment at the end.

These overlap §§1/5 by design; the new scenarios above isolate each QA-named behavior with its own evidence block.

## 7. Summary table

| Scenario | Method | Result |
|---|---|---|
| Duplicate webhook delivery | Harness `dupwebhook` (+ existing `duplicate`) | **PASS** — one activation, one license |
| Invalid webhook signature | Real-SDK probe (`test_realsig_probe.py`) + harness `badsig` | **PASS** — 400, no state change, not marked processed |
| Incorrect payment amount | Harness `badamount` | **PASS** — over and under both 400; corrected redelivery activates |
| Delayed payment confirmation | Harness `async` | **PASS** — `async_payment_succeeded` activates identically; `async_payment_failed` documented as a no-op gap |
| Expired checkout | Harness `expired` + code inspection | **PASS** — event ignored by design of the handler; enrollment stays pending; retry supersedes the session on the same enrollment |

Restrictions honored: local harness only, fake/test Stripe throughout, no live keys, no production data touched, no code changes made — this round was test and documentation only. The two new test files (`tests/test_phase2_controlled.py`, `tests/test_realsig_probe.py`) are additive and do not modify the existing suite.
