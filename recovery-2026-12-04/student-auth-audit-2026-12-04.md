# CPR Academy — Student Authentication Audit

**Date:** December 4, 2026
**Auditor:** Debo (Chief of Staff), at QA's direction (item 4 of the December 4 Phase 2 direction)
**Code audited:** `app.py` at commit **3535f00** (the production build), plus the home and My Courses templates. Audit only — no code was changed.
**Question from QA:** students sign in through an email-only process. Is it a secure, expiring email authentication link, or can anyone who knows a student's email address access their records?

## Verdict

**It is not an emailed link at all. Knowledge of a student's email address alone grants full access to that student's account. Classification: CRITICAL security defect — correction required before launch** (per the classification rule QA specified).

One-line evidence: `app.py:902–912` — `POST /resume` reads a single form field, `email`, looks the student up by it, and executes `session["student_id"] = student["id"]`. No password, no token, no emailed link, no expiry, no verification of any kind that the person typing the email owns it.

## (a) The exact route

```python
@app.route("/resume", methods=["POST"])          # app.py:902
def resume():
    email = (request.form.get("email") or "").strip().lower()
    store = load_store()
    student = next((s for s in store["students"] if s["email"] == email), None)
    if not student:
        flash("No student found with that email yet — enroll in a course first.")
        return redirect(url_for("home"))
    session["student_id"] = student["id"]        # app.py:910
    return redirect(url_for("my_courses"))
```

The sign-in form is on the home page (`templates/home.html:48–54`): one email input and a "Sign Back In" button. **No email is sent by this route or anywhere in the sign-in flow** — there is no mail code in the route, no token is generated, and nothing expires. (Any impression that the site "emails a sign-in link" is not supported by the code: nothing is emailed; the form posts the email and the session is set immediately.) Two aggravating details:

- **No rate limiting or lockout:** unlimited attempts are possible, and the route is an enumeration oracle — an unknown email gets "No student found with that email yet," a known email gets signed in. An attacker can both discover which emails are registered and then walk straight into those accounts.
- **No logging:** a `/resume` sign-in leaves no record anywhere in the store.

## (b) Other student-auth paths

Only one other path sets `session["student_id"]`, and it is legitimate: **enrollment**. In payments mode, `POST /enroll/<cid>` sets `session["student_id"] = created["student_id"]` (app.py:823) for the student record just created/found from the enrollment form; in off mode the same happens at app.py:898. That is the student enrolling in the same request — the exposure is not the enrollment itself but that the identical session is afterwards re-obtainable by anyone via `/resume` with nothing but the email. There is no password, PIN, token, or second factor anywhere in the student flow. `current_student()` (app.py:717–724) trusts `session["student_id"]` completely.

## (c) What the session grants

Everything student-facing is gated only by that session (`current_student` / `own_enrollment_or_404`, app.py:946–951):

- **`/my` — My Courses (app.py:923):** the student's full name (page heading), every enrollment with its status, booking details, certificate code, and — for BLS enrollments whose license is assigned — **the student's actual HeartCode BLS access code, displayed in full** (`templates/my.html:40–42`). That code is a purchased AHA license credential: whoever sees it can redeem it at eLearning.heart.org. This is the sharpest concrete impact: email knowledge alone exposes a paid credential.
- **`/learn/<eid>` (app.py:954)** and module completion: full course content and progress mutation.
- **`/quiz/<eid>` (app.py:1002):** take the assessment; passing generates the completion certificate code.
- **`/upload-completion/<eid>` (app.py:1049):** upload a completion-certificate file onto the enrollment and move it to COMPLETION_SUBMITTED.
- **`/book/<eid>` (app.py:1344):** book a hands-on skills session in the student's name.
- **`/billing/success` (app.py:1110–1118):** triggers payment reconciliation scoped to the signed-in student.

In short, the session is the whole account: personal data (name, email, enrollments, bookings), a redeemable paid AHA access code, and write access to coursework, assessments, uploads, and bookings.

## (d) Session cookie configuration

`app.py` sets exactly one session-related value: `app.secret_key` (app.py:78), from the `ACADEMY_SECRET_KEY` environment variable. Everything else is framework default — there is **no** `SESSION_COOKIE_SECURE`, `SESSION_COOKIE_HTTPONLY`, `SESSION_COOKIE_SAMESITE`, or `PERMANENT_SESSION_LIFETIME` setting anywhere in app.py, and `session.permanent` is never set. Under Flask 3.1.3 defaults that means:

- The cookie is a browser-session cookie (not permanent; it dies with the browser) — the only mitigating property, and it does not matter here, because a fresh session can be minted at will through `/resume`.
- `HttpOnly` is on (Flask default), but `Secure` is off and no `SameSite` attribute is set.
- **Compounding item (flagged as unverified):** if `ACADEMY_SECRET_KEY` is not set in the production environment, the secret falls back to the literal string `"academy-dev-secret-key"` printed in the source (app.py:78) — with which anyone could forge a session cookie for any student (or the instructor) without touching `/resume` at all. Whether production sets the variable was not verified in this audit (no environment access was used); it should be confirmed on the Render environment page.

## (e) Instructor authentication — separate, and not the problem

The instructor side is a genuinely separate mechanism: `/instructor/login` (app.py:1480–1488) requires a username (`INSTRUCTOR_USER = "ddennis"`, app.py:150) and a password taken from the `ACADEMY_INSTRUCTOR_PASSWORD` environment variable (app.py:151), and sets a distinct flag, `session["instructor"] = True`; every instructor route checks that flag. The instructor does **not** authenticate through `/resume`, and student sessions carry no instructor privilege. (One minor note: the credential comparison is a plain `==`, not a constant-time compare — worth tidying in the same pass, not a finding on its own.)

## Secondary observation (not part of the classification)

`/certificate/<code>` (app.py:1078) is public by design — it is the employer-facing verification page — and renders the student's name, course, and status to anyone holding the code. Certificate codes are generated as `"DBO-2026-" + secrets.token_hex(3).upper()` (app.py:1033): six hex characters, about 16.7 million combinations. That is a deliberate public-verification trade-off, but the small code space is worth QA's awareness alongside the main finding.

## Conclusion and directed fix

- **Classification: CRITICAL security defect requiring correction before launch.** Email knowledge alone grants full student-account access, including a redeemable paid AHA access code. The Academy must not launch to real students in this state.
- **Derrick's directed fix (recorded December 4, 2026): student sign-in must require email AND password** — in his words, protection "even from me." Per QA's direction, that fix is to be addressed through a **separately approved implementation plan**, not as part of Phase 2's payment work.
- **This audit changed no code.** The fix, its design (password storage, reset flow, migration of existing student records), and its approval are the next step, and they belong to Derrick and QA.
