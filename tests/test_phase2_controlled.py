"""Phase 2 controlled integration tests — QA direction, December 4, 2026.

Companion to tests/test_checkout_local.py (same rig: fake stripe module
first on sys.path, throwaway data file, no network, no real keys). One
scenario per process:

    ACADEMY_PAYMENTS=live STRIPE_WEBHOOK_SECRET=whsec_test_local \
        .venv-test/bin/python tests/test_phase2_controlled.py dupwebhook
    ... badsig | badamount | async | expired

Scenarios:
- dupwebhook: the SAME checkout.session.completed event delivered twice
  must yield exactly one activation and one license; a second, different
  event for the settled enrollment must not re-apply anything.
- badsig: signature verification failure. The fake's construct_event does
  not verify signatures (by design), so this scenario patches it to raise
  the way the real SDK does on a bad signature, and checks the APP's
  handling: HTTP 400, no state change, event NOT marked processed, and a
  later valid delivery of a proper event still activates. The real SDK's
  rejection of bad signatures is proven separately by
  tests/test_realsig_probe.py against the installed stripe package.
- badamount: paid amount != expected amount (over and under) -> 400, no
  activation, event not marked processed; corrected redelivery activates.
- async: delayed payment confirmation — checkout.session.completed with
  payment_status 'unpaid' is rejected (400, stays pending);
  checkout.session.async_payment_succeeded activates identically;
  checkout.session.async_payment_failed is acknowledged with no state
  change (the handler has no branch for it — documented behavior).
- expired: checkout.session.expired is acknowledged with no state change
  (no handler branch); after the session expires, resubmitting the
  enrollment form creates a FRESH session on the SAME enrollment, and
  paying that session activates it.
"""
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(HERE, "fake_stripe"))  # fake stripe wins
sys.path.insert(0, ROOT)

import app as academy  # noqa: E402

_tmp = tempfile.mkdtemp(prefix="academy-p2-")
academy.DATA_FILE = os.path.join(_tmp, "academy.json")
CAPTURE = os.path.join(_tmp, "stripe_capture.json")
os.environ["FAKE_STRIPE_CAPTURE"] = CAPTURE

SKILLS = "bls-skills"  # BLS Skills Check-Off — $128 = 12800 cents, no license
BLS = "bls"            # BLS Provider (Blended) — $183 = 18300, license path
FORM = {"name": "Test Student", "email": "test@student.example", "ack": "yes"}
FAILURES = []


def check(label, cond, detail=""):
    print(("PASS" if cond else "FAIL"), "-", label, detail)
    if not cond:
        FAILURES.append(label)


def enroll(client, course=SKILLS):
    if os.path.exists(CAPTURE):
        os.remove(CAPTURE)
    return client.post(f"/enroll/{course}", data=FORM)


def pending_enrollment():
    store = academy.load_store()
    pend = [e for e in store["enrollments"] if e["status"] == "PENDING_PAYMENT"]
    return pend[-1] if pend else None


def post_event(client, eid, amount_total, event_id, course=SKILLS,
               etype="checkout.session.completed", payment_status="paid"):
    event = {
        "id": event_id, "type": etype,
        "data": {"object": {
            "id": "cs_test_fake123", "payment_status": payment_status,
            "currency": "usd", "amount_total": amount_total,
            "payment_intent": "pi_test_fake",
            "metadata": {"enrollment_id": eid, "course_id": course},
        }},
    }
    return client.post("/webhooks/stripe", data=json.dumps(event),
                       content_type="application/json",
                       headers={"Stripe-Signature": "t=1,v1=fake"})


def _add_license(lic_id, course_id):
    store = academy.load_store()
    store["licenses"].append({
        "id": lic_id, "code": "TEST-CODE-" + lic_id, "kind": "code",
        "course_id": course_id, "status": "available", "is_sample": True,
        "note": "Local test license — not a real AHA license.",
        "added_at": academy.now_iso(), "assigned_to": None, "assigned_at": None})
    academy.save_store(store)


def _assigned(store, eid):
    return [lic for lic in store["licenses"]
            if lic.get("assigned_to") == eid and lic["status"] == "assigned"]


def scenario_dupwebhook():
    client = academy.app.test_client()
    _add_license("LIC-P2-DUP-1", BLS)
    enroll(client, BLS)
    pend = pending_enrollment()
    check("dupwebhook: pending enrollment expects 18300",
          pend is not None and pend.get("expected_amount_cents") == 18300)
    r = post_event(client, pend["id"], 18300, "evt_p2_dup", course=BLS)
    store = academy.load_store()
    e = academy.find_enrollment(store, pend["id"])
    check("dupwebhook: first delivery 200, activated, exactly one license",
          r.status_code == 200 and e["status"] == "LICENSE_ASSIGNED"
          and len(_assigned(store, pend["id"])) == 1,
          f"status={e['status']} licenses={len(_assigned(store, pend['id']))}")
    first_license = e.get("license_id")
    # The exact same event delivered a second time (Stripe retry / replay).
    r = post_event(client, pend["id"], 18300, "evt_p2_dup", course=BLS)
    store = academy.load_store()
    e = academy.find_enrollment(store, pend["id"])
    check("dupwebhook: same event redelivered -> 200 'already processed'",
          r.status_code == 200 and b"already processed" in r.data,
          f"got {r.status_code} {r.data[:60]!r}")
    check("dupwebhook: redelivery changed nothing (status, license, count)",
          e["status"] == "LICENSE_ASSIGNED"
          and e.get("license_id") == first_license
          and len(_assigned(store, pend["id"])) == 1
          and store["stripe_events"].count("evt_p2_dup") == 1,
          f"events={store['stripe_events'].count('evt_p2_dup')}")
    # A different event id for the same, already-settled enrollment.
    r = post_event(client, pend["id"], 18300, "evt_p2_dup_other", course=BLS)
    store = academy.load_store()
    e = academy.find_enrollment(store, pend["id"])
    check("dupwebhook: second event on settled enrollment assigns no 2nd license",
          r.status_code == 200 and e.get("license_id") == first_license
          and len(_assigned(store, pend["id"])) == 1)


class SignatureVerificationError(Exception):
    """Stand-in for stripe.error.SignatureVerificationError — what the
    real SDK raises from Webhook.construct_event on a bad signature
    (proven against the installed SDK by test_realsig_probe.py). The app
    catches the exception generically, so the class identity does not
    affect the code path under test."""


def scenario_badsig():
    import stripe as fake_stripe  # the fake module (first on sys.path)
    client = academy.app.test_client()
    enroll(client)
    pend = pending_enrollment()

    original = fake_stripe.Webhook.construct_event

    def raising_construct_event(payload, sig_header, secret):
        raise SignatureVerificationError(
            "No signatures found matching the expected signature for payload.")

    fake_stripe.Webhook.construct_event = staticmethod(raising_construct_event)
    try:
        r = post_event(client, pend["id"], 12800, "evt_p2_badsig")
    finally:
        fake_stripe.Webhook.construct_event = original
    check("badsig: rejected delivery answers HTTP 400 'invalid signature'",
          r.status_code == 400 and b"invalid signature" in r.data,
          f"got {r.status_code} {r.data[:60]!r}")
    store = academy.load_store()
    e = academy.find_enrollment(store, pend["id"])
    check("badsig: no state change (still PENDING_PAYMENT / pending)",
          e["status"] == "PENDING_PAYMENT" and e["payment_status"] == "pending",
          f"status={e['status']} pay={e['payment_status']}")
    check("badsig: event NOT marked processed",
          "evt_p2_badsig" not in store.get("stripe_events", []))
    kinds = [entry.get("kind") for entry in store.get("webhook_log", [])]
    check("badsig: rejection recorded in the webhook activity log",
          "invalid_signature" in kinds, f"kinds={kinds}")
    # The rejected delivery must not poison anything: a proper event for
    # the same enrollment still activates it afterwards.
    r = post_event(client, pend["id"], 12800, "evt_p2_after_badsig")
    store = academy.load_store()
    e = academy.find_enrollment(store, pend["id"])
    check("badsig: subsequent valid delivery activates normally",
          r.status_code == 200 and e["payment_status"] == "paid"
          and e["status"] == "ENROLLED")


def scenario_badamount():
    client = academy.app.test_client()
    enroll(client)
    pend = pending_enrollment()
    check("badamount: pending enrollment expects 12800",
          pend is not None and pend.get("expected_amount_cents") == 12800)
    r = post_event(client, pend["id"], 12999, "evt_p2_overpay")
    store = academy.load_store()
    e = academy.find_enrollment(store, pend["id"])
    check("badamount: overpayment (12999) rejected 400, no activation",
          r.status_code == 400 and e["status"] == "PENDING_PAYMENT"
          and e["payment_status"] == "pending",
          f"got {r.status_code} status={e['status']}")
    check("badamount: rejected event NOT marked processed",
          "evt_p2_overpay" not in store.get("stripe_events", []))
    r = post_event(client, pend["id"], 12799, "evt_p2_underpay")
    store = academy.load_store()
    e = academy.find_enrollment(store, pend["id"])
    check("badamount: underpayment by 1 cent (12799) also rejected 400",
          r.status_code == 400 and e["status"] == "PENDING_PAYMENT",
          f"got {r.status_code}")
    # Corrected redelivery of the SAME event id with the exact amount.
    r = post_event(client, pend["id"], 12800, "evt_p2_overpay")
    store = academy.load_store()
    e = academy.find_enrollment(store, pend["id"])
    check("badamount: corrected redelivery of same event id activates",
          r.status_code == 200 and e["payment_status"] == "paid"
          and e["status"] == "ENROLLED",
          f"status={e['status']} pay={e['payment_status']}")


def scenario_async():
    client = academy.app.test_client()
    enroll(client)
    pend = pending_enrollment()
    # Delayed-payment methods: checkout.session.completed fires first
    # with payment_status 'unpaid' — that must NOT activate.
    r = post_event(client, pend["id"], 12800, "evt_p2_async_unpaid",
                   payment_status="unpaid")
    store = academy.load_store()
    e = academy.find_enrollment(store, pend["id"])
    check("async: completed-with-unpaid rejected 400, stays pending",
          r.status_code == 400 and e["status"] == "PENDING_PAYMENT"
          and e["payment_status"] == "pending",
          f"got {r.status_code} status={e['status']}")
    check("async: unpaid event NOT marked processed",
          "evt_p2_async_unpaid" not in store.get("stripe_events", []))
    # The money lands later: async_payment_succeeded activates it through
    # the exact same verification + activation path as 'completed'.
    r = post_event(client, pend["id"], 12800, "evt_p2_async_ok",
                   etype="checkout.session.async_payment_succeeded")
    store = academy.load_store()
    e = academy.find_enrollment(store, pend["id"])
    check("async: async_payment_succeeded activates identically",
          r.status_code == 200 and e["payment_status"] == "paid"
          and e["status"] == "ENROLLED" and e.get("amount_paid") == 12800,
          f"status={e['status']} pay={e['payment_status']}")
    # Failure side: a second enrollment whose async payment fails.
    enroll(client)
    pend2 = pending_enrollment()
    r = post_event(client, pend2["id"], 12800, "evt_p2_async_failed",
                   etype="checkout.session.async_payment_failed",
                   payment_status="unpaid")
    store = academy.load_store()
    e2 = academy.find_enrollment(store, pend2["id"])
    check("async: async_payment_failed acknowledged 200, NO state change "
          "(handler has no branch for it — enrollment stays pending)",
          r.status_code == 200 and e2["status"] == "PENDING_PAYMENT"
          and e2["payment_status"] == "pending",
          f"got {r.status_code} status={e2['status']}")
    check("async: async_payment_failed event IS marked processed",
          "evt_p2_async_failed" in store.get("stripe_events", []))


def scenario_expired():
    import stripe as fake_stripe  # the fake module (first on sys.path)
    client = academy.app.test_client()
    r1 = enroll(client)
    pend = pending_enrollment()
    sid1 = pend["stripe_session_id"]
    check("expired: enrollment pending with session attached",
          pend is not None and bool(sid1)
          and r1.status_code == 303)
    # Stripe reports the session expired. The webhook handler has no
    # branch for checkout.session.expired: the delivery is acknowledged
    # and recorded, and the enrollment is left exactly as it was.
    r = post_event(client, pend["id"], 12800, "evt_p2_expired",
                   etype="checkout.session.expired", payment_status="unpaid")
    store = academy.load_store()
    e = academy.find_enrollment(store, pend["id"])
    check("expired: expired event acknowledged 200, enrollment unchanged",
          r.status_code == 200 and e["status"] == "PENDING_PAYMENT"
          and e["payment_status"] == "pending",
          f"got {r.status_code} status={e['status']}")
    # Retry: with the session expired at Stripe, resubmitting the form
    # supersedes it with a fresh session on the SAME enrollment.
    fake_stripe.checkout.Session.test_set(sid1, status="expired")
    r2 = enroll(client)
    store = academy.load_store()
    mine = [x for x in store["enrollments"]
            if x["course_id"] == SKILLS]
    e = mine[-1]
    check("expired: retry reuses the SAME enrollment (no duplicate)",
          len(mine) == 1 and e["id"] == pend["id"],
          f"enrollments={len(mine)}")
    check("expired: fresh session superseded the expired one (attempt 2)",
          e["stripe_session_id"] != sid1
          and e.get("checkout_attempt") == 2
          and fake_stripe.checkout.Session.sessions_created == 2,
          f"attempt={e.get('checkout_attempt')} "
          f"sessions={fake_stripe.checkout.Session.sessions_created}")
    check("expired: retry redirects to the fresh session",
          r2.status_code == 303
          and r2.headers.get("Location", "").endswith(e["stripe_session_id"]))
    # Paying the fresh session activates the original enrollment.
    r = post_event(client, e["id"], 12800, "evt_p2_expired_paid")
    store = academy.load_store()
    e = academy.find_enrollment(store, pend["id"])
    check("expired: payment on the fresh session activates the enrollment",
          r.status_code == 200 and e["payment_status"] == "paid"
          and e["status"] == "ENROLLED",
          f"status={e['status']} pay={e['payment_status']}")


SCENARIOS = {"dupwebhook": scenario_dupwebhook, "badsig": scenario_badsig,
             "badamount": scenario_badamount, "async": scenario_async,
             "expired": scenario_expired}

if __name__ == "__main__":
    name = sys.argv[1]
    print(f"--- scenario: {name} (ACADEMY_PAYMENTS={academy.PAYMENTS_MODE}) ---")
    SCENARIOS[name]()
    if FAILURES:
        print(f"RESULT: {len(FAILURES)} FAILURE(S): {FAILURES}")
        sys.exit(1)
    print("RESULT: ALL PASS")
