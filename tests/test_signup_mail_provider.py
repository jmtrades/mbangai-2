"""The signup mail provider path, with fake SendGrid and SMTP at the network boundary. CONTROLLED: nothing is sent, and a provider's acceptance here
says nothing about a real sender domain or inbox."""
import json, smtplib, uuid
import httpx, pytest
from operator_ai import signup_mail as SM
from operator_ai.live import net

LINK = "https://app.example.invalid/?token=SU-DEMOTOKEN123456#/verify"


@pytest.fixture
def env(monkeypatch):
    SM.set_provider(None)
    monkeypatch.setenv("OPERATOR_SIGNUP_MAIL", "provider"); monkeypatch.setenv("OPERATOR_SIGNUP_MAIL_FROM", "accounts@example.invalid")
    monkeypatch.setenv("OPERATOR_PUBLIC_URL", "https://mbangai.com")   # F-1: a real provider is never handed a relative link (TestClient is http)
    for k in ("PROVIDER", "SENDGRID_KEY", "SMTP_HOST", "SMTP_PORT", "SMTP_USER", "SMTP_PASSWORD"): monkeypatch.delenv("OPERATOR_SIGNUP_MAIL_" + k, raising=False)
    yield monkeypatch
    net.set_transport(None)


def _sendgrid(monkeypatch, handler):
    monkeypatch.setenv("OPERATOR_SIGNUP_MAIL_PROVIDER", "sendgrid"); monkeypatch.setenv("OPERATOR_SIGNUP_MAIL_SENDGRID_KEY", "SG.DEMO-KEY")
    seen = []
    def h(req):
        seen.append(req); return handler(req)
    net.set_transport(httpx.MockTransport(h)); return seen


def test_missing_settings_send_nothing_and_name_what_is_missing(env):
    with pytest.raises(SM.NotConfigured, match="OPERATOR_SIGNUP_MAIL_PROVIDER"): SM.send("signup", "pat@example.invalid", LINK)
    env.setenv("OPERATOR_SIGNUP_MAIL_PROVIDER", "sendgrid")
    st = SM.provider_status(); assert st["configured"] is False and st["missing"] == ["OPERATOR_SIGNUP_MAIL_SENDGRID_KEY"]
    with pytest.raises(SM.NotConfigured, match="SENDGRID_KEY"): SM.send("signup", "pat@example.invalid", LINK)


def test_sendgrid_acceptance_is_not_delivery_and_the_link_is_not_tracked(env):
    seen = _sendgrid(env, lambda r: httpx.Response(202, headers={"x-message-id": "sg-demo-1"}))
    r = SM.send("signup", "pat@example.invalid", LINK)
    assert r == {"transport": "provider", "provider": "sendgrid", "accepted": True, "delivered": False, "message_id": "sg-demo-1"}
    assert len(seen) == 1 and str(seen[0].url) == "https://api.sendgrid.com/v3/mail/send" and seen[0].headers["authorization"] == "Bearer SG.DEMO-KEY"
    b = json.loads(seen[0].content)
    assert b["personalizations"][0]["to"] == [{"email": "pat@example.invalid"}] and b["from"] == {"email": "accounts@example.invalid", "name": "MBang AI"}
    assert LINK in b["content"][0]["value"] and b["subject"] == "Finish creating your MBang AI account"
    assert b["tracking_settings"]["click_tracking"] == {"enable": False, "enable_text": False} and b["tracking_settings"]["open_tracking"] == {"enable": False}


@pytest.mark.parametrize("status", [400, 401, 403, 429, 500])
def test_a_refusal_is_recorded_as_not_accepted_and_is_not_retried(env, status):
    seen = _sendgrid(env, lambda r: httpx.Response(status, text=f"nope {LINK}"))
    r = SM.send("reset", "pat@example.invalid", LINK)
    assert r["accepted"] is False and r["delivered"] is False and f"HTTP {status}" in r["reason"] and "SU-DEMOTOKEN" not in json.dumps(r)
    assert len(seen) == 1


def test_a_timeout_is_unknown_not_refused_and_is_not_resent(env):
    calls = []
    def boom(req): calls.append(1); raise httpx.ReadTimeout("slow")
    _sendgrid(env, boom)
    r = SM.send("signup", "pat@example.invalid", LINK)
    assert r["accepted"] is None and r["delivered"] is False and "unknown" in r["reason"] and calls == [1]


class FakeSMTP:
    instances = []; refuse = {}; fail = None
    def __init__(self, host, port, timeout=None, **k):
        self.host, self.port, self.tls, self.logged, self.sent = host, port, False, None, []; FakeSMTP.instances.append(self)
    def starttls(self, context=None): self.tls = True
    def login(self, u, p): self.logged = u
    def send_message(self, m):
        if FakeSMTP.fail: raise FakeSMTP.fail
        self.sent.append(m); return FakeSMTP.refuse
    def quit(self): pass


@pytest.fixture
def smtp(env):
    FakeSMTP.instances, FakeSMTP.refuse, FakeSMTP.fail = [], {}, None
    env.setattr(smtplib, "SMTP", FakeSMTP); env.setattr(smtplib, "SMTP_SSL", FakeSMTP)
    env.setenv("OPERATOR_SIGNUP_MAIL_PROVIDER", "smtp"); env.setenv("OPERATOR_SIGNUP_MAIL_SMTP_HOST", "mail.example.invalid")
    env.setenv("OPERATOR_SIGNUP_MAIL_SMTP_USER", "demo-user"); env.setenv("OPERATOR_SIGNUP_MAIL_SMTP_PASSWORD", "demo-password")
    return env


def test_smtp_uses_tls_before_login_and_reports_accepted_only(smtp):
    r = SM.send("signup", "pat@example.invalid", LINK)
    s = FakeSMTP.instances[0]
    assert r["accepted"] is True and r["delivered"] is False and s.tls and s.logged == "demo-user" and s.port == 587
    m = s.sent[0]; assert m["To"] == "pat@example.invalid" and "MBang AI" in m["From"] and LINK in m.get_body(("plain",)).get_content() and LINK.replace("&", "&amp;") in m.get_body(("html",)).get_content()   # master I-1: plain + HTML button


@pytest.mark.parametrize("fail,accepted", [(smtplib.SMTPServerDisconnected("gone"), None), (TimeoutError("slow"), None), (smtplib.SMTPDataError(554, b"no"), False)],
                         ids=["disconnected", "timeout", "refused"])
def test_smtp_failures_stay_truthful(smtp, fail, accepted):
    FakeSMTP.fail = fail
    r = SM.send("signup", "pat@example.invalid", LINK)
    assert r["accepted"] is accepted and r["delivered"] is False


def test_smtp_refused_recipient_is_not_accepted(smtp):
    FakeSMTP.refuse = {"pat@example.invalid": (550, b"no such user")}
    assert SM.send("signup", "pat@example.invalid", LINK)["accepted"] is False


def test_a_registered_provider_still_wins_and_must_answer(env):
    SM.set_provider(lambda *a: {"delivered": True, "note": "fake"})
    try:
        assert SM.send("signup", "pat@example.invalid", LINK)["delivered"] is True
        SM.set_provider(lambda *a: {"nope": 1})
        with pytest.raises(SM.NotConfigured): SM.send("signup", "pat@example.invalid", LINK)
    finally: SM.set_provider(None)


# ------------------------------------------------------------ through the real signup route
def _audit(action):
    from operator_ai import db
    with db.use(db.DB): return db.q("SELECT * FROM audit WHERE action=? ORDER BY id DESC LIMIT 1", (action,), one=True)


def _start(email):
    from fastapi.testclient import TestClient
    from operator_ai.app import app
    from operator_ai import buyer
    buyer._RL.clear()
    with TestClient(app) as c:
        return c.post("/api/signup/start", json={"display": "Pat Example", "email": email, "business": "Pat's Clinic", "accept_terms": True})


def _addr(tag): return f"{tag}.{uuid.uuid4().hex[:10]}@shop.example"


def test_signup_route_sends_through_the_provider_and_keeps_its_answer_neutral(env):
    seen = _sendgrid(env, lambda r: httpx.Response(202, headers={"x-message-id": "sg-route-1"}))
    r = _start(_addr("patroute"))
    assert r.status_code == 200 and "token" not in r.text.lower().replace("dev_token", "") and "sg-route-1" not in r.text
    assert len(seen) == 1 and b"SU-" in seen[0].content
    a = _audit("signup_mail_accepted")
    assert a and "sg-route-1" in a["detail"] and "delivery not known" in a["detail"]
    assert "patroute" not in json.dumps(dict(a)) and "SU-" not in json.dumps(dict(a))


def _mail_state():
    from fastapi.testclient import TestClient
    from operator_ai.app import app
    with TestClient(app) as c: return c.get("/api/signup/mail").json()


@pytest.mark.parametrize("status", [401, 403, "not_configured"])
def test_signup_route_answer_is_the_same_when_the_provider_refuses_and_the_owner_is_told(env, status):
    """Honesty contract (16-17 Nov): a config refusal is 503 MAIL_OFF for EVERY address (no enumeration), the owner is told, the
    link is revoked, nothing claims a message went out, and GET /api/signup/mail says not ready until the circuit closes."""
    from operator_ai import buyer, tenancy
    buyer._MAIL_BROKEN["until"] = 0.0
    notices = []; env.setattr(buyer, "_owner_notice", lambda t, b: notices.append(t))
    try:
        _sendgrid(env, lambda r: httpx.Response(202))
        ok = _start(_addr("patsame")); assert ok.status_code == 200 and _mail_state()["ready"] is True
        if status == "not_configured": env.delenv("OPERATOR_SIGNUP_MAIL_SENDGRID_KEY"); env.setattr(SM, "ready", lambda: True)
        else: _sendgrid(env, lambda r: httpx.Response(status, text="bad key"))
        bad_addr = _addr("patsame")
        bad = _start(bad_addr)
        assert bad.status_code == 503 and bad.json()["detail"] == SM.MAIL_OFF
        assert "sent" not in bad.text.lower().replace("can't send", "")
        assert notices[-1] in ("Sign-up mail is refused by the provider", "Sign-up mail is not configured")
        row = tenancy.reg_exec("SELECT revoked FROM pending_signups WHERE email_lower=? AND kind='signup'", (bad_addr.lower(),), one=True)
        assert row and row["revoked"] == 1
        if status != "not_configured": assert _audit("signup_mail_refused")
        other = _start(_addr("patother"))                    # a different address: same answer while the circuit is open, nothing tried
        assert other.status_code == 503 and other.json() == bad.json()
        st = _mail_state(); assert st["ready"] is False and st["message"] == SM.MAIL_OFF
        buyer._MAIL_BROKEN["until"] = 0.0                     # circuit expires
        if status != "not_configured": _sendgrid(env, lambda r: httpx.Response(202))
        else: env.setenv("OPERATOR_SIGNUP_MAIL_SENDGRID_KEY", "SG.DEMO-KEY")
        assert _mail_state()["ready"] is True
    finally:
        buyer._MAIL_BROKEN["until"] = 0.0


def test_readiness_names_missing_mail_settings_only_by_name(env):
    from operator_ai import readiness
    env.setenv("OPERATOR_SIGNUP_MAIL_PROVIDER", "sendgrid")
    code, body = readiness.ready_report({"disk_free_mb": 9999, "mem_avail_mb": 9999, "job_workers": 1, "role": "leader"}, True, with_scorecard=False)
    assert body["checks"]["signup_mail"] is False and any("OPERATOR_SIGNUP_MAIL_SENDGRID_KEY" in r for r in body["reasons"])
    env.setenv("OPERATOR_SIGNUP_MAIL_SENDGRID_KEY", "SG.DEMO-KEY")
    code, body = readiness.ready_report({"disk_free_mb": 9999, "mem_avail_mb": 9999, "job_workers": 1, "role": "leader"}, True, with_scorecard=False)
    assert body["checks"]["signup_mail"] == "provider" and "SG.DEMO-KEY" not in json.dumps(body, default=str)
