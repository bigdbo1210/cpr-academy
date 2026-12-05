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
    @staticmethod
    def create(**kwargs):
        capture = os.environ.get("FAKE_STRIPE_CAPTURE")
        if capture:
            with open(capture, "w") as f:
                json.dump(kwargs, f)
        return StripeObject({
            "id": "cs_test_fake123",
            "url": "https://checkout.stripe.com/c/pay/cs_test_fake123"})

    @staticmethod
    def retrieve(session_id):
        raise RuntimeError(
            "fake stripe: checkout.Session.retrieve is not configured — "
            "the scenario must patch it (see scenario_reconcile)")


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
