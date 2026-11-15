"""F-010: honest email-link flow. Existing account on sign-up -> one 'you already have an account' email an hour (same neutral screen);
reset for a never-contact address -> explicit answer; a failing never-contact check -> 'try again', logged at ERROR, still nothing sent.
Mail runs on the DEV transport (a local outbox file; nothing leaves the machine). Run on its own."""
import json, os, re, uuid, logging
from pathlib import Path
import pytest
from fastapi.testclient import TestClient

PW = "f010-test-password-1"
TOKEN_RX = re.compile(r"\b(SU|PR)-[A-Za-z0-9_-]{20,}")   # no trailing \b: a url-safe token can end in "-" (the old \b dropped it, verify then said 403)


@pytest.fixture(scope="module")
def env():
    os.environ["OPERATOR_SIGNUP_MAIL"] = "dev"
    os.environ.pop("OPERATOR_ENV", None); os.environ.pop("OPERATOR_COOKIE_SECURE", None)
    from operator_ai import db
    db.DEMO_DB = Path(db.DB).with_name("demo_f010.db")
    from operator_ai.app import app
    boot = TestClient(app); boot.__enter__()
    yield {"app": app}
    os.environ.pop("OPERATOR_SIGNUP_MAIL", None)


def _c(env):
    from operator_ai import buyer; buyer._RL.clear()
    c = TestClient(env["app"]); c.__enter__(); return c


def _outbox(email, kind):
    from operator_ai import signup_mail
    p = signup_mail.outbox_path()
    rows = [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()] if p.exists() else []
    return [x for x in rows if x["to"] == email and x["kind"] == kind]


def _start(env, email):
    return _c(env).post("/api/signup/start", json={"email": email, "display": "Test Person", "accept_terms": True})


def _member(env):
    email = f"f010-{uuid.uuid4().hex[:8]}@example.com"
    assert _start(env, email).status_code == 200
    tok = TOKEN_RX.search(_outbox(email, "signup")[-1]["token_or_link"]).group(0)
    v = _c(env).post("/api/signup/verify", json={"token": tok, "password": PW}); assert v.status_code == 200, v.text
    return email


def test_existing_account_gets_one_sign_in_email_an_hour_and_the_same_screen(env):
    email = _member(env)
    fresh = _start(env, f"f010-new-{uuid.uuid4().hex[:8]}@example.com").json()
    r1 = _start(env, email); assert r1.status_code == 200
    assert r1.json()["message"] == fresh["message"] and r1.json()["ok"] is True          # no account enumeration
    mails = _outbox(email, "exists")
    assert len(mails) == 1 and mails[0]["subject"] == "You already have an MBang AI account"
    assert "#/signin" in mails[0]["token_or_link"] and not TOKEN_RX.search(mails[0]["token_or_link"])   # no token in it
    assert _start(env, email).status_code == 200 and len(_outbox(email, "exists")) == 1   # second try inside the hour: no second email


def test_reset_for_a_never_contact_address_says_so(env, monkeypatch):
    from operator_ai import action_safety
    monkeypatch.setattr(action_safety, "never_contact", lambda e: True)
    j = _c(env).post("/api/auth/reset/start", json={"email": "blocked-person@example.com"}).json()
    assert j["ok"] is False and j["blocked"] is True and "can't receive email from us" in j["message"]
    assert not _outbox("blocked-person@example.com", "reset")


def test_a_failing_block_check_asks_to_retry_and_logs_error(env, monkeypatch, caplog):
    from operator_ai import action_safety
    def boom(e): raise RuntimeError("list unavailable")
    monkeypatch.setattr(action_safety, "never_contact", boom)
    email = f"f010-retry-{uuid.uuid4().hex[:8]}@example.com"
    with caplog.at_level(logging.ERROR, logger="operator_ai.signup"):
        j = _start(env, email).json()
    assert j["ok"] is False and j.get("retry") is True and "Try again in a minute" in j["message"] and not j.get("blocked")
    assert any("signup_block_check_failed" in r.getMessage() for r in caplog.records)
    assert not _outbox(email, "signup")                                                    # still fail-closed: nothing sent
    r = _c(env).post("/api/auth/reset/start", json={"email": email}).json()
    assert r["ok"] is False and r.get("retry") is True


def test_exists_mail_compose_is_plain_and_branded():
    from operator_ai import signup_mail
    m = signup_mail.compose("exists", "https://app.example.invalid/#/signin")
    assert m["from_name"] == "MBang AI" and "already has one" in m["text"] and "Sign in" in m["html"]
