"""Shared fixtures of the opus v7 / v8 regression tests: every chat scenario runs over HTTP as the owner, as a student and as a member who
really signed up (several filters only run in a member's own workspace). Import `signed_up` and `who` (fixtures) into the test file."""
import contextlib
import json
import re
import secrets
import time

import pytest
from operator_ai import db
from tests.audit596_kit import cards, client, me, model, model_off, pending, tools_run, turn  # noqa: F401

ROLES = ("owner", "student", "member")
# customer-facing rule 5: none of these may reach a member, whatever the feature
BANNED = re.compile(r"\b(?:programmes?|courses?|course\s+materials?|lessons?|modules?|guidance|methods?|from\s+the\s+model|best\s+practice,\s+not\s+from)\b", re.I)


@pytest.fixture(scope="module")
def signed_up():
    from fastapi.testclient import TestClient
    from operator_ai import buyer
    from operator_ai.app import app
    with TestClient(app):
        buyer._RL.clear(); c = TestClient(app, raise_server_exceptions=False); tag = secrets.token_hex(3)
        r = c.post("/api/signup", json={"invite": buyer.new_invite("v8" + tag, 7, "test"), "business": "DEMO Harbour Studio " + tag, "display": "Sam", "username": "v8-member-" + tag,
                                        "password": secrets.token_urlsafe(18), "accept_terms": True})
        assert r.status_code == 200, r.text
        yield c


@pytest.fixture(params=ROLES)
def who(request, signed_up):
    """-> (role, http client)"""
    if request.param == "member":
        yield request.param, signed_up; return
    c = client(request.param)
    yield request.param, c
    c.__exit__(None, None, None)


@contextlib.contextmanager
def workspace(role):
    """The database this login's chats use: a member who signed up has their own."""
    from operator_ai import tenancy
    if role != "member":
        yield; return
    t = next(t for t in reversed(tenancy.all_tenants()) if str(t["name"]).startswith("DEMO Harbour Studio"))
    with tenancy.use(t["id"]): yield


def blob(m):
    return (m.get("text") or "") + "\n" + json.dumps(m["meta"].get("events") or [], ensure_ascii=False)


def guards(tid, wait=3.0):
    """(guard, action) rows of a chat. They are written in one batch just after the turn is done, so this waits for them."""
    end = time.time() + wait
    while True:
        try: rows = db.q("SELECT guard, action FROM guard_events WHERE thread_id=?", (tid,))
        except Exception: rows = []   # the table is made by the first batch
        if rows or time.time() > end: return [(r["guard"], r["action"]) for r in rows]
        time.sleep(0.1)
