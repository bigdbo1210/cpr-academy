# Implementation Plan 2 — Secure Student Authentication (Email + Password)
Prepared Dec 4, 2026, for QA review and Derrick's final authorization. PLANS ONLY — nothing implemented, deployed, or charged.

## Why this is critical (audit, Dec 4, 2026 — verified in app.py)
- The sign-in route `/resume` (~line 902) accepts an email address only. If a student record exists for that email, it sets `session["student_id"]` and opens the account. No password, no link, no code, no expiry check. **Anyone who knows or guesses a student's email address has full access to that student's account** — including enrollments, payment records, and the redeemable HeartCode access code shown in My Courses (confirmed in the course flow text, line ~206). Derrick directed email-and-password sign-in on Dec 4; this plan implements that direction.

## Design

### 1. Credentials
- Passwords hashed with Werkzeug's `generate_password_hash` (scrypt by default) — Werkzeug ships with Flask, so **no new dependency and no new cost**. Plaintext passwords are never stored, logged, or displayed; the hash lives in a new `password_hash` field on the student record.
- Minimum password length 10 characters (proposal), checked server-side. No composition rules beyond length.

### 2. Where passwords are set
- **New students:** the enrollment form gains a "create a password" field (entered twice). The account and its password are created together, inside the same store transaction as the enrollment.
- **Existing students (migration):** current records have no password. On the first sign-in attempt after launch, the student is routed to a one-time **account claim** flow: a signed, single-use, expiring claim link sent to the email address on file (see §4 for the delivery dependency). Setting a password through that link activates password sign-in for that account. Until claimed, email-only access is **disabled** the moment this change deploys — leaving it open for unclaimed accounts would leave the vulnerability in place. The instructor can also issue a claim link manually from the dashboard for a student who calls in.
- The seeded sample student is excluded from claim and gets a fixed demo password set at seed time, clearly a demo account.

### 3. Sign-in, session, logout
- `/resume` becomes email + password. Wrong password and unknown email return the **same** generic message ("Email or password not recognized") so the form cannot be used to probe which emails are registered.
- Sessions: Flask's signed cookie session stays, hardened — `ACADEMY_SECRET_KEY` must be set in the Render environment (the code currently falls back to a published development default, line ~78; the plan includes verifying/setting the environment value at deploy time — Derrick's hands if a new secret must be entered, never through chat). Session becomes permanent with a 7-day lifetime and refreshes on activity; explicit logout already exists (`/signout` clears the session) and stays.
- **Rate limiting:** failed sign-in attempts are counted per email + IP in the store (timestamped attempt records, pruned automatically): 5 failures locks sign-in for that email for 15 minutes, with the lock and each failure written to an auth log the instructor can review. No external service.

### 4. Email verification and password recovery — one dependency to decide
- Both flows use signed, single-use, time-limited tokens (itsdangerous, also a Flask dependency — no new packages): verification/claim links expire in 24 hours; password-reset links expire in 1 hour and invalidate on use or on password change.
- **Dependency:** these links must be *emailed*, and the Academy currently has no outbound email channel of its own. Options, for Derrick's decision:
  - **(Recommended)** Send from the Academy's existing business mailbox infrastructure the same way the magazine's delivery function sends from its Gmail — a small server-side send using an account Derrick designates for the Academy. $0 additional if an existing mailbox is used.
  - Instructor-assisted reset only (no email): the instructor verifies identity by phone and issues a one-time reset link/code in person. $0, but weaker and slower for students.
  - Plan builds the token machinery either way; the send channel is the only open choice. **No email is sent and no channel is connected without Derrick's designation.**

### 5. Protecting what the account exposes
- With password sign-in in place, the HeartCode access code, payment history, and enrollment records sit behind authentication for the first time. No change to what the dashboard shows — only to who can reach it.
- Instructor access is unchanged (separate instructor session) and is not weakened by any student-side change.

### 6. Migration safety
- Fresh PostgreSQL backup export + counts before deploy (standing rule). The change is additive (new optional fields: `password_hash`, `email_verified_at`, claim/reset token metadata, auth-attempt records). Existing students, enrollments, bookings, licenses, and payment records are not modified. Rollback = redeploy prior commit; accounts created with passwords during a rolled-back window keep their hashes in the record (harmless under the old code, which ignores the field).

## Testing (Stripe test mode where payments are touched; no real charges)
- Local harness: correct password signs in; wrong password and unknown email give the identical generic refusal; 5 failures trigger the 15-minute lock; claim link works once and expires; reset link works once, expires in 1 hour, and kills the old password; logout clears access; a session cannot open another student's records by tampering (student_id comes only from the server-side session).
- Local PostgreSQL suite: the same auth scenarios in database mode, plus concurrent failed-attempt counting without lost updates.
- Browser verification (acceptance standard): register a new test student with a password, sign out, sign back in; attempt access with email only and document refusal; run the claim flow for an existing test record; screenshot each step.
- Full regression: existing 60+ checks pass; the Dec 4 browser student journey is re-run end to end under the new sign-in.

## Deployment and rollback
- Backup + counts → single commit → manual Render deploy → deployed commit verified → configuration re-read (mode, keys, webhook secret) → browser verification. Rollback as in §6.

## Cost
$0.00 additional. Monthly infrastructure remains $13.30.

## Open decisions for Derrick / QA
1. Email channel for verification / claim / reset links: designated existing mailbox (recommended) vs. instructor-assisted only. → **QA: designated Academy business mailbox; configuration to be submitted for Derrick's approval (see Addendum §3).**
2. Minimum password length: 10 (proposed). → **QA superseded: 15 minimum (Addendum §1).**
3. Session lifetime: 7 days with activity refresh (proposed). → **QA superseded: 30-minute inactivity / 24-hour absolute (Addendum §5).**
4. Lockout: 5 failures / 15 minutes (proposed). → **QA approved with added safeguards (Addendum §6).**

---

# Addendum — QA Required Security Safeguards (Independent QA Review, Dec 4, 2026)
Determination: APPROVED WITH REQUIRED SECURITY SAFEGUARDS. The following are binding and override the plan where they differ.

## 1. Password security
- Werkzeug scrypt hashing (as planned). **Minimum length is now 15 characters** (plan proposed 10 — superseded). Passwords of at least 64 characters, including spaces (passphrases), must be accepted.
- Reject commonly used and compromised passwords: check against a bundled common-password blocklist at set/reset time (a static list shipped with the code — no external service, no cost).
- Password fields must allow pasting and password managers (no paste blocking, no autocomplete suppression on the new-password fields beyond standard `autocomplete="new-password"` / `"current-password"` attributes).

## 2. Registration and account ownership
- Email ownership is verified before an account can be used (claim/verification link per §4).
- Registration with an email that already belongs to an existing student must NOT create or hand over that account: the response is the generic one, and the existing owner receives the claim/verification path. This closes the takeover-by-registration route.
- Existing students complete the secure claim process; email-only authentication is disabled completely at deploy (as planned).
- Enrollments, payment records, and course access codes are untouched by the migration (as planned).

## 3. Email delivery
- A **designated Academy business mailbox** sends: account verification, account activation, password recovery, enrollment confirmations, and official course access notifications.
- Academy mail stays separate from Keys and Kentucky Bourbon magazine mail — no shared mailbox with the magazine.
- Outbound mail uses the provider's supported authenticated method (e.g., app password / OAuth as the provider requires); credentials live only in Render environment variables or the portal settings store — **never in GitHub or source code**.
- **A concrete mailbox configuration proposal (which mailbox, sending method, from-name/address, credential storage) is submitted to Derrick for approval before any connection is made.** Academy mailbox on file: dontbeordinarycpr@yahoo.com is the CPR business email; whether it is the designated sender, or a different Academy mailbox is created, is Derrick's call in that proposal.

## 4. Verification and recovery tokens
- Claim/verification links expire in 24 hours; reset links in 1 hour (as planned). Tokens are single-use, generated with a CSPRNG-backed signer, and only a hash of the token is stored server-side, so a store leak does not yield usable links.
- A password change invalidates all outstanding reset tokens **and all existing sessions** for that student (implemented via a per-student `session_version` counter checked on every request — see §5).
- Tokens never appear in application logs (log the event and student ID, never the token or link).
- Instructor-assisted recovery requires documented identity verification: the instructor records who was verified, how (e.g., photo ID seen on a skills-session visit, or callback to the number on file), and when, on the student record, before issuing a claim/reset link.
- All authentication responses stay generic (§2 and Plan §3) so registered emails cannot be enumerated.

## 5. Session security (supersedes Plan §3)
- **30-minute inactivity timeout and 24-hour absolute lifetime** (the proposed 7-day refreshed session is rejected).
- Cookie flags: Secure, HttpOnly, SameSite=Lax on the session cookie.
- Because Flask's cookie session cannot be revoked server-side by itself, each student record carries a `session_version`; the session cookie stores the version at sign-in and every protected route rejects a stale version. Logout and password change bump the version — that is the server-side revocation mechanism.
- Session renewal happens at authentication (fresh session on sign-in; session data regenerated to prevent fixation).
- **CSRF protection** on all authenticated forms: per-session CSRF token required on every student-side POST (enrollment, booking, uploads, profile changes) and instructor-side POSTs alike.
- Every protected student route performs its own server-side authorization check (student owns the record requested) — no route relies on navigation hiding.
- `ACADEMY_SECRET_KEY`: confirm a unique, securely generated production value is set in Render; the code's published development fallback must not be the operating value in production. Deploying the new auth system **invalidates all previously issued sessions** (secret rotation and/or version bump at deploy accomplishes this).

## 6. Login rate limiting (extends Plan §3)
- 5 failed attempts / 15 minutes stands, applied per-account AND per-IP, with progressive delays before the hard lock.
- Anti-lockout safeguard: the lock throttles attempts but the legitimate owner can always recover through the email claim/reset path (which is not subject to the login lock), so an attacker cannot indefinitely lock a student out of their own account.
- Identical messages and equivalent response behavior for unknown email vs. wrong password (no enumeration through text or timing-obvious differences).

## 7. Instructor security (audit expanded — findings from app.py, Dec 4)
Current state, verified in code: instructor sign-in is a fixed username (`ddennis`) with the password held in the `ACADEMY_INSTRUCTOR_PASSWORD` environment variable (not in code, not a default) — but the comparison is plaintext, there is **no rate limiting, no audit log, and no session expiry** on the instructor side, and the instructor session is a bare boolean flag in the same cookie session.
Required under this plan:
- Instructor login gets the same rate limiting (§6), an audit log of sign-ins (success and failure, timestamped, no passwords logged), session timeout aligned with §5, and CSRF protection on instructor POSTs.
- Student and instructor authorization stay strictly separate (no student session can reach instructor routes and vice versa — verified by route checks, tested both ways).
- Demo/sample credentials: the seeded Sample Student (sample@student.demo) exists in the production store from the original seeding. Under this plan it is excluded from sign-in entirely in the hosted environment (claim flow disabled for it; no password set), and demo accounts are confined to isolated test environments going forward. ACADEMY_SEED_DEMO remains 0.

## 8. Secure rollback procedure (completed text received Dec 4, 2026)
Rollback to the previous application build is **not approved**, because it would restore the email-only authentication vulnerability. The rollback procedure must satisfy one of two shapes:
- **(a)** Roll back the code while **preserving the corrected authentication controls** (the auth change is structured so it can be retained independently of other changes in the same release), or
- **(b)** If the auth controls cannot be preserved, **temporarily disable student account access entirely** for the duration of the rollback window (sign-in closed with a plain notice and the instructor phone number), rather than reopening email-only access.
Under no circumstances does a rollback reopen unauthorized access to student records or redeemable AHA course codes. Per QA's additional clarification, the rollback procedure is **tested, not merely documented**: the acceptance suite (§9) includes a secure-rollback drill in the isolated environment demonstrating that student records and codes stay closed under whichever rollback shape is used.

## 9. Required acceptance testing (QA-specified, all documented PASS/FAIL)
New student registration · email verification · successful password authentication · incorrect password rejection · email-only access rejection · existing-account takeover prevention · existing student account claim · expired token rejection · reused token rejection · password recovery · session invalidation following a password change · session expiration and logout · login rate limiting · unauthorized access to another student's records · student attempt to access instructor functionality · CSRF protection · PostgreSQL concurrency and data persistence · complete Stripe test-payment and enrollment workflow under the new authentication system · secure rollback behavior.
All in the isolated test environment with an isolated database (§10), Stripe test mode only, with browser evidence for the student-facing scenarios.

## 10. Deployment and financial controls (QA-specified)
Local development and full regression first · isolated database for acceptance testing · fresh production database backup before deployment · pre- and post-deployment record counts documented · existing Academy records preserved · Stripe test mode exclusively · **monthly budget $13.30, additional expense $0.00** · no unauthorized purchases · no real charges · no production launch.

## Final deliverables (QA-specified)
GitHub commit references · browser screenshots · authentication test results · database verification · **email delivery evidence** (actual verification/claim/reset/confirmation emails received in testing) · consolidated security acceptance report.

## Additional QA clarifications (binding)
- Password-recovery and verification-email requests are rate-limited **independently** of login attempts (separate counters), so the recovery channel cannot be used to flood a student's inbox.
- CSRF protection covers authentication and recovery forms as well as authenticated forms.
- Instructor credentials must have **no fallback to publicly known defaults**: the instructor password comes only from the environment; if the environment variable is absent, instructor sign-in is disabled rather than defaulting to anything. (Code check Dec 4: the password is read from `ACADEMY_INSTRUCTOR_PASSWORD`; the implementation must confirm there is no default value in that read, and add one if the check finds otherwise.)
- The secure rollback procedure is tested as part of acceptance (§8/§9), not only documented.
