"""Owner sign-up alert (8 Dec 2026): every new member sign-up, by email link or by Google, sends exactly ONE notification email, to
the owner account (jmtrades1990@gmail.com) and to no other address. It carries the member's name and email, the sign-up method, the
plan and the UK time.

Nothing leaves the machine: the mail provider's sender (signup_mail._send_sendgrid) is replaced by a recorder, and Google's token
endpoint is the same fake test_f011_google_signin uses. The recorder sees EVERY message the app hands to the mail provider, so the
test can say both "one alert" and "nothing to anyone else"."""
import base64, hashlib, json, os, re, threading, time, uuid
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient

OWNER = "jmtrades1990@gmail.com"
CID = "alert-test-client-id.apps.googleusercontent.com"
PW = "alert-test-password-1"
TOKEN_RX = re.compile(r"\b(SU)-[A-Za-z0-9_-]{20,}")
ENV = {"OPERATOR_SIGNUP_MAIL": "provider", "OPERATOR_SIGNUP_MAIL_PROVIDER": "sendgrid", "OPERATOR_SIGNUP_MAIL_FROM": "hello@mbangai.test",
       "OPERATOR_SIGNUP_MAIL_SENDGRID_KEY": "SG.test-not-a-real-key", "OPERATOR_PUBLIC_URL": "https://mbangai.test",
       "OPERATOR_GOOGLE_CLIENT_ID": CID, "OPERATOR_GOOGLE_CLIENT_SECRET": "test-secret-not-real"}


@pytest.fixture(scope="module")
def app():
    old = {k: os.environ.get(k) for k in ENV}
    os.environ.update(ENV)
    os.environ.pop("OPERATOR_ENV", None); os.environ.pop("OPERATOR_COOKIE_SECURE", None)
    from operator_ai import db, auth
    auth.COOKIE_SECURE = False
    db.DEMO_DB = Path(db.DB).with_name("demo_owner_alert.db")
    from operator_ai.app import app as _app
    boot = TestClient(_app); boot.__enter__()
    yield _app
    for k, v in old.items():
        if v is None: os.environ.pop(k, None)
        else: os.environ[k] = v


@pytest.fixture
def mail(app, monkeypatch):
    """Every message handed to the mail provider, as (to, msg). The alert's own thread runs inline so the count is exact."""
    from operator_ai import signup_mail, owner_signup_alert as A, buyer
    sent = []
    def fake(to, msg):
        sent.append({"to": to, **msg}); return {"provider": "sendgrid", "accepted": True, "delivered": False, "message_id": f"m-{len(sent)}"}
    monkeypatch.setattr(signup_mail, "_send_sendgrid", fake)
    monkeypatch.setattr(signup_mail, "_send_smtp", fake)
    monkeypatch.setattr(A, "_spawn", lambda fn: fn())
    monkeypatch.setattr(buyer, "_MAIL_BROKEN", {"until": 0.0})
    return sent


def _client(app):
    from operator_ai import buyer; buyer._RL.clear()
    c = TestClient(app, follow_redirects=False); c.__enter__(); return c

def _alerts(sent): return [m for m in sent if m["subject"].startswith("New ") and "member" in m["subject"]]
def _email(tag): return f"{tag}-{uuid.uuid4().hex[:8]}@shop.example"


def _email_signup(app, sent, email, name):
    c = _client(app)
    r = c.post("/api/signup/start", json={"email": email, "display": name, "accept_terms": True})
    assert r.status_code == 200, r.text
    links = [m for m in sent if m["to"] == email and "Finish creating" in m["subject"]]
    assert links, [(m["to"], m["subject"]) for m in sent]
    tok = TOKEN_RX.search(links[-1]["text"]).group(0)
    v = c.post("/api/signup/verify", json={"token": tok, "password": PW})
    assert v.status_code == 200, v.text
    return c, tok, v.json()


def test_email_link_signup_sends_exactly_one_alert_to_the_owner_only(app, mail):
    email = _email("ana")
    c, tok, j = _email_signup(app, mail, email, "Ana Lee")
    alerts = _alerts(mail)
    assert len(alerts) == 1, [(m["to"], m["subject"]) for m in mail]            # exactly one
    a = alerts[0]
    assert a["to"] == OWNER                                                     # to that address
    assert {m["to"] for m in mail} == {email, OWNER}                            # and only that address (plus the member's own link)
    assert [m["to"] for m in mail].count(OWNER) == 1
    t = a["text"]
    assert "Name: Ana Lee" in t and f"Email: {email}" in t and "Sign-up method: Email link" in t, t
    assert re.search(r"^Plan: \S.+$", t, re.M), t
    assert re.search(r"^Time: (Mon|Tue|Wed|Thu|Fri|Sat|Sun) \d{2} [A-Z][a-z]{2} \d{4} \d{2}:\d{2} UK time$", t, re.M), t
    assert f"Workspace: {j['tenant']['id']}" in t
    assert tok not in json.dumps(alerts) and PW not in json.dumps(alerts) and "http" not in t   # no link, token or password in the alert
    # the same link again (replay) is refused and sends nothing more
    assert c.post("/api/signup/verify", json={"token": tok, "password": PW}).status_code == 403
    assert len(_alerts(mail)) == 1 and [m["to"] for m in mail].count(OWNER) == 1
    from operator_ai import owner_signup_alert as A
    row = A.sent_for(email); assert row and row["state"] == "accepted", row


def _jwt(claims):
    enc = lambda d: base64.urlsafe_b64encode(json.dumps(d).encode()).rstrip(b"=").decode()
    return f"{enc({'alg': 'RS256'})}.{enc(claims)}.sig"

@pytest.fixture
def google(monkeypatch):
    import httpx
    st = {}
    class R:
        def __init__(self, code, j): self.status_code, self._j = code, j
        def json(self): return self._j
    def post(url, data=None, **k):
        from operator_ai import google_signin as G
        assert url == G.TOKEN_URL, url
        ch = base64.urlsafe_b64encode(hashlib.sha256(data["code_verifier"].encode()).digest()).rstrip(b"=").decode()
        if ch != st["challenge"]: return R(400, {"error": "invalid_grant"})
        return R(200, {"id_token": _jwt({"iss": "https://accounts.google.com", "aud": CID, "exp": time.time() + 600, "nonce": st["nonce"], "sub": st["sub"],
                                         "email": st["email"], "email_verified": True, "name": st["name"]}), "access_token": "x"})
    monkeypatch.setattr(httpx, "post", post)
    return st

def _google(app, google, email, name, intent="signup"):
    c = _client(app)
    r = c.get(f"/api/auth/google/start?intent={intent}"); assert r.status_code == 302, r.text
    q = {k: v[0] for k, v in parse_qs(urlparse(r.headers["location"]).query).items()}
    google.update(email=email, name=name, sub="g-" + uuid.uuid4().hex[:10], challenge=q["code_challenge"], nonce=q["nonce"])
    cb = c.get(f"/api/auth/google/callback?code=fake-code&state={q['state']}"); assert cb.status_code == 302, cb.text
    return c, cb.headers["location"]


def test_google_signup_sends_exactly_one_alert_to_the_owner_only(app, mail, google):
    email = _email("gee")
    c, loc = _google(app, google, email, "Gee Tester")
    assert loc == "/" and c.get("/api/me").json()["user"]["username"] == email
    assert len(mail) == 1, [(m["to"], m["subject"]) for m in mail]              # the alert is the ONLY mail a Google sign-up sends
    a = mail[0]
    assert a["to"] == OWNER and {m["to"] for m in mail} == {OWNER}
    t = a["text"]
    assert "Name: Gee Tester" in t and f"Email: {email}" in t and "Sign-up method: Google" in t and "UK time" in t and re.search(r"^Plan: \S", t, re.M), t
    # signing in again with the same Google account is not a new member: no second alert
    c2 = _client(app); r = c2.get("/api/auth/google/start?intent=signin")
    q = {k: v[0] for k, v in parse_qs(urlparse(r.headers["location"]).query).items()}
    google.update(challenge=q["code_challenge"], nonce=q["nonce"])
    assert c2.get(f"/api/auth/google/callback?code=fake-code&state={q['state']}").headers["location"] == "/"
    assert len(mail) == 1


def test_a_member_supplied_name_can_never_add_a_recipient_or_a_header(app, mail):
    email = _email("eve")
    _email_signup(app, mail, email, "Eve\r\nBcc: someone.else@evil.example\nTo: third@evil.example")
    alerts = _alerts(mail)
    assert len(alerts) == 1 and alerts[0]["to"] == OWNER
    assert "\n" not in alerts[0]["subject"] and "\r" not in alerts[0]["subject"]
    assert {m["to"] for m in mail} == {email, OWNER}


def test_one_alert_per_member_even_when_asked_twice_or_at_once(app, mail):
    from operator_ai import owner_signup_alert as A
    who = _email("twice")
    out = []
    ts = [threading.Thread(target=lambda: out.append(A.notify(who, "Twice Asked", "email", "t-x"))) for _ in range(8)]
    [t.start() for t in ts]; [t.join() for t in ts]
    out.append(A.notify(who.upper(), "Twice Asked", "google", "t-x"))          # same member, different case: still the same one
    assert sum(1 for o in out if o.get("sent")) == 1, out
    assert len(mail) == 1 and mail[0]["to"] == OWNER
    assert all(o.get("to", OWNER) == OWNER for o in out)


def test_mail_off_sends_nothing_and_dev_writes_only_a_local_line(app, mail, monkeypatch):
    from operator_ai import owner_signup_alert as A
    monkeypatch.setenv("OPERATOR_SIGNUP_MAIL", "off")
    r = A.notify(_email("off"), "Off Person", "email", "t-off")
    assert r["sent"] is False and r["state"] == "mail_off" and mail == []
    monkeypatch.setenv("OPERATOR_SIGNUP_MAIL", "dev")
    p = A._outbox(); n0 = len(p.read_text(encoding="utf-8").splitlines()) if p.exists() else 0
    who = _email("dev")
    r = A.notify(who, "Dev Person", "google", "t-dev")
    assert r["sent"] is False and r["state"] == "dev_outbox" and mail == []
    lines = [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines()]
    assert len(lines) == n0 + 1 and lines[-1]["to"] == OWNER and lines[-1]["label"].startswith("DEV ONLY") and f"Email: {who}" in lines[-1]["text"]
    from operator_ai import signup_mail
    sm = signup_mail.outbox_path()      # the sign-up link outbox other tests count is untouched
    assert not sm.exists() or who not in sm.read_text(encoding="utf-8")


def test_message_has_the_five_facts_and_real_uk_time():
    from operator_ai import owner_signup_alert as A
    winter = A.compose("Sam Winter", "sam@shop.example", "google", "Membership, monthly", at=1796764440)    # 2026-12-08 21:14 UTC = 21:14 GMT
    assert "Time: Tue 08 Dec 2026 21:14 UK time" in winter["text"], winter["text"]
    summer = A.compose("Sam Summer", "sam@shop.example", "email", "Membership, yearly", at=1782907200)     # 2026-07-01 12:00 UTC = 13:00 BST
    assert "Time: Wed 01 Jul 2026 13:00 UK time" in summer["text"], summer["text"]
    for m, method, plan in ((winter, "Google", "Membership, monthly"), (summer, "Email link", "Membership, yearly")):
        assert f"Sign-up method: {method}" in m["text"] and f"Plan: {plan}" in m["text"] and "Email: sam@shop.example" in m["text"] and "Name: Sam" in m["text"]
        assert m["from_name"] == "MBang AI" and m["subject"].startswith("New MBang AI member: Sam")


def test_the_recipient_is_fixed_in_code():
    from operator_ai import owner_signup_alert as A
    src = Path(A.__file__).read_text(encoding="utf-8")
    assert A.OWNER_ALERT_TO == OWNER
    assert "os.environ" not in src and "getenv" not in src                   # no setting can change or add a recipient
    assert src.count("_transport(") == 1 and "_transport(OWNER_ALERT_TO, msg)" in src   # one send call, and its recipient is the constant
    buyer_src = (Path(A.__file__).parent / "buyer.py").read_text(encoding="utf-8")
    assert buyer_src.count("owner_signup_alert.notify(") == 1 and "def _provision_member" in buyer_src
