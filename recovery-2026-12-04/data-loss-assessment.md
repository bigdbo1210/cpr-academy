# CPR Academy — Data Loss Assessment

December 4, 2026. Prepared under Derrick's Priority 1 data-protection directive.
Nothing in this assessment is reconstructed or assumed; each item is tied to its source.

## What was lost

When commit ce741fc was deployed to Render at 8:41:17 PM on December 4, 2026
(deploy dep-dc9mn0h7lnhs7393d7r0), the Academy's data file (data/academy.json)
was discarded. The service has no persistent disk (verified in render.yaml) and
Render's filesystem is temporary, so the file did not survive the deploy. On the
next boot the application found no data file and re-seeded its demo data set
(app.py, seed_if_empty).

Contents of the store at the moment of the wipe, per the evening's verified record:
- The evening's test enrollments in PENDING_PAYMENT status, including ENR-D51308
  ($619 BLS Instructor) and ENR-EDAC45 ($166 Babysitters), each holding its Stripe
  checkout session ID and expected amount.
- Test student records created by Derrick during testing (test identities only).
- Portal-saved payment settings, including the webhook signing secret then on file.

## Whether it can be recovered

The wiped data file itself cannot be recovered from Render. No persistent disk
existed and no snapshot or backup of the file had ever been taken.
The payment facts behind those enrollments survive in full in Stripe and are
preserved in stripe-transaction-register.md in this same folder. The enrollment
records themselves were test records; per Derrick's directive, no student record
will be fabricated or reconstructed without supporting evidence, and none is
needed here (see below).

## Whether actual student records were affected

No. Verified basis:
- Every payment ever processed by the Academy was a Stripe test-mode payment made
  by Derrick himself with the test card 4242 (see the register).
- Live mode shows zero transactions and zero webhook deliveries, ever.
- The Academy has never enrolled a real student or taken a real payment.
- The only records lost were demo seed data and Derrick's own test enrollments.
  Demo seed data re-generated itself automatically on the next boot.

## Current state of the Academy store (post-wipe)

Per Derrick's own screenshots on December 4, 2026 (~8:46–8:52 PM):
- Dashboard: 2 enrollments (the re-seeded demo enrollment plus one fresh test
  enrollment Derrick created at ~8:50 PM, still showing payment pending),
  1 session booked, 1 skills verified, 0 awaiting license, 2 licenses available.
- Payments & Billing: mode "test" (from Render environment), Stripe secret key
  from environment ending Pqxc; webhook signing secret initially "Not set" after
  the wipe, then saved by Derrick (secret ending WJD, per his report).

## Open item — now diagnosed

At 8:51 PM and 8:54 PM, Reconcile attempts returned an Internal Server Error.
Render's logs (read December 4, 2026) give the cause: an AttributeError in
app.py — the code called .get() on a Stripe Session object, which the current
Stripe library does not support (line 839 in the reconcile activation check;
the same pattern crashed the webhook handler at line 934 once the signing
secret was corrected and a delivery finally passed verification at 8:50 PM).
Local tests missed it because the test harness's fake Stripe module returns
plain dictionaries, where .get() works. The fix is to convert the Session to
a dictionary (or use attribute access) at every point the code reads a Stripe
API object, and to correct the test harness so it reproduces the real
library's behavior. No deployment of any fix has been made, per the standing
restrictions.

## Evidence capture results (December 4, 2026, ~8:59–9:02 PM)

- Render service plan: Free ($0/month, 0.1 CPU, 512 MB RAM). No persistent
  disk attached; disks are not supported on free plans. Live commit ce741fc.
  The 8:41–8:46 PM deploy window shows no errors in the logs.
- Current store: 2 enrollments — ENR-SAMPLE (demo) and ENR-3522CF (Derrick's
  8:50 PM test enrollment, BLS, $173, payment intent
  pi_3Uj87oKGMoFNDkFf0fDphQzz), still "Payment pending" because the webhook
  crashed after Stripe marked the payment paid.
- Payments & Billing tiles: mode test; secret key (environment) ending Pqxc;
  webhook signing secret (portal) ending wUJD — saved and in effect.
