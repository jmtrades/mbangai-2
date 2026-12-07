"""Launch FINAL security batch: F-013 session tokens hashed at rest, F-102 headers on every 2xx, F-104 security.txt."""
import hashlib, time, pytest
from fastapi.testclient import TestClient
from operator_ai import app as A, auth, db, public_site


@pytest.fixture
def c(): return TestClient(A.app)


def _user(name="f013_user"):
    db.init(); auth.init(); auth.create_user(name, "owner", "F013", pw="correct horse 1", demo=False)
    return db.q("SELECT * FROM users WHERE username=?", (name,), one=True)


def test_no_raw_session_token_at_rest_and_login_logout_work():
    u = _user(); t = auth._session(u)
    stored = [r["token"] for r in db.q("SELECT token FROM sessions WHERE user_id=?", (u["id"],))]
    assert stored and t not in stored and all(s.startswith("s2$") and len(s) == 67 for s in stored)
    assert stored[0] == "s2$" + hashlib.sha256(t.encode()).hexdigest()
    class Rq:
        def __init__(s, tok): s.cookies = {"opai_session": tok}; s.headers = {}
    assert auth.current(Rq(t))["username"] == "f013_user" and db.session_live(t)
    assert auth.current(Rq(stored[0])) is None        # the value in a leaked database is not a sign-in
    t2 = auth._session(u); assert auth.end_other_sessions(u["id"], t) == 1 and auth.current(Rq(t2)) is None and auth.current(Rq(t))
    auth.end_session(t); assert auth.current(Rq(t)) is None


def test_old_raw_rows_are_hashed_in_place_and_stay_signed_in():
    u = _user("f013_old"); raw = "T.demo.rawtoken_from_before_the_deploy"
    db.x("INSERT INTO sessions(token,user_id,created) VALUES(?,?,?)", (raw, u["id"], time.time()))
    auth.init(); auth.init()   # repeatable
    rows = [r["token"] for r in db.q("SELECT token FROM sessions WHERE user_id=?", (u["id"],))]
    assert rows == [db.tok_hash(raw)]
    class Rq: cookies = {"opai_session": raw}; headers = {}
    assert auth.current(Rq())["username"] == "f013_old"


def test_approval_binding_still_recognises_the_sign_in():
    from operator_ai import exec_hub
    u = _user("f013_bind"); t = auth._session(u)
    sh = hashlib.sha256(t.encode()).hexdigest()[:32]
    assert exec_hub._session_live("f013_bind", sh)
    auth.end_session(t); assert not exec_hub._session_live("f013_bind", sh)


@pytest.mark.parametrize("path", ["/api/me", "/health", "/robots.txt", "/.well-known/security.txt", "/", "/pricing", "/no-such-page", "/api/guardrail/check"])
def test_security_headers_on_every_response(c, path):
    r = c.get(path, follow_redirects=False)
    for h in ("content-security-policy", "x-frame-options", "referrer-policy", "permissions-policy", "x-content-type-options"):
        assert r.headers.get(h), (path, r.status_code, h)


def test_security_txt(c):
    r = c.get("/.well-known/security.txt")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/plain")
    assert "Contact: mailto:" in r.text and "Expires: " in r.text and "Canonical: " in r.text
    exp = [l for l in r.text.splitlines() if l.startswith("Expires: ")][0][9:]
    assert time.strptime(exp, "%Y-%m-%dT%H:%M:%S.000Z") > time.gmtime(time.time() + 150 * 86400)
    assert public_site.security_txt(now=1).splitlines()[1] == "Expires: 1970-06-30T00:00:00.000Z"


# ---- F-041: autonomy caps have maximums; standing approval needs the password, the typed word and a 24 h wait ----
def test_autonomy_caps_have_maximums_and_types_are_checked():
    from operator_ai import autonomy, tenancy
    from tests.exec_fakes import tenant, OWNER
    with tenancy.use(tenant()):
        lim = autonomy.limits()
        with pytest.raises(autonomy.OverLimit) as e: autonomy.save({"ad_cap_month": 999999}, OWNER)
        assert "The most you can set on your plan is £" in str(e.value)
        with pytest.raises(autonomy.OverLimit): autonomy.save({"credits_cap": lim["credits_cap"] + 1}, OWNER)
        for bad in ({"ad_cap_month": -1}, {"credits_cap": "lots"}, {"ad_cap_month": float("nan")}, {"ad_cap_month": True}, {"standing": "yes"}, {"channels": "email_send"}):
            with pytest.raises(ValueError): autonomy.save(bad, OWNER)
        c = autonomy.save({"ad_cap_month": lim["ad_cap_month"], "credits_cap": 10}, OWNER)
        assert c["ad_cap_month"] == lim["ad_cap_month"] and c["credits_cap"] == 10 and c["standing"] is False


def test_standing_approval_needs_reauth_then_waits_24h(monkeypatch):
    from operator_ai import autonomy, tenancy, exec_hub as hub
    from tests.exec_fakes import tenant, OWNER
    mail = {"to": ["test-contact@example.com"], "subject": "TEST DELETE ME", "body": "Sandbox only."}
    with tenancy.use(tenant()):
        with pytest.raises(PermissionError): autonomy.save({"standing": True, "channels": ["email_send"]}, OWNER)          # one bare call no longer turns it on
        assert autonomy.get()["standing"] is False
        autonomy.save({"standing": True, "channels": ["email_send"]}, OWNER, verified=True)
        assert autonomy.get()["standing"] and not autonomy.standing_active() and not autonomy.allows("email_send")           # confirmed, still waiting
        assert hub.propose("email_send", "send", mail, OWNER)["status"] == "awaiting"
        with pytest.raises(PermissionError): autonomy.save({"channels": ["email_send", "calendar"]}, OWNER)                 # adding an area needs it again
        autonomy.save({"ad_cap_month": 10}, OWNER)                                                                           # caps alone don't
        real = autonomy.time.time
        monkeypatch.setattr(autonomy.time, "time", lambda: real() + autonomy.COOLDOWN_S + 5)
        assert autonomy.standing_active() and autonomy.allows("email_send")
        autonomy.save({"standing": False}, OWNER); assert not autonomy.allows("email_send")                                  # off is always one call
        t0 = real(); autonomy.kill(OWNER); assert real() - t0 < 1.0 and autonomy.paused()                                    # kill switch within a second


def test_autonomy_route_403_without_password_422_over_limit():
    from fastapi import HTTPException
    from operator_ai import autonomy, tenancy
    from tests.exec_fakes import tenant, OWNER
    with tenancy.use(tenant()):
        db.x("INSERT OR IGNORE INTO users(username,role,display,pw,demo) VALUES('boss','owner','Boss','x$y',0)")
        db.x("UPDATE users SET pw=? WHERE username='boss'", (auth.hashpw("right-password-1"),))
        for body, code in (({"standing": True, "channels": ["email_send"]}, 403),
                           ({"standing": True, "channels": ["email_send"], "password": "wrong", "confirm": "ALLOW EMAIL"}, 403),
                           ({"standing": True, "channels": ["email_send"], "password": "right-password-1", "confirm": "yes"}, 403),
                           ({"ad_cap_month": 999999, "credits_cap": 100000}, 422)):
            with pytest.raises(HTTPException) as e: autonomy.api_save(body, OWNER)
            assert e.value.status_code == code, body
        out = autonomy.api_save({"standing": True, "channels": ["email_send"], "password": "right-password-1", "confirm": "allow email"}, OWNER)
        assert out["standing"] and out["standing_pending"] and out["approval_required"] and "password" not in out and "confirm" not in out
        row = db.q("SELECT detail FROM audit WHERE action='autonomy_setup' ORDER BY id DESC LIMIT 1", one=True)
        assert "reauth=True" in row["detail"] and "right-password" not in row["detail"]


# ---- F-022: a member's coach answer is an allow-list ----
def test_member_coach_run_is_an_allow_list():
    out = {"answer": "Do the thing.", "_run_id": 7, "mode": "rules", "queries": ["thunder dome", "who created Grok AI"], "provenance": "general", "coverage_signal": "weak",
           "covered": "no", "method": {"rule": "x"}, "excluded": [{"note": "n"}], "unsourced_figures": ["40%"], "best_practice": True, "memory": True, "general_advice": True,
           "label": "General advice: not taken from your course materials", "citations": [{"ref": "S1", "title": "Lesson"}], "related": [{"title": "Lesson 2"}, "What should my offer be?"]}
    r = {"id": 7, "agent": "coach", "title": "Coach: q", "status": "done", "started": 1.0, "finished": 2.0, "subject": "m", "llm": ["grok-x"], "trace": [{"step": "search", "queries": ["a"]}],
         "input": {"question": "q", "student": "m", "memory": True, "ai": "off: budget 0"}, "output": out}
    v = A.member_run_view(r)
    assert set(v) == {"id", "agent", "title", "status", "started", "finished", "subject", "input", "output"}
    assert v["output"] == {"answer": "Do the thing.", "_run_id": 7, "mode": "rules", "related": ["What should my offer be?"]} and v["input"] == {"question": "q"}
    import json
    flat = json.dumps(v)
    for k in A.MEMBER_DENY_KEYS: assert f'"{k}"' not in flat, k
    assert "thunder" not in flat and "grok" not in flat.lower() and "General advice" not in flat
    other = {"id": 8, "agent": "webinar_ops", "output": {"title": "T", "method": "x"}}; assert A.member_run_view(other) is other   # only coach answers are narrowed here


# ---- F-014, replaced by v4 B2 (SW-1 / LT-62): 8 fails lock the username everywhere for 15 minutes; reset password still works ----
def test_bad_attempts_from_one_ip_do_not_lock_the_member_out_elsewhere():
    auth._FAILS.clear()
    for _ in range(20): auth.note_failure("198.51.100.20", "Member@Shop.example")
    assert auth.throttled("198.51.100.20", "member@shop.example") > 0     # the hammering device waits
    assert auth.throttled("198.51.100.21", "member@shop.example") == 0    # t985u: one hammering address does not lock the member out elsewhere
    assert auth.throttled("198.51.100.21", "other@shop.example") == 0     # other members are not
    assert "too many sign-in attempts" in auth.LOCKED_MSG.lower() and "reset your password" in auth.LOCKED_MSG   # v4 B2: per account too
    for i in range(auth.FAIL_HARD_USER): auth.note_failure(f"203.0.113.{i % 250}", "spread@shop.example")   # t985u: the hard per-account ceiling
    assert auth.throttled("192.0.2.99", "spread@shop.example") > 0        # guessing spread over many addresses is still slowed
    auth._FAILS.clear()
