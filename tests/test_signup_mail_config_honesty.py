"""CLAUDE_NEXT_PROMPT item 3: when the mail provider refuses because of OUR settings (SendGrid 401/403, SMTP login refused,
NotConfigured), the visitor never sees "we've sent a link". They get the MAIL_OFF answer (503), the same for a new address, an
existing member and a reset, the link is revoked and the owner is told. A fake provider only; nothing leaves the machine."""
import os, uuid
from pathlib import Path
import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def env():
    os.environ["OPERATOR_SIGNUP_MAIL"] = "dev"
    os.environ.pop("OPERATOR_ENV", None); os.environ.pop("OPERATOR_COOKIE_SECURE", None)
    from operator_ai import db
    db.DEMO_DB = Path(db.DB).with_name("demo_mailcfg.db")
    from operator_ai.app import app
    boot = TestClient(app); boot.__enter__()
    yield app
    os.environ.pop("OPERATOR_SIGNUP_MAIL", None)


def _c(app):
    from operator_ai import buyer; buyer._RL.clear()
    c = TestClient(app); c.__enter__(); return c


def _mail(): return f"cfg-{uuid.uuid4().hex[:8]}@shop.example"


@pytest.fixture
def provider(monkeypatch):
    from operator_ai import signup_mail as SM, buyer
    st = {"sent": [], "answer": None}
    def fn(kind, to, link, hint=""):
        st["sent"].append((kind, to))
        a = st["answer"]
        if a == "notconfigured": raise SM.NotConfigured("key missing; nothing was sent")
        if a == "ok": return {"provider": "fake", "accepted": True, "delivered": False, "message_id": "m1"}
        return SM._not_accepted("fake", "the provider refused the message (HTTP 401)", config=True)
    monkeypatch.setattr(SM, "transport", lambda: "provider")
    monkeypatch.setattr(SM, "ready", lambda: True)
    monkeypatch.setitem(SM._PROVIDER, "fn", fn)
    told = []
    monkeypatch.setattr(buyer, "_owner_notice", lambda t, b="": told.append(t))
    buyer._MAIL_BROKEN["until"] = 0
    st["told"] = told
    yield st
    buyer._MAIL_BROKEN["until"] = 0


@pytest.mark.parametrize("answer", ["refused", "notconfigured"])
def test_config_refusal_is_mail_off_not_we_sent(env, provider, answer):
    from operator_ai import signup_mail as SM, tenancy
    provider["answer"] = answer
    em = _mail()
    r = _c(env).post("/api/signup/start", json={"email": em, "display": "Test Person", "accept_terms": True})
    assert r.status_code == 503 and r.json()["detail"] == SM.MAIL_OFF and "sent" not in r.json()["detail"].lower().replace("can't send", "")
    assert provider["told"] and len(provider["sent"]) == 1
    row = tenancy.reg_exec("SELECT revoked FROM pending_signups WHERE email_lower=? AND kind='signup'", (em,), one=True)
    assert row and row["revoked"] == 1                          # the link that never went out can't be used


def test_every_address_then_gets_the_same_answer(env, provider):
    from operator_ai import signup_mail as SM
    provider["answer"] = "refused"
    c = _c(env)
    first = c.post("/api/signup/start", json={"email": _mail(), "display": "A", "accept_terms": True})
    n = len(provider["sent"])
    again = [c.post("/api/signup/start", json={"email": _mail(), "display": "B", "accept_terms": True}),
             c.post("/api/auth/reset/start", json={"email": _mail()}),
             c.post("/api/signup/resend", json={"email": _mail()})]
    for r in [first, *again]:
        assert r.status_code == 503 and r.json()["detail"] == SM.MAIL_OFF
    assert len(provider["sent"]) == n                           # no further attempts while it's known broken


def test_existing_member_gets_the_same_answer_as_a_new_address(env, provider, monkeypatch):
    from operator_ai import signup_mail as SM, buyer
    provider["answer"] = "refused"
    monkeypatch.setattr(buyer, "_email_can_start", lambda e, k: False)
    monkeypatch.setattr(buyer, "_existing_member", lambda e: True)
    r = _c(env).post("/api/signup/start", json={"email": _mail(), "display": "Old Member", "accept_terms": True})
    assert r.status_code == 503 and r.json()["detail"] == SM.MAIL_OFF and provider["sent"][-1][0] == "exists"


def test_a_working_provider_still_says_the_neutral_sent_line(env, provider):
    provider["answer"] = "ok"
    r = _c(env).post("/api/signup/start", json={"email": _mail(), "display": "Test Person", "accept_terms": True})
    assert r.status_code == 200 and "sent a link" in r.json()["message"] and not provider["told"]


def test_sendgrid_and_smtp_mark_settings_refusals():
    from operator_ai import signup_mail as SM
    assert SM._not_accepted("sendgrid", "x", config=True)["config"] is True
    assert "config" not in SM._not_accepted("sendgrid", "x")
