"""Email executor: SendGrid / Gmail / SMTP shapes against fakes, footer + unsubscribe, sequences via the scheduler tick."""
import base64, json, time, pytest
from operator_ai import tenancy, exec_hub as hub, db
from operator_ai.areas import email_send as EM
from tests.exec_fakes import net, tenant, OWNER, COACH, Resp  # noqa: F401

BASE = {"from_email": "hello@acme.example", "from_name": "Acme", "postal_address": "1 High St, Leeds LS1 1AA"}
SG = {**BASE, "provider": "sendgrid", "sendgrid_api_key": "SG.secret"}
GMAIL = {**BASE, "provider": "gmail", "client_id": "cid", "client_secret": "csec", "refresh_token": "rtok-secret"}
SMTPC = {**BASE, "provider": "smtp", "smtp_host": "smtp.acme.example", "smtp_port": "587", "smtp_user": "hello@acme.example", "smtp_password": "pw-secret"}
MAIL = {"to": ["sam@example.com", "jo@example.org"], "subject": "Quick question", "body": "Hi,\n\nAre you free to chat next week?\n\nAcme"}

def test_practice_default_gated_and_offline(net):
    t = tenant()
    with tenancy.use(t):
        a = hub.propose("email_send", "send", MAIL, OWNER)
        assert a["status"] == "awaiting" and a["mode"] == "practice" and "2 recipient" in a["summary"]["text"]
        assert db.q("SELECT * FROM queue WHERE kind='ex-email_send'", one=True)
        d = hub.decide(a["id"], "approved", OWNER); assert d["status"] == "done" and d["result"]["sent"] == 2
    assert net.calls == []

def test_sendgrid_live_shape_one_per_recipient_footer(net):
    net.on("POST", "/v3/mail/send", Resp(202, None)); t = tenant("email_send", SG, live=True)
    with tenancy.use(t): d = hub.decide(hub.propose("email_send", "send", MAIL, OWNER)["id"], "approved", OWNER)
    assert d["status"] == "done", d
    assert [c["url"] for c in net.calls] == ["https://api.sendgrid.com/v3/mail/send"] * 2
    j = net.calls[0]["json"]; assert net.calls[0]["headers"]["Authorization"] == "Bearer SG.secret"
    assert j["personalizations"] == [{"to": [{"email": "sam@example.com"}]}] and j["from"] == {"email": "hello@acme.example", "name": "Acme"}
    body = j["content"][0]["value"]
    assert "Written with an AI assistant" in body and "1 High St" in body and "unsubscribe" in body
    assert j["headers"]["List-Unsubscribe"] == "<mailto:hello@acme.example?subject=unsubscribe>"
    assert "SG.secret" not in json.dumps(d)

def test_gmail_refresh_then_raw_send(net):
    net.on("POST", "oauth2.googleapis.com/token", {"access_token": "at1"}); net.on("POST", "messages/send", {"id": "m1"})
    t = tenant("email_send", GMAIL, live=True)
    with tenancy.use(t): d = hub.decide(hub.propose("email_send", "send", {**MAIL, "to": ["sam@example.com"]}, OWNER)["id"], "approved", OWNER)
    assert d["status"] == "done" and d["result"]["ids"] == ["m1"]
    assert net.calls[0]["data"]["grant_type"] == "refresh_token" and net.calls[1]["headers"]["Authorization"] == "Bearer at1"
    raw = base64.urlsafe_b64decode(net.calls[1]["json"]["raw"]).decode()
    assert "To: sam@example.com" in raw and "Subject: Quick question" in raw and "List-Unsubscribe" in raw and "AI assistant" in raw
    assert "rtok-secret" not in json.dumps(d)

class FakeSMTP:
    sent, logins = [], []
    def __init__(self, host, port, timeout=None): self.host = host
    def starttls(self): pass
    def login(self, u, p): FakeSMTP.logins.append(u)
    def send_message(self, m): FakeSMTP.sent.append(m)
    def quit(self): pass

def test_smtp_send(net, monkeypatch):
    monkeypatch.setattr(EM, "SMTP", FakeSMTP); FakeSMTP.sent = []; t = tenant("email_send", SMTPC, live=True)
    with tenancy.use(t): d = hub.decide(hub.propose("email_send", "send", MAIL, OWNER)["id"], "approved", OWNER)
    assert d["status"] == "done" and len(FakeSMTP.sent) == 2 and FakeSMTP.sent[1]["To"] == "jo@example.org"
    assert d["calls"][0] == {"method": "SMTP", "url": "smtp://smtp.acme.example:587"} and "pw-secret" not in json.dumps(d)

def test_validation_and_spam_wording():
    assert EM.validate({"to": ["nope"], "subject": "", "body": "x"})
    assert any("guarantees" in e for e in EM.validate({**MAIL, "body": "Guaranteed results, act now"}))
    assert any("At most" in e for e in EM.validate({**MAIL, "to": [f"a{i}@x.com" for i in range(51)]}))

def test_sendgrid_auth_error_and_suppression(net):
    net.on("POST", "/v3/mail/send", Resp(401, {"errors": [{"message": "bad key"}]})); t = tenant("email_send", SG, live=True)
    with tenancy.use(t):
        d = hub.decide(hub.propose("email_send", "send", MAIL, OWNER)["id"], "approved", OWNER)
        assert d["status"] == "failed" and d["error"]["kind"] == "auth"
        assert hub.propose("email_send", "suppress", {"emails": ["sam@example.com"]}, OWNER)["status"] == "done"   # ungated
        net.routes.clear(); net.on("POST", "/v3/mail/send", Resp(202, None)); net.on("GET", "/v3/scopes", {"scopes": ["mail.send"]}); n0 = len(net.calls)
        d = hub.decide(hub.propose("email_send", "send", {**MAIL, "subject": "Another"}, OWNER)["id"], "approved", OWNER)
        # Phase H: after the rejected key, the next job first re-checks the connection (one read); it passes, so exactly one send follows
        assert d["result"]["sent"] == 1 and d["result"]["skipped_unsubscribed"] == 1
        assert [c["method"] for c in net.calls[n0:]] == ["GET", "POST"] and net.calls[n0]["url"].endswith("/v3/scopes")

def test_sequence_one_approval_then_tick(net):
    net.on("POST", "/v3/mail/send", Resp(202, None)); t = tenant("email_send", SG, live=True)
    steps = [{"subject": "Hello", "body": "One", "day": 0}, {"subject": "Following up", "body": "Two", "day": 3}, {"subject": "Last note", "body": "Three", "day": 7}]
    with tenancy.use(t):
        a = hub.propose("email_send", "sequence", {"to": MAIL["to"], "steps": steps}, OWNER); assert a["status"] == "awaiting" and "over 7 days" in a["summary"]["text"]
        d = hub.decide(a["id"], "approved", OWNER); assert d["result"] == {"sent_now": 2, "skipped_unsubscribed": 0, "queued_later": 4, "steps": 3}
        sends = lambda: [c for c in net.calls if c["url"].endswith("/mail/send")]
        assert len(sends()) == 2 and EM.tick(time.time()) == 0
        hub.propose("email_send", "suppress", {"emails": ["jo@example.org"]}, OWNER)
        assert EM.tick(time.time() + 3.1 * 86400) == 1 and sends()[-1]["json"]["subject"] == "Following up"
        hub.set_live("email_send", False, OWNER)
        assert hub.tick(time.time() + 8 * 86400) == 0          # full scheduler tick: live switched off -> stopped, no reply check
        st = {r["status"] for r in db.q("SELECT status FROM ex_email_seq")}; assert st == {"sent", "skipped", "stopped"}

def test_coach_cannot_approve_and_standing(net):
    t = tenant()
    with tenancy.use(t):
        a = hub.propose("email_send", "send", MAIL, COACH)
        with pytest.raises(PermissionError): hub.decide(a["id"], "approved", COACH)
        with pytest.raises(PermissionError): hub.set_standing("email_send", True, OWNER, daily_cap=5)   # locked: sends always wait
        assert hub.propose("email_send", "send", {**MAIL, "subject": "Standing"}, OWNER)["status"] == "awaiting"

def test_chat_routes_and_practice_send():
    from operator_ai import agent_plus as AP, agent_exec as X
    from tests.test_agent_exec import T
    tool = lambda s: AP.fast_plan(s, 1, OWNER)[0]["calls"][0]["tool"]
    assert tool("send an email to sam@example.com about next week") == "email_send"
    assert tool("start a follow-up sequence to sam@example.com and jo@example.org") == "email_sequence"
    assert tool("never email sam@example.com again") == "email_unsubscribe"
    t = tenant()
    with tenancy.use(t):
        tt = T("send an email to sam@example.com about next week"); X.TOOLS["email_send"](tt, 1, {}, OWNER)
        a = tt.cards("ex_action")[0]["action"]; assert a["status"] == "awaiting" and a["payload"]["to"] == ["sam@example.com"] and "PRACTICE" in tt.said[-1]
        ts = T("start a follow-up sequence to sam@example.com"); X.TOOLS["email_sequence"](ts, 1, {}, OWNER)
        assert len(ts.cards("ex_action")[0]["action"]["payload"]["steps"]) == 3

def test_sendgrid_suppressions_pulled_into_do_not_email(net):
    net.on("GET", "/suppression/bounces", [{"email": "Bad@Example.com"}]); net.on("GET", "/suppression/unsubscribes", [{"email": "jo@example.org"}])
    net.on("GET", "/suppression/spam_reports", []); net.on("GET", "/suppression/blocks", [])
    t = tenant("email_send", SG, live=True)
    with tenancy.use(t):
        d = hub.propose("email_send", "replies", {}, OWNER); assert d["status"] == "done"
        assert {x["email"]: x["why"] for x in d["result"]["added"]} == {"bad@example.com": "bounced", "jo@example.org": "unsubscribed"}
        assert EM.suppressed() == {"bad@example.com", "jo@example.org"}
    assert all(c["headers"]["Authorization"] == "Bearer SG.secret" and c["params"]["start_time"] > 0 for c in net.calls)

def test_gmail_unsubscribe_reply_and_bounce(net):
    net.on("POST", "oauth2.googleapis.com/token", {"access_token": "at1"}); net.on("POST", "messages/send", {"id": "m1"})
    net.on("GET", "/messages/r1", {"snippet": "Unsubscribe please", "payload": {"headers": [{"name": "From", "value": "Sam <sam@example.com>"}, {"name": "Subject", "value": "Re: Quick question"}]}})
    net.on("GET", "/messages/r2", {"snippet": "Delivery to jo@example.org failed permanently", "payload": {"headers": [{"name": "From", "value": "Mail Delivery Subsystem <mailer-daemon@googlemail.com>"}, {"name": "Subject", "value": "Delivery Status Notification"}]}})
    net.on("GET", "/messages/r3", {"snippet": "Sounds great, Tuesday works", "payload": {"headers": [{"name": "From", "value": "lee@example.com"}, {"name": "Subject", "value": "Re: hi"}]}})
    net.on("GET", "/users/me/messages", {"messages": [{"id": "r1"}, {"id": "r2"}, {"id": "r3"}]})
    t = tenant("email_send", GMAIL, live=True)
    with tenancy.use(t):
        hub.decide(hub.propose("email_send", "send", MAIL, OWNER)["id"], "approved", OWNER)
        d = hub.propose("email_send", "replies", {}, OWNER)
        assert sorted((x["email"], x["why"]) for x in d["result"]["added"]) == [("jo@example.org", "bounced"), ("sam@example.com", "asked to unsubscribe")]

def test_imap_and_hourly_tick(net, monkeypatch):
    import email.message as M
    def mk(frm, subj, body):
        m = M.EmailMessage(); m["From"] = frm; m["Subject"] = subj; m.set_content(body); return m.as_bytes()
    msgs = [mk("sam@example.com", "Re: Quick question", "STOP\n\n> earlier"), mk("lee@example.com", "Re: hi", "yes please")]
    class FakeIMAP:
        def __init__(self, host, port): pass
        def login(self, u, p): pass
        def select(self, box, readonly=False): pass
        def search(self, *a): return "OK", [b"1 2"]
        def fetch(self, i, what): return "OK", [(b"x", msgs[int(i) - 1])]
        def logout(self): pass
    monkeypatch.setattr(EM, "IMAP", FakeIMAP)
    t = tenant("email_send", {**SMTPC, "imap_host": "imap.acme.example"}, live=True)
    with tenancy.use(t):
        assert EM.replies_tick(time.time()) == 1 and EM.suppressed() == {"sam@example.com"}
        assert EM.replies_tick(time.time() + 60) == 0          # hourly
        hub.set_live("email_send", False, OWNER); assert EM.replies_tick(time.time() + 7200) == 0   # only for live senders
