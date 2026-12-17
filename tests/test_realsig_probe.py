"""Real-SDK signature probe — NO fake stripe module on the path.

Uses the stripe package actually installed in .venv-test (the same SDK
the app imports in production) to prove what app.py relies on at
app.py:1264: stripe.Webhook.construct_event RAISES
SignatureVerificationError when the signature does not match — a
tampered payload or a wrong secret — and returns the event when it
does. app.py catches that exception and answers HTTP 400 (proven for
the app itself by the `badsig` scenario in test_phase2_controlled.py).

Fully offline: the signature header is computed locally with
HMAC-SHA256 exactly as Stripe documents (v1 = HMAC(secret,
"<timestamp>.<payload>")). No network, no keys — the webhook secret
below is a local test string.

    .venv-test/bin/python tests/test_realsig_probe.py
"""
import hashlib
import hmac
import json
import sys
import time

import stripe  # the REAL installed package — this file adds no fake path

try:
    SigError = stripe.SignatureVerificationError
except AttributeError:  # older/newer layouts
    from stripe.error import SignatureVerificationError as SigError

SECRET = "whsec_test_local"
FAILURES = []


def check(label, cond, detail=""):
    print(("PASS" if cond else "FAIL"), "-", label, detail)
    if not cond:
        FAILURES.append(label)


def sign(payload_bytes, secret, ts):
    signed = str(ts).encode() + b"." + payload_bytes
    sig = hmac.new(secret.encode(), signed, hashlib.sha256).hexdigest()
    return f"t={ts},v1={sig}"


payload = json.dumps({
    "id": "evt_probe_real", "type": "checkout.session.completed",
    "data": {"object": {"id": "cs_probe", "payment_status": "paid"}},
}).encode()
ts = int(time.time())

print(f"--- probe: real stripe SDK {stripe.VERSION} "
      f"({stripe.__file__}) ---")

# 1) Correctly signed payload + correct secret -> event returned.
event = stripe.Webhook.construct_event(payload, sign(payload, SECRET, ts), SECRET)
check("realsig: valid signature returns the event",
      event["id"] == "evt_probe_real")

# 2) Tampered payload (signature computed over different bytes) -> raise.
tampered = payload.replace(b"evt_probe_real", b"evt_probe_evil!")
raised = False
try:
    stripe.Webhook.construct_event(tampered, sign(payload, SECRET, ts), SECRET)
except SigError:
    raised = True
check("realsig: tampered payload raises SignatureVerificationError", raised)

# 3) Wrong webhook secret -> raise.
raised = False
try:
    stripe.Webhook.construct_event(payload, sign(payload, SECRET, ts),
                                   "whsec_some_other_secret")
except SigError:
    raised = True
check("realsig: wrong secret raises SignatureVerificationError", raised)

# 4) Garbage signature header -> raise.
raised = False
try:
    stripe.Webhook.construct_event(payload, "t=1,v1=deadbeef", SECRET)
except SigError:
    raised = True
check("realsig: garbage signature header raises SignatureVerificationError",
      raised)

if FAILURES:
    print(f"RESULT: {len(FAILURES)} FAILURE(S): {FAILURES}")
    sys.exit(1)
print("RESULT: ALL PASS")
