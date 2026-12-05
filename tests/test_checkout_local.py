"""Local checkout tests for the CPR Academy — run one scenario per process:

    ACADEMY_PAYMENTS=off  .venv-test/bin/python tests/test_checkout_local.py off
    ACADEMY_PAYMENTS=live .venv-test/bin/python tests/test_checkout_local.py live
    ACADEMY_PAYMENTS=live ACADEMY_TEST_CHARGE_CENTS=100 \
        .venv-test/bin/python tests/test_checkout_local.py testcharge
    ACADEMY_PAYMENTS=live ACADEMY_INSTRUCTOR_PASSWORD=<pw> \
        .venv-test/bin/python tests/test_checkout_local.py reconcile
    ACADEMY_PAYMENTS=live STRIPE_WEBHOOK_SECRET=whsec_test_local \
        .venv-test/bin/python tests/test_checkout_local.py stripeobj
    ACADEMY_PAYMENTS=live STRIPE_WEBHOOK_SECRET=whsec_test_local \
        .venv-test/bin/python tests/test_checkout_local.py duplicate
    ACADEMY_PAYMENTS=live STRIPE_WEBHOOK_SECRET=whsec_test_local \
        .venv-test/bin/python tests/test_checkout_local.py concurrent
    ACADEMY_PAYMENTS=live STRIPE_WEBHOOK_SECRET=whsec_test_local \
        .venv-test/bin/python tests/test_checkout_local.py dupsubmit
    ACADEMY_PAYMENTS=live STRIPE_WEBHOOK_SECRET=whsec_test_local \
        .venv-test/bin/python tests/test_checkout_local.py reconcile_race

PostgreSQL-mode verification (row locking, DB transactions, version
conflicts against a real local PostgreSQL) is a separate script:
    .venv-test/bin/python tests/test_postgres_local.py

The live, testcharge and reconcile scenarios also need a webhook secret in
the environment (any value — the fake module does not verify signatures):
    STRIPE_WEBHOOK_SECRET=whsec_test_local

The fake stripe module returns StripeObject instances (attribute access,
no .get()) — NOT plain dicts — so dict-style misuse of Stripe API objects
raises AttributeError in the harness exactly as it did in production on
December 4, 2026. Uses a throwaway data file. No live Stripe calls, no
real keys.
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

# Isolate storage: never touch the real data/academy.json in tests.
_tmp = tempfile.mkdtemp(prefix="academy-test-")
academy.DATA_FILE = os.path.join(_tmp, "academy.json")
CAPTURE = os.path.join(_tmp, "stripe_capture.json")
os.environ["FAKE_STRIPE_CAPTURE"] = CAPTURE

COURSE = "bls-skills"  # BLS Skills Check-Off — catalog price $83 = 8300 cents
FORM = {"name": "Test Student", "email": "test@student.example", "ack": "yes"}
FAILURES = []


def check(label, cond, detail=""):
    print(("PASS" if cond else "FAIL"), "-", label, detail)
    if not cond:
        FAILURES.append(label)


def capture():
    if not os.path.exists(CAPTURE):
        return None
    with open(CAPTURE) as f:
        return json.load(f)


def enroll(client, course=COURSE):
    if os.path.exists(CAPTURE):
        os.remove(CAPTURE)
    return client.post(f"/enroll/{course}", data=FORM)


def pending_enrollment():
    store = academy.load_store()
    pend = [e for e in store["enrollments"] if e["status"] == "PENDING_PAYMENT"]
    return pend[-1] if pend else None


def post_webhook(client, eid, amount_total, event_id, course=COURSE):
    event = {
        "id": event_id, "type": "checkout.session.completed",
        "data": {"object": {
            "id": "cs_test_fake123", "payment_status": "paid", "currency": "usd",
            "amount_total": amount_total, "payment_intent": "pi_test_fake",
            "metadata": {"enrollment_id": eid, "course_id": course},
        }},
    }
    return client.post("/webhooks/stripe", data=json.dumps(event),
                       content_type="application/json",
                       headers={"Stripe-Signature": "t=1,v1=fake"})


def scenario_off():
    client = academy.app.test_client()
    page = client.get(f"/course/{COURSE}").get_data(as_text=True)
    check("off: course page shows reserve-seat note", "reserves your seat" in page)
    check("off: course page has no pay button", "Enroll & Pay" not in page)
    resp = enroll(client)
    check("off: enroll redirects to My Courses (no Stripe)",
          resp.status_code == 302 and "/my" in resp.headers.get("Location", ""),
          f"got {resp.status_code} -> {resp.headers.get('Location')}")
    check("off: Stripe was never called", capture() is None)
    store = academy.load_store()
    enr = [e for e in store["enrollments"] if e["course_id"] == COURSE]
    check("off: enrollment created with payment not_required",
          bool(enr) and enr[-1]["payment_status"] == "not_required"
          and enr[-1]["status"] == "ENROLLED")


def scenario_live():
    client = academy.app.test_client()
    page = client.get(f"/course/{COURSE}").get_data(as_text=True)
    check("live: course page shows what's-included line", "What's included" in page)
    check("live: course page shows enroll & pay button",
          "Enroll &amp; Pay $83" in page)
    check("live: reserve-seat note hidden", "reserves your seat" not in page)
    resp = enroll(client)
    check("live: enroll 303-redirects to Stripe checkout",
          resp.status_code == 303
          and resp.headers.get("Location", "").startswith("https://checkout.stripe.com/"),
          f"got {resp.status_code} -> {resp.headers.get('Location')}")
    cap = capture() or {}
    item = (cap.get("line_items") or [{}])[0]
    pd = item.get("price_data") or {}
    check("live: checkout amount is catalog 8300 cents", pd.get("unit_amount") == 8300,
          f"got {pd.get('unit_amount')}")
    check("live: product name has no TEST tag",
          "TEST CHARGE" not in (pd.get("product_data") or {}).get("name", ""))
    pend = pending_enrollment()
    check("live: pending enrollment stored expected_amount_cents=8300",
          pend is not None and pend.get("expected_amount_cents") == 8300)
    # Correct-amount webhook flips to paid.
    r = post_webhook(client, pend["id"], 8300, "evt_live_ok")
    store = academy.load_store()
    e = academy.find_enrollment(store, pend["id"])
    check("live: webhook 200 + enrollment paid",
          r.status_code == 200 and e["payment_status"] == "paid"
          and e["status"] == "ENROLLED", f"status={e['status']} pay={e['payment_status']}")
    # Amount-mismatch webhook is rejected with a 400 (so Stripe keeps
    # retrying and the failure stays visible) and does NOT activate.
    enroll(client)
    pend2 = pending_enrollment()
    r = post_webhook(client, pend2["id"], 9999, "evt_live_bad")
    store = academy.load_store()
    e2 = academy.find_enrollment(store, pend2["id"])
    check("live: mismatched amount does NOT activate enrollment",
          r.status_code == 400 and e2["payment_status"] == "pending"
          and e2["status"] == "PENDING_PAYMENT")
    # The rejected event was not marked processed: the same event id with
    # the correct amount still activates the enrollment.
    r = post_webhook(client, pend2["id"], 8300, "evt_live_bad")
    store = academy.load_store()
    e2 = academy.find_enrollment(store, pend2["id"])
    check("live: corrected redelivery of same event activates enrollment",
          r.status_code == 200 and e2["payment_status"] == "paid"
          and e2["status"] == "ENROLLED")


def scenario_testcharge():
    client = academy.app.test_client()
    resp = enroll(client)
    check("test$: enroll 303-redirects to Stripe checkout",
          resp.status_code == 303
          and resp.headers.get("Location", "").startswith("https://checkout.stripe.com/"))
    cap = capture() or {}
    item = (cap.get("line_items") or [{}])[0]
    pd = item.get("price_data") or {}
    check("test$: checkout amount is 100 cents", pd.get("unit_amount") == 100,
          f"got {pd.get('unit_amount')}")
    check("test$: product name tagged TEST CHARGE",
          "TEST CHARGE" in (pd.get("product_data") or {}).get("name", ""))
    pend = pending_enrollment()
    check("test$: pending enrollment stored expected_amount_cents=100",
          pend is not None and pend.get("expected_amount_cents") == 100)
    # Catalog amount must NOT satisfy a test-charge enrollment.
    post_webhook(client, pend["id"], 8300, "evt_test_catalog_amt")
    store = academy.load_store()
    e = academy.find_enrollment(store, pend["id"])
    check("test$: catalog amount rejected for test enrollment",
          e["payment_status"] == "pending")
    # The $1 amount flips it to paid.
    post_webhook(client, pend["id"], 100, "evt_test_ok")
    store = academy.load_store()
    e = academy.find_enrollment(store, pend["id"])
    check("test$: $1 webhook flips enrollment to paid",
          e["payment_status"] == "paid" and e["status"] == "ENROLLED")


def scenario_reconcile():
    import stripe as fake_stripe  # the fake module (first on sys.path)
    holder = {}

    def fake_retrieve(session_id):
        # A StripeObject, like the real SDK returns — NOT a plain dict.
        return fake_stripe.StripeObject({
            "id": session_id, "payment_status": "paid", "currency": "usd",
            "amount_total": 8300, "payment_intent": "pi_test_fake",
            "metadata": {"enrollment_id": holder.get("eid", ""),
                         "course_id": COURSE}})

    fake_stripe.checkout.Session.retrieve = staticmethod(fake_retrieve)
    client = academy.app.test_client()
    # 1) The billing success page reconciles the signed-in student's pending
    #    enrollment straight from Stripe — no webhook involved.
    enroll(client)
    pend = pending_enrollment()
    holder["eid"] = pend["id"]
    r = client.get("/billing/success")
    store = academy.load_store()
    e = academy.find_enrollment(store, pend["id"])
    check("reconcile: success page activates paid enrollment without webhook",
          r.status_code == 200 and e["payment_status"] == "paid"
          and e["status"] == "ENROLLED",
          f"status={e['status']} pay={e['payment_status']}")
    # 2) The instructor Payments & Billing "reconcile" action recovers a
    #    different pending enrollment.
    enroll(client)
    pend2 = pending_enrollment()
    holder["eid"] = pend2["id"]
    pw = os.environ.get("ACADEMY_INSTRUCTOR_PASSWORD", "")
    check("reconcile: instructor password env set", bool(pw))
    client.post("/instructor/login", data={"username": "ddennis", "password": pw})
    r = client.post("/instructor/payments", data={"action": "reconcile"})
    store = academy.load_store()
    e2 = academy.find_enrollment(store, pend2["id"])
    check("reconcile: instructor action activates paid enrollment",
          r.status_code == 302 and e2["payment_status"] == "paid"
          and e2["status"] == "ENROLLED",
          f"status={e2['status']} pay={e2['payment_status']}")
    # 3) Idempotent: a second full reconcile recovers nothing.
    #    (reconcile_pending_payments is self-contained since the Phase 2
    #    lock-duration restructure: it snapshots, calls Stripe outside
    #    any lock, and applies inside a short store transaction.)
    counts = academy.reconcile_pending_payments()
    check("reconcile: second run recovers nothing (idempotent)",
          counts["recovered"] == 0, f"counts={counts}")


def scenario_stripeobj():
    """Regression for the December 4, 2026 HTTP 500s: Stripe API objects
    are StripeObjects, not dicts. The fake's construct_event/retrieve
    return StripeObjects with no .get(); the app must normalize them and
    activate the enrollment instead of crashing."""
    import stripe as fake_stripe  # the fake module (first on sys.path)
    probe = fake_stripe.Webhook.construct_event(json.dumps({
        "id": "evt_probe", "type": "checkout.session.completed",
        "data": {"object": {"id": "cs_probe", "metadata": {"enrollment_id": "X"}}}}),
        "t=1,v1=fake", "whsec_test_local")
    check("stripeobj: fake event is a StripeObject, not a dict",
          isinstance(probe, fake_stripe.StripeObject) and not isinstance(probe, dict))
    check("stripeobj: attribute and [] access work",
          probe.id == "evt_probe" and probe["data"]["object"]["id"] == "cs_probe")
    raised = False
    try:
        probe.get("id")
    except AttributeError:
        raised = True
    check("stripeobj: .get() on a StripeObject raises AttributeError "
          "(the production failure mode)", raised)
    nested_raised = False
    try:
        probe["data"]["object"].get("metadata")
    except AttributeError:
        nested_raised = True
    check("stripeobj: nested .get() also raises AttributeError", nested_raised)
    check("stripeobj: to_dict() yields plain dicts",
          isinstance(probe.to_dict()["data"]["object"], dict))

    client = academy.app.test_client()
    enroll(client)
    pend = pending_enrollment()
    r = post_webhook(client, pend["id"], 8300, "evt_obj_ok")
    check("stripeobj: webhook answers 200, not 500",
          r.status_code == 200, f"got {r.status_code}")
    store = academy.load_store()
    e = academy.find_enrollment(store, pend["id"])
    check("stripeobj: enrollment activated from StripeObject payload",
          e["payment_status"] == "paid" and e["status"] == "ENROLLED",
          f"status={e['status']} pay={e['payment_status']}")

    # Reconcile path with a StripeObject session, through the real
    # billing-success route (which runs reconcile in a store transaction).
    holder = {}

    def fake_retrieve(session_id):
        return fake_stripe.StripeObject({
            "id": session_id, "payment_status": "paid", "currency": "usd",
            "amount_total": 8300, "payment_intent": "pi_test_fake",
            "metadata": {"enrollment_id": holder.get("eid", ""),
                         "course_id": COURSE}})

    fake_stripe.checkout.Session.retrieve = staticmethod(fake_retrieve)
    enroll(client)
    pend2 = pending_enrollment()
    holder["eid"] = pend2["id"]
    r = client.get("/billing/success")
    store = academy.load_store()
    e2 = academy.find_enrollment(store, pend2["id"])
    check("stripeobj: reconcile activates from a StripeObject session",
          r.status_code == 200 and e2["payment_status"] == "paid"
          and e2["status"] == "ENROLLED",
          f"status={e2['status']} pay={e2['payment_status']}")


def _add_license(lic_id, course_id):
    store = academy.load_store()
    store["licenses"].append({
        "id": lic_id, "code": "TEST-CODE-" + lic_id, "kind": "code",
        "course_id": course_id, "status": "available", "is_sample": True,
        "note": "Local test license — not a real AHA license.",
        "added_at": academy.now_iso(), "assigned_to": None, "assigned_at": None})
    academy.save_store(store)


def _assigned_licenses(store, eid):
    return [lic for lic in store["licenses"]
            if lic.get("assigned_to") == eid and lic["status"] == "assigned"]


def scenario_duplicate():
    """Duplicate protection: the same event twice, a second event for an
    already-activated enrollment, and a corrected redelivery after a 400
    must each yield exactly one activation and one license."""
    client = academy.app.test_client()
    _add_license("LIC-TEST-DUP-1", "bls")
    enroll(client, "bls")  # BLS Provider (Blended) — $173 = 17300, license path
    pend = pending_enrollment()
    check("dup: pending enrollment expects 17300",
          pend is not None and pend.get("expected_amount_cents") == 17300)
    r = post_webhook(client, pend["id"], 17300, "evt_dup_1", course="bls")
    store = academy.load_store()
    e = academy.find_enrollment(store, pend["id"])
    check("dup: first delivery activates + assigns exactly one license",
          r.status_code == 200 and e["status"] == "LICENSE_ASSIGNED"
          and len(_assigned_licenses(store, pend["id"])) == 1,
          f"status={e['status']} licenses={len(_assigned_licenses(store, pend['id']))}")
    first_license = e.get("license_id")
    # Same event redelivered: acknowledged, nothing re-applied.
    r = post_webhook(client, pend["id"], 17300, "evt_dup_1", course="bls")
    store = academy.load_store()
    e = academy.find_enrollment(store, pend["id"])
    check("dup: same event redelivered is a no-op",
          r.status_code == 200 and b"already processed" in r.data
          and e["status"] == "LICENSE_ASSIGNED"
          and e.get("license_id") == first_license
          and len(_assigned_licenses(store, pend["id"])) == 1)
    # A different event for the same (already settled) enrollment must not
    # assign a second license or re-activate.
    r = post_webhook(client, pend["id"], 17300, "evt_dup_2", course="bls")
    store = academy.load_store()
    e = academy.find_enrollment(store, pend["id"])
    check("dup: second event on settled enrollment assigns no second license",
          r.status_code == 200 and e.get("license_id") == first_license
          and len(_assigned_licenses(store, pend["id"])) == 1)
    # Corrected redelivery after a 400: wrong amount first (rejected, not
    # marked processed), then the same event id with the right amount.
    _add_license("LIC-TEST-DUP-2", "bls")
    enroll(client, "bls")
    pend2 = pending_enrollment()
    r = post_webhook(client, pend2["id"], 9999, "evt_dup_3", course="bls")
    store = academy.load_store()
    e2 = academy.find_enrollment(store, pend2["id"])
    check("dup: wrong amount rejected 400, still pending, no license",
          r.status_code == 400 and e2["status"] == "PENDING_PAYMENT"
          and len(_assigned_licenses(store, pend2["id"])) == 0)
    r = post_webhook(client, pend2["id"], 17300, "evt_dup_3", course="bls")
    store = academy.load_store()
    e2 = academy.find_enrollment(store, pend2["id"])
    check("dup: corrected redelivery activates with exactly one license",
          r.status_code == 200 and e2["status"] == "LICENSE_ASSIGNED"
          and len(_assigned_licenses(store, pend2["id"])) == 1,
          f"status={e2['status']}")
    assigned_total = [lic for lic in store["licenses"] if lic["status"] == "assigned"]
    check("dup: exactly two licenses assigned overall (one per enrollment)",
          len(assigned_total) == 2, f"got {len(assigned_total)}")


def scenario_concurrent():
    """Concurrency controls: a stale save is refused instead of
    overwriting, and simultaneous payment-critical cycles (webhook +
    enrollment creation, two store transactions) lose no records.
    Runs against the store layer with threads (file mode locally; the
    same store_transaction uses SELECT ... FOR UPDATE under PostgreSQL)."""
    import threading

    # A) Optimistic version check: two copies loaded at the same version;
    # the first save wins, the second is refused — not applied.
    s1 = academy.load_store()
    s2 = academy.load_store()
    s1["enrollments"].append({"id": "ENR-CONC-A", "student_id": "STU-CONC",
                              "course_id": COURSE, "status": "ENROLLED"})
    academy.save_store(s1)
    s2["enrollments"].append({"id": "ENR-CONC-B", "student_id": "STU-CONC",
                              "course_id": COURSE, "status": "ENROLLED"})
    refused = False
    try:
        academy.save_store(s2)
    except academy.StoreConflictError:
        refused = True
    check("concurrent: stale save refused with StoreConflictError", refused)
    store = academy.load_store()
    ids = [e["id"] for e in store["enrollments"]]
    check("concurrent: winner's record intact, stale record never landed",
          "ENR-CONC-A" in ids and "ENR-CONC-B" not in ids)
    version_after_a = store["_version"]

    # B) Two store transactions released at the same instant.
    barrier = threading.Barrier(2)
    errors = []

    def worker(tag):
        def mut(s):
            s["enrollments"].append({"id": "ENR-THREAD-" + tag,
                                     "student_id": "STU-CONC",
                                     "course_id": COURSE, "status": "ENROLLED"})
        try:
            barrier.wait(timeout=15)
            academy.store_transaction(mut)
        except Exception as exc:  # noqa: BLE001 — reported as a check below
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(tag,)) for tag in ("1", "2")]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    check("concurrent: both store transactions completed without error",
          not errors, f"errors={errors}")
    store = academy.load_store()
    ids = [e["id"] for e in store["enrollments"]]
    check("concurrent: both transaction records survived (no lost update)",
          "ENR-THREAD-1" in ids and "ENR-THREAD-2" in ids)
    check("concurrent: version advanced once per committed cycle",
          store["_version"] == version_after_a + 2,
          f"version={store['_version']} expected {version_after_a + 2}")

    # C) A webhook activation and an enrollment creation at the same
    # instant: both effects must land.
    client = academy.app.test_client()
    enroll(client)
    pend = pending_enrollment()
    barrier2 = threading.Barrier(2)
    outcome = {}

    def webhook_worker():
        c = academy.app.test_client()
        try:
            barrier2.wait(timeout=15)
            outcome["webhook"] = post_webhook(c, pend["id"], 8300, "evt_conc_hook")
        except Exception as exc:  # noqa: BLE001
            outcome["webhook_error"] = exc

    def enroll_worker():
        def mut(s):
            s["enrollments"].append({"id": "ENR-CONC-NEW",
                                     "student_id": "STU-CONC",
                                     "course_id": COURSE,
                                     "status": "PENDING_PAYMENT"})
        try:
            barrier2.wait(timeout=15)
            academy.store_transaction(mut)
        except Exception as exc:  # noqa: BLE001
            outcome["enroll_error"] = exc

    t1 = threading.Thread(target=webhook_worker)
    t2 = threading.Thread(target=enroll_worker)
    t1.start()
    t2.start()
    t1.join(timeout=30)
    t2.join(timeout=30)
    check("concurrent: simultaneous webhook + enrollment ran clean",
          "webhook_error" not in outcome and "enroll_error" not in outcome
          and outcome.get("webhook") is not None
          and outcome["webhook"].status_code == 200,
          f"outcome={ {k: type(v).__name__ for k, v in outcome.items()} }")
    store = academy.load_store()
    e = academy.find_enrollment(store, pend["id"])
    check("concurrent: webhook activation AND new enrollment both survived",
          e is not None and e["payment_status"] == "paid"
          and academy.find_enrollment(store, "ENR-CONC-NEW") is not None)


def scenario_dupsubmit():
    """Duplicate enrollment submissions (Phase 2, payment integrity):
    a double-submit must produce exactly one pending enrollment and one
    payable checkout session; a canceled checkout resumes the same
    session; an expired session is superseded by a fresh session on the
    SAME enrollment; and a create retried under the same Stripe
    idempotency key returns the original session."""
    import stripe as fake_stripe  # the fake module (first on sys.path)
    client = academy.app.test_client()

    # 1) Double-submit: two POSTs of the same form, same student+course.
    r1 = enroll(client)
    loc1 = r1.headers.get("Location", "")
    r2 = enroll(client)
    loc2 = r2.headers.get("Location", "")
    store = academy.load_store()
    mine = [e for e in store["enrollments"] if e["course_id"] == COURSE]
    check("dupsubmit: double-submit creates exactly one enrollment",
          len(mine) == 1 and mine[0]["status"] == "PENDING_PAYMENT",
          f"enrollments={len(mine)}")
    check("dupsubmit: both POSTs redirect to the SAME checkout session",
          r1.status_code == 303 and r2.status_code == 303 and loc1 == loc2,
          f"{loc1} vs {loc2}")
    check("dupsubmit: exactly one Stripe session was created",
          fake_stripe.checkout.Session.sessions_created == 1,
          f"sessions_created={fake_stripe.checkout.Session.sessions_created} "
          f"create_calls={fake_stripe.checkout.Session.create_calls}")
    pend = mine[0]
    sid = pend["stripe_session_id"]

    # 2) A create retried under the same idempotency key (the lost-
    #    response case) returns the original session, never a second.
    retry = fake_stripe.checkout.Session.create(
        mode="payment",
        line_items=[{"price_data": {"currency": "usd",
                                     "product_data": {"name": "retry probe"},
                                     "unit_amount": 8300}, "quantity": 1}],
        metadata={"enrollment_id": pend["id"], "course_id": COURSE},
        idempotency_key="enroll-%s-1" % pend["id"])
    check("dupsubmit: retried create with same idempotency key returns "
          "the original session",
          retry["id"] == sid
          and fake_stripe.checkout.Session.sessions_created == 1,
          f"retry id={retry['id']} original={sid}")

    # 3) Canceled checkout, then resubmit: the still-open session resumes
    #    — same enrollment, same session, nothing new created.
    client.get("/billing/cancel")
    r3 = enroll(client)
    store = academy.load_store()
    mine = [e for e in store["enrollments"] if e["course_id"] == COURSE]
    check("dupsubmit: resubmit after cancel reuses the open session",
          len(mine) == 1 and mine[0]["stripe_session_id"] == sid
          and r3.headers.get("Location", "") == loc1
          and fake_stripe.checkout.Session.sessions_created == 1)

    # 4) Expired session: a fresh session supersedes it on the SAME
    #    enrollment record — still exactly one enrollment, one live path.
    fake_stripe.checkout.Session.test_set(sid, status="expired")
    r4 = enroll(client)
    store = academy.load_store()
    mine = [e for e in store["enrollments"] if e["course_id"] == COURSE]
    e = mine[0]
    check("dupsubmit: expired session superseded on the same enrollment",
          len(mine) == 1 and e["id"] == pend["id"]
          and e["stripe_session_id"] != sid
          and e.get("checkout_attempt") == 2
          and fake_stripe.checkout.Session.sessions_created == 2,
          f"attempt={e.get('checkout_attempt')} "
          f"sessions={fake_stripe.checkout.Session.sessions_created}")
    check("dupsubmit: redirect goes to the fresh session",
          r4.status_code == 303
          and r4.headers.get("Location", "").endswith(e["stripe_session_id"]))

    # 5) The fresh session's payment activates that one enrollment.
    r = post_webhook(client, e["id"], 8300, "evt_dupsubmit_ok")
    store = academy.load_store()
    e = academy.find_enrollment(store, pend["id"])
    check("dupsubmit: webhook on the fresh session activates the enrollment",
          r.status_code == 200 and e["payment_status"] == "paid"
          and e["status"] == "ENROLLED",
          f"status={e['status']} pay={e['payment_status']}")
    total = [x for x in store["enrollments"] if x["course_id"] == COURSE]
    check("dupsubmit: still exactly one enrollment at the end",
          len(total) == 1, f"total={len(total)}")


def scenario_reconcile_race():
    """Reconcile lock-duration restructure: Stripe is consulted OUTSIDE
    the store transaction, so a webhook can settle the enrollment while
    reconcile is between its lookup and its apply phase. The apply phase
    must then skip it — no double activation, no second license, and the
    recovery is not counted as reconcile's."""
    import stripe as fake_stripe  # the fake module (first on sys.path)
    _add_license("LIC-TEST-RACE-1", "bls")
    client = academy.app.test_client()
    enroll(client, "bls")  # BLS Provider (Blended) — $173, license path
    pend = pending_enrollment()
    check("race: pending enrollment expects 17300",
          pend is not None and pend.get("expected_amount_cents") == 17300)

    def racing_retrieve(session_id):
        # While reconcile is "asking Stripe", the webhook lands and
        # settles the enrollment through the normal path.
        post_webhook(client, pend["id"], 17300, "evt_race_hook", course="bls")
        return fake_stripe.StripeObject({
            "id": session_id, "payment_status": "paid", "currency": "usd",
            "amount_total": 17300, "payment_intent": "pi_test_fake",
            "metadata": {"enrollment_id": pend["id"], "course_id": "bls"}})

    fake_stripe.checkout.Session.retrieve = staticmethod(racing_retrieve)
    counts = academy.reconcile_pending_payments()
    store = academy.load_store()
    e = academy.find_enrollment(store, pend["id"])
    check("race: reconcile counts no recovery for the webhook-settled enrollment",
          counts["recovered"] == 0, f"counts={counts}")
    check("race: enrollment activated exactly once, by the webhook",
          e["payment_status"] == "paid" and e["status"] == "LICENSE_ASSIGNED",
          f"status={e['status']} pay={e['payment_status']}")
    check("race: exactly one license assigned (no double-assign)",
          len(_assigned_licenses(store, pend["id"])) == 1,
          f"licenses={len(_assigned_licenses(store, pend['id']))}")


SCENARIOS = {"off": scenario_off, "live": scenario_live, "testcharge": scenario_testcharge,
             "reconcile": scenario_reconcile, "stripeobj": scenario_stripeobj,
             "duplicate": scenario_duplicate, "concurrent": scenario_concurrent,
             "dupsubmit": scenario_dupsubmit, "reconcile_race": scenario_reconcile_race}

if __name__ == "__main__":
    name = sys.argv[1]
    print(f"--- scenario: {name} (ACADEMY_PAYMENTS={academy.PAYMENTS_MODE}, "
          f"TEST_CHARGE_CENTS={academy.TEST_CHARGE_CENTS}) ---")
    SCENARIOS[name]()
    if FAILURES:
        print(f"RESULT: {len(FAILURES)} FAILURE(S): {FAILURES}")
        sys.exit(1)
    print("RESULT: ALL PASS")
