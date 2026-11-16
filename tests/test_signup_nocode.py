"""P18: invitation-free sign-up (email -> single-use link -> password), reset by email link, sessions and revocation.
Mail boundary runs on the DEV transport (a local outbox file; nothing leaves the machine). Run on its own."""
import json, os, re, threading, time, pytest
from pathlib import Path
from fastapi.testclient import TestClient

PW = "nocode-test-password-1"
TOKEN_RX = re.compile(r"\b(SU|PR)-[A-Za-z0-9_-]{20,}")   # no trailing \b: a url-safe token can end in "-" (the old \b dropped it, verify then said 403)

@pytest.fixture(scope="module")
def env():
    os.environ["OPERATOR_SIGNUP_MAIL"] = "dev"
    os.environ.pop("OPERATOR_ENV", None); os.environ.pop("OPERATOR_COOKIE_SECURE", None)
    from operator_ai import db
    db.DEMO_DB = Path(db.DB).with_name("demo_nocode.db")
    from operator_ai.app import app
    from operator_ai import auth
    boot = TestClient(app); boot.__enter__()
    with db.use(db.DB):
        auth.create_user("owner-nocode", "owner", "Owner", pw="owner-nocode-pw-1", demo=False)
        auth.create_user("boss@owner.example", "owner", "Owner by email", pw="owner-nocode-pw-2", demo=False)   # an owner login that IS an email
    owner = TestClient(app); owner.__enter__()
    assert owner.post("/api/auth/login", json={"username": "owner-nocode", "password": "owner-nocode-pw-1"}).status_code == 200
    yield {"app": app, "owner": owner}
    os.environ.pop("OPERATOR_SIGNUP_MAIL", None)

def _c(env):
    from operator_ai import buyer; buyer._RL.clear()
    c = TestClient(env["app"]); c.__enter__(); return c

def _outbox():
    from operator_ai import signup_mail
    p = signup_mail.outbox_path()
    return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()] if p.exists() else []

def _start(env, email, display="Test Person", **kw):
    c = _c(env)
    r = c.post("/api/signup/start", json={"email": email, "display": display, "accept_terms": True, **kw})
    return c, r

def _token_from_outbox(email, kind="signup"):
    rows = [x for x in _outbox() if x["to"] == email and x["kind"] == kind]
    assert rows, f"no {kind} mail for {email} in the dev outbox"
    m = TOKEN_RX.search(rows[-1]["token_or_link"]); assert m; return m.group(0)

def _tenants():
    from operator_ai import tenancy
    return {t["id"] for t in tenancy.all_tenants()}

def _signup(env, email, display="Test Person"):
    _, r = _start(env, email, display); assert r.status_code == 200, r.text
    tok = _token_from_outbox(email)
    c = _c(env); v = c.post("/api/signup/verify", json={"token": tok, "password": PW}); assert v.status_code == 200, v.text
    return c, v.json(), tok

# ---------------------------------------------------------------- the happy path and the neutral answers
def test_start_then_verify_creates_one_workspace_and_signs_in(env):
    n0 = len(_outbox()); before = _tenants()
    c, r = _start(env, "ana@shop.example", "Ana Lee")
    assert r.status_code == 200, r.text
    j = r.json(); assert "sent a link" in j["message"] and j["expires_minutes"] == 60
    assert _tenants() == before                                   # nothing is created before the link is used
    assert j.get("dev_only") is True and j["dev_token"].startswith("SU-")   # labelled dev echo (dev transport, not production)
    ob = _outbox(); assert len(ob) == n0 + 1 and ob[-1]["label"].startswith("DEV ONLY") and ob[-1]["to"] == "ana@shop.example"
    tok = _token_from_outbox("ana@shop.example"); assert tok == j["dev_token"]
    # the registry holds only the hash
    from operator_ai import tenancy
    row = tenancy.reg_exec("SELECT * FROM pending_signups WHERE email_lower='ana@shop.example'", one=True)
    assert row and row["token_hash"] != tok and tok not in json.dumps(row) and row["consumed_at"] is None
    v = c.post("/api/signup/verify", json={"token": tok, "password": PW})
    assert v.status_code == 200, v.text
    jv = v.json(); assert jv["verified"] and jv["recovery_code"].startswith("RC-") and jv["tenant"]["id"] in _tenants() - before
    me = c.get("/api/me").json(); assert me["user"]["username"] == "ana@shop.example" and me["tenant"]["id"] == jv["tenant"]["id"]
    assert tenancy.reg_exec("SELECT via FROM signups WHERE username='ana@shop.example'", one=True)["via"] == "email"
    assert _c(env).post("/api/auth/login", json={"username": "Ana@Shop.example", "password": PW}).status_code == 200

def test_existing_email_gets_neutral_answer_and_no_token(env):
    n0 = len(_outbox()); before = _tenants()
    _, r = _start(env, "ana@shop.example", "Someone Else")
    assert r.status_code == 200 and "sent a link" in r.json()["message"]
    new = _outbox()[n0:]   # F-010: the address's owner gets ONE "you already have an account" email (no token); no new account
    assert "dev_token" not in r.json() and [x["kind"] for x in new] == ["exists"] and not TOKEN_RX.search(new[0]["token_or_link"]) and _tenants() == before
    # and the invite / community path still refuses a second account with a clear 409 (unchanged behaviour)
    code = env["owner"].post("/api/buyers/community", json={"max_uses": 5}).json()["code"]
    r2 = _c(env).post("/api/signup", json={"invite": code, "display": "X", "email": "ana@shop.example", "password": PW, "accept_terms": True})
    assert r2.status_code == 409

def test_replay_is_403_and_creates_nothing(env):
    c, j, tok = _signup(env, "bea@shop.example")
    before = _tenants()
    r = _c(env).post("/api/signup/verify", json={"token": tok, "password": "another-password-12"})
    assert r.status_code == 403 and _tenants() == before

def test_concurrent_duplicate_verify_creates_exactly_one_tenant(env):
    _, r = _start(env, "cai@shop.example"); tok = _token_from_outbox("cai@shop.example")
    before = _tenants(); results = []
    def go():
        c = TestClient(env["app"]); c.__enter__()
        results.append(c.post("/api/signup/verify", json={"token": tok, "password": PW}).status_code)
    ts = [threading.Thread(target=go) for _ in range(2)]
    for t in ts: t.start()
    for t in ts: t.join(30)
    assert sorted(results) == [200, 403], results
    from operator_ai import tenancy
    assert len(_tenants() - before) == 1
    assert len(tenancy.reg_exec("SELECT * FROM logins WHERE username='cai@shop.example'")) == 1

def test_expired_token_is_403(env):
    _, r = _start(env, "dee@shop.example"); tok = _token_from_outbox("dee@shop.example")
    from operator_ai import tenancy
    tenancy.reg_exec("UPDATE pending_signups SET expires=? WHERE email_lower='dee@shop.example'", (time.time() - 1,), write=True)
    before = _tenants()
    assert _c(env).post("/api/signup/verify", json={"token": tok, "password": PW}).status_code == 403 and _tenants() == before

def test_wrong_shape_is_400(env):
    c = _c(env)
    assert c.post("/api/signup/verify", json={"token": "garbage", "password": PW}).status_code == 400
    assert c.post("/api/signup/verify", json={"token": "", "password": PW}).status_code == 400
    assert c.post("/api/signup/verify", json={"token": "SU-" + "a" * 30, "password": "short"}).status_code == 400
    assert c.post("/api/signup/verify", json={"token": "PR-" + "a" * 30, "password": PW}).status_code == 400   # a reset link on the signup step
    assert c.post("/api/signup/start", json={"email": "not-an-email", "display": "X", "accept_terms": True}).status_code == 400
    assert c.post("/api/signup/start", json={"email": "ok@shop.example", "display": "", "accept_terms": True}).status_code == 400
    assert c.post("/api/signup/start", json={"email": "ok@shop.example", "display": "X", "accept_terms": False}).status_code == 400
    # a too-easy password does not burn the link: the same token works again with a proper one
    _, r = _start(env, "eve@shop.example"); tok = _token_from_outbox("eve@shop.example")
    assert c.post("/api/signup/verify", json={"token": tok, "password": "aaaaaaaaaaaa"}).status_code == 400
    v = c.post("/api/signup/verify", json={"token": tok, "password": PW}); assert v.status_code == 200, v.text

# ---------------------------------------------------------------- the mail boundary never claims delivery
def test_mail_off_and_provider_never_claim_delivery(env, monkeypatch):
    from operator_ai import signup_mail, db
    n0 = len(_outbox())
    monkeypatch.setenv("OPERATOR_SIGNUP_MAIL", "off")
    assert signup_mail.send("signup", "x@shop.example", "SU-x", "") == {"transport": "off", "delivered": False, "reason": "mail not configured"}
    _, r = _start(env, "fay@shop.example")
    # stress test 12 Nov 2026: mail off must say so (503, plain words), never "we've sent a link"; no token is issued
    assert r.status_code == 503 and "isn't set up" in r.json()["detail"] and "sent a link" not in r.text and len(_outbox()) == n0
    with db.use(db.DB):
        assert db.q("SELECT 1 FROM audit WHERE action='mail_not_configured' AND actor='signup_mail'", one=True)   # the owner is told
    from operator_ai import tenancy
    assert not tenancy.reg_exec("SELECT token_hash FROM pending_signups WHERE email_lower='fay@shop.example'", one=True)
    assert _c(env).get("/api/signup/mail").json() == {"ready": False, "message": signup_mail.MAIL_OFF, "google": False}   # F-011: google hidden without a client id
    monkeypatch.setenv("OPERATOR_SIGNUP_MAIL", "provider")
    signup_mail.set_provider(None)
    with pytest.raises(signup_mail.NotConfigured): signup_mail.send("signup", "x@shop.example", "SU-x", "")
    signup_mail.set_provider(lambda *a: {"accepted": True})      # a provider that forgets to say whether it delivered is not trusted
    with pytest.raises(signup_mail.NotConfigured): signup_mail.send("reset", "x@shop.example", "PR-x", "")
    signup_mail.set_provider(None)
    _, r = _start(env, "gus@shop.example")                           # provider chosen but its settings missing: honest 503, no token
    assert r.status_code == 503 and "dev_token" not in r.text
    monkeypatch.setenv("OPERATOR_SIGNUP_MAIL", "bogus")
    assert signup_mail.transport() == "off"

def test_no_token_or_secret_in_response_or_logs_outside_dev(env, monkeypatch):
    from operator_ai import signup_mail, tenancy, db
    monkeypatch.setenv("OPERATOR_ENV", "production")              # dev transport + production -> no echo, no outbox
    assert not signup_mail.dev_tokens_visible()
    n0 = len(_outbox())
    _, r = _start(env, "hal@shop.example")
    assert r.status_code == 503 and not TOKEN_RX.search(r.text) and "dev" not in r.text.lower() and len(_outbox()) == n0   # dev refused in production = no mail
    # nothing stored or logged in clear: the registry row has only a hash; no audit line anywhere carries a token
    rows = tenancy.reg_exec("SELECT * FROM pending_signups")
    assert all(not TOKEN_RX.search(json.dumps(x)) for x in rows)
    with db.use(db.DB): assert not any(TOKEN_RX.search(json.dumps(a)) for a in db.q("SELECT * FROM audit"))
    monkeypatch.delenv("OPERATOR_ENV")
    monkeypatch.setenv("OPERATOR_COOKIE_SECURE", "1")             # hosted (HTTPS) counts as production too
    assert not signup_mail.dev_tokens_visible()

# ---------------------------------------------------------------- collisions, rate limits
def test_owner_recipient_collision_gets_neutral_answer_and_no_token(env):
    n0 = len(_outbox())
    for email in ("boss@owner.example",            # an existing owner login
                  "jmtrades1990@gmail.com",        # box-wide never-contact list
                  "owner@shop.example", "admin@shop.example", "sample@shop.example"):   # reserved prefixes
        _, r = _start(env, email)
        assert r.status_code == 200 and "dev_token" not in r.json(), (email, r.text)
        if email == "jmtrades1990@gmail.com":   # audit LD-01a (14 Nov): a never-contact address is told plainly, never "we've sent"
            assert r.json().get("blocked") and "can't be used" in r.json()["message"], r.text
        else: assert "sent a link" in r.json()["message"], (email, r.text)
    assert len(_outbox()) == n0
    from operator_ai import tenancy
    assert not tenancy.reg_exec("SELECT 1 FROM pending_signups WHERE email_lower IN ('boss@owner.example','jmtrades1990@gmail.com','owner@shop.example')")

def test_rate_limits_per_email_and_per_ip(env):
    from operator_ai import buyer
    # per address: re-requests re-issue (old link dead) up to the cap, then the answer stays neutral with no new link
    toks = []
    for i in range(buyer.EMAIL_REISSUE_MAX):
        _, r = _start(env, "ida@shop.example"); assert r.status_code == 200 and "dev_token" in r.json(); toks.append(r.json()["dev_token"])
    n = len(_outbox())
    _, r = _start(env, "ida@shop.example"); assert r.status_code == 200 and "dev_token" not in r.json() and len(_outbox()) == n
    assert r.json().get("capped") and "newest email" in r.json()["message"] and "sent a" not in r.json()["message"]   # audit LD-01c
    assert len(set(toks)) == len(toks)
    c = _c(env)
    v0 = c.post("/api/signup/verify", json={"token": toks[0], "password": PW}); assert v0.status_code == 400 and "replaced" in v0.text   # superseded link (master I-1)
    assert c.post("/api/signup/verify", json={"token": toks[-1], "password": PW}).status_code == 200  # audit LD-01c: the cap keeps the newest link alive
    # per connection: the public proxy's real-IP header picks the bucket
    buyer._RL.clear(); c = TestClient(env["app"]); c.__enter__()
    lim = int(os.environ.get("OPERATOR_SIGNUP_START_PER_IP_HOUR", "30"))
    for i in range(lim):
        assert c.post("/api/signup/start", json={"email": f"ip{i}@shop.example", "display": "X", "accept_terms": True}, headers={"x-forwarded-for": "203.0.113.50"}).status_code == 200
    assert c.post("/api/signup/start", json={"email": "ipx@shop.example", "display": "X", "accept_terms": True}, headers={"x-forwarded-for": "203.0.113.50"}).status_code == 429
    assert c.post("/api/signup/start", json={"email": "ipy@shop.example", "display": "X", "accept_terms": True}, headers={"x-forwarded-for": "203.0.113.51"}).status_code == 200
    buyer._RL.clear()

# ---------------------------------------------------------------- sessions: logout, reset by email, suspension, revocation, isolation
def test_logout_ends_the_server_side_session(env):
    c, j, _ = _signup(env, "jo@shop.example")
    tok = c.cookies.get("opai_session"); assert tok and tok.startswith(f"T.{j['tenant']['id']}.")
    assert c.get("/api/me").json()["user"]["username"] == "jo@shop.example"
    assert c.post("/api/auth/logout").status_code == 200
    from operator_ai import tenancy, db
    with tenancy.use(tenancy.get(j["tenant"]["id"])): assert not db.q("SELECT 1 FROM sessions WHERE token=?", (db.tok_hash(tok),), one=True)
    x = _c(env); x.cookies.set("opai_session", tok)
    assert not x.get("/api/me").json().get("user")
    assert x.get("/api/tenant/setup").status_code == 401

def test_reset_by_email_link(env):
    c, j, _ = _signup(env, "kim@shop.example")
    n0 = len(_outbox())
    r = _c(env).post("/api/auth/reset/start", json={"email": "Kim@Shop.example"})
    assert r.status_code == 200 and "reset link" in r.json()["message"] and r.json()["dev_token"].startswith("PR-")
    tok = _token_from_outbox("kim@shop.example", "reset"); assert tok == r.json()["dev_token"]
    x = _c(env)
    assert x.post("/api/auth/reset/verify", json={"token": tok, "password": "aaaaaaaaaaaa"}).status_code == 400
    ok = x.post("/api/auth/reset/verify", json={"token": tok, "password": "Reset-by-mail-pw-7"})
    assert ok.status_code == 200 and ok.json()["recovery_code"].startswith("RC-"), ok.text
    assert not c.get("/api/me").json().get("user")                                                 # every old session is gone
    assert x.get("/api/me").json()["user"]["username"] == "kim@shop.example"                          # the resetting browser is signed in
    assert x.post("/api/auth/reset/verify", json={"token": tok, "password": "Reset-by-mail-pw-8"}).status_code == 403   # single use
    assert _c(env).post("/api/auth/login", json={"username": "kim@shop.example", "password": PW}).status_code == 401
    assert _c(env).post("/api/auth/login", json={"username": "kim@shop.example", "password": "Reset-by-mail-pw-7"}).status_code == 200
    # the recovery-code reset still works alongside
    assert _c(env).post("/api/auth/reset", json={"email": "kim@shop.example", "code": ok.json()["recovery_code"], "password": "Recovery-code-pw-9"}).status_code == 200
    # unknown address / the owner's own login: neutral, nothing issued
    n = len(_outbox())
    for e in ("nobody@shop.example", "boss@owner.example"):
        r = _c(env).post("/api/auth/reset/start", json={"email": e}); assert r.status_code == 200 and "dev_token" not in r.json()
    assert len(_outbox()) == n
    assert _c(env).post("/api/auth/reset/start", json={"email": "nope"}).status_code == 400
    assert _c(env).post("/api/auth/reset/verify", json={"token": "SU-" + "a" * 30, "password": PW}).status_code == 400   # a signup link on the reset step

def test_suspended_tenant_is_denied_everywhere(env):
    c, j, _ = _signup(env, "lou@shop.example"); tid = j["tenant"]["id"]
    assert c.get("/api/tenant/setup").status_code == 200
    r = env["owner"].post("/api/buyers/suspend", json={"tid": tid}); assert r.status_code == 200 and r.json()["tenant"]["status"] == "suspended"
    assert c.get("/api/tenant/setup").status_code == 401 and not c.get("/api/me").json().get("user")
    assert _c(env).post("/api/auth/login", json={"username": "lou@shop.example", "password": PW}).status_code == 401
    n = len(_outbox())
    r = _c(env).post("/api/auth/reset/start", json={"email": "lou@shop.example"}); assert r.status_code == 200 and "dev_token" not in r.json() and len(_outbox()) == n
    # resume: signing in works again (sessions were ended, so the old cookie stays dead)
    env["owner"].post("/api/buyers/suspend", json={"tid": tid, "resume": True})
    assert not c.get("/api/me").json().get("user")
    assert _c(env).post("/api/auth/login", json={"username": "lou@shop.example", "password": PW}).status_code == 200

def test_owner_revokes_a_pending_signup(env):
    _, r = _start(env, "max@shop.example"); tok = _token_from_outbox("max@shop.example")
    lst = env["owner"].get("/api/buyers/signups"); assert lst.status_code == 200
    row = next(x for x in lst.json()["signups"] if x["email_lower"] == "max@shop.example"); assert row["state"] == "pending" and "token" not in json.dumps(row).replace("token_hash", "")
    assert not TOKEN_RX.search(lst.text)
    assert env["owner"].post("/api/buyers/signups/revoke", json={"email": "max@shop.example"}).json()["revoked"] == 1
    before = _tenants()
    assert _c(env).post("/api/signup/verify", json={"token": tok, "password": PW}).status_code == 403 and _tenants() == before
    # revoking after the link was used suspends that workspace and ends its sessions
    c, j, _ = _signup(env, "ned@shop.example")
    rv = env["owner"].post("/api/buyers/signups/revoke", json={"email": "ned@shop.example"}).json(); assert rv["suspended"] == [j["tenant"]["id"]]
    assert not c.get("/api/me").json().get("user") and c.get("/api/tenant/setup").status_code == 401
    assert _c(env).post("/api/buyers/signups/revoke", json={"email": "ned@shop.example"}).status_code in (401, 403)   # owner only

def test_cross_tenant_isolation(env):
    a, ja, _ = _signup(env, "ola@shop.example"); b, jb, _ = _signup(env, "pat@shop.example")
    assert ja["tenant"]["id"] != jb["tenant"]["id"]
    assert a.get("/api/me").json()["tenant"]["id"] == ja["tenant"]["id"] and b.get("/api/me").json()["tenant"]["id"] == jb["tenant"]["id"]
    # a's session token re-labelled with b's workspace id is anonymous there
    ta = a.cookies.get("opai_session"); forged = f"T.{jb['tenant']['id']}." + ta.split(".", 2)[2]
    x = _c(env); x.cookies.set("opai_session", forged)
    assert not x.get("/api/me").json().get("user") and x.get("/api/tenant/setup").status_code == 401
    # a's token is not a session in the owner database either
    from operator_ai import db
    with db.use(db.DB): assert not db.q("SELECT 1 FROM sessions WHERE token=?", (db.tok_hash(ta),), one=True)
    # a's password does not open b's account, and b's team cannot see a
    assert _c(env).post("/api/auth/login", json={"username": "pat@shop.example", "password": "wrong-password-xyz"}).status_code == 401
    team = b.get("/api/tenant/team").json(); assert {m["username"] for m in team["members"]} == {"pat@shop.example"}

def test_invite_and_community_paths_still_work(env):
    code = env["owner"].post("/api/buyers/community", json={"max_uses": 5}).json()["code"]
    c = _c(env)
    r = c.post("/api/signup", json={"invite": code, "display": "Quin", "email": "quin@shop.example", "password": PW, "accept_terms": True})
    assert r.status_code == 200 and r.json()["recovery_code"].startswith("RC-"), r.text
    assert c.get("/api/me").json()["user"]["username"] == "quin@shop.example"
    inv = env["owner"].post("/api/buyers/invite", json={"note": "t"}).json()["code"]
    r = _c(env).post("/api/signup", json={"invite": inv, "business": "Rae Co", "display": "Rae", "email": "rae@shop.example", "password": PW, "accept_terms": True})
    assert r.status_code == 200 and r.json()["tenant"]["name"] == "Rae Co"
    assert _c(env).post("/api/signup", json={"invite": inv, "display": "Sal", "email": "sal@shop.example", "password": PW, "accept_terms": True}).status_code == 403   # single use


# ---------------------------------------------------------------- master prompt I-1: resend, replaced link, link shape, HTML button, bounce
def test_resend_replaces_the_old_link_which_then_says_so(env):
    c, r = _start(env, "resend@shop.example", "Rae Send"); assert r.status_code == 200, r.text
    old = _token_from_outbox("resend@shop.example")
    link = [x for x in _outbox() if x["to"] == "resend@shop.example"][-1]["token_or_link"]
    assert link.endswith("?token=" + old) and "#" not in link                  # ?token= only, no hash
    r2 = _c(env).post("/api/signup/resend", json={"email": "resend@shop.example"}); assert r2.status_code == 200, r2.text
    assert "fresh link" in r2.json()["message"]
    new = _token_from_outbox("resend@shop.example"); assert new != old
    v = _c(env).post("/api/signup/verify", json={"token": old, "password": PW})
    assert v.status_code == 400 and "replaced" in v.json()["detail"]
    v = _c(env).post("/api/signup/verify", json={"token": new, "password": PW}); assert v.status_code == 200, v.text


def test_resend_for_an_unknown_address_is_neutral_and_sends_nothing(env):
    n0 = len(_outbox())
    r = _c(env).post("/api/signup/resend", json={"email": "nobody-waiting@shop.example"})
    assert r.status_code == 200 and "fresh link" in r.json()["message"] and len(_outbox()) == n0


def test_mail_has_one_finish_button_and_no_vendor_name():
    from operator_ai import signup_mail
    m = signup_mail.compose("signup", "https://example.invalid/?token=SU-abcdefghijklmnopqrstuvwx")
    assert m["html"].count("Finish creating your account") == 1 and 'href="https://example.invalid/?token=SU-' in m["html"]
    assert "sendgrid" not in (m["html"] + m["text"]).lower() and m["from_name"] == "MBang AI"


def test_a_bounced_address_is_told_plainly(env):
    from operator_ai import signup_mail
    signup_mail.record_events([{"event": "bounce", "email": "bounced@shop.example"}])
    _, r = _start(env, "bounced@shop.example", "Bo Unce")
    assert r.status_code == 200 and r.json()["ok"] is False and "couldn't deliver" in r.json()["message"]
