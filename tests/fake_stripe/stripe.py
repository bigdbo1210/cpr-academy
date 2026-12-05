"""Test double for the `stripe` package — local tests only.

Placed first on sys.path by tests/test_checkout_local.py so the app imports
this module instead of the real SDK. No network, no real keys.
- checkout.Session.create records its kwargs to $FAKE_STRIPE_CAPTURE (JSON)
  and returns a fake hosted-checkout session.
- Webhook.construct_event just parses the request body as JSON (signature
  verification is exercised against Stripe's real test tooling separately).

Everything the "API" returns is a StripeObject, NOT a plain dict — that is
the point. The real library hands back attribute-style objects, and the
December 4, 2026 production failure was code treating such an object as a
plain dict: .get() raised AttributeError, the webhook answered HTTP 500,
and the enrollment stayed PENDING_PAYMENT. The old version of this double
returned plain dicts everywhere, which is exactly why the local suite
passed while production crashed. StripeObject below therefore supports
attribute access and [] access and provides to_dict(), but deliberately
has NO .get() method: dict-style misuse raises AttributeError, like the
real failure mode, so the regression cannot slip back in unnoticed.
"""
import json
import os

api_key = None


def _wrap(value):
    if isinstance(value, dict):
        return StripeObject(value)
    if isinstance(value, list):
        return [_wrap(v) for v in value]
    return value


def _unwrap(value):
    if isinstance(value, StripeObject):
        return value.to_dict()
    if isinstance(value, list):
        return [_unwrap(v) for v in value]
    return value


class StripeObject:
    """Attribute-style Stripe API object. Supports obj.attr, obj["key"],
    "key" in obj, .keys() and .to_dict(). Deliberately NOT a dict and has
    no .get(): calling .get() on it raises AttributeError."""

    def __init__(self, data=None):
        object.__setattr__(self, "_data", {})
        for key, value in (data or {}).items():
            self._data[key] = _wrap(value)

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        try:
            return object.__getattribute__(self, "_data")[name]
        except KeyError:
            raise AttributeError(name)

    def __setattr__(self, name, value):
        self._data[name] = _wrap(value)

    def __getitem__(self, key):
        return self._data[key]

    def __setitem__(self, key, value):
        self._data[key] = _wrap(value)

    def __contains__(self, key):
        return key in self._data

    def __repr__(self):
        return "StripeObject(%r)" % (self._data,)

    def keys(self):
        return self._data.keys()

    def to_dict(self):
        return {key: _unwrap(value) for key, value in self._data.items()}


class _Session:
    """A small session registry, faithful where the app depends on it:

    - create() honors idempotency keys the way Stripe does: a second
      create with the same key returns the ORIGINAL session and does not
      create a new one (create_calls counts invocations,
      sessions_created counts genuinely new sessions).
    - retrieve() returns the registered session — a StripeObject with
      status "open" and payment_status "unpaid" until a scenario moves
      it with test_set() (e.g. status "expired", or "complete"/"paid").
      Unknown ids raise, as before, so a scenario that needs a session
      the registry does not know about must still patch retrieve.
    """

    _by_id = {}
    _by_idempotency_key = {}
    create_calls = 0
    sessions_created = 0

    @staticmethod
    def create(**kwargs):
        _Session.create_calls += 1
        capture = os.environ.get("FAKE_STRIPE_CAPTURE")
        if capture:
            with open(capture, "w") as f:
                json.dump(kwargs, f)
        key = kwargs.get("idempotency_key")
        if key and key in _Session._by_idempotency_key:
            return _Session._by_idempotency_key[key]
        _Session.sessions_created += 1
        sid = "cs_test_fake%d" % _Session.sessions_created
        item = (kwargs.get("line_items") or [{}])[0]
        price = item.get("price_data") or {}
        session = StripeObject({
            "id": sid,
            "url": "https://checkout.stripe.com/c/pay/" + sid,
            "status": "open",
            "payment_status": "unpaid",
            "currency": price.get("currency", "usd"),
            "amount_total": (price.get("unit_amount") or 0) * item.get("quantity", 1),
            "payment_intent": None,
            "metadata": kwargs.get("metadata") or {},
        })
        _Session._by_id[sid] = session
        if key:
            _Session._by_idempotency_key[key] = session
        return session

    @staticmethod
    def retrieve(session_id):
        if session_id in _Session._by_id:
            return _Session._by_id[session_id]
        raise RuntimeError(
            "fake stripe: checkout.Session.retrieve is not configured for "
            "%r — the scenario must patch it (see scenario_reconcile)"
            % (session_id,))

    expired_ids = []

    @staticmethod
    def expire(session_id):
        """Mirror of the real Session.expire: only an OPEN session can be
        expired; expiring anything else is an error, as in the real API.
        Expired ids are recorded so scenarios can assert the close."""
        if session_id not in _Session._by_id:
            raise RuntimeError(
                "fake stripe: checkout.Session.expire is not configured "
                "for %r" % (session_id,))
        session = _Session._by_id[session_id]
        if session["status"] != "open":
            raise RuntimeError(
                "fake stripe: cannot expire session %r in status %r"
                % (session_id, session["status"]))
        session["status"] = "expired"
        _Session.expired_ids.append(session_id)
        return session

    @staticmethod
    def test_set(session_id, **fields):
        """Move a registered session through its lifecycle in a test."""
        session = _Session._by_id[session_id]
        for name, value in fields.items():
            session[name] = value
        return session


class _Checkout:
    Session = _Session


checkout = _Checkout()


class _Webhook:
    @staticmethod
    def construct_event(payload, sig_header, secret):
        if isinstance(payload, (bytes, bytearray)):
            payload = payload.decode("utf-8")
        return StripeObject(json.loads(payload))


Webhook = _Webhook()
