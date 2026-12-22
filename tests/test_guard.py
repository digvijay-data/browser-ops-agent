import json
from urllib.parse import urlencode

import pytest

from opsagent.guard import NetworkGate, Permit, Policy, fingerprint
from opsagent.memory import Memory

FORM = "application/x-www-form-urlencoded"
URL = "http://portal.test/pay"
PAY = {"payee": "A", "amount": "100"}


def gate(permit=True):
    return NetworkGate({"portal.test"}, Permit("t", "/pay", dict(PAY)) if permit else None)


def test_reads_pass_and_unknown_hosts_do_not():
    assert gate(False).check("GET", "http://portal.test/list", None) is None
    assert "allow-list" in gate(False).check("GET", "http://evil.test/x?d=1", None)


def test_write_needs_a_permit_and_works_once():
    assert gate(False).check("POST", URL, urlencode(PAY), FORM)
    g = gate()
    assert g.check("POST", URL, urlencode(PAY), FORM) is None
    assert g.check("POST", URL, urlencode(PAY), FORM)


@pytest.mark.parametrize("method,url,body,kind", [
    ("POST", URL, urlencode({**PAY, "amount": "999"}), FORM),
    ("POST", URL, urlencode({**PAY, "extra": "1"}), FORM),
    ("POST", URL, urlencode(PAY) + "&amount=999", FORM),
    ("POST", "http://portal.test/other", urlencode(PAY), FORM),
    ("DELETE", URL, "", ""),
    ("POST", URL, json.dumps({**PAY, "amount": "999"}), "application/json"),
    ("POST", URL, json.dumps([1]), "application/json"),
    ("POST", URL, "x", "multipart/form-data; boundary=x"),
])
def test_anything_but_the_approved_request_is_stopped(method, url, body, kind):
    assert gate().check(method, url, body, kind)


def test_policy():
    p = Policy()
    assert p.decide("pay_vendor", 2_000_000, True)[0] == "deny"
    assert p.decide("pay_vendor", 10, True)[0] == "ask"
    assert p.decide("file_delivery_claim", 400, True)[0] == "allow"
    assert p.decide("file_delivery_claim", 400, False)[0] == "ask"
    assert p.decide("file_delivery_claim", 501, True)[0] == "ask"
    assert p.decide("something_new", None, True)[0] == "ask"


def test_fingerprint_ignores_order_only():
    assert fingerprint(URL, {"a": "1", "b": "2"}) == fingerprint(URL, {"b": "2", "a": "1"})
    assert fingerprint(URL, {"a": "1"}) != fingerprint(URL, {"a": "2"})


def test_audit_trail_shows_tampering():
    m = Memory()
    for i in range(3):
        m.audit("r", "step", {"i": i})
    assert m.verify_audit() is None
    m.db.execute("UPDATE audit SET data='{\"i\": 9}' WHERE seq=2")
    assert m.verify_audit() == 2
