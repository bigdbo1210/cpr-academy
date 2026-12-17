# CPR Academy — Stripe Transaction Register (Preserved Record)

Created December 4, 2026, under Derrick's Priority 1 data-protection directive.
Source: Stripe dashboard and webhook delivery logs, read directly on December 4, 2026.
Account: acct_1UeLQAKGMoFNDkFf — Don't Be Ordinary CPR.

## Test mode — December 4, 2026 (all times Eastern)

Every payment below was made with the Stripe test card 4242 by Derrick himself,
under the test customer name "kay nelson." No real card was charged. No real money moved.

| Time | Amount | Course | Payment Intent | Webhook delivery | Result |
|---|---|---|---|---|---|
| 7:03 PM | $173 | BLS | pi_3Uj6RyKGMoFNDkFf1HFkt5Mc | none — no test endpoint existed yet | Payment succeeded in Stripe; enrollment never activated |
| 7:20 PM | $173 | BLS | pi_3Uj6iIKGMoFNDkFf0TJIb7cI | none — no test endpoint existed yet | Payment succeeded in Stripe; enrollment never activated |
| 7:35 PM | $328 | ACLS | pi_3Uj6x0KGMoFNDkFf0cAue1lE | none — no test endpoint existed yet | Payment succeeded in Stripe; enrollment never activated |
| 7:48 PM | $619 | BLS Instructor (ENR-D51308) | pi_3Uj79bKGMoFNDkFf1N7mIoFt | 7:48 PM to test endpoint we_1Uj74zKGMoFNDkFfsBSgocZj | Site rejected delivery: HTTP 400 "invalid signature" |
| 7:49 PM | — | (second delivery in the same window; payment intent not separately recorded) | — | 7:49 PM | Site rejected delivery: HTTP 400 "invalid signature" |
| 7:57 PM | $328 | course enrollment | pi_3Uj7HoKGMoFNDkFf0a1Db9mQ | 7:57 PM | Site rejected delivery: HTTP 400 "invalid signature" |
| 8:05 PM | $93 | Bloodborne Pathogens | pi_3Uj7PRKGMoFNDkFf1Tv860ZH | 8:05 PM | Site rejected delivery: HTTP 400 "invalid signature" |
| 8:18 PM | $166 | Babysitters (ENR-EDAC45) | pi_3Uj7cTKGMoFNDkFf01jFWz7g | 8:18 PM | Site rejected delivery: HTTP 400 "invalid signature"; Stripe retry was scheduled ~9:05 PM |

Root cause of the rejections: the Academy portal held the LIVE endpoint's signing
secret (last four T6Zs) while the site ran in test mode. Test deliveries are signed
with the test endpoint's own secret, so every signature check failed.

A further test enrollment was made at 8:50 PM, after Derrick saved the test
endpoint's signing secret (portal tile confirms last four wUJD, source: portal).
That secret is CORRECT — proven by the delivery record below: from 8:50 PM on,
deliveries passed signature verification and reached the payment handler.

| 8:49 PM | $173 | BLS (ENR-3522CF) | pi_3Uj87oKGMoFNDkFf0fDphQzz | 8:49:00 PM | Site answered 404 (no webhook secret in effect at that moment) |
| 8:50 PM | $173 | BLS (ENR-3522CF) | pi_3Uj87oKGMoFNDkFf0fDphQzz | 8:50:58 PM, event evt_1Uj87qKGMoFNDkFfZvqi3FWO, session cs_test_a0xEK8zuAVX73cVYa7k7bZFVbePuQpS7eDCs9PAM7I8zeUqpjh65tO7olS | Signature VERIFIED; handler crashed: HTTP 500 (see below). Enrollment still shows payment pending |
| 7:57 PM event, retried | $328 | PALS (ENR-8BCA30) | pi_3Uj7HoKGMoFNDkFf0a1Db9mQ | retry 8:57:17 PM, event evt_1Uj7HgKGMoFNDkFfTAsj5VJP, session cs_test_a0oUDvwjSuna5z0XCKgjhA1LWM07xMtfzTXz1dfdNiJsYCYNVasb4Ge5G8 | Signature VERIFIED; handler crashed: HTTP 500. ENR-8BCA30 was wiped by the 8:41 PM deploy and no longer exists in the Academy store |

Total test-endpoint deliveries on December 4: 8, all failed — five HTTP 400
(wrong signing secret), one HTTP 404 (no secret in effect), two HTTP 500
(handler crash after the signature verified).

The HTTP 500 cause, from Render's service logs (read December 4, 2026):
the Stripe library returns a Session object, and the code read it with
.get() as if it were a plain dictionary — AttributeError at app.py line 934
(webhook, reading metadata) and line 839 (reconcile's activation check,
via line 892). Local tests did not catch this because the test harness's
fake Stripe module returns plain dictionaries. Stripe records both payments
as payment_status "paid"; the Academy never completed activation.

## Live mode

- Live webhook endpoint: we_1UgwlEKGMoFNDkFfVg42RSDk — zero deliveries, ever.
- Live transactions: none. The Academy has never taken a live payment.

## Webhook endpoints on record

- Live: we_1UgwlEKGMoFNDkFfVg42RSDk — https://cpr-academy.onrender.com/webhooks/stripe — events: checkout.session.completed, charge.dispute.created, charge.refunded — signing secret last four: T6Zs.
- Test: we_1Uj74zKGMoFNDkFfsBSgocZj — created December 4, 2026, 7:44 PM by importing the live destination — same URL and events — its own signing secret (Derrick reports the secret he saved from it ends in WJD; independent last-four verification pending).
