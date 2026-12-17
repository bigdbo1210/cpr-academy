# CPR Academy — Phase 2, Step 1: Corrective Development Results

Completed December 4, 2026. Commit **5e261fd**, pushed to GitHub
(bigdbo1210/cpr-academy, master) on top of ffb9d78. Local work only at
this step — nothing deployed, no live service touched, no payment of
any kind run, no secrets in the diff (scanned).

## Changes (app.py)

1. **Stripe object `.get()` defect — fixed.** New `_stripe_to_plain()`
   helper normalizes every Stripe API response to plain dictionaries
   and lists at the boundary (via `to_dict()` when available, then a
   recursive walk). Applied at all three consumption points: the
   webhook handler, `reconcile_pending_payments()`, and `enroll()`.
   This was the defect behind the HTTP 500s that left ENR-3522CF stuck
   at payment pending on December 4.
2. **Concurrency controls — implemented.** The store document carries
   a `_version` counter. `save_store()` is version-checked in both
   storage modes (PostgreSQL: conditional UPDATE on the loaded version;
   file mode: on-disk version check) and raises `StoreConflictError`
   instead of overwriting newer data. New `store_transaction()` runs
   payment-critical cycles as one unit — in database mode, a single
   transaction with SELECT ... FOR UPDATE on the store row, with
   whole-cycle retry on a version race. Wired into webhook event
   processing (seen-check, activation, and event-ID record now commit
   atomically), reconcile on the billing success page, the instructor
   Reconcile action, and enrollment creation (the Stripe API call stays
   deliberately outside the lock).
3. **Duplicate protection — verified and tightened.**
   `_activate_paid_enrollment()` hard-guards on PENDING_PAYMENT and
   reports whether it activated; reconcile counts a recovery only on a
   true activation. The ce741fc mechanisms (processed event IDs,
   no-op redelivery, failed verifications not marked processed, one
   license per enrollment) were verified and kept.

## Test harness rebuilt

`tests/fake_stripe/stripe.py` now returns StripeObjects with attribute
and key access and `to_dict()`, but **no `.get()` method** — dict-style
misuse raises AttributeError exactly as it did in production. The old
harness used plain dicts throughout, which is why local tests passed
while production crashed.

## Local test results — all 7 scenarios PASS on the fixed code

- off: 5/5 · live: 10/10 · testcharge: 6/6 · reconcile: 4/4
- stripeobj: 8/8 — including "webhook answers 200, not 500," activation
  from a StripeObject webhook payload, and activation from a
  StripeObject reconcile.
- duplicate: 7/7 — same event twice is a no-op; a second event on a
  settled enrollment assigns no second license; a wrong-amount delivery
  (400) followed by a corrected redelivery of the same event activates
  with exactly one license; exactly 2 licenses across 2 enrollments.
- concurrent: 7/7 — a stale save is refused with StoreConflictError and
  never lands; two simultaneous transactions both survive with the
  version advancing exactly 2; simultaneous webhook + enrollment
  creation both land.

## Pre-fix demonstration

With app.py reverted to ffb9d78 and the new harness kept, the December 4
production failure reproduces locally: stripeobj 3 FAIL ("webhook
answers 200, not 500: got 500"; enrollment stuck PENDING_PAYMENT),
live 3 FAIL, duplicate 6 FAIL. The fixed tree was re-verified after
restoring it. The defect is reproduced and closed locally.

## Caveats

1. The PostgreSQL code paths are compile-verified but were not
   execution-verified locally (no local PostgreSQL/psycopg on this
   machine). The concurrency acceptance was proven against the store
   layer in file mode with threads, the plan's stated fallback. The
   Step 2 reconcile of ENR-3522CF exercises the database transaction
   path live, end to end.
2. Design note: reconcile runs inside `store_transaction`, so in
   database mode the row lock is held across its Stripe session
   lookups. Bounded (few pending records) and correctness-first; noted
   for the record.

## Flagged for Derrick / QA — observed, not changed

In test/live mode, `enroll()` creates a new PENDING_PAYMENT enrollment
on every form submission — double-submitting the enrollment form
creates two pending enrollments for the same student and course (off
mode dedupes; paid mode never did). Phase 2's duplicate-protection
item is scoped to webhook delivery, so behavior was left unchanged.
Decision needed: add form-level duplicate protection to Phase 2 scope,
or carry it as a known item.
