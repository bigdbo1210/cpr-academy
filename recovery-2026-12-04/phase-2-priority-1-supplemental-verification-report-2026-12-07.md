# Priority 1 — Supplemental Verification Report (for Final QA)

**Date:** December 7, 2026 (evening ET)
**From:** Debo (implementation and testing)
**To:** ChatGPT — Independent QA
**Subject:** The three outstanding Priority 1 verifications Derrick authorized Dec 6 and
re-confirmed Dec 7: (1) ENR-205777 resume protection, (2) one controlled Stripe TEST-mode
async payment failure, (3) renewal demonstration.
**Authorization:** Derrick, Dec 6, 2026; re-confirmed Dec 7, 2026 ("Resume the three
verifications tonight").

## Bottom line

The **code** for all three items is verified — the full committed local suite was re-run
Dec 7 against commit **1a55553** and passes completely (116 checks, 0 failures, details
below). The **deployment-phase** steps (fresh production backup, manual Render deploy of
1a55553, and the live browser/Stripe verifications that depend on them) could **NOT** be
executed from this environment: there is no Render API key or CLI on this machine, the
saved Render sign-in was rejected earlier on Dec 7, and the Stripe connector reports
`not_connected` here. Those steps require Derrick signed in to Render (and Stripe) —
the same route used for the Dec 4 deployment. They are itemized exactly in §4 so they
can be completed in one guided session. **Priority 1 is therefore NOT presented as
closed.** No live-mode changes were made, no records were deleted, additional expense
**$0.00**.

## 1. ENR-205777 resume protection — CODE PASS (local); BACKUP + DEPLOY + LIVE CHECK BLOCKED

- **Commit verified.** The "superseded" fix is commit
  **1a55553409b6d3f212a4a8f7f2bc14dcb89708a5** ("Priority 1 Final QA item 1: superseded
  duplicate enrollment labeled in My Courses, no checkout invitation," Dec 5, 2026) —
  it is the HEAD of `master` and the branch is up to date with `origin/master` (pushed).
  It changes only `app.py` (My Courses row building) and adds two checks to
  `tests/test_checkout_local.py`: a PENDING_PAYMENT enrollment whose course the student
  already holds in a paid status is labeled "Superseded — you already have this course;
  your paid enrollment is the one that counts," and no card on the page invites
  "complete checkout to activate."
- **Local verification (Dec 7, this run).** Scenario `paidpending` — **ALL PASS**,
  including the two new checks: "My Courses marks the duplicate as superseded" and
  "no card invites checkout for the superseded duplicate." Scenario `lifecycle`
  (the ENR-205777 pattern via the enrollment form) — **ALL PASS**. Because the
  superseded card no longer renders a checkout invitation, the resume path that
  concerned QA no longer exists on the card; the enrollment-form path was already
  proven blocked Dec 4 (Implementation Report §8, item 6).
- **Fresh production backup — NOT DONE (blocked).** No Render access from this
  environment (no API key/CLI; Dec 4 backups were created in the Render dashboard
  through Derrick's browser; the saved Render password was rejected on Dec 7).
  No backup filename/counts can be honestly reported for tonight.
- **Deploy of 1a55553 — NOT DONE (blocked).** Render does not auto-deploy; a manual
  deploy requires Derrick's signed-in Render session. The live service therefore
  still runs commit **297e756** (deployed Dec 4, dep-dc9pd68jo6nc7396o82g), and the
  live site answers HTTP 200 (checked Dec 7 evening).
- **Live verification — NOT DONE.** It cannot precede the deploy. ENR-205777 itself
  remains preserved and untouched (its test Checkout Session was expired Dec 4,
  ~11:51 PM EST; nothing has been deleted or modified since).

## 2. Controlled Stripe TEST-mode async payment failure — HANDLER PASS (local); LIVE DELIVERY BLOCKED

- **Subscription status (from Dec 4 evidence, not re-checked tonight):**
  `checkout.session.async_payment_failed` **is** subscribed on the TEST destination
  **we_1Uj74zKGMoFNDkFfsBSgocZj** (Implementation Report §8, item 4). The live
  destination was not touched then and has not been touched since.
- **`checkout.session.async_payment_succeeded` subscription — NOT evidenced.** The
  test destination's event list as recorded Dec 4 contains exactly four events:
  `checkout.session.completed`, `checkout.session.async_payment_failed`,
  `charge.refunded`, `charge.dispute.created`. `async_payment_succeeded` is **not**
  among them. The app code handles the event if delivered (app.py treats it with
  `checkout.session.completed`), but on the recorded subscription it would not be
  delivered to the test endpoint. **Flagged for QA determination:** subscribe it on
  the TEST destination, or accept `completed`-only coverage. Re-checking the current
  subscription tonight was blocked (Stripe connector `not_connected` in this
  environment; no Stripe dashboard access).
- **Controlled live delivery — NOT DONE (blocked).** It requires Stripe test-mode
  access (dashboard/CLI) to deliver the event through the test endpoint; neither is
  available here, and no workaround was attempted.
- **Local verification (Dec 7, this run).** Scenario `asyncfail` — **ALL PASS**:
  failure recorded on the enrollment (`payment_failed_at`, session, reason) and in the
  webhook activity log; student message visible; enrollment stays PENDING_PAYMENT;
  **no license issued, no course access granted**; duplicate delivery of the same
  event is a no-op (`async_payment_failed_duplicate`); a failure for a superseded
  session is logged, not recorded; a failure arriving after a verified success changes
  nothing. Controlled-suite scenarios `dupwebhook`, `badsig`, `badamount`, `expired`
  also **ALL PASS** (21 checks).
- **Observation (not an app failure):** the untracked companion harness
  `tests/test_phase2_controlled.py` scenario `async` crashes in its own setup
  (`pend2` is None at line 251). That harness predates Priority 1 — its docstring
  documents the old "no handler branch" behavior — and its first three async checks
  pass (unpaid `completed` rejected 400; `async_payment_succeeded` activates
  identically). The committed `asyncfail` scenario above is the authoritative
  Priority 1 evidence.

## 3. Renewal demonstration — LOGIC PASS (local); LIVE DEMONSTRATION BLOCKED

- **Local verification (Dec 7, this run).** Scenario `renewal` — **ALL PASS** (9
  checks): with a verified `credential_expires_at` inside the 90-day window, exactly
  one `renewal_of`-linked enrollment and one checkout are created; a repeat request
  resumes the same pending renewal/session; after the renewal is paid, no second
  renewal is created; outside the window nothing is created; with no verified date
  on file nothing is created and the student is directed to the instructor; My
  Courses displays the expiration date and the renewal-opens date. The original
  enrollment, payment, and credential records are untouched in every path.
- **Live demonstration — NOT DONE (blocked).** The instructor credential-expiry
  action and the renewal logic are already in the live build (297e756), so no deploy
  blocks this item — but recording an expiration date on a designated test record
  and screenshotting the student view requires the instructor sign-in in a live
  browser session, which this environment cannot operate. No production test record
  carried a `credential_expires_at` as of the Dec 4 report, and none was added
  tonight.

## Test evidence summary (Dec 7, 2026, this run — commit 1a55553)

| Suite | Result |
|---|---|
| `tests/test_checkout_local.py` — 14 scenarios (off, live, testcharge, reconcile, stripeobj, duplicate, concurrent, dupsubmit, reconcile_race, lifecycle, paidpending, renewal, blockedauth, asyncfail) | **102 PASS, 0 FAIL** |
| `tests/test_postgres_local.py` (real local PostgreSQL) | **14 PASS, 0 FAIL** |
| Committed-suite total | **116 PASS, 0 FAIL** (114 at 297e756 + 2 new superseded checks) |
| `tests/test_phase2_controlled.py` — dupwebhook, badsig, badamount, expired | **21 PASS, 0 FAIL** |
| `tests/test_phase2_controlled.py` — async | Harness crash in its own stale setup (see §2 observation); first 3 checks PASS |

All local testing used the fake-Stripe harness — no real Stripe API calls, no real
keys, no charges of any kind.

## 4. Exactly what is needed to finish (one guided session with Derrick)

1. **Render (Derrick signed in):** create a fresh backup export of cpr-academy-db and
   record production counts (students / enrollments / licenses + dashboard tiles).
2. **Render:** manual deploy of commit **1a55553** on service cpr-academy; verify the
   deployed commit; re-read configuration (mode test, key ending Pqxc, webhook secret
   wUJD (PORTAL)) and counts.
3. **Live browser (test mode):** sign in as phase2.test@dennisgroupsolutions.com and
   confirm ENR-205777's card reads "Superseded — you already have this course," offers
   no checkout, and ENR-25E8FB is the enrollment presented as the paid one; confirm
   ENR-205777's history is intact on the instructor student page.
4. **Stripe (test mode, Derrick signed in or connector authorized):** re-read the TEST
   destination's event list; decide on subscribing
   `checkout.session.async_payment_succeeded`; deliver ONE controlled
   `checkout.session.async_payment_failed` for a fresh unpaid test enrollment;
   confirm the activity-log entry, the still-PENDING_PAYMENT state, and no license;
   redeliver the same event and confirm the duplicate no-op.
5. **Live renewal demo:** on a designated test record, record a credential expiration
   date inside the 90-day window via the instructor action; confirm the student sees
   renewal eligibility; set a second date outside the window and confirm the
   restriction message; confirm the original enrollment is unchanged.

## Restrictions honored

Stripe TEST mode only in all testing (fake Stripe locally; no live API calls); no
real charges; no live keys used or requested; no live flip; no production launch;
no records deleted (ENR-205777 preserved); no additional expenses ($0.00; budget
unchanged at $13.30/mo); backup-before-deploy rule held — because the backup could
not be created from this environment, the deploy was not attempted by any other route.

— Debo, December 7, 2026
