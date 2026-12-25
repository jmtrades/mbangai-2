"""Shared helpers for the regression tests of the v7 live QA round (tests/test_opus_v7_*.py). Everything goes through the real chat over HTTP."""
import secrets
import time

from operator_ai import db
from tests.audit596_kit import client

ROLES = ("owner", "student", "member")


def who(role):
    """A logged-in client. "member" is a real sign-up in its own workspace: several filters only run there."""
    if role != "member": return client(role)
    from operator_ai import buyer
    c = client(None)
    buyer._RL.clear()
    r = c.post("/api/signup", json={"invite": buyer.new_invite("v7", 7, "test"), "business": "Riverside Growth DEMO", "display": "Sam", "username": "v7-" + secrets.token_hex(4),
                                    "password": secrets.token_urlsafe(18), "accept_terms": True})
    assert r.status_code == 200, r.text
    return c


def guards(tid):
    """[(guard, action, reason)] recorded for one chat."""
    for _ in range(50):   # written just after the reply is marked done
        if db.q("SELECT 1 FROM sqlite_master WHERE name='guard_events'") and db.q("SELECT 1 FROM guard_events WHERE thread_id=? AND guard='reply'", (tid,)): break
        time.sleep(0.1)
    return [(r["guard"], r["action"], r["reason_code"]) for r in db.q("SELECT guard, action, reason_code FROM guard_events WHERE thread_id=?", (tid,))]
