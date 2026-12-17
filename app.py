"""
Don't Be Ordinary CPR, AED & First Aid Training, LLC — course platform.

For the American Heart Association courses (BLS, Heartsaver, ACLS, PALS,
and the BLS Instructor course), the only credential this Academy stands
behind is the official AHA eCard, issued through the AHA Training Center
pathway. The online portion of those courses is AHA's own (eLearning /
Training Central): the student uploads the AHA completion certificate
here, the instructor verifies it, and the in-person hands-on skills
session follows — only the instructor can mark skills passed. The
Academy issues NO completion certificate of its own for AHA courses
(Derrick's directive, 2026-12-16). An Academy course-completion
certificate with a public verification code remains only for the
Academy's own non-AHA courses. This platform never fabricates a
credential.

Run:  flask --app app run   (or: python app.py)
Instructor login: username ddennis; password set via ACADEMY_INSTRUCTOR_PASSWORD.
"""
from flask import Flask, render_template, request, redirect, url_for, flash, session, send_from_directory
import json
import os
import secrets
import threading
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo

LOCAL_TZ = ZoneInfo("America/New_York")  # Derrick's business runs on Louisville time

# --- Instructor availability for session booking -------------------------
# Set by Derrick 2026-10-25/26. He teaches 7th grade Mon–Thu (JCPS), so on
# school days only the evening block is offered; Fridays add the morning;
# Saturdays are a full class day (9–3); Sundays are by appointment only
# (phone) and never appear in the picker. On JCPS school-out days his
# daytime opens up, so all three blocks are offered. School-out dates are
# the verified JCPS 2026–27 calendar (see jcps-2026-27-school-out-days.md).
BLOCK_MORNING = "Morning (9:00–11:00 AM)"
BLOCK_AFTERNOON = "Afternoon (1:00–3:00 PM)"
BLOCK_EVENING = "Evening (5:00–7:00 PM)"
ALL_BLOCKS = [BLOCK_MORNING, BLOCK_AFTERNOON, BLOCK_EVENING]


def _expand_range(a, b):
    d = datetime.fromisoformat(a).date()
    end = datetime.fromisoformat(b).date()
    while d <= end:
        yield d.isoformat()
        d += timedelta(days=1)


SCHOOL_OUT_DAYS = set()
for _a, _b in [
    ("2026-08-04", "2026-08-04"),  # Non-Flex In-Service
    ("2026-09-07", "2026-09-07"),  # Labor Day
    ("2026-09-23", "2026-09-23"),  # Family-Teacher Conferences
    ("2026-09-28", "2026-10-02"),  # Fall Break
    ("2026-11-02", "2026-11-03"),  # Gold Day + Election Day
    ("2026-11-25", "2026-11-27"),  # Thanksgiving Break
    ("2026-12-21", "2027-01-01"),  # Winter/Christmas Break
    ("2027-01-18", "2027-01-18"),  # MLK Jr. Day
    ("2027-02-15", "2027-02-16"),  # Gold Day + Conferences
    ("2027-03-26", "2027-03-26"),  # PD Flex Day
    ("2027-03-29", "2027-04-02"),  # Spring Break
    ("2027-04-30", "2027-04-30"),  # Oaks Day
    ("2027-05-18", "2027-05-18"),  # Primary Election Day
]:
    SCHOOL_OUT_DAYS.update(_expand_range(_a, _b))


def blocks_for_date(d):
    """Time blocks offered on a given date (a datetime.date)."""
    if d.weekday() == 6:  # Sunday — by appointment only, call ahead
        return []
    if d.weekday() == 5:  # Saturday — classes 9 AM to 3 PM
        return [BLOCK_MORNING, BLOCK_AFTERNOON]
    if d.isoformat() in SCHOOL_OUT_DAYS:  # school is out — daytime opens
        return list(ALL_BLOCKS)
    if d.weekday() == 4:  # Friday — 8–11 AM and 4–9 PM
        return [BLOCK_MORNING, BLOCK_EVENING]
    return [BLOCK_EVENING]  # Mon–Thu school days — 4–9 PM window

app = Flask(__name__)
app.secret_key = os.environ.get("ACADEMY_SECRET_KEY", "academy-dev-secret-key")

# Payments: "off" (default) | "test" | "live". Environment variables are
# the baseline; values Derrick saves himself in the instructor Payments &
# Billing portal (/instructor/payments) override them — see
# payment_settings(). Only Derrick holds the instructor login, and the
# portal never displays a saved secret back.
PAYMENTS_MODE = os.environ.get("ACADEMY_PAYMENTS", "off")
STRIPE_SECRET_KEY = os.environ.get("STRIPE_SECRET_KEY", "")
STRIPE_WEBHOOK_SECRET = os.environ.get("STRIPE_WEBHOOK_SECRET", "")

# $1-test support: when ACADEMY_TEST_CHARGE_CENTS is set to a positive
# integer (e.g. "100"), EVERY checkout charges that amount instead of the
# catalog price, and the Stripe product name is tagged "— TEST CHARGE".
# Intended only for a brief live smoke test: set it, redeploy, run the
# test charge, refund it, then DELETE the variable and redeploy.
def _test_charge_cents():
    raw = os.environ.get("ACADEMY_TEST_CHARGE_CENTS", "").strip()
    try:
        value = int(raw)
    except ValueError:
        return None
    return value if value > 0 else None

TEST_CHARGE_CENTS = _test_charge_cents()

def _stripe():
    import stripe  # lazy import: the app runs fine without the package in off mode
    stripe.api_key = payment_settings()["secret_key"]
    return stripe


def _stripe_to_plain(obj):
    """Normalize a Stripe API object into plain dicts, lists and scalars.

    The Stripe library returns StripeObject instances (from
    Webhook.construct_event, checkout Session.create/retrieve, ...).
    Code downstream of those calls uses plain-dict access (.get(), []),
    and on December 4, 2026 a signature-verified webhook delivery died
    with AttributeError -> HTTP 500 because a Stripe object was treated
    as a plain dict — the enrollment stayed PENDING_PAYMENT even though
    Stripe had the payment as paid. Every Stripe response is therefore
    converted at the boundary, before any verification logic runs, so
    the rest of the app only ever sees plain data."""
    if hasattr(obj, "to_dict"):
        try:
            obj = obj.to_dict()
        except Exception:
            pass
    if isinstance(obj, dict):
        return {key: _stripe_to_plain(value) for key, value in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_stripe_to_plain(value) for value in obj]
    return obj


def payment_settings():
    """Effective payment configuration. Values Derrick saves in the
    instructor Payments & Billing portal (stored server-side in the data
    store) take precedence; environment variables are the fallback.
    Secrets are never rendered back to any page — the portal shows only
    whether one is set and its last four characters."""
    try:
        saved = load_store().get("settings", {})
    except Exception:
        saved = {}
    return {
        "mode": saved.get("payments_mode") or PAYMENTS_MODE,
        "secret_key": saved.get("stripe_secret_key") or STRIPE_SECRET_KEY,
        "webhook_secret": saved.get("stripe_webhook_secret") or STRIPE_WEBHOOK_SECRET,
    }

INSTRUCTOR_USER = "ddennis"
INSTRUCTOR_PASSWORD = os.environ.get("ACADEMY_INSTRUCTOR_PASSWORD", "academy123")  # set ACADEMY_INSTRUCTOR_PASSWORD in production

# -----------------------------
# Course catalog (Derrick's real menu; names/prices aligned to the live
# Stripe catalog 2026-11-22 — Bucket A wording + Bucket B prices)
# -----------------------------

COURSES = [
    {"id": "bls", "name": "BLS Provider (Bundled)", "price": 183, "bank": "cpr", "workflow": "aha_blended",
     "includes": ["Online course", "eBook", "In-person skills assessment", "AHA eCard"],
     "tag": "Blended learning — HeartCode online portion + hands-on skills session",
     "blurb": "HeartCode BLS Online is the online portion of BLS blended learning that will adequately prepare students for hands-on practice and testing of BLS skills. It uses a variety of eLearning assets such as dramatizations, animations, self-directed learning, and interactive activities to teach students BLS knowledge and skills. This listing includes the HeartCode BLS Online license, the BLS Provider Manual eBook (included, and required course material), your hands-on skills session with an AHA Instructor, and your AHA BLS Provider eCard — all included in the $183 price, with no extra charge for the skills session or eCard. All included — online course, eBook, in-person skills assessment, and eCard. One price. Nothing to buy after."},
    {"id": "bls-skills", "name": "BLS Skills Check-Off", "price": 128, "bank": "cpr", "workflow": "skills_only",
     "includes": ["In-person skills assessment", "AHA eCard"],
     "tag": "Hands-on skills session only",
     "credential": "Your official AHA BLS Provider eCard (valid two years). The $128 includes the hands-on skills session and the eCard, issued through the authorized AHA pathway after we verify your official online completion and you pass the hands-on skills session. No online license and no eBook are included.",
     "blurb": "This is the hands-on skills session for HeartCode BLS blended learning. HeartCode BLS Online is the online portion of BLS blended learning that will adequately prepare students for hands-on practice and testing of BLS skills. If you have already completed HeartCode BLS Online on your own, book this session to complete your hands-on practice and skills testing with an AHA Instructor. Successful completion of both a HeartCode Online course and a hands-on skills session is required to receive an American Heart Association course completion eCard, valid for two years. No online license and no eBook are included with this session. Skills assessment and eCard included. One price."},
    {"id": "heartsaver-skills", "name": "Heartsaver Skills Check-Off", "price": 141, "bank": "cpr", "workflow": "skills_only",
     "includes": ["In-person skills assessment", "AHA eCard"],
     "tag": "Hands-on skills session only",
     "credential": "Your official AHA Heartsaver eCard (valid two years). The $141 includes the hands-on skills session and the eCard, issued through the authorized AHA pathway after we verify your official online completion and you pass the hands-on skills session. No online license and no eBook are included.",
     "blurb": "This is the hands-on skills session for Heartsaver blended learning. Heartsaver Online is the online portion of Heartsaver blended learning that will adequately prepare students for hands-on practice and testing of skills. If you have already completed a Heartsaver Online course on your own (Heartsaver CPR AED or Heartsaver First Aid CPR AED), book this session to complete your hands-on practice and skills testing with an AHA Instructor. Successful completion of both a Heartsaver Online course and a hands-on skills session is required to receive an American Heart Association course completion eCard, valid for two years. No online license and no eBook are included with this session. Skills assessment and eCard included. One price."},
    {"id": "acls", "name": "ACLS (Bundled)", "price": 364, "bank": "cpr", "workflow": "aha_online",
     "includes": ["Online course", "eBook", "In-person skills assessment", "AHA eCard"],
     "tag": "Blended learning — HeartCode online portion + hands-on skills session",
     "credential": "Your official American Heart Association ACLS Provider eCard (valid two years), issued through the authorized AHA pathway after you complete the included HeartCode ACLS online course and pass your hands-on skills session. The $364 includes the online license (with the ACLS Provider Manual eBook inside the HeartCode course), the skills session, and the eCard — no additional charge.",
     "blurb": "HeartCode ACLS Online is the online portion of ACLS blended learning that will prepare students for hands-on practice and testing of skills. It uses a personalized adaptive algorithm that sets learners on the most efficient path to ACLS mastery. Students follow a continuously adapting learning path that is personalized by their own inputs: their performance, and their self-reported confidence level related to each probe. The course content is presented in the form of self-directed learning content, probes, and cognitive assessment activities. This listing includes the HeartCode ACLS Online license (the ACLS Provider Manual eBook is included inside the HeartCode course — nothing extra to buy), your hands-on skills session with an AHA Instructor, and your AHA ACLS Provider eCard — all included in the $364 price, with no extra charge for the skills session or eCard. All included — online course, eBook, in-person skills assessment, and eCard. One price. Nothing to buy after."},
    {"id": "pals", "name": "PALS (Bundled)", "price": 373, "bank": "cpr", "workflow": "aha_online",
     "includes": ["Online course", "eBook", "In-person skills assessment", "AHA eCard"],
     "tag": "Blended learning — HeartCode online portion + hands-on skills session",
     "credential": "Your official American Heart Association PALS Provider eCard (valid two years), issued through the authorized AHA pathway after you complete the included HeartCode PALS online course and pass your hands-on skills session. The $373 includes the online license (with the PALS Provider Manual eBook inside the HeartCode course), the skills session, and the eCard — no additional charge.",
     "blurb": "HeartCode PALS Online is the online portion of PALS blended learning that will prepare students for hands-on practice and testing of PALS skills. It uses a personalized adaptive algorithm that sets students on the most efficient path to PALS mastery. Students follow a continuously adapting learning path that is personalized by their own inputs: their performance, and their self-reported confidence level related to each probe. The course content is presented in the form of self-directed learning content, probes, and cognitive assessment activities. This listing includes the HeartCode PALS Online license (the PALS Provider Manual eBook is included inside the HeartCode course — nothing extra to buy), your hands-on skills session with an AHA Instructor, and your AHA PALS Provider eCard — all included in the $373 price, with no extra charge for the skills session or eCard. All included — online course, eBook, in-person skills assessment, and eCard. One price. Nothing to buy after."},
    {"id": "heartsaver-cpr-aed", "name": "Heartsaver CPR AED (Bundled)", "price": 163, "bank": "cpr", "workflow": "blended",
     "includes": ["Online course", "eBook", "In-person skills assessment", "AHA eCard"],
     "tag": "Blended learning — online portion + hands-on skills session",
     "credential": "Your official American Heart Association Heartsaver eCard (valid two years), issued through the authorized AHA pathway after you complete the online course and pass your hands-on skills session. The $163 includes the online course, the course eBook, the skills session, and the eCard — no additional charge.",
     "blurb": "Heartsaver® CPR AED Online is a self-directed course that provides the highest quality training in the lifesaving skills of CPR and how to use an AED. This course is designed for anyone with little or no medical training who needs CPR training and a course completion card for job, regulatory (eg, OSHA), or other requirements. Heartsaver courses can also be taken by anyone who wants to be prepared to act in an emergency. This listing includes the online course, the Heartsaver course eBook (included, and required course material), your hands-on skills session with an AHA Instructor, and your AHA eCard — all included in the $163 price. All included — online course, eBook, in-person skills assessment, and eCard. One price. Nothing to buy after."},
    {"id": "pediatric", "name": "Heartsaver Pediatric (Bundled)", "price": 156, "bank": "cpr", "workflow": "blended",
     "includes": ["Online course", "eBook", "In-person skills assessment", "AHA eCard"],
     "tag": "Blended learning — online portion + hands-on skills session",
     "credential": "Your official American Heart Association Heartsaver eCard (valid two years), issued through the authorized AHA pathway after you complete the online course and pass your hands-on skills session. The $156 includes the online course, the course eBook, the skills session, and the eCard — no additional charge.",
     "blurb": "Heartsaver® Pediatric First Aid CPR AED Online is a self-directed course that provides the highest quality training in the lifesaving skills of first aid, CPR, and how to use an AED. The course is intended for those involved in childcare who must be prepared to respond to illnesses and injuries in a child or infant in the first few minutes until professional help arrives. This listing includes the online course, the Heartsaver course eBook (included, and required course material), your hands-on skills session with an AHA Instructor, and your AHA eCard — all included in the $156 price."},
    {"id": "heartsaver-combined", "name": "Heartsaver First Aid CPR AED (Bundled)", "price": 168, "bank": "cpr", "workflow": "blended",
     "includes": ["Online course", "eBook", "In-person skills assessment", "AHA eCard"],
     "tag": "Blended learning — online portion + hands-on skills session",
     "credential": "Your official American Heart Association Heartsaver eCard (valid two years), issued through the authorized AHA pathway after you complete the online course and pass your hands-on skills session. The $168 includes the online course, the course eBook, the skills session, and the eCard — no additional charge.",
     "blurb": "The complete Heartsaver package in one course: Heartsaver First Aid together with Heartsaver CPR AED — first aid, CPR, and AED training for adults, children, and infants, in a single enrollment instead of two separate courses. It is designed for anyone with little or no medical training who needs the full course completion card for job, regulatory (eg, OSHA), or other requirements, and for anyone who wants to be prepared to act in an emergency. This listing includes the online course, the Heartsaver course eBook (included, and required course material), your hands-on skills session with an AHA Instructor, and your AHA eCard — all included in the $168 price. All included — online course, eBook, in-person skills assessment, and eCard. One price. Nothing to buy after."},
    {"id": "first-aid", "name": "Heartsaver First Aid (Online-Only)", "price": 73, "bank": "knowledge", "workflow": "blended",
     "includes": ["Online course", "eBook"],
     "tag": "Online course — no hands-on skills session",
     "credential": "Your official American Heart Association Heartsaver First Aid eCard (valid two years), issued through the authorized AHA pathway once you complete the course requirements. The $73 includes the online course and the course eBook — no additional charge.",
     "blurb": "Heartsaver® First Aid Online is a self-directed course that provides students the highest quality training in the lifesaving skills of first aid. This course is designed for anyone with little or no medical training who needs first aid training and a course completion card for job, regulatory (eg, OSHA), or other requirements. Heartsaver courses can also be taken by anyone who wants to be prepared to act in an emergency. This listing includes the online course and the Heartsaver course eBook (included, and required course material) — all included in the $73 price. All included — online course and eBook. One price. Nothing to buy after."},
    {"id": "aed", "name": "AED Training", "price": 104, "bank": "cpr", "workflow": "blended",
     "includes": ["Online course", "Course-completion certificate"],
     "tag": "Online course — no hands-on skills session",
     "credential": "A Don't Be Ordinary CPR, AED & First Aid Training, LLC online course-completion certificate with a unique verification code. This is not an AHA eCard.",
     "blurb": "Focused AED training: how an AED works, pad placement, safety, special situations, and confident, fast response when someone collapses."},
    {"id": "heartsaver-k12-fa", "name": "Heartsaver First Aid CPR AED for K-12 Schools (Bundled)", "price": 142, "bank": "cpr", "workflow": "blended",
     "includes": ["Online course", "eBook", "In-person skills assessment", "AHA eCard"],
     "tag": "Blended learning — online portion + hands-on skills session",
     "credential": "Your official American Heart Association Heartsaver eCard (valid two years), issued through the authorized AHA pathway after you complete the online course and pass your hands-on skills session. The $142 includes the online course, the course eBook, the skills session, and the eCard — no additional charge.",
     "blurb": "Heartsaver® First Aid CPR AED for K-12 Schools is the AHA course built for K-12 school communities — students, faculty, and staff. It teaches first aid, CPR, and how to use an AED, with the child and infant CPR AED topics schools need. This listing is for K-12 students, faculty, and staff only. This listing includes the online course, the Heartsaver course eBook (included, and required course material), your hands-on skills session with an AHA Instructor, and your AHA eCard — all included in the $142 price. All included — online course, eBook, in-person skills assessment, and eCard. One price. Nothing to buy after."},
    {"id": "heartsaver-k12-cpr", "name": "Heartsaver CPR AED for K-12 Schools (Bundled)", "price": 138, "bank": "cpr", "workflow": "blended",
     "includes": ["Online course", "eBook", "In-person skills assessment", "AHA eCard"],
     "tag": "Blended learning — online portion + hands-on skills session",
     "credential": "Your official American Heart Association Heartsaver eCard (valid two years), issued through the authorized AHA pathway after you complete the online course and pass your hands-on skills session. The $138 includes the online course, the course eBook, the skills session, and the eCard — no additional charge.",
     "blurb": "Heartsaver® CPR AED for K-12 Schools is the AHA course built for K-12 school communities — students, faculty, and staff. It teaches CPR and how to use an AED, including child and infant CPR AED. This listing is for K-12 students, faculty, and staff only. This listing includes the online course, the Heartsaver course eBook (included, and required course material), your hands-on skills session with an AHA Instructor, and your AHA eCard — all included in the $138 price. All included — online course, eBook, in-person skills assessment, and eCard. One price. Nothing to buy after."},
    {"id": "babysitter", "name": "Babysitters & Nanny (Blended)", "price": 156, "bank": "knowledge", "workflow": "blended",
     "includes": ["Online course", "Hands-on skills session", "Course-completion certificate"],
     "tag": "Blended learning — online portion + hands-on skills session",
     "blurb": "Safety, first aid, and emergency confidence for the people families trust with their children — the skills babysitters and nannies actually use on the job."},
    {"id": "osha", "name": "Heartsaver Bloodborne Pathogens", "price": 93, "bank": "knowledge", "workflow": "online_only",
     "includes": ["Online course", "Course-completion certificate"],
     "tag": "Online course — no hands-on skills session",
     "blurb": "Heartsaver® Bloodborne Pathogens is designed to meet Occupational Safety and Health Administration (OSHA) requirements for bloodborne pathogens training when paired with site-specific instruction. Bloodborne Pathogens Online is a self-directed course that uses interactive lessons to teach you comprehensive skills for protecting, acting, cleaning, and telling as it relates to practical application for dealing with bloodborne pathogens. Bloodborne pathogens training is an annual requirement — plan to retake it each year."},
    {"id": "instructor", "name": "BLS Instructor Course (Blended)", "price": 654, "bank": "knowledge", "workflow": "blended",
     "includes": ["BLS Instructor Essentials online course", "In-person instructor session", "Printed BLS Instructor manual", "AHA BLS Instructor eCard"],
     "tag": "Blended learning — BLS Instructor Essentials online portion + in-person instructor session",
     "credential": "Your official American Heart Association BLS Instructor eCard, issued through the AHA Training Center pathway after you complete BLS Instructor Essentials online, your in-person instructor session, and monitored teaching. This course earns the AHA Instructor eCard — the Academy does not issue a completion certificate for it.",
     "blurb": "Teach what you know. This is the American Heart Association BLS Instructor pathway — BLS Instructor Essentials, coaching practice, and monitored teaching — the route to leading BLS classes of your own. The $654 price includes the printed BLS Instructor manual. All included — online course, eBook, in-person skills assessment, and eCard. One price. Nothing to buy after."},
    {"id": "bls-es", "name": "HeartCode BLS — Spanish", "price": 73, "bank": "cpr", "workflow": "aha_online",
     "includes": ["Online course", "BLS eBook"],
     "tag": "Online course in Spanish — eLearning only; hands-on skills completed with a Spanish-speaking instructor elsewhere",
     "credential": "Your official American Heart Association BLS Provider eCard (valid two years), issued through the authorized AHA pathway by the Spanish-speaking AHA Instructor who completes your hands-on skills session. This listing covers the online course and the eBook only — the hands-on skills session is completed separately and is not included in the $73 price.",
     "blurb": "HeartCode BLS Online — taken in Spanish. Spanish is selected in the course's own language menu, and the translated BLS Provider Manual eBook is included for the language selected. This listing is the online course only: your course is assigned to you through AHA Training Central — watch your email for your course assignment from the American Heart Association — and you complete it at eLearning.heart.org. The hands-on skills session is NOT included and is not taught by Don't Be Ordinary CPR: you complete your hands-on practice and skills testing with a Spanish-speaking AHA Instructor in your area, and that instructor issues your official AHA BLS Provider eCard. All included — online course and eBook. One price. Nothing to buy after."},
    {"id": "heartsaver-fa-cpr-aed-es", "name": "Heartsaver First Aid CPR AED Online — Spanish", "price": 58, "bank": "cpr", "workflow": "aha_online",
     "includes": ["Online course"],
     "tag": "Online course in Spanish — eLearning only; hands-on skills completed with a Spanish-speaking instructor elsewhere",
     "credential": "Your official American Heart Association Heartsaver eCard (valid two years), issued through the authorized AHA pathway by the Spanish-speaking AHA Instructor who completes your hands-on skills session. This listing covers the online course only — the hands-on skills session is completed separately and is not included in the $58 price.",
     "blurb": "Heartsaver® First Aid CPR AED Online — Spanish version (product 20-1471, 2020 guidelines). A self-directed course, taken entirely in Spanish, that provides the highest quality training in first aid, CPR, and how to use an AED. This listing is the online course only: your course is assigned to you through AHA Training Central — watch your email for your course assignment from the American Heart Association — and you complete it at eLearning.heart.org. The hands-on skills session is NOT included and is not taught by Don't Be Ordinary CPR: you complete your hands-on practice and skills testing with a Spanish-speaking AHA Instructor in your area, and that instructor issues your official AHA Heartsaver eCard. All included — online course. One price. Nothing to buy after."},
    {"id": "heartsaver-cpr-aed-es", "name": "Heartsaver CPR AED Online — Spanish", "price": 54, "bank": "cpr", "workflow": "aha_online",
     "includes": ["Online course"],
     "tag": "Online course in Spanish — eLearning only; hands-on skills completed with a Spanish-speaking instructor elsewhere",
     "credential": "Your official American Heart Association Heartsaver eCard (valid two years), issued through the authorized AHA pathway by the Spanish-speaking AHA Instructor who completes your hands-on skills session. This listing covers the online course only — the hands-on skills session is completed separately and is not included in the $54 price.",
     "blurb": "Heartsaver® CPR AED Online — Spanish version (product 20-1470, 2020 guidelines). A self-directed course, taken entirely in Spanish, that provides the highest quality training in the lifesaving skills of CPR and how to use an AED. This listing is the online course only: your course is assigned to you through AHA Training Central — watch your email for your course assignment from the American Heart Association — and you complete it at eLearning.heart.org. The hands-on skills session is NOT included and is not taught by Don't Be Ordinary CPR: you complete your hands-on practice and skills testing with a Spanish-speaking AHA Instructor in your area, and that instructor issues your official AHA Heartsaver eCard. All included — online course. One price. Nothing to buy after."},
]
HOW_IT_WORKS = {
    "bls": "(1) Pay $183 — the price includes your official HeartCode BLS online license, the BLS Provider Manual eBook (included and required), your hands-on skills session, and your AHA BLS Provider eCard; there is no additional charge for the skills session or the eCard. (2) Once your payment is confirmed by our server, your unique HeartCode access code appears in My Courses. (3) Complete the official AHA online course at eLearning.heart.org. (4) Upload your AHA completion certificate here — your instructor verifies it through the official AHA verification service. (5) Book your included hands-on skills session. (6) Pass the hands-on practice and skills testing; your roster is submitted through our Training Site arrangement, and your official eCard is issued.",
    "acls": "(1) Enroll and pay $364 — the price includes your official HeartCode ACLS Online license (the ACLS Provider Manual eBook is included inside the HeartCode course), your hands-on skills session, and your AHA ACLS Provider eCard; there is no additional charge for the skills session or the eCard. (2) Your HeartCode ACLS Online course is assigned to you through AHA Training Central — watch your email for your course assignment from the American Heart Association. (3) Complete the online course at eLearning.heart.org: self-directed learning content, probes, and cognitive assessment activities, including the course exam (84% to pass). (4) Book your included hands-on skills session with an AHA Instructor and pass the hands-on practice and skills testing. (5) Your official AHA ACLS Provider eCard is issued once you have successfully completed both parts — the online course and the hands-on skills session — and is valid for two years.",
    "pals": "(1) Enroll and pay $373 — the price includes your official HeartCode PALS Online license (the PALS Provider Manual eBook is included inside the HeartCode course), your hands-on skills session, and your AHA PALS Provider eCard; there is no additional charge for the skills session or the eCard. (2) Your HeartCode PALS Online course is assigned to you through AHA Training Central — watch your email for your course assignment from the American Heart Association. (3) Complete the online course at eLearning.heart.org: the PALS precourse self-assessment, self-directed learning content, probes, and cognitive assessment activities, including the course exam (84% to pass). (4) Book your included hands-on skills session with an AHA Instructor and pass the hands-on practice and skills testing. (5) Your official AHA PALS Provider eCard is issued once you have successfully completed both parts — the online course and the hands-on skills session — and is valid for two years.",
    "bls-skills": "This is the hands-on finish for students who already completed the official AHA HeartCode BLS online course on their own. Enroll, book your hands-on skills session, and upload your official AHA completion certificate — your instructor verifies the completion record before skills testing. Pass the hands-on skills session and your official AHA BLS Provider eCard is issued through the authorized pathway. The $128 covers the skills session and the eCard; no online license is included or charged, and no eBook is included.",
    "heartsaver-skills": "This is the hands-on finish for students who already completed the official AHA Heartsaver online course on their own. Enroll, book your hands-on skills session, and upload your official AHA completion certificate — your instructor verifies the completion record before skills testing. Pass the hands-on skills session and your official AHA Heartsaver eCard is issued through the authorized pathway. The $141 covers the skills session and the eCard; no online license is included or charged, and no eBook is included.",
    "bls-es": "(1) Enroll and pay $73 — the price includes your official HeartCode BLS Online license in Spanish (select Spanish in the course language menu; the translated BLS Provider Manual eBook is included for the language selected) and your enrollment. There is no hands-on skills session with Don't Be Ordinary CPR in this listing. (2) Your course is assigned to you through AHA Training Central — watch your email for your course assignment from the American Heart Association. (3) Complete the online course at eLearning.heart.org. (4) Arrange your hands-on skills session with a Spanish-speaking AHA Instructor in your area and pass the hands-on practice and skills testing. (5) That instructor issues your official AHA BLS Provider eCard, valid for two years.",
    "heartsaver-fa-cpr-aed-es": "(1) Enroll and pay $58 — the price includes your official Heartsaver First Aid CPR AED Online course in Spanish (2020 guidelines version) and your enrollment. There is no hands-on skills session with Don't Be Ordinary CPR in this listing. (2) Your course is assigned to you through AHA Training Central — watch your email for your course assignment from the American Heart Association. (3) Complete the online course at eLearning.heart.org. (4) Arrange your hands-on skills session with a Spanish-speaking AHA Instructor in your area and pass the hands-on practice and skills testing. (5) That instructor issues your official AHA Heartsaver eCard, valid for two years.",
    "heartsaver-cpr-aed-es": "(1) Enroll and pay $54 — the price includes your official Heartsaver CPR AED Online course in Spanish (2020 guidelines version) and your enrollment. There is no hands-on skills session with Don't Be Ordinary CPR in this listing. (2) Your course is assigned to you through AHA Training Central — watch your email for your course assignment from the American Heart Association. (3) Complete the online course at eLearning.heart.org. (4) Arrange your hands-on skills session with a Spanish-speaking AHA Instructor in your area and pass the hands-on practice and skills testing. (5) That instructor issues your official AHA Heartsaver eCard, valid for two years.",
    "heartsaver-cpr-aed": "(1) Complete the online modules in order — adult CPR and AED first, then child and infant add-ons — and pass the 15-question assessment (80% to pass). Your Heartsaver course eBook is included with your enrollment and is required course material. (2) Book your hands-on skills session — it is included in your price. (3) Your instructor verifies your skills in person — then your official AHA eCard is issued through the American Heart Association.",
    "pediatric": "(1) Complete the online modules in order and pass the 15-question assessment (80% to pass). Your Heartsaver course eBook is included with your enrollment and is required course material. (2) Book your hands-on skills session — it is included in your price. (3) Your instructor verifies your skills in person, including child and infant CPR — then your official AHA eCard is issued through the American Heart Association.",
    "heartsaver-k12-fa": "(1) Complete the online modules in order — the CPR AED modules first, then the first aid modules — and pass the course assessment. Your Heartsaver course eBook is included with your enrollment and is required course material. (2) Book your hands-on skills session — it is included in your price. (3) Your instructor verifies your skills in person — then your official AHA eCard is issued through the American Heart Association.",
    "heartsaver-k12-cpr": "(1) Complete the online modules in order — adult CPR and AED first, then child and infant add-ons — and pass the course assessment. Your Heartsaver course eBook is included with your enrollment and is required course material. (2) Book your hands-on skills session — it is included in your price. (3) Your instructor verifies your skills in person — then your official AHA eCard is issued through the American Heart Association.",
    "heartsaver-combined": "(1) Complete the online modules in order — the CPR AED modules first, then the first aid modules — and pass the 30-question assessment (80% to pass). Your Heartsaver course eBook is included with your enrollment and is required course material. (2) Book your hands-on skills session — it is included in your price. (3) Your instructor verifies your skills in person — then your official AHA eCard is issued through the American Heart Association.",
    "first-aid": "(1) Complete the online modules in order and pass the 15-question assessment (80% to pass). (2) Once you have completed the course requirements, your official AHA Heartsaver First Aid eCard is issued through the American Heart Association.",
    "aed": "(1) Complete the online modules in order and pass the 10-question assessment (80% to pass). This course is completed entirely online — there is no hands-on skills session or skills assessment. (2) Once you pass the assessment, your certificate is issued here.",
    "babysitter": "(1) Complete the online modules in order and pass the 15-question assessment (80% to pass). (2) Book your hands-on skills session for practice and review with your instructor. (3) Once that session is verified, your certificate is issued here.",
    "osha": "this course is 100% online — there is no hands-on skills session. Complete the four modules in order and pass the 10-question assessment (80% to pass), and your certificate is issued immediately. Bloodborne pathogens training is an annual requirement — plan to retake it each year.",
    "instructor": "(1) Complete the online modules in order and pass the 15-question assessment (80% to pass). (2) Book your in-person instructor session, which includes coaching practice and monitored teaching. (3) Complete your monitored teaching — your official AHA BLS Instructor eCard is then issued through the AHA Training Center pathway. There is no Academy-issued certificate for this course; the AHA Instructor eCard is the credential.",
}

POLICY_VERSION = "2026-10-21-v1"  # All-sales-final + rescheduling terms version

PREREQUISITES = {
    "bls": "You need internet access to complete the official AHA HeartCode BLS online course at eLearning.heart.org before your hands-on skills session. Designed for healthcare providers and students in clinical programs.",
    "acls": "A current BLS Provider card is required. This course is built for providers who are already proficient in BLS skills: you should be able to recognize common cardiac rhythms, read and interpret ECGs, and understand ACLS pharmacology before you begin. You also need internet access to complete the online course at eLearning.heart.org. Designed for healthcare professionals who direct or participate in the management of cardiopulmonary arrest and other cardiovascular emergencies.",
    "pals": "Current BLS Provider status and internet access to complete the online course at eLearning.heart.org. Designed for healthcare professionals who respond to emergencies in infants and children.",
    "bls-skills": "You must have already completed BLS online coursework (with us or another program) and bring your completion record and a photo ID.",
    "heartsaver-skills": "You must have already completed Heartsaver online coursework (with us or another program) and bring your completion record and a photo ID.",
    "bls-es": "You need internet access to complete the official AHA HeartCode BLS online course at eLearning.heart.org, and access to a Spanish-speaking AHA Instructor in your area for the hands-on skills session (not included in this listing). Designed for healthcare providers and students in clinical programs.",
    "heartsaver-fa-cpr-aed-es": "None. You need internet access to complete the online course at eLearning.heart.org, and access to a Spanish-speaking AHA Instructor in your area for the hands-on skills session (not included in this listing).",
    "heartsaver-cpr-aed-es": "None. You need internet access to complete the online course at eLearning.heart.org, and access to a Spanish-speaking AHA Instructor in your area for the hands-on skills session (not included in this listing).",
    "heartsaver-cpr-aed": "None.",
    "pediatric": "None. Designed for childcare providers, teachers, coaches, and parents.",
    "heartsaver-k12-fa": "None. Open to K-12 school students, faculty, and staff only.",
    "heartsaver-k12-cpr": "None. Open to K-12 school students, faculty, and staff only.",
    "heartsaver-combined": "None.",
    "first-aid": "None.",
    "aed": "None.",
    "babysitter": "Designed for ages 11 and up who care for children.",
    "osha": "None. Your employer remains responsible for site-specific training under OSHA's standard; OSHA does not certify students.",
    "instructor": "Current AHA BLS Provider certification and instructor pathway approval required.",
}

CREDENTIAL_OFFERED = {
    "online_only": "A Don't Be Ordinary CPR, AED & First Aid Training, LLC online course-completion certificate with a unique verification code. This is not an AHA eCard.",
    "blended": "A Don't Be Ordinary CPR, AED & First Aid Training, LLC course-completion certificate, issued after your instructor verifies your hands-on skills in person. This is not an AHA eCard.",
    "skills_only": "Your official AHA Provider eCard (valid two years). The price includes the hands-on skills session and the eCard, issued through the authorized AHA pathway after we verify your official online completion and you pass the hands-on skills session. No online license and no eBook are included.",
    "aha_blended": "Your official American Heart Association BLS Provider eCard (valid two years), issued through the authorized AHA pathway after you complete the included HeartCode BLS online course and pass your hands-on skills session. The $183 includes the online license, the BLS Provider Manual eBook (included and required), the skills session, and the eCard — no additional charge.",
    "aha_online": "Your official American Heart Association Provider eCard (valid two years), issued through the authorized AHA pathway after you complete the included HeartCode online course and pass your hands-on skills session. The price includes the online license (with the Provider Manual eBook inside the HeartCode course), the skills session, and the eCard — no additional charge.",
}

COURSE_BY_ID = {c["id"]: c for c in COURSES}

def course_workflow(course):
    return course.get("workflow", "blended")

def requires_skills(course):
    return course_workflow(course) not in ("online_only", "aha_online")

def is_skills_only(course):
    return course_workflow(course) == "skills_only"

def direct_booking(course):
    """Courses with no Academy online modules: book the hands-on skills
    session straight from enrollment (skills-only check-off)."""
    return course_workflow(course) == "skills_only"

OFFICIAL_COURSES = {"bls", "bls-skills", "heartsaver-skills"}  # AHA eCard pathway

def is_official(course):
    return course["id"] in OFFICIAL_COURSES

# Courses whose pages carry the official-AHA language (Derrick's ruling,
# 2026-10-23): AHA's own course titles delivered through the Training Site
# arrangement — the BLS eCard pathway above plus the Heartsaver line. The
# remaining courses are developed by Don't Be Ordinary CPR and carry the
# independent-course wording.
OFFICIAL_LANGUAGE_IDS = OFFICIAL_COURSES | {"heartsaver-cpr-aed", "pediatric", "heartsaver-combined", "first-aid", "acls", "pals",
                                            "bls-es", "heartsaver-fa-cpr-aed-es", "heartsaver-cpr-aed-es", "heartsaver-k12-fa", "heartsaver-k12-cpr"}

def is_official_language(course):
    return course["id"] in OFFICIAL_LANGUAGE_IDS

# Courses whose ONLY credential is the official AHA eCard, issued through
# the Training Center pathway (Derrick's directive, 2026-12-16): the
# Academy issues no completion certificate of its own for these courses —
# no cert code is minted, and student-facing copy points to the AHA eCard.
# The Academy completion certificate remains only for the Academy's own
# non-AHA courses (AED Training, Babysitters & Nanny, Bloodborne
# Pathogens).
AHA_ECARD_COURSES = OFFICIAL_LANGUAGE_IDS | {"instructor"}

def issues_aha_ecard(course):
    return course["id"] in AHA_ECARD_COURSES

MODULE_SETS = {
    "cpr": [
        ("Foundations: Recognize the Emergency",
         "Most cardiac arrests are witnessed by someone who was not prepared to act. This module covers how to recognize an emergency, check responsiveness, activate the emergency response, and send for an AED — the first links in the chain of survival.",
         "You will also learn what good CPR actually looks like: fast, deep compressions with full chest recoil, and minimal interruptions. Everything else in this course builds on these foundations."),
        ("Core Skills, Step by Step",
         "Here the technique becomes muscle memory: hand placement, compression rate of 100 to 120 per minute, depth of about 2 inches for an adult, opening the airway, and giving effective breaths.",
         "You will walk through AED operation step by step — power, pads, clear, shock — including child and infant differences and special situations like water, hair, and medication patches."),
        ("Scenarios: Putting It Together",
         "Real emergencies are messy. This module works through realistic scenarios — a coworker down in the break room, a child unresponsive at the pool, a lone-rescuer situation — so your first real emergency is not the first time you have thought it through.",
         "Finish this module, pass the assessment, and you are ready to book your hands-on skills session with your instructor."),
    ],
    "knowledge": [
        ("Foundations: See It Early",
         "The best outcomes start with recognition. This module teaches systematic assessment: scene safety first, then what the person in front of you needs in the first sixty seconds.",
         "You will learn the priorities that run through every emergency in this course — protect yourself, call for help early, and treat the most life-threatening problem first."),
        ("Core Knowledge, Step by Step",
         "The core content of your course, broken into short, clear lessons: what is happening, why it matters, and exactly what to do — and what not to do.",
         "Each lesson ends with the decision points you will actually face, so the knowledge is ready when a real situation calls for it."),
        ("Scenarios: Putting It Together",
         "Work through realistic situations drawn from workplaces, childcare settings, and homes. Decide what you would do — then compare against best practice.",
         "Finish this module, pass the assessment, and complete any required hands-on or instructor-review step for your course."),
    ],
}

QUIZ_BANKS = {
    "cpr": [
        ("What is the correct compression rate for adult CPR?",
         ["60 to 80 per minute", "100 to 120 per minute", "As fast as possible", "Exactly 90 per minute"], 1),
        ("How deep should adult chest compressions be?",
         ["About 1 inch", "About 2 inches", "At least 4 inches", "Depth does not matter"], 1),
        ("You find an adult unresponsive and not breathing normally. What do you do first?",
         ["Give 2 breaths and wait", "Call 911 (or send someone) and get an AED", "Check their pulse for 60 seconds", "Move them to a bed"], 1),
        ("What is the compression-to-breath ratio for a single rescuer doing adult CPR?",
         ["15 to 2", "30 to 2", "5 to 1", "Continuous breaths only"], 1),
        ("When should an AED be used on a person in cardiac arrest?",
         ["Only by medical professionals", "After 10 minutes of CPR", "As soon as it is available", "Only if breaths fail"], 2),
    ],
    "knowledge": [
        ("What is the first step for severe, life-threatening bleeding?",
         ["Apply a tourniquet immediately", "Apply firm, direct pressure", "Elevate and wait", "Wash the wound first"], 1),
        ("Under standard precautions, how should you treat blood and body fluids?",
         ["As infectious only from people who look ill", "As potentially infectious, every time", "As safe with gloves off", "Only hospital staff need precautions"], 1),
        ("Which statement about Shaken Baby Syndrome (abusive head trauma) is true?",
         ["Shaking a baby is safe if brief", "It can cause brain injury or death and must never happen", "It only harms premature babies", "It is the same as normal play"], 1),
        ("An adult is choking and cannot speak or cough. What should you do?",
         ["Give them water", "Perform abdominal thrusts", "Wait for it to clear", "Lay them flat"], 1),
        ("What is the correct first aid for a minor burn?",
         ["Apply butter or ice", "Cool it under running water", "Pop any blisters", "Cover it with a tight bandage immediately"], 1),
    ],
}

# Per-course content overrides: a course with its own modules and its own
# assessment lives here; other courses fall back to their bank's shared set.
# Content is written for the Academy in the instructor's own teaching voice,
# teaching the established clinical facts of each subject.
COURSE_CONTENT = {
}

from course_content import CONTENT as _EXTRA_CONTENT
COURSE_CONTENT.update(_EXTRA_CONTENT)

def course_modules(course):
    # Every course carries its own content. No shared banks: a course with
    # no entry here has no modules, by design.
    cc = COURSE_CONTENT.get(course["id"])
    return cc["modules"] if cc else []

def course_questions(course):
    cc = COURSE_CONTENT.get(course["id"])
    return cc["questions"] if cc else []

# -----------------------------
# Storage
# -----------------------------
# Production storage is Render PostgreSQL whenever DATABASE_URL is set:
# the whole store lives as one JSONB document in a single-row table and
# every save is a single atomic upsert, so deploys and restarts can never
# erase it and simultaneous writes can never tear it. The document also
# carries a version counter: a plain save lands only if the stored
# version still matches the version that was loaded (a mismatch raises
# StoreConflictError instead of overwriting), and payment-critical
# load-modify-save cycles run through store_transaction(), which locks
# the row with SELECT ... FOR UPDATE and retries the whole cycle on a
# version race — so simultaneous writes can never silently lose a
# record either. (December 4, 2026:
# the old JSON file lived on Render's temporary disk and the 8:41 PM deploy
# wiped a night of test enrollments and saved settings — see
# recovery-2026-12-04/data-loss-assessment.md.) Without DATABASE_URL the
# local JSON file is used, as before, for development and the test suite.

DATA_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "academy.json")
DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()

def _db_conn():
    import psycopg  # lazy: only needed when DATABASE_URL is set
    conn = psycopg.connect(DATABASE_URL)
    conn.execute(
        "CREATE TABLE IF NOT EXISTS academy_store ("
        "id integer PRIMARY KEY, doc jsonb NOT NULL, "
        "updated_at timestamptz NOT NULL DEFAULT now())")
    return conn

STORE_VERSION_KEY = "_version"

class StoreConflictError(Exception):
    """A save lost the optimistic-version race: the store changed after
    this copy was loaded. The write is refused — never applied over the
    newer data — and the caller retries the whole load-modify-save cycle
    against a freshly loaded store (see store_transaction)."""

def _store_version(store):
    if isinstance(store, dict):
        value = store.get(STORE_VERSION_KEY, 0)
        if isinstance(value, int):
            return value
    return 0

def _is_version_race(exc):
    """True for errors that mean 'another writer got there first' and a
    retry of the whole cycle is the right response."""
    if isinstance(exc, StoreConflictError):
        return True
    return type(exc).__name__ in (
        "UniqueViolation", "SerializationFailure", "DeadlockDetected")

# Serializes file-mode critical sections within this process. (Database
# mode does not rely on it: PostgreSQL row locking does the job there,
# across processes as well.)
_FILE_LOCK = threading.RLock()

def _load_store_db():
    with _db_conn() as conn:
        row = conn.execute("SELECT doc FROM academy_store WHERE id = 1").fetchone()
    if row is None:
        return None
    doc = row[0]
    return json.loads(doc) if isinstance(doc, str) else doc

def _save_store_db(store):
    """Version-checked save: the update lands only if the database still
    holds the version this store was loaded at. A mismatch raises
    StoreConflictError instead of silently overwriting the newer data
    (the lost-update failure the Phase 2 review flagged)."""
    from psycopg.types.json import Jsonb
    expected = _store_version(store)
    doc = dict(store)
    doc[STORE_VERSION_KEY] = expected + 1
    with _db_conn() as conn:
        cur = conn.execute(
            "UPDATE academy_store SET doc = %s, updated_at = now() "
            "WHERE id = 1 AND COALESCE((doc->>'_version')::bigint, 0) = %s",
            (Jsonb(doc), expected))
        if cur.rowcount == 1:
            store[STORE_VERSION_KEY] = expected + 1
            return
        exists = conn.execute(
            "SELECT 1 FROM academy_store WHERE id = 1").fetchone()
        if exists is None and expected == 0:
            conn.execute(
                "INSERT INTO academy_store (id, doc, updated_at) "
                "VALUES (1, %s, now())", (Jsonb(doc),))
            store[STORE_VERSION_KEY] = expected + 1
            return
    raise StoreConflictError(
        "store changed since it was loaded (expected version %d)" % expected)

def _save_store_file(store):
    """File-mode save with the same optimistic version check as the
    database path, so a stale in-memory copy can never overwrite newer
    records in local/test runs either."""
    expected = _store_version(store)
    with _FILE_LOCK:
        current_version = None
        if os.path.exists(DATA_FILE):
            try:
                with open(DATA_FILE, "r") as f:
                    current = json.load(f)
                if isinstance(current, dict):
                    current_version = _store_version(current)
            except (json.JSONDecodeError, OSError):
                current_version = None
        if current_version is not None and current_version != expected:
            raise StoreConflictError(
                "store changed since it was loaded (expected version %d, "
                "file holds %d)" % (expected, current_version))
        store[STORE_VERSION_KEY] = expected + 1
        os.makedirs(os.path.dirname(DATA_FILE), exist_ok=True)
        with open(DATA_FILE, "w") as f:
            json.dump(store, f, indent=2)

def _store_transaction_db(mutator):
    """One load-modify-save cycle inside a single PostgreSQL transaction
    that holds the store row with SELECT ... FOR UPDATE, so concurrent
    payment-critical writers queue instead of overwriting each other.
    The version counter still increments on every committed cycle."""
    from psycopg.types.json import Jsonb
    conn = _db_conn()
    try:
        row = conn.execute(
            "SELECT doc FROM academy_store WHERE id = 1 FOR UPDATE").fetchone()
        if row is None:
            store = {"students": [], "enrollments": [], "bookings": [], "licenses": []}
        else:
            doc = row[0]
            store = json.loads(doc) if isinstance(doc, str) else dict(doc)
            for key in ("students", "enrollments", "bookings", "licenses"):
                store.setdefault(key, [])
        store.setdefault(STORE_VERSION_KEY, 0)
        result = mutator(store)
        store[STORE_VERSION_KEY] = _store_version(store) + 1
        conn.execute(
            "INSERT INTO academy_store (id, doc, updated_at) VALUES (1, %s, now()) "
            "ON CONFLICT (id) DO UPDATE SET doc = EXCLUDED.doc, updated_at = now()",
            (Jsonb(store),))
        conn.commit()
        return result
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

def store_transaction(mutator, attempts=8):
    """Run a payment-critical load-modify-save cycle (webhook processing,
    payment reconciliation, enrollment creation) as one locked,
    version-checked unit. mutator(store) mutates the store and returns
    the value this function returns. If another writer commits first,
    the whole cycle retries against a freshly loaded store rather than
    overwriting their change. In database mode the cycle runs inside a
    SELECT ... FOR UPDATE transaction; in file mode an in-process lock
    plus the version check in save_store provide the same guarantee."""
    last_error = None
    for _ in range(attempts):
        try:
            if DATABASE_URL:
                return _store_transaction_db(mutator)
            with _FILE_LOCK:
                store = load_store()
                result = mutator(store)
                save_store(store)
                return result
        except Exception as exc:
            if not _is_version_race(exc):
                raise
            last_error = exc
    raise last_error

def load_store():
    empty = {"students": [], "enrollments": [], "bookings": [], "licenses": [],
             STORE_VERSION_KEY: 0}
    if DATABASE_URL:
        # A database read failure must surface, never silently serve an
        # empty store as if the records had vanished.
        store = _load_store_db()
        if store is None:
            return empty
    else:
        if not os.path.exists(DATA_FILE):
            return empty
        try:
            with open(DATA_FILE, "r") as f:
                store = json.load(f)
        except (json.JSONDecodeError, OSError):
            return empty
    for key, val in empty.items():
        store.setdefault(key, val)
    return store

UPLOAD_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "uploads")
ALLOWED_UPLOAD_EXTS = {"pdf", "png", "jpg", "jpeg"}

def assign_license(store, enrollment):
    """Assign the first available license for the enrollment's course.
    One license -> one enrollment, never reused. Returns True if assigned."""
    if enrollment.get("license_id"):
        return True
    for lic in store.get("licenses", []):
        if lic["course_id"] == enrollment["course_id"] and lic["status"] == "available":
            lic["status"] = "assigned"
            lic["assigned_to"] = enrollment["id"]
            lic["assigned_at"] = now_iso()
            enrollment["license_id"] = lic["id"]
            return True
    return False

def license_of(store, enrollment):
    for lic in store.get("licenses", []):
        if lic["id"] == enrollment.get("license_id"):
            return lic
    return None

def save_store(store):
    if DATABASE_URL:
        _save_store_db(store)
        return
    _save_store_file(store)

def now_iso():
    return datetime.now(timezone.utc).isoformat()

def new_id(prefix):
    return prefix + "-" + secrets.token_hex(3).upper()

def find_course(cid):
    return COURSE_BY_ID.get(cid)

def find_enrollment(store, eid):
    for e in store["enrollments"]:
        if e["id"] == eid:
            return e
    return None

def student_of(store, enrollment):
    for s in store["students"]:
        if s["id"] == enrollment["student_id"]:
            return s
    return None

def seed_if_empty():
    store = load_store()
    if store["students"] or store["enrollments"]:
        return
    ts = now_iso()
    student = {"id": "STU-SAMPLE", "name": "Sample Student", "email": "sample@student.demo", "created_at": ts}
    enrollment = {
        "id": "ENR-SAMPLE", "student_id": student["id"], "course_id": "bls",
        "status": "SKILLS_PASSED", "modules_done": [0, 1, 2, 3, 4, 5, 6, 7], "quiz_score": 100,
        # BLS is an AHA course: no Academy cert code — the credential is
        # the official AHA eCard on the roster/eCard pathway.
        "cert_code": None, "created_at": ts, "completed_at": ts,
        "roster_status": "not_submitted", "ecard_status": "pending",
        "skills": {"verified_by": "Derrick D. Dennis, Instructor", "at": ts},
    }
    friday = (datetime.now(timezone.utc) + timedelta(days=3)).strftime("%Y-%m-%d")
    booking = {"id": "BOK-SAMPLE", "enrollment_id": enrollment["id"], "date": friday,
               "block": "Morning (9:00–11:00 AM)", "created_at": ts}
    store["students"].append(student)
    store["enrollments"].append(enrollment)
    store["bookings"].append(booking)
    # Sample license records for demonstration ONLY — clearly labeled, never
    # real AHA licenses. Real inventory is entered by the administrator.
    for i in (1, 2):
        store.setdefault("licenses", []).append({
            "id": f"LIC-SAMPLE-{i}", "code": f"SAMPLE-TEST-CODE-00{i}",
            "kind": "code", "course_id": "bls", "status": "available",
            "is_sample": True, "note": "Sample record for testing — NOT a real AHA license.",
            "added_at": ts, "assigned_to": None, "assigned_at": None})
    save_store(store)

def migrate_enr_3522cf():
    """One-time, evidence-based restoration of the December 4, 2026 test
    enrollment ENR-3522CF, whose record was wiped by that night's 8:41 PM
    deploy (recovery-2026-12-04/data-loss-assessment.md). Every field is
    sourced from Stripe's own checkout.session.completed event
    evt_1Uj87qKGMoFNDkFfZvqi3FWO and the instructor-dashboard capture of
    December 4, 2026 — nothing is invented, and the status stays
    PENDING_PAYMENT, which is its true state: Stripe recorded the payment
    as paid, but activation never completed. Runs only when
    ACADEMY_MIGRATE_ENR_3522CF=1 and the record is absent; the flag is
    removed from the environment after the storage cutover deploy."""
    if os.environ.get("ACADEMY_MIGRATE_ENR_3522CF") != "1":
        return
    store = load_store()
    if find_enrollment(store, "ENR-3522CF"):
        return
    ts = "2026-12-05T01:50:58+00:00"  # Stripe event time: Dec 4, 2026, 8:50:58 PM ET
    student = {"id": new_id("STU"), "name": "derrick dennis",
               "email": "derrick.dennis@kw.com", "created_at": ts}
    enrollment = {
        "id": "ENR-3522CF", "student_id": student["id"], "course_id": "bls",
        "status": "PENDING_PAYMENT", "modules_done": [], "quiz_score": None,
        "cert_code": None, "created_at": ts, "completed_at": None, "skills": None,
        "policy_version": POLICY_VERSION, "policy_accepted_at": ts,
        "payment_status": "pending", "expected_amount_cents": 17300,
        "stripe_session_id": "cs_test_a0xEK8zuAVX73cVYa7k7bZFVbePuQpS7eDCs9PAM7I8zeUqpjh65tO7olS",
        "stripe_payment_intent": "pi_3Uj87oKGMoFNDkFf0fDphQzz",
        "migrated_from_stripe_event": "evt_1Uj87qKGMoFNDkFfZvqi3FWO",
    }
    store["students"].append(student)
    store["enrollments"].append(enrollment)
    save_store(store)

# Seed the demo board on hosted demos and locally on first run. With
# PostgreSQL storage, seed_if_empty checks the database and no-ops when
# records already exist.
if os.environ.get("ACADEMY_SEED_DEMO") == "1" or DATABASE_URL or not os.path.exists(DATA_FILE):
    seed_if_empty()
migrate_enr_3522cf()

STATUS_LABELS = {
    "ENROLLED": "Enrolled — ready to learn",
    "LEARNING": "Learning in progress",
    "ONLINE_COMPLETE": "Online complete — book your hands-on skills session",
    "SKILLS_BOOKED": "Skills session booked",
    "SKILLS_PASSED": "Skills verified by instructor",
    "COMPLETE": "Course complete",
    "AWAITING_LICENSE": "Access code being assigned — it will appear in My Courses",
    "LICENSE_ASSIGNED": "HeartCode access code assigned — complete your AHA online course",
    "COMPLETION_SUBMITTED": "Completion certificate submitted — awaiting instructor verification",
    "VERIFIED": "AHA completion verified — book your hands-on skills session",
    "ECARD_ISSUED": "Official AHA eCard issued",
    "PENDING_PAYMENT": "Payment pending — complete checkout to activate your course",
    "REFUNDED": "Refunded — access suspended (contact us with questions)",
}

def current_student(store):
    sid = session.get("student_id")
    if not sid:
        return None
    for s in store["students"]:
        if s["id"] == sid:
            return s
    return None

# -----------------------------
# Enrollment lifecycle classification (Phase 2 Priority 1)
# -----------------------------
# Duplicate protection covers the WHOLE enrollment lifecycle, not just
# the pending window: a student who already paid for a course must never
# be offered a second payable checkout for it. (The December 4, 2026
# browser test proved the pending-only check let a student who had
# completed Heartsaver First Aid create a second enrollment and a fresh
# $73 checkout.) Re-entry happens only through the explicit paths: the
# Renew / Recertify action (renewal window, below) or a one-time
# instructor authorization recorded on the enrollment.

PAID_ENROLLMENT_STATUSES = (
    "ENROLLED", "LEARNING", "AWAITING_LICENSE", "LICENSE_ASSIGNED",
    "ONLINE_COMPLETE", "SKILLS_BOOKED", "COMPLETION_SUBMITTED", "VERIFIED",
    "SKILLS_PASSED", "COMPLETE", "ECARD_ISSUED",
)
TERMINAL_ENROLLMENT_STATUSES = ("COMPLETE", "ECARD_ISSUED", "SKILLS_PASSED")
RENEWAL_WINDOW_DAYS = 90


def _is_blocked_enrollment(e):
    """A refunded or disputed enrollment: no automatic repurchase, ever.
    The dispute webhook keeps the enrollment's status but flags
    payment_status, so both signals count."""
    return (e.get("status") == "REFUNDED"
            or e.get("payment_status") in ("refunded", "disputed"))


def _classify_student_course(store, student_id, cid):
    """Group one student's enrollments for one course into the buckets
    the enroll / renew decision tree branches on."""
    mine = [e for e in store["enrollments"]
            if e["student_id"] == student_id and e["course_id"] == cid]
    return {
        "paid": [e for e in mine
                 if e["status"] in PAID_ENROLLMENT_STATUSES
                 and not _is_blocked_enrollment(e)],
        "pending": [e for e in mine if e["status"] == "PENDING_PAYMENT"],
        "blocked": [e for e in mine if _is_blocked_enrollment(e)],
        "authorized": [e for e in mine
                       if (e.get("reenroll_authorization") or {}).get("at")
                       and not (e.get("reenroll_authorization") or {}).get("consumed_at")],
    }


def credential_expiry(e):
    """The credential expiration date VERIFIED on the student's record
    (credential_expires_at, recorded by the instructor), or None.
    Validity periods are per-credential and are never assumed — when no
    verified date is on file, renewal eligibility cannot be computed and
    the student is directed to the instructor."""
    raw = (e or {}).get("credential_expires_at")
    if not raw:
        return None
    try:
        return datetime.fromisoformat(str(raw)).date()
    except ValueError:
        return None


def renewal_state(e, today=None):
    """Renewal eligibility for a terminal enrollment: the window opens
    RENEWAL_WINDOW_DAYS before the credential's actual expiration date
    and stays open after it (a lapsed credential still renews here)."""
    expires = credential_expiry(e)
    if expires is None:
        return {"expires": None, "eligible": False, "opens": None}
    if today is None:
        today = datetime.now(LOCAL_TZ).date()
    opens = expires - timedelta(days=RENEWAL_WINDOW_DAYS)
    eligible = (e.get("status") in TERMINAL_ENROLLMENT_STATUSES
                and (expires - today).days <= RENEWAL_WINDOW_DAYS)
    return {"expires": expires, "eligible": eligible, "opens": opens}


def _expire_checkout_session(session_id):
    """Best-effort: close an abandoned Checkout Session so it can never
    be paid later (QA priority rule — a paid enrollment supersedes an
    abandoned pending one, and the abandoned session must not produce an
    unintended second activation). Runs OUTSIDE any store transaction
    and never raises: the caller's flow must not break on a Stripe
    hiccup, and the record itself is always preserved."""
    if not session_id:
        return False
    try:
        stripe = _stripe()
        current = _stripe_to_plain(stripe.checkout.Session.retrieve(session_id))
        if current.get("status") == "open":
            stripe.checkout.Session.expire(session_id)
        return True
    except Exception:
        return False

# -----------------------------
# Public site
# -----------------------------

@app.route("/")
def home():
    return render_template("home.html", courses=COURSES)

@app.route("/course/<cid>")
def course_detail(cid):
    course = find_course(cid)
    if not course:
        return "Course not found", 404
    if not course.get("enrollment_open", True):
        flash(f"Registration for {course['name']} is not open yet — it is in final preparation. Call (502) 835-8535 to be notified.")
    return render_template("course.html", course=course,
                           payments_mode=payment_settings()["mode"],
                           test_charge_cents=TEST_CHARGE_CENTS,
                           official_aha=is_official_language(course),
                           how=HOW_IT_WORKS.get(cid, ""),
                           workflow=course_workflow(course),
                           prereq=PREREQUISITES.get(cid, ""),
                           credential=course.get("credential") or CREDENTIAL_OFFERED[course_workflow(course)],
                           policy_version=POLICY_VERSION)

@app.route("/enroll/<cid>", methods=["POST"])
def enroll(cid):
    course = find_course(cid)
    if not course:
        return "Course not found", 404
    if not course.get("enrollment_open", True):
        flash("Registration for this course is not open yet.")
        return redirect(url_for("course_detail", cid=cid))
    name = (request.form.get("name") or "").strip()
    email = (request.form.get("email") or "").strip().lower()
    if not name or "@" not in email:
        flash("Please enter your name and a valid email to enroll.")
        return redirect(url_for("course_detail", cid=cid))
    if request.form.get("ack") != "yes":
        flash("Please read the course disclosures and check the acknowledgment box to enroll — so the format, the document you will receive, and the sales and rescheduling terms are on record for us both.")
        return redirect(url_for("course_detail", cid=cid))
    store = load_store()
    if payment_settings()["mode"] in ("test", "live"):
        # Pending enrollment first; access activates ONLY when Stripe's
        # signature-verified webhook confirms payment (see stripe_webhook).
        # The record is created in one locked store transaction and the
        # checkout session id attached in a second one, so the Stripe API
        # call in between never holds the store lock.
        #
        # Duplicate protection (Phase 2, payment integrity — full
        # lifecycle, Priority 1): _enroll_decision classifies EVERY
        # enrollment the student holds for this course before anything is
        # created, inside the same locked transaction:
        #   - a paid/active/completed enrollment means the student already
        #     owns the course: NO new enrollment and NO checkout — the
        #     student is sent to My Courses, and any abandoned pending
        #     enrollment for the course is superseded (its session is
        #     closed after the transaction, outside the lock, so it can
        #     never activate later; the record is preserved);
        #   - a PENDING_PAYMENT enrollment is resumed as-is (double-click,
        #     refresh, back-button resubmit), with at most one live
        #     payable session on it;
        #   - a one-time instructor re-enrollment authorization is
        #     consumed atomically in this transaction to create exactly
        #     one new pending enrollment;
        #   - a refunded/disputed enrollment blocks automatic repurchase
        #     and routes the student to the instructor;
        #   - otherwise one new pending enrollment is created.
        # Session handling after the decision is unchanged (see
        # _checkout_redirect): a fresh session is created on the SAME
        # enrollment only when there is none or the old one is
        # finished/expired, and every Session.create carries an
        # idempotency key derived from the enrollment id and the attempt
        # number, so a create whose response was lost (or two submits
        # racing) returns the original session instead of a second
        # payable one. The attempt number advances only when a known
        # session is being superseded, so a retry after a lost create
        # replays under the same key.
        charge_cents = TEST_CHARGE_CENTS if TEST_CHARGE_CENTS else int(course["price"]) * 100
        product_name = course["name"] + (" — TEST CHARGE" if TEST_CHARGE_CENTS else "")
        created = {}

        def _new_pending(student_id, **extra):
            pending = {
                "id": new_id("ENR"), "student_id": student_id, "course_id": cid,
                "status": "PENDING_PAYMENT", "modules_done": [], "quiz_score": None,
                "cert_code": None, "created_at": now_iso(), "completed_at": None,
                "skills": None,
                "policy_version": POLICY_VERSION, "policy_accepted_at": now_iso(),
                "payment_status": "pending",
                "expected_amount_cents": charge_cents,
                "checkout_attempt": 0,
            }
            pending.update(extra)
            return pending

        def _use_pending(pending):
            created["decision"] = "checkout"
            created["enrollment_id"] = pending["id"]
            created["session_id"] = pending.get("stripe_session_id")
            created["attempt"] = pending.get("checkout_attempt") or 0
            created["expected_cents"] = pending.get("expected_amount_cents")

        def _enroll_decision(s):
            student = next((x for x in s["students"] if x["email"] == email), None)
            if not student:
                student = {"id": new_id("STU"), "name": name, "email": email,
                           "created_at": now_iso()}
                s["students"].append(student)
            created["student_id"] = student["id"]
            cls = _classify_student_course(s, student["id"], cid)
            if cls["paid"]:
                created["decision"] = "already"
                created["close_sessions"] = [
                    (e["id"], e["stripe_session_id"]) for e in cls["pending"]
                    if e.get("stripe_session_id")]
                return
            if cls["pending"]:
                _use_pending(cls["pending"][0])
                return
            if cls["authorized"]:
                src = cls["authorized"][0]
                pending = _new_pending(student["id"],
                                       reenrollment_authorized_from=src["id"])
                s["enrollments"].append(pending)
                src["reenroll_authorization"]["consumed_at"] = now_iso()
                src["reenroll_authorization"]["consumed_by"] = pending["id"]
                _use_pending(pending)
                return
            if cls["blocked"]:
                created["decision"] = "instructor"
                return
            pending = _new_pending(student["id"])
            s["enrollments"].append(pending)
            _use_pending(pending)

        store_transaction(_enroll_decision)
        session["student_id"] = created["student_id"]
        if created["decision"] == "already":
            # Close the abandoned pending enrollment's session (Stripe
            # call — outside any store lock), then stamp the record.
            closed_ids = [eid for eid, sid in created.get("close_sessions", [])
                          if _expire_checkout_session(sid)]
            if closed_ids:
                def _stamp_closed(s):
                    for eid in closed_ids:
                        e = find_enrollment(s, eid)
                        if e is not None:
                            e["abandoned_session_closed_at"] = now_iso()
                store_transaction(_stamp_closed)
            flash(f"You already have {course['name']} — your enrollment is below, and there is nothing more to pay for this course. If you believe this is a mistake, call (502) 835-8535.")
            return redirect(url_for("my_courses"))
        if created["decision"] == "instructor":
            flash(f"Our records show a refund or dispute on an earlier enrollment for {course['name']}, so a new enrollment for this course needs your instructor's okay first. Call (502) 835-8535 and we will take care of you.")
            return redirect(url_for("my_courses"))
        return _checkout_redirect(course, created, charge_cents, product_name)
    # Payments off: no checkout. The same full-lifecycle classification
    # applies (Priority 1 parity), so a student who already holds the
    # course is never silently re-enrolled here either — re-entry is the
    # Renew / Recertify action or an instructor authorization.
    student = next((s for s in store["students"] if s["email"] == email), None)
    if not student:
        student = {"id": new_id("STU"), "name": name, "email": email, "created_at": now_iso()}
        store["students"].append(student)
    session["student_id"] = student["id"]
    cls = _classify_student_course(store, student["id"], cid)
    if cls["paid"]:
        flash(f"You already have {course['name']} — your enrollment is below, and there is nothing more to pay for this course. If you believe this is a mistake, call (502) 835-8535.")
        return redirect(url_for("my_courses"))
    if cls["blocked"] and not cls["authorized"]:
        flash(f"Our records show a refund or dispute on an earlier enrollment for {course['name']}, so a new enrollment for this course needs your instructor's okay first. Call (502) 835-8535 and we will take care of you.")
        return redirect(url_for("my_courses"))
    if cls["pending"]:
        flash(f"Your enrollment in {course['name']} is already on record and waiting on payment confirmation.")
        return redirect(url_for("my_courses"))
    new_enrollment = {
        "id": new_id("ENR"), "student_id": student["id"], "course_id": cid,
        "status": "ENROLLED", "modules_done": [], "quiz_score": None,
        "cert_code": None, "created_at": now_iso(), "completed_at": None, "skills": None,
        "policy_version": POLICY_VERSION, "policy_accepted_at": now_iso(),
        "payment_status": "not_required",
    }
    if cls["authorized"]:
        src = cls["authorized"][0]
        new_enrollment["reenrollment_authorized_from"] = src["id"]
        src["reenroll_authorization"]["consumed_at"] = now_iso()
        src["reenroll_authorization"]["consumed_by"] = new_enrollment["id"]
    store["enrollments"].append(new_enrollment)
    if course_workflow(course) == "aha_blended":
        # Off mode: no payment to verify, so assignment is the manual
        # administrator fallback. In test/live mode the webhook assigns.
        new_enrollment["status"] = "AWAITING_LICENSE"
    save_store(store)
    flash(f"You're enrolled in {course['name']} — welcome, {name.split()[0]}! Your enrollment and policy acknowledgment are on record.")
    return redirect(url_for("my_courses"))


def _checkout_redirect(course, created, charge_cents, product_name):
    """Send a PENDING_PAYMENT enrollment to its one live payable Stripe
    Checkout Session. Shared by enroll() and the Renew / Recertify
    action so both paths carry identical duplicate protection.

    Reuses the existing session while Stripe still holds it open — that
    includes a student who canceled out of checkout and comes back: the
    same live session simply resumes, so there is never a second payable
    path for the same enrollment. The lookup runs outside the store
    lock; the session id is only ever replaced inside the attach
    transaction below. A fresh session is created on the SAME enrollment
    only when there is none or the old one is finished/expired, and
    every Session.create carries an idempotency key derived from the
    enrollment id and the attempt number, so a create whose response was
    lost (or two submits racing) returns the original session instead of
    a second payable one."""
    stripe = _stripe()
    checkout = None
    if created["session_id"] and created["expected_cents"] == charge_cents:
        try:
            prior = _stripe_to_plain(
                stripe.checkout.Session.retrieve(created["session_id"]))
        except Exception:
            prior = None
        if prior is not None and prior.get("status") == "open":
            checkout = prior
        elif prior is not None and prior.get("status") == "complete":
            # Already paid (or payment processing): never open a
            # second payable path — the success page reconciles the
            # enrollment against Stripe.
            return redirect(url_for("billing_success"))

    if checkout is None:
        # A new session is needed: first attempt, a lost create, or
        # the prior session expired/finished and is superseded here.
        attempt = (created["attempt"] + 1 if created["session_id"]
                   else (created["attempt"] or 1))
        try:
            checkout = _stripe_to_plain(stripe.checkout.Session.create(
                mode="payment",
                line_items=[{"price_data": {
                    "currency": "usd",
                    "product_data": {"name": product_name},
                    "unit_amount": charge_cents,
                }, "quantity": 1}],
                metadata={"enrollment_id": created["enrollment_id"],
                          "course_id": course["id"]},
                success_url=request.host_url.rstrip("/") + "/billing/success",
                cancel_url=request.host_url.rstrip("/") + "/billing/cancel",
                idempotency_key="enroll-%s-%d" % (created["enrollment_id"], attempt),
            ))
        except Exception:
            flash("Payment is temporarily unavailable — please call (502) 835-8535 and we will take care of you.")
            return redirect(url_for("course_detail", cid=course["id"]))

        def _attach_session(s):
            p = find_enrollment(s, created["enrollment_id"])
            if p is not None and p.get("status") == "PENDING_PAYMENT":
                p["stripe_session_id"] = checkout["id"]
                p["checkout_attempt"] = attempt
                p["expected_amount_cents"] = charge_cents

        store_transaction(_attach_session)
    return redirect(checkout["url"], code=303)


@app.route("/renew/<eid>", methods=["POST"])
def renew(eid):
    """Renew / Recertify (Phase 2 Priority 1): the ONLY self-service
    re-entry for a student whose enrollment reached a terminal state.
    Eligibility is computed from the credential expiration date verified
    on the student's record — the window opens RENEWAL_WINDOW_DAYS
    before that date; with no verified date on file the student is
    directed to the instructor. A renewal creates exactly ONE new
    enrollment linked to the original via renewal_of and is never
    auto-charged: in paid mode it goes through the same single-session
    checkout discipline as a first enrollment, and simultaneous renewal
    requests resume the same pending renewal instead of minting
    duplicate payable sessions."""
    store = load_store()
    e = own_enrollment_or_404(store, eid)
    if not e:
        flash("Please enroll or sign back in to renew.")
        return redirect(url_for("home"))
    course = find_course(e["course_id"])
    if e["status"] not in TERMINAL_ENROLLMENT_STATUSES:
        flash("This enrollment is still in progress — renewal opens once the course is complete.")
        return redirect(url_for("my_courses"))
    state = renewal_state(e)
    if state["expires"] is None:
        flash("We do not have a verified expiration date for this credential on file, so your renewal needs your instructor's help. Call (502) 835-8535 and we will set it up.")
        return redirect(url_for("my_courses"))
    if not state["eligible"]:
        flash(f"Renewal for {course['name']} opens {state['opens'].strftime('%B %d, %Y')} — {RENEWAL_WINDOW_DAYS} days before your credential expires on {state['expires'].strftime('%B %d, %Y')}. Your current credential is still valid until then.")
        return redirect(url_for("my_courses"))
    mode = payment_settings()["mode"]
    charge_cents = TEST_CHARGE_CENTS if TEST_CHARGE_CENTS else int(course["price"]) * 100
    product_name = course["name"] + (" — TEST CHARGE" if TEST_CHARGE_CENTS else "")
    created = {}

    def _renew_decision(s):
        src = find_enrollment(s, eid)
        renewals = [x for x in s["enrollments"] if x.get("renewal_of") == eid]
        settled = [x for x in renewals
                   if x["status"] in PAID_ENROLLMENT_STATUSES
                   and not _is_blocked_enrollment(x)]
        if settled:
            created["decision"] = "already"
            return
        pend = [x for x in renewals if x["status"] == "PENDING_PAYMENT"]
        if pend:
            p = pend[0]
        else:
            p = {
                "id": new_id("ENR"), "student_id": src["student_id"],
                "course_id": src["course_id"],
                "status": "PENDING_PAYMENT" if mode in ("test", "live") else "ENROLLED",
                "modules_done": [], "quiz_score": None,
                "cert_code": None, "created_at": now_iso(), "completed_at": None,
                "skills": None,
                "policy_version": POLICY_VERSION, "policy_accepted_at": now_iso(),
                "payment_status": "pending" if mode in ("test", "live") else "not_required",
                "renewal_of": eid,
            }
            if mode in ("test", "live"):
                p["expected_amount_cents"] = charge_cents
                p["checkout_attempt"] = 0
            elif course_workflow(course) == "aha_blended":
                p["status"] = "AWAITING_LICENSE"
            s["enrollments"].append(p)
        created["decision"] = "checkout" if mode in ("test", "live") else "enrolled"
        created["enrollment_id"] = p["id"]
        created["session_id"] = p.get("stripe_session_id")
        created["attempt"] = p.get("checkout_attempt") or 0
        created["expected_cents"] = p.get("expected_amount_cents")

    store_transaction(_renew_decision)
    if created["decision"] == "already":
        flash(f"You have already renewed {course['name']} — your current enrollment is below.")
        return redirect(url_for("my_courses"))
    if created["decision"] == "enrolled":
        flash(f"You're renewed in {course['name']} — welcome back! Your renewal enrollment is below.")
        return redirect(url_for("my_courses"))
    return _checkout_redirect(course, created, charge_cents, product_name)

@app.route("/resume", methods=["POST"])
def resume():
    email = (request.form.get("email") or "").strip().lower()
    store = load_store()
    student = next((s for s in store["students"] if s["email"] == email), None)
    if not student:
        flash("No student found with that email yet — enroll in a course first.")
        return redirect(url_for("home"))
    session["student_id"] = student["id"]
    return redirect(url_for("my_courses"))

@app.route("/signout")
def signout():
    session.clear()
    return redirect(url_for("home"))

# -----------------------------
# Student journey
# -----------------------------

@app.route("/my")
def my_courses():
    store = load_store()
    student = current_student(store)
    if not student:
        return render_template("my.html", student=None, rows=[])
    paid_course_ids = {e["course_id"] for e in store["enrollments"]
                       if e["student_id"] == student["id"]
                       and e["status"] in PAID_ENROLLMENT_STATUSES}
    rows = []
    for e in store["enrollments"]:
        if e["student_id"] == student["id"]:
            booking = next((b for b in store["bookings"] if b["enrollment_id"] == e["id"]), None)
            _course = find_course(e["course_id"])
            _renewal = renewal_state(e)
            # A pending enrollment superseded by a paid enrollment for the
            # same course (the ENR-205777 pattern) must never invite the
            # student to complete checkout for it — its session is closed
            # and the paid enrollment is the one that counts. (Priority 1
            # Final QA Review, item 1, Dec 5, 2026.)
            _superseded = (e["status"] == "PENDING_PAYMENT"
                           and e["course_id"] in paid_course_ids)
            _label = ("Superseded — you already have this course; "
                      "your paid enrollment is the one that counts"
                      if _superseded else
                      STATUS_LABELS.get(e["status"], e["status"]))
            rows.append({"e": e, "course": _course, "workflow": course_workflow(_course),
                         "license": license_of(store, e),
                         "total": 0 if (direct_booking(_course) or course_workflow(_course) in ("aha_blended", "aha_online")) else len(course_modules(_course)),
                         "label": _label, "booking": booking,
                         "credential_expires": _renewal["expires"],
                         "renewal_eligible": _renewal["eligible"],
                         "renewal_opens": _renewal["opens"]})
    return render_template("my.html", student=student, rows=rows)

def payment_blocked(e):
    """When payments are enabled, only paid (or grandfathered) enrollments
    may learn, test, or book. In off mode nothing is ever blocked."""
    if payment_settings()["mode"] == "off":
        return False
    return e.get("payment_status") not in ("paid", "not_required")

def own_enrollment_or_404(store, eid):
    student = current_student(store)
    e = find_enrollment(store, eid)
    if not e or not student or e["student_id"] != student["id"]:
        return None
    return e

@app.route("/learn/<eid>")
def learn(eid):
    store = load_store()
    e = own_enrollment_or_404(store, eid)
    if not e:
        flash("Please enroll or sign back in to continue your course.")
        return redirect(url_for("home"))
    course = find_course(e["course_id"])
    if payment_blocked(e):
        flash("This enrollment is waiting on payment confirmation. Once Stripe confirms your payment, your course activates automatically.")
        return redirect(url_for("my_courses"))
    if course_workflow(course) == "aha_blended":
        flash("Your coursework for this course is the official AHA HeartCode BLS online course at eLearning.heart.org — your access code and instructions are in My Courses.")
        return redirect(url_for("my_courses"))
    if direct_booking(course):
        flash("This course has no online modules — book your hands-on skills session to complete it.")
        return redirect(url_for("book", eid=eid))
    modules = course_modules(course)
    total = len(modules)
    done_set = {i for i in e["modules_done"] if 0 <= i < total}
    nxt = 0
    while nxt in done_set:
        nxt += 1
    return render_template("learn.html", e=e, course=course, modules=modules,
                           next_idx=nxt, total=total,
                           aha_ecard=issues_aha_ecard(course))

@app.route("/module/<eid>/<int:idx>", methods=["POST"])
def module_done(eid, idx):
    store = load_store()
    e = own_enrollment_or_404(store, eid)
    if not e:
        return redirect(url_for("home"))
    course = find_course(e["course_id"])
    total = len(course_modules(course))
    done_set = {i for i in e["modules_done"] if 0 <= i < total}
    nxt = 0
    while nxt in done_set:
        nxt += 1
    if idx in done_set:
        pass  # already complete — no-op
    elif e["status"] in ("ENROLLED", "LEARNING") and idx == nxt:
        done_set.add(idx)
        e["modules_done"] = sorted(done_set)
        e["status"] = "LEARNING"
        save_store(store)
    else:
        flash("Modules must be completed in order — finish the current module first.")
    return redirect(url_for("learn", eid=eid))

@app.route("/quiz/<eid>", methods=["GET", "POST"])
def quiz(eid):
    store = load_store()
    e = own_enrollment_or_404(store, eid)
    if not e:
        return redirect(url_for("home"))
    course = find_course(e["course_id"])
    if payment_blocked(e):
        flash("This enrollment is waiting on payment confirmation.")
        return redirect(url_for("my_courses"))
    if course_workflow(course) == "aha_blended":
        flash("Your assessment is inside the official AHA HeartCode BLS online course — there is no separate quiz for this course on this site.")
        return redirect(url_for("my_courses"))
    questions = course_questions(course)
    total_modules = len(course_modules(course))
    done_count = len({i for i in e["modules_done"] if 0 <= i < total_modules})
    if e["status"] in ("ONLINE_COMPLETE", "SKILLS_BOOKED", "SKILLS_PASSED", "COMPLETE"):
        flash("You have already passed this assessment — your result is locked in.")
        return redirect(url_for("my_courses"))
    if done_count < total_modules:
        flash("Finish all the modules — in order — before the assessment.")
        return redirect(url_for("learn", eid=eid))
    if request.method == "POST":
        correct = 0
        for i, (_, _, answer) in enumerate(questions):
            if request.form.get(f"q{i}") == str(answer):
                correct += 1
        score = round(correct / len(questions) * 100)
        e["quiz_score"] = score
        if score >= 80:
            if not issues_aha_ecard(course) and not e["cert_code"]:
                # Academy completion certificates are minted only for the
                # Academy's own non-AHA courses — never for AHA courses.
                e["cert_code"] = "DBO-2026-" + secrets.token_hex(3).upper()
            e["completed_at"] = now_iso()
            if requires_skills(course):
                e["status"] = "ONLINE_COMPLETE"
                save_store(store)
                if issues_aha_ecard(course):
                    flash(f"You passed with {score}%. Now book your hands-on skills session — your official AHA eCard is issued through the American Heart Association after your instructor verifies your skills.")
                else:
                    flash(f"You passed with {score}%. Now book your hands-on skills session — your certificate is issued after your instructor verifies your skills.")
            else:
                e["status"] = "COMPLETE"
                save_store(store)
                if issues_aha_ecard(course):
                    flash(f"You passed with {score}%. This course is completed entirely online — your official AHA eCard is issued through the American Heart Association once your course requirements are complete.")
                else:
                    flash(f"You passed with {score}%. This course is completed entirely online — your certificate is ready.")
            return redirect(url_for("my_courses"))
        save_store(store)
        flash(f"You scored {score}% — 80% is required to pass. Review the modules and try again; your instructor would rather you really know this.")
        return redirect(url_for("quiz", eid=eid))
    return render_template("quiz.html", e=e, course=course, questions=questions)

@app.route("/upload-completion/<eid>", methods=["POST"])
def upload_completion(eid):
    store = load_store()
    e = own_enrollment_or_404(store, eid)
    if not e:
        return redirect(url_for("home"))
    course = find_course(e["course_id"])
    wf = course_workflow(course)
    allowed = (wf == "aha_blended" and e["status"] in ("LICENSE_ASSIGNED", "COMPLETION_SUBMITTED")) or \
              (e["course_id"] in ("bls-skills", "heartsaver-skills") and e["status"] in ("ENROLLED", "SKILLS_BOOKED"))
    f = request.files.get("certificate")
    if not allowed or not f or not f.filename:
        flash("That upload is not available for this enrollment right now.")
        return redirect(url_for("my_courses"))
    ext = f.filename.rsplit(".", 1)[-1].lower() if "." in f.filename else ""
    if ext not in ALLOWED_UPLOAD_EXTS:
        flash("Please upload your AHA completion certificate as a PDF or an image (PNG/JPG).")
        return redirect(url_for("my_courses"))
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    fname = f"{eid}.{ext}"
    f.save(os.path.join(UPLOAD_DIR, fname))
    e["completion_upload"] = {"filename": fname, "at": now_iso()}
    e.pop("completion_verified", None)
    if wf == "aha_blended":
        e["status"] = "COMPLETION_SUBMITTED"
    save_store(store)
    flash("Completion certificate received — your instructor will verify it through the official AHA verification service. Your skills session unlocks once it's verified.")
    return redirect(url_for("my_courses"))

@app.route("/certificate/<code>")
def certificate(code):
    session.pop("_flashes", None)  # the certificate always renders as a clean document
    store = load_store()
    e = next((x for x in store["enrollments"] if x.get("cert_code") == code), None)
    if not e:
        return render_template("certificate.html", found=False, code=code)
    student = student_of(store, e)
    course = find_course(e["course_id"])
    booking = next((b for b in store["bookings"] if b["enrollment_id"] == e["id"]), None)
    if e["status"] not in ("SKILLS_PASSED", "COMPLETE"):
        return render_template("certificate_pending.html", e=e, student=student,
                               course=course,
                               label=STATUS_LABELS.get(e["status"], e["status"]))

    def fmt_date(iso):
        # Stored timestamps are UTC; certificates show Louisville dates.
        try:
            dt = datetime.fromisoformat(iso)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(LOCAL_TZ).strftime("%B %d, %Y")
        except (TypeError, ValueError):
            return ""

    return render_template("certificate.html", found=True, e=e, student=student,
                           course=course, code=code,
                           show_aha_lines=course_workflow(course) != "online_only",
                           needs_skills=requires_skills(course),
                           completed_date=fmt_date(e.get("completed_at")),
                           skills_date=fmt_date(e["skills"]["at"]) if e.get("skills") else "")

@app.route("/billing/success")
def billing_success():
    # Reconcile on arrival: if Stripe's webhook has not landed yet (or
    # failed), verify this student's pending enrollments directly against
    # Stripe before showing the success page. Never let a reconcile error
    # break the page — the webhook remains the primary path.
    try:
        if session.get("student_id") and payment_settings()["mode"] in ("test", "live"):
            reconcile_pending_payments(student_id=session["student_id"])
    except Exception:
        pass
    return render_template("billing.html", state="success")

@app.route("/billing/cancel")
def billing_cancel():
    return render_template("billing.html", state="cancel")


def _webhook_log(store, kind, detail):
    """Append a payment-diagnostics entry the instructor can read on the
    Payments & Billing page. Capped so the store stays small."""
    log = store.setdefault("webhook_log", [])
    log.append({"at": now_iso(), "kind": kind, "detail": detail})
    del log[:-100]


def _activation_blocker(e, course, obj):
    """Return None when a paid Stripe checkout object may activate its
    enrollment, otherwise a plain reason string. The four checks: a real
    enrollment, a real course, payment_status 'paid', currency 'usd', and
    the amount exactly matching what the enrollment expected."""
    if e is None:
        return "no enrollment matches the checkout metadata"
    if course is None:
        return "enrollment's course no longer exists"
    if obj.get("payment_status") != "paid":
        return "payment_status is %r, not 'paid'" % obj.get("payment_status")
    if obj.get("currency") != "usd":
        return "currency is %r, not 'usd'" % obj.get("currency")
    expected_cents = e.get("expected_amount_cents") or int(course["price"]) * 100
    if obj.get("amount_total") != expected_cents:
        return "amount_total %r does not match expected %r" % (
            obj.get("amount_total"), expected_cents)
    return None


def _activate_paid_enrollment(store, e, obj):
    """Apply a verified paid checkout to its enrollment. Only ever called
    after _activation_blocker passes, and only on PENDING_PAYMENT
    enrollments, so replays and reconciles can never double-assign a
    license or re-activate a settled enrollment. The status is re-checked
    here as a hard guard: activating an already-settled enrollment is a
    no-op and returns False."""
    if e.get("status") != "PENDING_PAYMENT":
        return False
    course = find_course(e["course_id"])
    e["status"] = "ENROLLED"
    e["payment_status"] = "paid"
    if course and course_workflow(course) == "aha_blended":
        # Automatic assignment only after verified payment.
        e["status"] = "LICENSE_ASSIGNED" if assign_license(store, e) else "AWAITING_LICENSE"
    e["stripe_session_id"] = obj.get("id")
    e["stripe_payment_intent"] = obj.get("payment_intent")
    e["paid_at"] = now_iso()
    e["amount_paid"] = obj.get("amount_total")
    return True


def reconcile_pending_payments(student_id=None):
    """Backup path when a webhook is delayed or lost: ask Stripe directly
    about every PENDING_PAYMENT enrollment's checkout session and activate
    the ones Stripe confirms as paid. Self-contained: it snapshots the
    pending enrollments, talks to Stripe, and applies the results itself.
    Returns counts: recovered / still_pending / errors.

    Lock discipline (Phase 2 QA): the Stripe lookups run OUTSIDE any store
    transaction, so the PostgreSQL row lock is never held across a network
    call. The verified results are applied inside one short
    store_transaction that re-checks each enrollment is still
    PENDING_PAYMENT before activating it — if the webhook settled the
    enrollment while Stripe was being asked, the apply step skips it (no
    double activation, no second license, and it is not counted as a
    reconcile recovery)."""
    counts = {"recovered": 0, "still_pending": 0, "errors": 0}
    if payment_settings()["mode"] not in ("test", "live"):
        return counts
    try:
        stripe = _stripe()
    except Exception:
        return counts
    snapshot = load_store()
    pendings = [e for e in snapshot["enrollments"]
                if e.get("status") == "PENDING_PAYMENT"
                and e.get("stripe_session_id")
                and (not student_id or e.get("student_id") == student_id)]
    if not pendings:
        return counts
    # Stripe lookups — no store lock is held across these calls.
    lookups = {}
    for e in pendings:
        try:
            lookups[e["id"]] = _stripe_to_plain(
                stripe.checkout.Session.retrieve(e["stripe_session_id"]))
        except Exception as exc:
            lookups[e["id"]] = exc

    def _apply(store):
        applied = {"recovered": 0, "still_pending": 0, "errors": 0}
        for snap in pendings:
            eid = snap["id"]
            result = lookups[eid]
            if isinstance(result, Exception):
                applied["errors"] += 1
                _webhook_log(store, "reconcile_error",
                             "%s: Stripe lookup failed (%s)" % (eid, result))
                continue
            e = find_enrollment(store, eid)
            if e is None or e.get("status") != "PENDING_PAYMENT":
                # Settled (or gone) while Stripe was being asked — the
                # webhook path already handled it; never re-apply.
                continue
            course = find_course(e["course_id"])
            blocker = _activation_blocker(e, course, result)
            if blocker is None:
                if _activate_paid_enrollment(store, e, result):
                    applied["recovered"] += 1
                    _webhook_log(store, "reconciled",
                                 "%s activated from Stripe session %s"
                                 % (eid, result.get("id")))
                else:
                    applied["still_pending"] += 1
            elif result.get("payment_status") == "paid":
                applied["errors"] += 1
                _webhook_log(store, "reconcile_blocked", "%s: %s" % (eid, blocker))
            else:
                applied["still_pending"] += 1
        return applied

    return store_transaction(_apply)

@app.route("/webhooks/stripe", methods=["POST"])
def stripe_webhook():
    """Signature-verified Stripe webhook. This is the ONLY path that can
    activate a paid enrollment. Idempotent: processed event ids are stored
    and replays are acknowledged without re-applying."""
    _pay = payment_settings()
    if _pay["mode"] not in ("test", "live") or not _pay["webhook_secret"]:
        return "payments disabled", 404
    try:
        stripe = _stripe()
        # Normalize at the boundary: construct_event returns a Stripe
        # object, and everything below uses plain-dict access. (Treating
        # the raw object as a dict is what produced the December 4
        # HTTP 500s — see _stripe_to_plain.)
        event = _stripe_to_plain(stripe.Webhook.construct_event(
            request.get_data(), request.headers.get("Stripe-Signature", ""),
            _pay["webhook_secret"]))
    except Exception:
        try:
            _store = load_store()
            _webhook_log(_store, "invalid_signature",
                         "Stripe delivery rejected — signature did not match the saved webhook secret")
            save_store(_store)
        except Exception:
            pass
        return "invalid signature", 400

    def _process(store):
        """Apply one verified event to the store. Runs inside
        store_transaction, so the seen-check, the activation and the
        event-id record commit atomically: a duplicate delivery racing
        this one is serialized and lands on the 'already processed'
        branch instead of double-applying."""
        seen = store.setdefault("stripe_events", [])
        if event["id"] in seen:
            return "already processed", 200
        etype = event["type"]
        obj = event["data"]["object"]
        if etype in ("checkout.session.completed", "checkout.session.async_payment_succeeded"):
            eid = (obj.get("metadata") or {}).get("enrollment_id")
            e = find_enrollment(store, eid) if eid else None
            course = find_course(e["course_id"]) if e else None
            blocker = _activation_blocker(e, course, obj)
            if blocker is not None:
                # Do NOT mark the event processed and do NOT answer 200: a
                # failed verification must stay visible and retryable instead
                # of leaving the enrollment silently pending forever. (The
                # transaction still saves — the log entry above is the record.)
                _webhook_log(store, "verification_failed",
                             "%s (%s): %s" % (event["id"], etype, blocker))
                return "payment verification failed: " + blocker, 400
            if e.get("status") == "PENDING_PAYMENT":
                _activate_paid_enrollment(store, e, obj)
                _webhook_log(store, "activated",
                             "%s activated by %s (event %s)" % (e["id"], etype, event["id"]))
        elif etype == "checkout.session.async_payment_failed":
            # Delayed payment failed (Phase 2 Priority 1): record the
            # failure on the enrollment and in the activity log so the
            # student sees a clear message and can retry checkout on the
            # SAME enrollment. It never activates and never assigns a
            # license, and a failure that arrives after a verified
            # success (out-of-order delivery) changes nothing.
            eid = (obj.get("metadata") or {}).get("enrollment_id")
            e = find_enrollment(store, eid) if eid else None
            sid = obj.get("id")
            if e is None:
                _webhook_log(store, "async_payment_failed",
                             f"{event['id']}: delayed payment failed but no enrollment matches the checkout metadata (session {sid})")
            elif e.get("status") != "PENDING_PAYMENT":
                _webhook_log(store, "async_payment_failed_after_settlement",
                             f"{e['id']} is already settled ({e['status']}) — delayed-payment failure for session {sid} changes nothing")
            elif e.get("stripe_session_id") and sid != e.get("stripe_session_id"):
                _webhook_log(store, "async_payment_failed_stale",
                             f"{e['id']}: failure reported for superseded session {sid} (current {e.get('stripe_session_id')}) — ignored")
            elif e.get("payment_failed_session") == sid and e.get("payment_failed_at"):
                _webhook_log(store, "async_payment_failed_duplicate",
                             f"{e['id']}: duplicate failure report for session {sid} — already recorded")
            else:
                err = obj.get("last_payment_error") or {}
                reason = err.get("message") if isinstance(err, dict) else None
                e["payment_failed_at"] = now_iso()
                e["payment_failed_session"] = sid
                e["payment_failure_reason"] = reason or "The delayed payment method failed."
                _webhook_log(store, "async_payment_failed",
                             f"{e['id']}: delayed payment failed (session {sid}): {e['payment_failure_reason']} — enrollment stays payment pending, no access granted")
        elif etype in ("charge.refunded", "charge.dispute.created"):
            pi = obj.get("payment_intent")
            for e in store["enrollments"]:
                if e.get("stripe_payment_intent") == pi and pi:
                    e["payment_status"] = "refunded" if etype == "charge.refunded" else "disputed"
                    e["status"] = "REFUNDED" if etype == "charge.refunded" else e["status"]
                    _webhook_log(store, etype, "%s marked %s" % (e["id"], e["payment_status"]))
        seen.append(event["id"])
        return "ok", 200

    body, status = store_transaction(_process)
    return body, status

@app.route("/manifest.webmanifest")
def pwa_manifest():
    return send_from_directory("static", "manifest.webmanifest",
                               mimetype="application/manifest+json")


@app.route("/sw.js")
def pwa_service_worker():
    resp = send_from_directory("static", "sw.js",
                               mimetype="application/javascript")
    resp.headers["Service-Worker-Allowed"] = "/"
    resp.headers["Cache-Control"] = "no-cache"
    return resp


@app.route("/policy")
def policy():
    return render_template("policy.html", policy_version=POLICY_VERSION)

@app.route("/verify", methods=["GET", "POST"])
def verify():
    if request.method == "POST":
        code = (request.form.get("code") or "").strip().upper()
        return redirect(url_for("certificate", code=code))
    return render_template("verify.html")

@app.route("/book/<eid>", methods=["GET", "POST"])
def book(eid):
    store = load_store()
    e = own_enrollment_or_404(store, eid)
    if not e:
        return redirect(url_for("home"))
    course = find_course(e["course_id"])
    if payment_blocked(e):
        flash("This enrollment is waiting on payment confirmation.")
        return redirect(url_for("my_courses"))
    bookable = e["status"] in ("ONLINE_COMPLETE", "SKILLS_BOOKED") or (
        direct_booking(course) and e["status"] in ("ENROLLED", "LEARNING")) or (
        course_workflow(course) == "aha_blended" and e["status"] == "VERIFIED")
    if not bookable:
        if course_workflow(course) == "aha_blended":
            flash("Your skills session unlocks after your instructor verifies your AHA online completion — upload your completion certificate in My Courses.")
        else:
            flash("Complete your online coursework first — then you can book your skills session.")
        return redirect(url_for("my_courses"))
    days = []
    base = datetime.now(timezone.utc).date()
    for i in range(1, 22):
        d = base + timedelta(days=i)
        if d.weekday() == 6:
            continue  # Sundays are by appointment only — never in the picker
        days.append({"value": d.isoformat(), "label": d.strftime("%A, %B %d")})
        if len(days) >= 14:
            break
    blocks_by_date = {day["value"]: blocks_for_date(datetime.fromisoformat(day["value"]).date())
                      for day in days}
    blocks = blocks_by_date[days[0]["value"]] if days else []
    if request.method == "POST":
        date = request.form.get("date")
        block = request.form.get("block")
        try:
            chosen = datetime.fromisoformat(date).date()
        except (TypeError, ValueError):
            chosen = None
        if chosen is None or block not in blocks_for_date(chosen):
            flash("That time block isn't offered on the day you picked — please choose from the blocks shown for that day. Sundays are by appointment only: call (502) 835-8535.")
            return redirect(url_for("book", eid=eid))
        existing = next((b for b in store["bookings"] if b["enrollment_id"] == eid), None)
        reschedules_used = 0
        if existing:
            # One complimentary reschedule per reservation, with at least
            # 24 hours' notice before the scheduled appointment.
            starts = {"Morning (9:00–11:00 AM)": 9, "Afternoon (1:00–3:00 PM)": 13,
                      "Evening (5:00–7:00 PM)": 17}
            try:
                appt = datetime.fromisoformat(existing["date"]).replace(
                    hour=starts.get(existing["block"], 9), tzinfo=LOCAL_TZ)
            except (TypeError, ValueError):
                appt = None
            reschedules_used = existing.get("reschedules_used", 0)
            if reschedules_used >= 1:
                flash("Your one complimentary reschedule for this reservation has already been used. A new appointment requires a new booking and payment — call (502) 835-8535 and we will help you.")
                return redirect(url_for("my_courses"))
            if appt is not None and (appt - datetime.now(LOCAL_TZ)) < timedelta(hours=24):
                flash("Complimentary rescheduling needs at least 24 hours' notice before your appointment — your session is inside that window, so the reserved session stands. No-shows forfeit the session; call (502) 835-8535 with any emergency.")
                return redirect(url_for("my_courses"))
            reschedules_used += 1
            store["bookings"] = [b for b in store["bookings"] if b["enrollment_id"] != eid]
        store["bookings"].append({"id": new_id("BOK"), "enrollment_id": eid,
                                  "date": date, "block": block, "created_at": now_iso(),
                                  "reschedules_used": reschedules_used})
        e["status"] = "SKILLS_BOOKED"
        save_store(store)
        if existing and reschedules_used:
            flash(f"Session rescheduled to {date} — {block}. That was your one complimentary reschedule for this reservation. Bring a photo ID.")
        elif issues_aha_ecard(course):
            flash(f"Skills session booked for {date} — {block}. Bring a photo ID. Your official AHA eCard is issued through the American Heart Association after your instructor verifies your skills. One complimentary reschedule is included with at least 24 hours' notice.")
        else:
            flash(f"Skills session booked for {date} — {block}. Bring a photo ID. Your certificate is issued here after your instructor verifies your skills. One complimentary reschedule is included with at least 24 hours' notice.")
        return redirect(url_for("my_courses"))
    return render_template("book.html", e=e, course=course, days=days, blocks=blocks,
                           blocks_by_date=blocks_by_date)

# -----------------------------
# Instructor
# -----------------------------

@app.route("/instructor/payments", methods=["GET", "POST"])
def instructor_payments():
    """Payments & Billing portal (instructor only). Derrick pastes the
    Stripe secret key and the webhook signing secret here; they are stored
    server-side in the data store and never displayed again — the page
    shows only whether each is set and its last four characters."""
    if not session.get("instructor"):
        return redirect(url_for("instructor_login"))
    store = load_store()
    saved = store.setdefault("settings", {})
    if request.method == "POST":
        action = request.form.get("action", "save")
        if action == "save":
            mode = request.form.get("payments_mode", "off")
            if mode not in ("off", "test", "live"):
                mode = "off"
            saved["payments_mode"] = mode
            key = (request.form.get("stripe_secret_key") or "").strip()
            if key:
                saved["stripe_secret_key"] = key
            whsec = (request.form.get("stripe_webhook_secret") or "").strip()
            if whsec:
                saved["stripe_webhook_secret"] = whsec
            save_store(store)
            flash("Payment settings saved.")
        elif action == "clear_key":
            saved.pop("stripe_secret_key", None)
            save_store(store)
            flash("Saved Stripe secret key removed. The environment key (if any) is in effect.")
        elif action == "clear_webhook":
            saved.pop("stripe_webhook_secret", None)
            save_store(store)
            flash("Saved webhook signing secret removed. The environment secret (if any) is in effect.")
        elif action == "reconcile":
            counts = reconcile_pending_payments()
            flash("Reconciled with Stripe: %d payment(s) recovered and activated, "
                  "%d still pending, %d could not be verified."
                  % (counts["recovered"], counts["still_pending"], counts["errors"]))
        return redirect(url_for("instructor_payments"))
    eff = payment_settings()

    def mask(value):
        return ("••••••••" + value[-4:]) if value else ""

    return render_template(
        "instructor_payments.html",
        mode=eff["mode"],
        key_masked=mask(eff["secret_key"]),
        key_source=("portal" if saved.get("stripe_secret_key")
                    else "environment" if STRIPE_SECRET_KEY else "none"),
        wh_masked=mask(eff["webhook_secret"]),
        wh_source=("portal" if saved.get("stripe_webhook_secret")
                   else "environment" if STRIPE_WEBHOOK_SECRET else "none"),
        webhook_url=request.host_url.rstrip("/") + "/webhooks/stripe",
        webhook_log=list(reversed(store.get("webhook_log", [])))[:15])


@app.route("/instructor/login", methods=["GET", "POST"])
def instructor_login():
    if request.method == "POST":
        if (request.form.get("username") == INSTRUCTOR_USER
                and request.form.get("password") == INSTRUCTOR_PASSWORD):
            session["instructor"] = True
            return redirect(url_for("instructor"))
        flash("Invalid instructor credentials.")
    return render_template("instructor_login.html")

@app.route("/instructor")
def instructor():
    if not session.get("instructor"):
        return redirect(url_for("instructor_login"))
    store = load_store()
    rows = []
    for e in sorted(store["enrollments"], key=lambda x: x["created_at"], reverse=True):
        booking = next((b for b in store["bookings"] if b["enrollment_id"] == e["id"]), None)
        rows.append({"e": e, "student": student_of(store, e),
                     "course": find_course(e["course_id"]), "booking": booking,
                     "label": STATUS_LABELS.get(e["status"], e["status"])})
    stats = {
        "enrollments": len(store["enrollments"]),
        "awaiting": sum(1 for e in store["enrollments"] if e["status"] in ("ONLINE_COMPLETE", "SKILLS_BOOKED")),
        "passed": sum(1 for e in store["enrollments"] if e["status"] == "SKILLS_PASSED"),
        "bookings": len(store["bookings"]),
        "awaiting_license": sum(1 for e in store["enrollments"] if e["status"] == "AWAITING_LICENSE"),
        "licenses_available": sum(1 for l in store.get("licenses", []) if l["status"] == "available"),
    }
    return render_template("instructor.html", rows=rows, stats=stats,
                           licenses=store.get("licenses", []))

@app.route("/instructor/student/<eid>")
def instructor_student(eid):
    if not session.get("instructor"):
        return redirect(url_for("instructor_login"))
    store = load_store()
    e = find_enrollment(store, eid)
    if not e:
        return redirect(url_for("instructor"))
    booking = next((b for b in store["bookings"] if b["enrollment_id"] == e["id"]), None)
    try:
        _dt = datetime.fromisoformat(e["created_at"])
        if _dt.tzinfo is None:
            _dt = _dt.replace(tzinfo=timezone.utc)
        enrolled_date = _dt.astimezone(LOCAL_TZ).strftime("%B %d, %Y")
    except (TypeError, ValueError):
        enrolled_date = ""
    return render_template("instructor_student.html", e=e,
                           student=student_of(store, e),
                           lic=license_of(store, e),
                           course=find_course(e["course_id"]), booking=booking,
                           enrolled_date=enrolled_date,
                           label=STATUS_LABELS.get(e["status"], e["status"]))

@app.route("/instructor/booking-cancel/<eid>", methods=["POST"])
def booking_cancel(eid):
    if not session.get("instructor"):
        return redirect(url_for("instructor_login"))
    store = load_store()
    e = find_enrollment(store, eid)
    if e:
        # Business-initiated cancellation: the student keeps a complimentary
        # replacement — clear the booking and the reschedule counter.
        store["bookings"] = [b for b in store["bookings"] if b["enrollment_id"] != eid]
        if e["status"] == "SKILLS_BOOKED":
            e["status"] = "ONLINE_COMPLETE" if e.get("quiz_score") is not None else "ENROLLED"
        save_store(store)
    return redirect(url_for("instructor"))

@app.route("/instructor/licenses", methods=["POST"])
def add_license():
    if not session.get("instructor"):
        return redirect(url_for("instructor_login"))
    code = (request.form.get("code") or "").strip()
    if not code:
        flash("Enter the access code or URL exactly as purchased.")
        return redirect(url_for("instructor"))
    store = load_store()
    store.setdefault("licenses", []).append({
        "id": new_id("LIC"), "code": code,
        "kind": request.form.get("kind", "code"),
        "course_id": request.form.get("course_id", "bls"),
        "status": "available",
        "is_sample": request.form.get("is_sample") == "yes",
        "note": (request.form.get("note") or "").strip(),
        "added_at": now_iso(), "assigned_to": None, "assigned_at": None})
    save_store(store)
    flash("License added to inventory as available.")
    return redirect(url_for("instructor"))

@app.route("/instructor/licenses/<lid>/void", methods=["POST"])
def void_license(lid):
    if not session.get("instructor"):
        return redirect(url_for("instructor_login"))
    store = load_store()
    for lic in store.get("licenses", []):
        if lic["id"] == lid and lic["status"] == "available":
            lic["status"] = "void"
    save_store(store)
    return redirect(url_for("instructor"))

@app.route("/instructor/assign-license/<eid>", methods=["POST"])
def assign_license_manual(eid):
    """Manual fulfillment fallback: administrator assigns the next
    available license to an enrollment awaiting one."""
    if not session.get("instructor"):
        return redirect(url_for("instructor_login"))
    store = load_store()
    e = find_enrollment(store, eid)
    if e and e["status"] == "AWAITING_LICENSE" and assign_license(store, e):
        e["status"] = "LICENSE_ASSIGNED"
        save_store(store)
        flash("License assigned.")
    else:
        flash("No available license in inventory for this course — add purchased licenses first.")
    return redirect(url_for("instructor_student", eid=eid))

@app.route("/instructor/verify-completion/<eid>", methods=["POST"])
def verify_completion(eid):
    if not session.get("instructor"):
        return redirect(url_for("instructor_login"))
    store = load_store()
    e = find_enrollment(store, eid)
    if e and e.get("completion_upload"):
        if request.form.get("decision") == "reject":
            e.pop("completion_verified", None)
            e["completion_rejected"] = {"by": "Derrick D. Dennis, Instructor",
                                        "at": now_iso(),
                                        "note": (request.form.get("note") or "").strip()}
            if course_workflow(find_course(e["course_id"])) == "aha_blended":
                e["status"] = "LICENSE_ASSIGNED"
            flash("Completion marked NOT verified — the student can re-upload.")
        else:
            e["completion_verified"] = {"by": "Derrick D. Dennis, Instructor", "at": now_iso()}
            e.pop("completion_rejected", None)
            if course_workflow(find_course(e["course_id"])) == "aha_blended":
                e["status"] = "VERIFIED"
            flash("Official completion verified.")
        save_store(store)
    return redirect(url_for("instructor_student", eid=eid))

@app.route("/instructor/roster-submit/<eid>", methods=["POST"])
def roster_submit(eid):
    if not session.get("instructor"):
        return redirect(url_for("instructor_login"))
    store = load_store()
    e = find_enrollment(store, eid)
    if e and e["status"] in ("SKILLS_PASSED", "ECARD_ISSUED"):
        e["roster_status"] = "submitted"
        e["roster_submitted_at"] = now_iso()
        save_store(store)
        flash("Roster marked submitted through the Training Site arrangement.")
    return redirect(url_for("instructor_student", eid=eid))

@app.route("/instructor/ecard-issue/<eid>", methods=["POST"])
def ecard_issue(eid):
    if not session.get("instructor"):
        return redirect(url_for("instructor_login"))
    store = load_store()
    e = find_enrollment(store, eid)
    if e and e["status"] == "SKILLS_PASSED":
        if e.get("roster_status") != "submitted":
            flash("Submit the roster first — the eCard follows the roster through the Training Site.")
            return redirect(url_for("instructor_student", eid=eid))
        e["ecard_status"] = "issued"
        e["ecard_issued_at"] = now_iso()
        e["status"] = "ECARD_ISSUED"
        save_store(store)
        flash("eCard marked issued.")
    return redirect(url_for("instructor_student", eid=eid))

@app.route("/instructor/completion-file/<eid>")
def completion_file(eid):
    if not session.get("instructor"):
        return redirect(url_for("instructor_login"))
    store = load_store()
    e = find_enrollment(store, eid)
    up = (e or {}).get("completion_upload") or {}
    path = os.path.join(UPLOAD_DIR, up.get("filename", ""))
    if not up or not os.path.exists(path):
        return "No uploaded file on record", 404
    from flask import send_file
    return send_file(path)

@app.route("/instructor/authorize-reenroll/<eid>", methods=["POST"])
def authorize_reenroll(eid):
    """One-time instructor-authorized re-enrollment (Phase 2 Priority 1):
    records WHO authorized it, WHY, and WHEN on the enrollment. The flag
    is spent atomically inside the store transaction that creates the
    re-enrollment (see enroll()), so it can never mint two."""
    if not session.get("instructor"):
        return redirect(url_for("instructor_login"))
    store = load_store()
    e = find_enrollment(store, eid)
    if e:
        auth = e.get("reenroll_authorization") or {}
        if auth.get("at") and not auth.get("consumed_at"):
            flash("A one-time re-enrollment authorization is already outstanding for this enrollment.")
        else:
            e["reenroll_authorization"] = {
                "authorized_by": "Derrick D. Dennis, Instructor",
                "reason": (request.form.get("reason") or "").strip(),
                "at": now_iso(), "consumed_at": None, "consumed_by": None,
            }
            save_store(store)
            flash("One-time re-enrollment authorized — the student's next enrollment submission for this course will use it, exactly once.")
    return redirect(url_for("instructor_student", eid=eid))

@app.route("/instructor/credential-expiry/<eid>", methods=["POST"])
def instructor_credential_expiry(eid):
    """Record the credential's ACTUAL expiration date on the student's
    record (from the issued credential). Renewal eligibility is computed
    from this verified date only — validity is never assumed."""
    if not session.get("instructor"):
        return redirect(url_for("instructor_login"))
    store = load_store()
    e = find_enrollment(store, eid)
    if e:
        raw = (request.form.get("credential_expires_at") or "").strip()
        try:
            parsed = datetime.fromisoformat(raw).date()
        except ValueError:
            flash("Enter the credential expiration date as YYYY-MM-DD.")
            return redirect(url_for("instructor_student", eid=eid))
        e["credential_expires_at"] = parsed.isoformat()
        save_store(store)
        flash(f"Credential expiration date recorded: {parsed.strftime('%B %d, %Y')}. Renewal opens {RENEWAL_WINDOW_DAYS} days before it.")
    return redirect(url_for("instructor_student", eid=eid))

@app.route("/instructor/skills-pass/<eid>", methods=["POST"])
def skills_pass(eid):
    if not session.get("instructor"):
        return redirect(url_for("instructor_login"))
    store = load_store()
    e = find_enrollment(store, eid)
    if e and e["status"] in ("ONLINE_COMPLETE", "SKILLS_BOOKED"):
        if e["course_id"] in OFFICIAL_COURSES and not e.get("completion_verified"):
            # Phase 2 rule: official online completion must be verified
            # before skills testing can be marked complete. (The BLS
            # blended pathway reaches SKILLS_BOOKED only via VERIFIED, so
            # this gate bites chiefly for the skills-only check-off.)
            if e["course_id"] in ("bls-skills", "heartsaver-skills"):
                flash("Verify this student's official AHA online completion before marking skills passed.")
                return redirect(url_for("instructor_student", eid=eid))
        if not e.get("completed_at"):
            e["completed_at"] = now_iso()
        if e["course_id"] not in AHA_ECARD_COURSES and not e.get("cert_code"):
            # AHA-course students receive the official AHA eCard through
            # the Training Center pathway, not an Academy completion
            # certificate — no cert code is minted for them.
            e["cert_code"] = "DBO-2026-" + secrets.token_hex(3).upper()
        if e["course_id"] in OFFICIAL_COURSES:
            e.setdefault("roster_status", "not_submitted")
            e.setdefault("ecard_status", "pending")
        e["status"] = "SKILLS_PASSED"
        e["skills"] = {"verified_by": "Derrick D. Dennis, Instructor", "at": now_iso()}
        save_store(store)
    return redirect(url_for("instructor"))

if __name__ == "__main__":
    app.run(debug=os.environ.get("ACADEMY_DEBUG", "1") == "1")
