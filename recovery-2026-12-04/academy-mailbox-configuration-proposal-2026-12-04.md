# Academy Mailbox Configuration Proposal — for Derrick's Approval
Prepared Dec 4, 2026, per QA direction. NOTHING IS CONNECTED. No credentials have been requested or entered. This proposal takes effect only on Derrick's approval.

## Proposed configuration
- **Mailbox:** dontbeordinarycpr@yahoo.com (existing CPR business email — no new account, no new cost)
- **Sender display name:** Don't Be Ordinary CPR Academy
- **From address:** dontbeordinarycpr@yahoo.com (Yahoo requires the From address to match the authenticated account)
- **Separate from the magazine:** this mailbox serves the Academy only. Keys and Kentucky Bourbon mail (keysandkentuckybourbon@gmail.com) is never used for Academy messages, and Academy mail is never used for the magazine.

## What it will send (transactional only — no marketing, no bulk)
1. Account verification and account-claim links (24-hour expiry).
2. Password recovery links (1-hour expiry).
3. Enrollment and payment confirmations.
4. Official AHA course access notifications (e.g., that a HeartCode code has been assigned / Training Central assignment sent).

## Outbound authentication method (evaluated)
- Yahoo supports third-party sending over **SMTP with an app password**: server `smtp.mail.yahoo.com`, port **465 with SSL** (or 587 with STARTTLS), username = the full Yahoo address, password = a dedicated **app password** generated in Yahoo Account Security ("Generate app password" under "Other ways to sign in"; Yahoo may require two-step verification to be on first).
- The app password is the provider-supported method — the Academy never uses Derrick's main Yahoo password, and the app password can be revoked on its own if it is ever compromised, without changing his login.
- Sending code uses Python's standard `smtplib` over SSL — no new packages, no email service subscription.

## Credential storage
- The app password is stored **only** as a Render environment variable (e.g., `ACADEMY_MAIL_USERNAME` / `ACADEMY_MAIL_APP_PASSWORD`), entered by Derrick's own hands or through the Secure Vault flow — never through chat, never in GitHub, never in source code, never in logs.
- If the variable is absent, the Academy's email features stay off and the site says so plainly; nothing falls back to a default credential.

## Sending limits (evaluated)
- Yahoo does not publish an exact consumer limit on its own help page (it withholds the number as an anti-spam measure). Yahoo's own business documentation and provider references put SMTP sending at about **500 messages per day, up to 100 recipients per message**, with hourly burst throttling that can temporarily block sending.
- Academy volume is transactional and small — verifications, recoveries, confirmations: realistically a few dozen on a busy day. That sits far inside the limit. The application will still space sends, log every send result, and treat a Yahoo throttle response as a queued retry, never as a lost email, and the activity will be visible to the instructor.
- This mailbox is not suitable for bulk or marketing sends, and none are planned through it.

## Delivery reliability (evaluated, stated plainly)
- Mail sent from a Yahoo address through Yahoo's own servers is authenticated as yahoo.com mail (Yahoo applies its own SPF/DKIM for its domain), so verification and confirmation emails should land normally at this volume.
- Limits of a consumer mailbox: no delivery SLA, no dedicated deliverability support, and Yahoo can challenge or lock the account if its systems flag unusual patterns. Mitigations in this design: dedicated app password, low transactional volume only, no attachments in auth mail, plain-text-first messages, and send-result logging so a failure is seen the same day.
- If Academy volume ever outgrows a consumer mailbox, the upgrade path is a dedicated transactional email service — that would be a new expense requiring Derrick's separate approval, and it is **not** proposed now.

## Cost
- **Additional recurring expense: $0.00.** Existing mailbox, standard-library sending, no service subscription. Monthly infrastructure remains $13.30.

## Setup sequence (only after Derrick approves this proposal)
1. Derrick turns on two-step verification for the Yahoo account if it is not already on, and generates an app password named for the Academy (his hands only).
2. The app password is placed into the Render environment through the secure flow (never through chat).
3. Debo sends one test verification email and one test confirmation email in the isolated test environment and captures delivery evidence for the QA file.
4. The mailbox goes live for Academy transactional mail only when the authentication system (Plan 2) deploys.

## Decision required from Derrick
Approve this configuration as written, or name the change he wants (different mailbox, different display name, or hold).

---

# Addendum — QA Operational Safeguards and Acceptance Testing (Final QA Review, Dec 4, 2026)
Configuration TECHNICALLY APPROVED by QA (mailbox, sender name, smtp.mail.yahoo.com:465 SSL, app-password authentication, Render environment storage, $0.00). The following safeguards are binding on the implementation:

## Operational safeguards
- The app password is never exposed through chat, screenshots, logs, or GitHub.
- Academy and magazine communications remain completely separate.
- Automated messages are transactional only.
- The ~500/day figure is a planning estimate, **not** a guaranteed Yahoo allowance; the design must behave correctly well below it and degrade gracefully if Yahoo throttles.
- **Persistent email queue with bounded retries:** outbound messages are queued in the database store and retried a bounded number of times with spacing on temporary failures; a message is never silently dropped, and its final state (sent / failed) is recorded.
- **Duplicate prevention:** a Stripe event redelivery must not produce a duplicate confirmation email — sends are keyed to the enrollment + message type and checked against the send log before sending (same idempotency discipline as payment activation).
- **No stale auth links:** an authentication link is checked for expiry **at send time**; a delayed retry never delivers an already-expired verification, claim, or reset link — the queue drops it and the student requests a fresh one.
- **Failed deliveries are visible:** the instructor dashboard shows failed email deliveries (recipient, type, time, failure state) alongside the payment activity.
- **Email failure never touches payments:** a failed or undeliverable email cannot reverse, block, or invalidate a verified successful payment or an activated enrollment. Email is notification; the payment record stands on Stripe's verification alone.
- AHA access codes and student information appear only in the messages that require them, addressed only to the student they belong to.

## Email acceptance testing (designated test recipients only)
Actual delivery and function verified for: (1) new account verification, (2) existing student account claim, (3) password recovery, (4) enrollment confirmation, (5) payment confirmation, (6) official course access notification, (7) expired and reused authentication links, (8) failed delivery and retry behavior, (9) duplicate email prevention, (10) email request rate limiting. Evidence (received emails) goes into the QA file.

## Owner-assisted configuration
When Derrick authorizes implementation, Debo walks him through generating the Yahoo app password and entering it into Render **one step at a time**, with Derrick confirming each step before the next — the same guided pattern used for the webhook secret. The password itself never passes through chat.
