"""t918u: a stale Whop event (signed but delayed, re-sent by Whop after a later state change) must not flip access back.
The live transition applied is the LAST one in time, not the last one delivered."""
import time

from fastapi.testclient import TestClient

from operator_ai import paywall
from tests.test_api_exec import app, owner  # noqa: F401
from tests.test_paywall_t909u import gate  # noqa: F401
from tests.test_whop_billing_20261203 import SECRET, _pay, _post, _sign


def _at(ev, epoch):
    ev = dict(ev); ev["timestamp"] = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(epoch)) + ".000Z"; return ev


def _send(c, ev):
    import json
    b = json.dumps(ev).encode(); return c.post("/api/webhooks/whop", content=b, headers=_sign(b))


def test_late_payment_after_cancel_does_not_reopen(app, gate):  # noqa: F811
    c, tid = owner(app); w = TestClient(app)
    t0 = time.time() - 200
    ev, mem = _pay(tid=tid); assert _send(w, _at(ev, t0)).json().get("plan") == "membership"
    off, _ = _pay(mem=mem, typ="membership.deactivated"); assert _send(w, _at(off, t0 + 60)).json().get("plan") == "free"
    assert c.get("/api/threads").status_code == 402
    again, _ = _pay(mem=mem, tid=tid)   # the earlier payment, re-delivered late with a new webhook id
    r = _send(w, _at(again, t0 + 10)).json()
    paywall.invalidate()
    assert c.get("/api/threads").status_code == 402, r


def test_late_cancel_after_rejoin_does_not_lock(app, gate):  # noqa: F811
    c, tid = owner(app); w = TestClient(app)
    t0 = time.time() - 200
    ev, mem = _pay(tid=tid); _send(w, _at(ev, t0))
    off, _ = _pay(mem=mem, typ="membership.deactivated"); _send(w, _at(off, t0 + 30))
    new, _ = _pay(mem=mem, tid=tid); _send(w, _at(new, t0 + 90))   # member rejoins
    assert c.get("/api/threads").status_code == 200
    stale, _ = _pay(mem=mem, typ="membership.deactivated"); _send(w, _at(stale, t0 + 40))   # old cancel arrives late
    paywall.invalidate()
    assert c.get("/api/threads").status_code == 200


def test_stale_event_that_first_names_tenant_links_newest_state(app, gate):  # noqa: F811
    """membership events carry no mbang_tenant: if they arrive (unclaimed) first, a later-delivered but OLDER payment that names the
    workspace still links it, and the newer stored state applies."""
    c, tid = owner(app); w = TestClient(app)
    t0 = time.time() - 200
    act, mem = _pay(typ="membership.activated"); r = _send(w, _at(act, t0 + 50)).json(); assert r.get("unclaimed"), r
    old, _ = _pay(mem=mem, tid=tid)   # earlier payment, delivered late, carries the workspace
    r = _send(w, _at(old, t0 + 10)).json()
    paywall.invalidate()
    assert c.get("/api/threads").status_code == 200, r


def test_stale_event_that_first_names_tenant_links_newest_ended_state(app, gate):  # noqa: F811
    c, tid = owner(app); w = TestClient(app)
    t0 = time.time() - 200
    off, mem = _pay(typ="membership.deactivated"); assert _send(w, _at(off, t0 + 50)).json().get("unclaimed")
    old, _ = _pay(mem=mem, tid=tid)
    r = _send(w, _at(old, t0 + 10)).json()
    paywall.invalidate()
    assert c.get("/api/threads").status_code == 402, r
