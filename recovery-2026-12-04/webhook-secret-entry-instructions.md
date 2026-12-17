# Entering the Test Webhook Signing Secret — Derrick's Steps

For use at the Phase 1 cutover. The secret's value never goes through chat
or through Debo — it moves directly from Stripe to the Academy portal in
Derrick's own hands. The Academy must remain in Stripe test mode
throughout; this is the TEST secret.

1. Open the Stripe Dashboard.
2. At the top of Stripe, use the account picker and switch to the
   test / sandbox view (the step that unlocks the test endpoint —
   the live view will only ever show the live secret ending T6Zs).
3. Go to Developers → Webhooks.
4. Open the endpoint for https://cpr-academy.onrender.com/webhooks/stripe
   in the test view (endpoint ID we_1Uj74zKGMoFNDkFfsBSgocZj).
5. In the Signing secret section, click Reveal, then copy the secret.
6. Go to the Academy: https://cpr-academy.onrender.com/instructor/payments
   and sign in as the instructor.
7. In the Connection settings card, paste the secret into the
   "Webhook signing secret" field. Leave the mode on
   "Test — Stripe test keys" and leave the secret-key field blank
   (blank means keep the existing key).
8. Click Save payment settings.
9. Confirm the WEBHOOK SIGNING SECRET tile at the top now shows the
   secret's last four characters as wUJD with source (PORTAL).

From that save onward, the secret is stored in PostgreSQL and survives
deploys and restarts. This paste never has to be repeated unless the
endpoint's secret is deliberately rolled in Stripe.
