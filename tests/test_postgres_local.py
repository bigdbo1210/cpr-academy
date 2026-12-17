"""PostgreSQL-mode verification for the CPR Academy store layer.

Runs the app's REAL database code paths (psycopg, DATABASE_URL set)
against an isolated, throwaway local PostgreSQL started by this script
via the `pgserver` package (bundled PostgreSQL binaries, unix-socket
data directory under the system temp dir). It never touches the
production database: the only DATABASE_URL it will use is the one
pgserver hands back for the throwaway instance, and the instance and
its data directory are deleted when the script ends.

    .venv-test/bin/python tests/test_postgres_local.py

Needs: pgserver and psycopg installed in the venv
    .venv-test/bin/pip install pgserver "psycopg[binary]"

Checks, all against academy_store's single-row JSONB document:
  1. the app connects and seeds through the DB path;
  2. SELECT ... FOR UPDATE row locking actually blocks a second writer
     until the first transaction commits;
  3. concurrent webhook processing + enrollment creation both land
     (no lost update);
  4. a stale version-checked save is refused (StoreConflictError);
  5. a mutator that raises mid-transaction rolls back — store and
     version unchanged;
  6. store_transaction retries after a version conflict and succeeds;
  7. duplicate webhook delivery + duplicate license protection hold in
     DB mode, and reconcile is idempotent in DB mode;
  8. Priority 1 lifecycle rules hold in DB mode: concurrent duplicate
     enrollment submissions mint exactly one enrollment, and a
     re-submission after payment is blocked (no second enrollment).
"""
import json
import os
import shutil
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

# App configuration must be in place BEFORE app.py is imported: it reads
# DATABASE_URL and the payments mode at module level.
os.environ.setdefault("ACADEMY_PAYMENTS", "live")
os.environ.setdefault("STRIPE_WEBHOOK_SECRET", "whsec_test_local")
os.environ.setdefault("ACADEMY_INSTRUCTOR_PASSWORD", "pg-test-instructor-pw")

FAILURES = []


def check(label, cond, detail=""):
    print(("PASS" if cond else "FAIL"), "-", label, detail)
    if not cond:
        FAILURES.append(label)


def _stage_pgserver():
    """Return the pgserver module, staged for this machine if needed.

    The venv's auditwheel library directory (pgserver.libs) is installed
    group-only (drwxrws---), and pgserver runs its bundled binaries as
    the unprivileged 'pgserver' user, which cannot read them in place —
    initdb dies with "libpq-...so: cannot open shared object file".
    Copying the package and its .libs directory into the temp dir with
    world-readable permissions is the whole fix; the copy is throwaway.
    """
    import pgserver as probe

    src_pkg = os.path.dirname(os.path.abspath(probe.__file__))
    src_libs = os.path.join(os.path.dirname(src_pkg), "pgserver.libs")
    stage = os.path.join(tempfile.gettempdir(), "cpr-pgserver-stage")
    marker = os.path.join(stage, "pgserver", "pginstall", "bin", "initdb")
    if not os.path.exists(marker):
        shutil.rmtree(stage, ignore_errors=True)
        os.makedirs(stage)
        shutil.copytree(src_pkg, os.path.join(stage, "pgserver"))
        if os.path.isdir(src_libs):
            shutil.copytree(src_libs, os.path.join(stage, "pgserver.libs"))
        for root, dirs, files in os.walk(stage):
            os.chmod(root, 0o755)
            for name in files:
                path = os.path.join(root, name)
                os.chmod(path, 0o755 if os.access(path, os.X_OK) else 0o644)
    sys.path.insert(0, stage)
    for name in [m for m in sys.modules if m == "pgserver" or m.startswith("pgserver.")]:
        del sys.modules[name]
    import pgserver
    assert stage in os.path.abspath(pgserver.__file__), pgserver.__file__
    return pgserver


def main():
    pgserver = _stage_pgserver()

    pgdata = tempfile.mkdtemp(prefix="cpr-academy-pg-")
    server = pgserver.get_server(pgdata)
    try:
        uri = server.get_uri()
        # Guard rail: this script exists to test a LOCAL throwaway
        # instance. Refuse to run against anything else.
        if pgdata not in uri and "host=" not in uri and "@/" not in uri:
            print("REFUSING: DATABASE_URL does not look like the local "
                  "pgserver socket URI: %s" % uri)
            return 1
        os.environ["DATABASE_URL"] = uri
        print("--- local PostgreSQL: %s ---" % server.get_uri("postgres")
              .split("?")[0])
        import psycopg
        with psycopg.connect(uri) as conn:
            version = conn.execute("SELECT version()").fetchone()[0]
        print("--- server: %s ---" % version)

        sys.path.insert(0, os.path.join(HERE, "fake_stripe"))
        sys.path.insert(0, ROOT)
        _tmp = tempfile.mkdtemp(prefix="academy-pg-test-")
        capture = os.path.join(_tmp, "stripe_capture.json")
        os.environ["FAKE_STRIPE_CAPTURE"] = capture
        import app as academy

        check("db: DATABASE_URL active in the app", bool(academy.DATABASE_URL))
        store = academy.load_store()
        check("db: app seeded through the DB path (sample enrollment present)",
              academy.find_enrollment(store, "ENR-SAMPLE") is not None)

        # -- 2) Row locking blocks a second writer -------------------
        import psycopg
        blocker = psycopg.connect(uri)
        blocker.execute("BEGIN")
        blocker.execute("SELECT doc FROM academy_store WHERE id = 1 FOR UPDATE")
        done = threading.Event()
        outcome = {}

        def blocked_writer():
            def mut(s):
                s["enrollments"].append({
                    "id": "ENR-PG-LOCK", "student_id": "STU-PG",
                    "course_id": "bls-skills", "status": "ENROLLED"})
            try:
                academy.store_transaction(mut)
                outcome["ok"] = True
            except Exception as exc:  # noqa: BLE001
                outcome["error"] = exc
            finally:
                done.set()

        t = threading.Thread(target=blocked_writer)
        t.start()
        time.sleep(1.5)
        check("db: second writer BLOCKED while the row lock is held",
              not done.is_set())
        blocker.execute("COMMIT")
        blocker.close()
        t.join(timeout=20)
        check("db: blocked writer completed after the lock was released",
              done.is_set() and outcome.get("ok") is True,
              f"outcome={ {k: type(v).__name__ for k, v in outcome.items()} }")
        store = academy.load_store()
        check("db: blocked writer's record landed after release",
              academy.find_enrollment(store, "ENR-PG-LOCK") is not None)

        # -- 3) Concurrent webhook + enrollment creation --------------
        client = academy.app.test_client()
        form = {"name": "PG Student", "email": "pg@student.example", "ack": "yes"}
        resp = client.post("/enroll/bls-skills", data=form)
        check("db: enroll POST redirects to Stripe checkout",
              resp.status_code == 303, f"got {resp.status_code}")
        store = academy.load_store()
        pend = [e for e in store["enrollments"]
                if e["status"] == "PENDING_PAYMENT"][-1]

        event = {
            "id": "evt_pg_conc", "type": "checkout.session.completed",
            "data": {"object": {
                "id": pend["stripe_session_id"], "payment_status": "paid",
                "currency": "usd", "amount_total": 12800,
                "payment_intent": "pi_pg_fake",
                "metadata": {"enrollment_id": pend["id"],
                             "course_id": "bls-skills"}}}}
        barrier = threading.Barrier(2)
        errors = {}

        def webhook_worker():
            c = academy.app.test_client()
            try:
                barrier.wait(timeout=15)
                r = c.post("/webhooks/stripe", data=json.dumps(event),
                           content_type="application/json",
                           headers={"Stripe-Signature": "t=1,v1=fake"})
                errors["webhook_status"] = r.status_code
            except Exception as exc:  # noqa: BLE001
                errors["webhook"] = exc

        def enroll_worker():
            def mut(s):
                s["enrollments"].append({
                    "id": "ENR-PG-CONC", "student_id": "STU-PG",
                    "course_id": "bls-skills", "status": "PENDING_PAYMENT"})
            try:
                barrier.wait(timeout=15)
                academy.store_transaction(mut)
            except Exception as exc:  # noqa: BLE001
                errors["enroll"] = exc

        t1 = threading.Thread(target=webhook_worker)
        t2 = threading.Thread(target=enroll_worker)
        t1.start()
        t2.start()
        t1.join(timeout=30)
        t2.join(timeout=30)
        store = academy.load_store()
        e = academy.find_enrollment(store, pend["id"])
        check("db: concurrent webhook + enrollment both landed (no lost update)",
              errors.get("webhook_status") == 200
              and "webhook" not in errors and "enroll" not in errors
              and e is not None and e["payment_status"] == "paid"
              and academy.find_enrollment(store, "ENR-PG-CONC") is not None,
              f"errors={ {k: type(v).__name__ for k, v in errors.items()} }")

        # -- 4) Version conflict refused -------------------------------
        stale = academy.load_store()
        fresh = academy.load_store()
        fresh["enrollments"].append({
            "id": "ENR-PG-VER", "student_id": "STU-PG",
            "course_id": "bls-skills", "status": "ENROLLED"})
        academy.save_store(fresh)
        stale["enrollments"].append({
            "id": "ENR-PG-STALE", "student_id": "STU-PG",
            "course_id": "bls-skills", "status": "ENROLLED"})
        refused = False
        try:
            academy.save_store(stale)
        except academy.StoreConflictError:
            refused = True
        store = academy.load_store()
        check("db: stale save refused with StoreConflictError, winner intact",
              refused
              and academy.find_enrollment(store, "ENR-PG-VER") is not None
              and academy.find_enrollment(store, "ENR-PG-STALE") is None)

        # -- 5) Rollback on mid-transaction failure --------------------
        before = academy.load_store()
        before_version = before["_version"]
        before_count = len(before["enrollments"])

        def bad_mut(s):
            s["enrollments"].append({
                "id": "ENR-PG-ROLLBACK", "student_id": "STU-PG",
                "course_id": "bls-skills", "status": "ENROLLED"})
            raise RuntimeError("injected failure mid-mutator")

        raised = False
        try:
            academy.store_transaction(bad_mut)
        except RuntimeError:
            raised = True
        after = academy.load_store()
        check("db: failed transaction rolls back (record absent, version unchanged)",
              raised
              and academy.find_enrollment(after, "ENR-PG-ROLLBACK") is None
              and after["_version"] == before_version
              and len(after["enrollments"]) == before_count,
              f"version {before_version} -> {after['_version']}")

        # -- 6) Retry after a version conflict succeeds ----------------
        calls = {"n": 0}

        def flaky_mut(s):
            calls["n"] += 1
            if calls["n"] == 1:
                raise academy.StoreConflictError("simulated first-try race")
            s["enrollments"].append({
                "id": "ENR-PG-RETRY", "student_id": "STU-PG",
                "course_id": "bls-skills", "status": "ENROLLED"})

        academy.store_transaction(flaky_mut)
        store = academy.load_store()
        check("db: store_transaction retries after a conflict and succeeds",
              calls["n"] == 2
              and academy.find_enrollment(store, "ENR-PG-RETRY") is not None,
              f"mutator calls={calls['n']}")

        # -- 7) Duplicate event + license protection in DB mode --------
        store = academy.load_store()
        store["licenses"].append({
            "id": "LIC-PG-1", "code": "TEST-CODE-LIC-PG-1", "kind": "code",
            "course_id": "bls", "status": "available", "is_sample": True,
            "note": "Local PG test license — not a real AHA license.",
            "added_at": academy.now_iso(), "assigned_to": None,
            "assigned_at": None})
        academy.save_store(store)
        client.post("/enroll/bls", data=form)
        store = academy.load_store()
        pend_bls = [e for e in store["enrollments"]
                    if e["status"] == "PENDING_PAYMENT"
                    and e["course_id"] == "bls"][-1]
        dup_event = {
            "id": "evt_pg_dup", "type": "checkout.session.completed",
            "data": {"object": {
                "id": pend_bls["stripe_session_id"], "payment_status": "paid",
                "currency": "usd", "amount_total": 18300,
                "payment_intent": "pi_pg_fake",
                "metadata": {"enrollment_id": pend_bls["id"],
                             "course_id": "bls"}}}}
        r1 = client.post("/webhooks/stripe", data=json.dumps(dup_event),
                         content_type="application/json",
                         headers={"Stripe-Signature": "t=1,v1=fake"})
        r2 = client.post("/webhooks/stripe", data=json.dumps(dup_event),
                         content_type="application/json",
                         headers={"Stripe-Signature": "t=1,v1=fake"})
        store = academy.load_store()
        e = academy.find_enrollment(store, pend_bls["id"])
        assigned = [lic for lic in store["licenses"]
                    if lic.get("assigned_to") == pend_bls["id"]
                    and lic["status"] == "assigned"]
        check("db: duplicate event delivery activates once, one license only",
              r1.status_code == 200 and r2.status_code == 200
              and b"already processed" in r2.data
              and e["status"] == "LICENSE_ASSIGNED" and len(assigned) == 1,
              f"status={e['status']} licenses={len(assigned)}")

        # Reconcile in DB mode: a second pending enrollment recovered
        # once; a second reconcile run recovers nothing more.
        import stripe as fake_stripe
        holder = {}

        def fake_retrieve(session_id):
            return fake_stripe.StripeObject({
                "id": session_id, "payment_status": "paid", "currency": "usd",
                "amount_total": 12800, "payment_intent": "pi_pg_fake",
                "metadata": {"enrollment_id": holder.get("eid", ""),
                             "course_id": "bls-skills"}})

        fake_stripe.checkout.Session.retrieve = staticmethod(fake_retrieve)
        client.post("/enroll/bls-skills", data={
            "name": "PG Two", "email": "pg2@student.example", "ack": "yes"})
        store = academy.load_store()
        pend2 = [e for e in store["enrollments"]
                 if e["status"] == "PENDING_PAYMENT"
                 and e["course_id"] == "bls-skills"][-1]
        holder["eid"] = pend2["id"]
        counts1 = academy.reconcile_pending_payments()
        counts2 = academy.reconcile_pending_payments()
        store = academy.load_store()
        e2 = academy.find_enrollment(store, pend2["id"])
        check("db: reconcile recovers the pending enrollment exactly once",
              counts1["recovered"] == 1 and counts2["recovered"] == 0
              and e2["payment_status"] == "paid" and e2["status"] == "ENROLLED",
              f"counts1={counts1} counts2={counts2}")

        # -- 8) Priority 1 lifecycle rules in DB mode -----------------
        # Concurrent duplicate submissions for a fresh student+course
        # produce exactly ONE pending enrollment under PostgreSQL.
        barrier3 = threading.Barrier(2)
        outcomes = {}

        def dup_enroll(tag):
            c = academy.app.test_client()
            try:
                barrier3.wait(timeout=15)
                outcomes[tag] = c.post("/enroll/first-aid", data={
                    "name": "PG Dup", "email": "pgdup@student.example",
                    "ack": "yes"}).status_code
            except Exception as exc:  # noqa: BLE001
                outcomes[tag] = exc

        ta = threading.Thread(target=dup_enroll, args=("a",))
        tb = threading.Thread(target=dup_enroll, args=("b",))
        ta.start()
        tb.start()
        ta.join(timeout=30)
        tb.join(timeout=30)
        store = academy.load_store()
        pgdup = next(s for s in store["students"]
                     if s["email"] == "pgdup@student.example")
        dup_rows = [e for e in store["enrollments"]
                    if e["course_id"] == "first-aid"
                    and e["student_id"] == pgdup["id"]]
        check("db: concurrent duplicate submissions create exactly one enrollment",
              outcomes.get("a") == 303 and outcomes.get("b") == 303
              and len(dup_rows) == 1,
              f"outcomes={ {k: (v if isinstance(v, int) else type(v).__name__) for k, v in outcomes.items()} } "
              f"enrollments={len(dup_rows)}")
        # Activate it through the webhook, then resubmit the form: the
        # full-lifecycle block must hold in DB mode too — no second
        # enrollment, redirect to My Courses.
        target = dup_rows[0]
        paid_event = {
            "id": "evt_pg_lifecycle", "type": "checkout.session.completed",
            "data": {"object": {
                "id": target["stripe_session_id"], "payment_status": "paid",
                "currency": "usd", "amount_total": 7300,
                "payment_intent": "pi_pg_fake",
                "metadata": {"enrollment_id": target["id"],
                             "course_id": "first-aid"}}}}
        r = client.post("/webhooks/stripe", data=json.dumps(paid_event),
                        content_type="application/json",
                        headers={"Stripe-Signature": "t=1,v1=fake"})
        resp = client.post("/enroll/first-aid", data={
            "name": "PG Dup", "email": "pgdup@student.example", "ack": "yes"})
        store = academy.load_store()
        dup_rows = [e for e in store["enrollments"]
                    if e["course_id"] == "first-aid"
                    and e["student_id"] == pgdup["id"]]
        e = academy.find_enrollment(store, target["id"])
        check("db: re-submit after payment creates no second enrollment",
              r.status_code == 200 and resp.status_code == 302
              and len(dup_rows) == 1
              and e["payment_status"] == "paid" and e["status"] == "ENROLLED",
              f"webhook={r.status_code} resubmit={resp.status_code} "
              f"enrollments={len(dup_rows)}")

        if FAILURES:
            print(f"RESULT: {len(FAILURES)} FAILURE(S): {FAILURES}")
            return 1
        print("RESULT: ALL PASS")
        return 0
    finally:
        try:
            server.cleanup()
        except Exception:
            pass
        shutil.rmtree(pgdata, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
