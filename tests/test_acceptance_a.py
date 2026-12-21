"""Controlled equivalents of acceptance Scenarios 1, 2, 4, 5 and 6 (master prompt section 18).

CONTROLLED ONLY. Every journey here runs the app's real routes and modules with fakes at the provider boundary, a temp data dir and DEMO data.
Nothing here is live proof: no real mail inbox, no real Linux desktop viewer, no real provider account, no real payment. A pass in this file must
never be reported as REAL VERIFIED. Each section starts with what it exercises and which steps still need a real external run.

A step the product does not have is marked xfail(strict=True, reason="NOT BUILT: ...") with a genuine assertion of the required behaviour, so it
turns into a failure the day somebody builds it and forgets to take the mark off."""
import datetime as dt, json, os, re, threading, time, uuid
from pathlib import Path
from zoneinfo import ZoneInfo
import pytest, requests
from fastapi.testclient import TestClient

os.environ.setdefault("OPERATOR_FLOWS_WORKER", "0")
from operator_ai import auth, buyer, connections, db, goals, goal_adapters as GA, goal_engine as GE, journey as J, settings, tenancy, threads
from operator_ai import booking_state as B, browser_service as bs, ecommerce as E, exec_hub as hub, llm
from operator_ai import book_funnel as BF, challenge as C, refund_executor as RX, refund_triage as RT, rev_share as RS, signup_mail
from operator_ai import task_events as TE, webinar_system as WS, webinarrun as WR
from operator_ai.agentpc import browser_session as bsn, sandbox as sb, viewer_auth as va
from operator_ai.agents import sales as SALES
from operator_ai.areas import booking as BK
from tests.exec_fakes import tenant, OWNER, COACH, Resp, net  # noqa: F401  (net is a fixture)
from tests.fakes import Wire
from tests.test_entry_points_wiring import FakeTurn
from tests.test_goal_adapters_live import CrmWire, connect_calendar, connect_crm
from tests.test_goal_scenarios import physio, pottery, adapter, send, steps, run_id, events, kinds, tagged_flows, b_goal, A_GOAL, _day, _iso, _dead_claim
from tests.test_member_computer_lifecycle import FakeBrowser, FakeDesktop, PLAN, _wait
from tests.test_refund_executor import FakeStripe, KEY, TERMS

# The app's own timers must not run during this file. Opening the app (the `app` fixture) starts the "goal-runner" thread, which every
# 5 s walks EVERY workspace on disk and ticks its goals, and agent_schedules' two threads (30 s). Every test here drives its goal with
# GE.drive(), synchronously. When a background tick lands in the middle of that, it holds the goal's next step in flight, drive() sees
# nothing ready and returns while the goal is still "executing" (Scenario 5, `assert v["status"] == "completed"`: seen on slow runs
# only, passing on the next run). So the timers are marked started before the app can start them; the last test of the file checks
# they are absent. Isolation only; no assertion is loosened. Same reason and same fix as tests/test_acceptance_b.py.
from operator_ai import agent_schedules as _agent_schedules
goals._started = True
_agent_schedules._started = True
# 16 Dec 2026: since a63aa9d5 the two start functions restart a timer whose thread is not alive, so the flag alone no longer
# holds them off (that is right for the app: a dead timer must come back). Here the start functions themselves do nothing, so
# no timer thread can exist whatever the flags say. The last test of the file still checks that none is running.
goals.start_ticker = lambda *a, **k: None
_agent_schedules.start = lambda *a, **k: None

@pytest.fixture(autouse=True)
def _preconfirmed(monkeypatch):   # these tests are about the built pages; the cost card / Go ahead step has its own tests (test_phase2_pause_resume)
    from operator_ai import paused_builds
    monkeypatch.setattr(paused_builds, "needs_confirm", lambda action: 0.0)


PW = "acceptance-test-password-1"
ROOT = Path(__file__).resolve().parents[1]
LON = ZoneInfo("Europe/London")


@pytest.fixture(autouse=True)
def _clean_goal_state():
    goals._INFLIGHT.clear()
    yield
    for n in list(GA._REG): GA.unregister(n)


@pytest.fixture(scope="module")
def app():
    from operator_ai.app import app as a
    with TestClient(a):
        yield a


def _client(app, **kw):
    buyer._RL.clear()
    c = TestClient(app, **kw); c.__enter__(); return c


# ==================================================================================================================
# Scenario 1: public member lifecycle and real empty production
#
# EXERCISED HERE: POST /api/signup/start and /verify, /api/auth/login, /logout, /reset/start, /reset/verify, /api/me, /api/tenant/setup, /api/profile,
# /api/dashboard, /api/leads, team routes, real session store and registry; the mail boundary on its DEV transport and a fake provider callable.
# NEEDS A REAL EXTERNAL STEP: the approved public domain; actual mail in the nominated inbox (delivery and bounce status come from a provider event feed
# that is not wired, so only "accepted" can ever be recorded here); a real mobile device, real keyboard pass and real screen reader. The accessibility
# and brand checks below read the shipped source only; they prove the labels exist, not that the experience works.
# Sign out other devices: built (POST /api/auth/sessions/revoke-others), tested in tests/test_internal_gaps.py.
# ==================================================================================================================
TOKEN_RX = re.compile(r"(?:SU|PR)-[A-Za-z0-9_-]{20,}")   # no trailing word boundary: a url-safe token can end in a hyphen


@pytest.fixture(scope="module")
def door(app):
    os.environ["OPERATOR_SIGNUP_MAIL"] = "dev"
    os.environ.pop("OPERATOR_ENV", None); os.environ.pop("OPERATOR_COOKIE_SECURE", None)
    with db.use(db.DB):
        for name in ("owner-acc", "platform.owner@acc.example"):
            if not db.q("SELECT 1 FROM users WHERE username=?", (name,), one=True): auth.create_user(name, "owner", "Owner", pw=PW, demo=False)
    owner = _client(app)
    assert owner.post("/api/auth/login", json={"username": "owner-acc", "password": PW}).status_code == 200
    yield {"app": app, "owner": owner}
    os.environ.pop("OPERATOR_SIGNUP_MAIL", None)
    signup_mail.set_provider(None)


def _outbox(email, kind="signup"):
    p = signup_mail.outbox_path()
    rows = [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()] if p.exists() else []
    return [r for r in rows if r["to"] == email and r["kind"] == kind]


def _link_token(email, kind="signup"):
    rows = _outbox(email, kind); assert rows, f"no {kind} mail for {email}"
    return TOKEN_RX.search(rows[-1]["token_or_link"]).group(0)


def _start(d, email, **kw):
    return _client(d["app"]).post("/api/signup/start", json={"email": email, "display": "Test Person", "accept_terms": True, **kw})


def _member(d, email):
    assert _start(d, email).status_code == 200
    c = _client(d["app"]); v = c.post("/api/signup/verify", json={"token": _link_token(email), "password": PW}); assert v.status_code == 200, v.text
    return c, v.json()


def _tids(): return {t["id"] for t in tenancy.all_tenants()}


class TestScenario1MemberLifecycle:
    def test_signup_to_truthful_empty_workspace_then_logout_login_reset(self, door):
        email = "ana.acc@shop.example"; before = _tids()
        # no invitation code anywhere in the request; nothing exists until the link is used
        r = _start(door, email); assert r.status_code == 200 and "sent a link" in r.json()["message"] and _tids() == before
        tok = _link_token(email); assert _outbox(email)[-1]["label"].startswith("DEV ONLY")           # the controlled mail is labelled as not delivered
        c = _client(door["app"])
        weak = c.post("/api/signup/verify", json={"token": tok, "password": "aaaaaaaaaaaa"}); assert weak.status_code == 400, weak.text   # a weak password does not burn the link
        v = c.post("/api/signup/verify", json={"token": tok, "password": PW}); assert v.status_code == 200, v.text
        j = v.json(); tid = j["tenant"]["id"]; assert j["verified"] and j["recovery_code"].startswith("RC-") and _tids() - before == {tid}
        me = c.get("/api/me").json(); assert me["user"]["username"] == email and me["tenant"]["id"] == tid and me["demo_mode"] is False and me["tenant"]["sample"] is False
        # the member's own facts, read back; never someone else's defaults
        biz = {"name": "Riverside Physio DEMO", "offer": "Initial physio assessment", "icp": "desk workers with back pain", "audience": "local", "price": "65", "goal": "more assessments"}
        s = c.post("/api/tenant/setup", json={"step": "business", "data": biz}); assert s.status_code == 200, s.text
        assert c.get("/api/tenant/setup").json()["business"] == biz and c.get("/api/me").json()["tenant"]["name"] == biz["name"]
        field = c.get("/api/profile").json()["sections"][0]["fields"][0]["id"]
        p = c.put("/api/profile", json={"data": {field: "Own DEMO fact"}}); assert p.status_code == 200, p.text
        assert "Own DEMO fact" in json.dumps(c.get("/api/profile").json())
        # truthful and empty: no sample revenue or leads, nothing connected
        d = c.get("/api/dashboard").json(); k = d["kpis"]
        assert (k["students"], k["outreach_total"], k["calls_booked"], k["clients_won"]) == (0, 0, 0, 0) and d["leads_by_tier"] == {} and d["queue"] == {}
        assert not k["demo_data"] and c.get("/api/leads").json()["total"] == 0
        with tenancy.use(tenancy.get(tid)):
            assert not [x for x in connections.status() if x.get("ready") or x.get("connected")]
            assert db.q("SELECT COUNT(*) n FROM leads", one=True)["n"] == 0 and db.q("SELECT COUNT(*) n FROM students", one=True)["n"] == 0
        # logout ends the server side session; a reconnect with the old cookie is anonymous
        old = c.cookies.get("opai_session"); assert c.post("/api/auth/logout").status_code == 200
        x = _client(door["app"]); x.cookies.set("opai_session", old); assert not x.get("/api/me").json().get("user") and x.get("/api/tenant/setup").status_code == 401
        # sign in again, reset by mail: every older session dies, the link works once, the old password stops
        c2 = _client(door["app"]); assert c2.post("/api/auth/login", json={"username": email.upper(), "password": PW}).status_code == 200
        assert _client(door["app"]).post("/api/auth/reset/start", json={"email": email}).status_code == 200
        pr = _link_token(email, "reset"); c3 = _client(door["app"])
        assert c3.post("/api/auth/reset/verify", json={"token": pr, "password": "Reset-acc-pw-77"}).status_code == 200
        assert not c2.get("/api/me").json().get("user") and c3.get("/api/me").json()["user"]["username"] == email
        assert _client(door["app"]).post("/api/auth/reset/verify", json={"token": pr, "password": "Reset-acc-pw-88"}).status_code == 403
        assert _client(door["app"]).post("/api/auth/login", json={"username": email, "password": PW}).status_code == 401
        # the role stays correct through all of it, and the facts survived the password change
        me = c3.get("/api/me").json(); assert me["user"]["role"] == "owner" and me["tenant"]["id"] == tid and c3.get("/api/tenant/setup").json()["business"] == {**biz, "name": "Own DEMO fact"}   # P9 L2: Get started shows the Business profile's current value (field 0 is business_name)
        assert field == "business_name"

    def test_expired_replayed_superseded_and_wrong_kind_links_create_nothing(self, door):
        before = _tids()
        assert _start(door, "exp.acc@shop.example").status_code == 200; tok = _link_token("exp.acc@shop.example")
        tenancy.reg_exec("UPDATE pending_signups SET expires=? WHERE email_lower='exp.acc@shop.example'", (time.time() - 1,), write=True)
        assert _client(door["app"]).post("/api/signup/verify", json={"token": tok, "password": PW}).status_code == 403 and _tids() == before
        assert _start(door, "sup.acc@shop.example").status_code == 200; first = _link_token("sup.acc@shop.example")
        assert _start(door, "sup.acc@shop.example").status_code == 200; second = _link_token("sup.acc@shop.example"); assert first != second
        assert _client(door["app"]).post("/api/signup/verify", json={"token": first, "password": PW}).status_code == 400 and _tids() == before   # superseded: "replaced" (master I-1)
        c = _client(door["app"]); assert c.post("/api/signup/verify", json={"token": second, "password": PW}).status_code == 200
        n = _tids(); assert _client(door["app"]).post("/api/signup/verify", json={"token": second, "password": PW}).status_code == 403 and _tids() == n
        assert _client(door["app"]).post("/api/auth/reset/verify", json={"token": second, "password": PW}).status_code == 400   # a signup link on the reset step
        # a duplicate signup for a used address and an owner's own address: the same neutral answer, no token, no mail
        for email in ("sup.acc@shop.example", "platform.owner@acc.example", "owner@shop.example"):
            m = len(_outbox(email)); r = _start(door, email)
            assert r.status_code == 200 and "dev_token" not in r.json() and "sent a link" in r.json()["message"] and len(_outbox(email)) == m, email
        for bad in ("not-an-email", "two@@shop.example", "no-dot@shop", ""):
            assert _start(door, bad).status_code == 400, bad

    def test_concurrent_duplicate_signup_makes_one_workspace(self, door):
        email = "cc.acc@shop.example"; assert _start(door, email).status_code == 200; tok = _link_token(email); before = _tids(); codes = []
        def go():
            c = TestClient(door["app"]); c.__enter__(); codes.append(c.post("/api/signup/verify", json={"token": tok, "password": PW}).status_code)
        ts = [threading.Thread(target=go) for _ in range(3)]; [t.start() for t in ts]; [t.join(30) for t in ts]
        assert sorted(codes) == [200, 403, 403], codes
        assert len(_tids() - before) == 1 and len(tenancy.reg_exec("SELECT 1 FROM logins WHERE username=?", (email,))) == 1

    def test_another_users_token_or_a_body_role_cannot_escalate_and_a_revoked_session_stays_dead(self, door):
        a, ja = _member(door, "aa.acc@shop.example"); b, jb = _member(door, "bb.acc@shop.example")
        # asking for a higher role in the signup body changes nothing and platform-owner routes stay shut
        r = _client(door["app"]).post("/api/signup/start", json={"email": "cc2.acc@shop.example", "display": "X", "accept_terms": True, "role": "admin", "tenant": ja["tenant"]["id"]}); assert r.status_code == 200
        c = _client(door["app"]); v = c.post("/api/signup/verify", json={"token": _link_token("cc2.acc@shop.example"), "password": PW, "role": "platform", "tenant": ja["tenant"]["id"]})
        assert v.status_code == 200 and v.json()["tenant"]["id"] not in (ja["tenant"]["id"], jb["tenant"]["id"])
        for member in (a, c):
            for path in ("/api/buyers", "/api/buyers/signups", "/api/buyers/overview"):
                assert member.get(path).status_code in (401, 403, 404), path
            assert member.post("/api/buyers/suspend", json={"tid": jb["tenant"]["id"]}).status_code in (401, 403, 404)
            assert member.post("/api/settings/live", json={"x": 1}).status_code in (401, 403, 404, 405)
            assert member.post("/api/profile/demo").status_code in (401, 403, 404)
        # A's cookie re-labelled for B's workspace is anonymous; B's reset link moves B only and never touches A
        fake = f"T.{jb['tenant']['id']}." + a.cookies.get("opai_session").split(".", 2)[2]
        x = _client(door["app"]); x.cookies.set("opai_session", fake); assert not x.get("/api/me").json().get("user")
        _client(door["app"]).post("/api/auth/reset/start", json={"email": "bb.acc@shop.example"}); pr = _link_token("bb.acc@shop.example", "reset")
        assert a.post("/api/auth/reset/verify", json={"token": pr, "password": "Moved-b-only-pw-5"}).status_code == 200
        assert a.get("/api/me").json()["user"]["username"] == "bb.acc@shop.example" and a.get("/api/me").json()["tenant"]["id"] == jb["tenant"]["id"]   # the holder of the link becomes B, in B's workspace, nothing more
        assert _client(door["app"]).post("/api/auth/login", json={"username": "aa.acc@shop.example", "password": PW}).status_code == 200
        # a team member invited as coach cannot become an owner and is gone at once on removal, even reconnecting with the same cookie
        b_owner = _client(door["app"])
        assert b_owner.post("/api/auth/login", json={"username": "bb.acc@shop.example", "password": "Moved-b-only-pw-5"}).status_code == 200
        code = b_owner.post("/api/tenant/team/invite", json={"role": "coach", "display": "Cole"}).json()["code"]
        k = _client(door["app"]); jr = k.post("/api/join", json={"accept_terms": True, "code": code, "username": "cole-acc", "password": PW, "display": "Cole", "role": "owner"})
        assert jr.status_code == 200 and jr.json()["role"] == "coach" and k.get("/api/me").json()["user"]["role"] == "coach"
        assert k.get("/api/buyers").status_code in (401, 403, 404) and k.post("/api/tenant/team/remove", json={"username": "bb.acc@shop.example"}).status_code in (400, 401, 403)
        cookie = k.cookies.get("opai_session")
        assert b_owner.post("/api/tenant/team/remove", json={"username": "cole-acc"}).status_code == 200
        db.sessions_changed()
        y = _client(door["app"]); y.cookies.set("opai_session", cookie); assert not y.get("/api/me").json().get("user") and y.get("/api/tenant/setup").status_code == 401
        assert _client(door["app"]).post("/api/auth/login", json={"username": "cole-acc", "password": PW}).status_code == 401

    def test_mail_accepted_is_recorded_apart_from_delivered(self, door, monkeypatch):
        """CONTROLLED: a fake provider callable. Delivery and inbox placement stay unknown here and in production until an event feed is wired."""
        def audit(action):
            with db.use(db.DB): return db.q("SELECT * FROM audit WHERE action=?", (action,))
        monkeypatch.setenv("OPERATOR_SIGNUP_MAIL", "provider")
        got = []; signup_mail.set_provider(lambda kind, to, link, hint="": got.append((kind, to)) or {"provider": "fake", "accepted": True, "delivered": False, "message_id": "m-acc-1"})
        n = len(audit("signup_mail_accepted"))
        r = _start(door, "mailed.acc@shop.example")
        assert r.status_code == 200 and "dev_token" not in r.json() and got == [("signup", "mailed.acc@shop.example")]
        rows = audit("signup_mail_accepted"); assert len(rows) == n + 1 and "delivery not known" in json.dumps(rows[-1]) and "mailed.acc" not in json.dumps(rows[-1])
        assert not audit("signup_mail_delivered")                                                    # there is no such record to fabricate
        signup_mail.set_provider(lambda kind, to, link, hint="": {"provider": "fake", "accepted": False, "delivered": False, "reason": "refused: invalid mailbox"})
        n2 = len(audit("signup_mail_refused")); assert _start(door, "bounce.acc@shop.example").status_code == 200
        assert len(audit("signup_mail_refused")) == n2 + 1
        row = tenancy.reg_exec("SELECT token_hash, consumed_at FROM pending_signups WHERE email_lower='bounce.acc@shop.example'", one=True)
        assert row["token_hash"] and row["consumed_at"] is None                                      # nothing consumed; they can ask again
        signup_mail.set_provider(None)

    def test_the_shipped_door_carries_the_brand_and_accessibility_hooks(self, door):
        """Static source reads only. A real device, keyboard and screen reader pass is still required."""
        from operator_ai import config
        assert config.PRODUCT_BRAND == "MBang AI"
        m = signup_mail.compose("signup", "https://x.invalid/l"); assert m["from_name"] == "MBang AI" and "MBang AI" in m["subject"] and "MBank" not in json.dumps(m)
        html_ = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
        assert 'name="viewport"' in html_ and "width=device-width" in html_ and "MBank" not in html_
        form = (ROOT / "web" / "src" / "components" / "form.tsx").read_text(encoding="utf-8")
        assert "htmlFor={cid}" in form and "aria-describedby" in form


# ==================================================================================================================
# Scenario 2: real computer inside chat and secure handback
#
# EXERCISED HERE: POST /api/browser/sessions and every control route, viewer tokens, leases, the session manager's state machine, durable progress events
# and restart reconciliation, with FakeBrowser and FakeDesktop (controlled doubles) as the runtime.
# NEEDS A REAL EXTERNAL STEP (and the scenario says a headless fixture is insufficient): actual Linux desktop and browser through the deployed viewer; the
# real bubblewrap, cgroup, egress, home and download isolation (tests/test_agentpc.py AGENTPC_REAL=1 on a Linux base); observing a real screen and real
# control. This host reports those capabilities as not available and the test below asserts that it says so.
# ==================================================================================================================
SECRET = "DEMO-Secret-Pw-73"


@pytest.fixture(scope="module")
def web(app):
    with db.use(db.DB):
        for name in ("acc-alice", "acc-bob"):
            if not db.q("SELECT 1 FROM users WHERE username=?", (name,), one=True): auth.create_user(name, "student", name, pw=PW, demo=False)
    def login(name):
        c = _client(app); assert c.post("/api/auth/login", json={"username": name, "password": PW}).status_code == 200
        c.headers["Origin"] = "http://testserver"; return c
    yield {"app": app, "alice": login("acc-alice"), "alice2": login("acc-alice"), "bob": login("acc-bob")}


@pytest.fixture()
def computer(monkeypatch):
    monkeypatch.setattr(bs, "_resolve", lambda host: {"93.184.216.34"})
    monkeypatch.setattr(bsn.MANAGER, "driver_factory", FakeBrowser); monkeypatch.setattr(bsn.MANAGER, "desktop_factory", FakeDesktop)
    bsn.MANAGER.reset(); yield bsn.MANAGER; bsn.MANAGER.reset()


def _s(c, sid): return c.get(f"/api/browser/sessions/{sid}").json()["session"]
def _start_pc(c, **kw):
    r = c.post("/api/browser/sessions", json={"url": "https://fixture.example/start", "steps": PLAN, "goal": "Send the DEMO request form", **kw}); assert r.status_code == 200, r.text
    return r.json()["session"]["id"]
def _vt(c, sid): return c.post(f"/api/browser/sessions/{sid}/viewer-token").json()["token"]
def _runtime(sid, tenant_id, user): return bsn.MANAGER.get(sid, tenant_id, user)


class TestScenario2ComputerAndHandback:
    def test_two_members_takeover_handback_reopen_and_the_same_goal_continues_without_duplicates(self, web, computer):
        A, A2, Bo = web["alice"], web["alice2"], web["bob"]
        sa, sb_ = _start_pc(A, expect_account="demo-alice@example.invalid"), _start_pc(Bo)
        assert sa != sb_
        _wait(A, sa, {"login_required"}); _wait(Bo, sb_, {"login_required"})
        ra, rb = _runtime(sa, "owner", "acc-alice"), _runtime(sb_, "owner", "acc-bob"); da, db_ = ra.driver, rb.driver
        assert ra.driver is not rb.driver and ra.profile != rb.profile and ra.artifacts != rb.artifacts
        task, profile = ra.task_id, ra.profile
        # the agent worked, chat has durable observations; the screen is masked until the member takes over
        ev = A.get("/api/progress/events").json()["events"]; mine = [e for e in ev if e["task_id"] == task]
        assert mine and {"action_started", "intervention_needed"} <= {e["kind"] for e in mine} and not [e for e in ev if e["member"] != "acc-alice"]
        vt = _vt(A, sa); f = A.get(f"/api/browser/sessions/{sa}/frame", headers={"X-Viewer-Token": vt}); assert f.status_code == 200 and f.headers["x-browser-masked"] == "1"
        lease = A.post(f"/api/browser/sessions/{sa}/control").json()["lease"]
        # simultaneous control and delayed private frames: no second controller, no live frame without the lease
        assert A.post(f"/api/browser/sessions/{sa}/control").status_code == 409 and A2.post(f"/api/browser/sessions/{sa}/control").status_code == 409
        assert A.get(f"/api/browser/sessions/{sa}/frame", headers={"X-Viewer-Token": vt}).status_code == 409
        assert A.post(f"/api/browser/sessions/{sa}/input", json={"lease": lease, "kind": "type", "text": SECRET}).status_code == 200
        # close and reopen the viewer: a reconnect rotates the lease, the old one is dead, what was typed is not replayed
        l2 = A.post(f"/api/browser/sessions/{sa}/reconnect").json()["lease"]
        assert A.post(f"/api/browser/sessions/{sa}/input", json={"lease": lease, "kind": "key", "key": "Enter"}).status_code == 409
        vt2 = _vt(A, sa); f = A.get(f"/api/browser/sessions/{sa}/frame", headers={"X-Viewer-Token": vt2, "X-Browser-Lease": l2}); assert f.status_code == 200 and f.headers["content-type"] == "image/jpeg" and "no-store" in f.headers["cache-control"]
        assert da.typed == [SECRET]
        assert A.post(f"/api/browser/sessions/{sa}/input", json={"lease": l2, "kind": "key", "key": "Enter"}).status_code == 200
        assert A.post(f"/api/browser/sessions/{sa}/handback", json={"lease": l2}).status_code == 200
        # the correct account was verified; the same goal resumes at the consequential step and waits for its own go-ahead
        s = _wait(A, sa, {"permission_required"}); assert s["goal"] == "Send the DEMO request form" and s["task_id"] == task and "#submit" not in da.clicks
        assert Bo.post(f"/api/browser/sessions/{sa}/permit", json={"step": s["needs_you"]["step"]}).status_code == 404
        assert A.post(f"/api/browser/sessions/{sa}/permit", json={"step": s["needs_you"]["step"]}).status_code == 200
        done = _wait(A, sa, {"completed", "failed"}); assert done["state"] == "completed" and done["effects"] == [{"step": 4, "label": "Submit the DEMO request form", "state": "verified"}]
        assert da.clicks.count("#submit") == 1 and da.gotos == ["https://fixture.example/start"] and ra.profile == profile and ra.task_id == task
        # the other member's computer never moved and nothing private leaked in any member-visible surface
        assert _s(Bo, sb_)["state"] == "login_required" and db_.typed == [] and db_.clicks == ["#next"]
        blob = json.dumps(A.get(f"/api/browser/sessions/{sa}").json()) + json.dumps(A.get("/api/progress/events").json()) + json.dumps(A.get(f"/api/browser/sessions/{sa}/history").json())
        assert SECRET not in blob and '"lease":' not in json.dumps(_s(A, sa))
        ver = [e for e in A.get("/api/progress/events").json()["events"] if e["task_id"] == task and e["kind"] == "outcome_verified"]; assert ver and ver[-1]["evidence"]["expected"] == "request received"

    def test_guessed_cross_user_stale_token_and_wrong_origin_show_no_screen(self, web, computer):
        A, A2, Bo = web["alice"], web["alice2"], web["bob"]
        sid = _start_pc(A); _wait(A, sid, {"login_required"}); url = f"/api/browser/sessions/{sid}/frame"; vt = _vt(A, sid)
        assert A.get(url).status_code == 401                                                     # the sign-in cookie alone opens nothing
        assert A2.get(url, headers={"X-Viewer-Token": vt}).status_code == 403                     # same member, another sign-in
        assert Bo.get(url, headers={"X-Viewer-Token": vt}).status_code == 404 and Bo.post(f"/api/browser/sessions/{sid}/viewer-token").status_code == 404
        assert A.get("/api/browser/sessions/guessed-id-1/frame", headers={"X-Viewer-Token": vt}).status_code == 404
        body, sig = vt.split("."); assert A.get(url, headers={"X-Viewer-Token": body + "." + sig[:-2] + ("AA" if not sig.endswith("AA") else "BB")}).status_code == 403
        expired, _ = va.mint("view", "owner", "acc-alice", sid, A.cookies.get("opai_session"), 0, ttl_s=1, now=time.time() - 120)
        r = A.get(url, headers={"X-Viewer-Token": expired}); assert r.status_code == 401 and r.headers["x-browser-error"] == "viewer_expired"
        c = TestClient(web["app"]); c.cookies.set("opai_session", A.cookies.get("opai_session"))
        for h in ({"Origin": "https://evil.example"}, {"Origin": "null"}, {}, {"Referer": "https://evil.example/x"}):
            for p in ("control", "cancel", "viewer-token", "handback"):
                r = c.post(f"/api/browser/sessions/{sid}/{p}", json={}, headers=h); assert r.status_code == 403 and r.headers["x-browser-error"] == "origin_denied", (h, p)
        assert A.get(url, headers={"X-Viewer-Token": vt, "Origin": "https://evil.example"}).status_code == 403
        # a logged-out sign-in's old cookie reaches nothing even with a token minted for it
        x = _client(web["app"]); assert x.post("/api/auth/login", json={"username": "acc-alice", "password": PW}).status_code == 200; x.headers["Origin"] = "http://testserver"
        tok = _vt(x, sid); ck = x.cookies.get("opai_session"); assert x.post("/api/auth/logout").status_code == 200; db.sessions_changed()
        y = _client(web["app"]); y.cookies.set("opai_session", ck); assert y.get(url, headers={"X-Viewer-Token": tok}).status_code in (401, 403)
        # ending the session kills every token, and nothing acts afterwards
        rt = _runtime(sid, "owner", "acc-alice"); clicks = list(rt.driver.clicks); drv = rt.driver
        assert A.post(f"/api/browser/sessions/{sid}/cancel").status_code == 200
        assert A.get(url, headers={"X-Viewer-Token": vt}).status_code in (403, 404) and A.post(f"/api/browser/sessions/{sid}/viewer-token").status_code in (404, 410)
        assert drv.clicks == clicks and drv.closed

    def test_wrong_account_expired_lease_cancelled_goal_and_worker_death_are_truthful_and_replay_nothing(self, web, computer, tmp_path, monkeypatch):
        A = web["alice"]; m = computer
        # wrong account after takeover: closed, the consequential step never ran
        sid = _start_pc(A, expect_account="demo-bob@example.invalid"); _wait(A, sid, {"login_required"}); rt = _runtime(sid, "owner", "acc-alice"); drv = rt.driver
        lease = A.post(f"/api/browser/sessions/{sid}/control").json()["lease"]
        A.post(f"/api/browser/sessions/{sid}/input", json={"lease": lease, "kind": "key", "key": "Enter"}); A.post(f"/api/browser/sessions/{sid}/handback", json={"lease": lease})
        s = _wait(A, sid, {"failed"}); assert s["reason"] == "wrong_account" and "#submit" not in drv.clicks and drv.closed
        # expired lease: never hands the half typed login to the agent; the member comes back on the same computer
        sid = _start_pc(A); _wait(A, sid, {"login_required"}); rt = _runtime(sid, "owner", "acc-alice")
        lease = A.post(f"/api/browser/sessions/{sid}/control").json()["lease"]; A.post(f"/api/browser/sessions/{sid}/input", json={"lease": lease, "kind": "type", "text": "half"})
        rt.lease_expires = time.time() - 1; m.sweep(); assert _s(A, sid)["state"] == "disconnected" and m.run_agent(rt) == "disconnected" and rt.cursor == 3
        assert A.post(f"/api/browser/sessions/{sid}/input", json={"lease": lease, "kind": "type", "text": "x"}).status_code == 409
        l2 = A.post(f"/api/browser/sessions/{sid}/reconnect").json()["lease"]; assert _s(A, sid)["id"] == sid and rt.driver.typed == ["half"]
        # a cancelled goal refuses the resume
        m.task_checkers.append(lambda tid, t, u: False)
        try:
            assert A.post(f"/api/browser/sessions/{sid}/handback", json={"lease": l2}).status_code == 200
            s = _wait(A, sid, {"failed"}); assert s["reason"] == "task_not_active"
        finally: m.task_checkers.pop()
        # worker death: the runtime dies; the state is failed, tokens stop, and a restart keeps it failed with the in-flight effect reported as unknown
        sid = _start_pc(A); _wait(A, sid, {"login_required"}); rt = _runtime(sid, "owner", "acc-alice"); vt = _vt(A, sid); rt.driver.dead = True; m.sweep()
        s = _s(A, sid); assert s["state"] == "failed" and s["reason"] == "runtime_terminated"
        assert A.get(f"/api/browser/sessions/{sid}/frame", headers={"X-Viewer-Token": vt}).status_code in (403, 404, 410)
        sid = A.post("/api/browser/sessions", json={"url": "https://fixture.example/form", "goal": "DEMO submit", "steps": [{"do": "goto", "url": "https://fixture.example/form"}, {"do": "click", "selector": "#submit", "confirm": True, "label": "Submit DEMO"}]}).json()["session"]["id"]
        _wait(A, sid, {"permission_required"}); rt = _runtime(sid, "owner", "acc-alice")
        rt.inflight = {"step": 1, "label": "Submit DEMO", "action_id": f"{sid}:step1", "at": time.time()}; m._persist(rt)
        db.x("UPDATE browser_sessions SET heartbeat=? WHERE id=?", (time.time() - bsn.ORPHAN_S - 5, sid)); monkeypatch.setattr(bsn, "BOOT", "rebooted")
        m2 = bsn.Manager(); r = m2.find(sid, "owner", "acc-alice"); assert r["state"] == "failed" and r["reason"] == "runtime_lost_restart" and r["live"] is False
        e = TE.events("owner", "acc-alice", task_id=rt.task_id, limit=500); assert e[-1]["kind"] == "outcome_unknown" and "Submit DEMO" in e[-1]["summary"]
        assert "#submit" not in rt.driver.clicks

    def test_this_host_says_it_has_no_real_isolation_or_desktop_rather_than_pretending(self, web, computer):
        caps = web["alice"].get("/api/browser/capabilities").json()["capabilities"]
        assert caps["native_desktop_apps"]["state"] != "available"
        host = sb.capabilities()
        for k in ("native_desktop", "browser_interactive"): assert host[k]["state"] == "unsupported", k
        if os.name == "nt":
            for k in ("process_isolation", "network_egress_policy", "resource_limits", "session_isolation"): assert host[k]["state"] == "unsupported", k


# ==================================================================================================================
# Scenario 4: service-business full goal A
#
# EXERCISED HERE: agent.plan -> the chat tool -> goal_engine intake / answer / approve / drive, the real SystemAdapter and real GHL and Google adapters over tests/fakes.Wire,
# the public signed event route, the approval queue, areas/booking through the executor hub with a fake requests boundary, booking_state, journey, flows. Negatives use the
# ControlledAdapter (a labelled DEMO fixture). A changed payload on the CRM card is proved at the adapter in tests/test_goal_adapters_live.py and is not repeated.
# NEEDS A REAL EXTERNAL STEP: a real nominated offer, real CRM and calendar accounts, real scopes, a real signed provider webhook, real sends and inbox readback, killing a real isolated worker.
# Offer send, chosen-time booking and qualified answers to the CRM are built; the tests below assert them with stand-in adapters (CONTROLLED).
# fields to the CRM contact and has no browser fallback when an official integration is absent. A person drives booking through the executor; the engine then observes it.
# ==================================================================================================================
EP = "/api/mbang/goals/engine"
ASK_A = "Get me 12 booked discovery calls a month for my physio clinic by 31 March"
SAM = "sam.demo@example.test"


def _signed_http(c, tid, gid, secret, event_id, typ, data, source="crm"):
    raw = json.dumps({"event_id": event_id, "type": typ, "source": source, "data": data}).encode(); ts = str(int(time.time()))
    return c.post(EP + f"/events/{tid}/{gid}", content=raw, headers={"content-type": "application/json", "x-goal-timestamp": ts, "x-goal-signature": GE.sign(secret, ts, raw)})


def _lead_state(gid, email): return GE._lead({"id": gid}, email)
def _offers(status=None):
    rows = db.q("SELECT * FROM queue WHERE kind='goal-slot-offer'")
    return [r for r in rows if status is None or r["status"] == status]
def _enquiry(gid, email, eid, answers=None, consent="yes", at=None):
    return send(gid, "enquiry", {"contact": {"email": email, "first_name": email.split(".")[0].title(), "consent_marketing": consent}, "answers": answers if answers is not None else {"ready": "Yes please, I'd like an assessment"}}, eid, at=at)
def _ready_a(fx=None, name="physio-A"):
    """A goal whose plan is approved and whose safe steps ran, ready for leads."""
    a = adapter(name, fx or physio()); gid = GE.intake(OWNER, {**A_GOAL, "adapter": name})["id"]; GE.drive(gid); GE.approve_plan(OWNER, gid, 1)
    db.decide(db.q("SELECT id FROM queue WHERE kind='goal-external-change'", one=True)["id"], "approved", by="boss"); GE.drive(gid)
    return a, gid
def _noon(days=1): return _day(days, 12).timestamp()
def _ex(where, *args):
    hub._init(); return db.q("SELECT * FROM ex_actions WHERE " + where, args)


class TestScenario4ServiceGoal:
    def test_natural_chat_to_connected_accounts_signed_lead_booking_readback_and_reschedule_on_one_workflow(self, app, net):
        wire = CrmWire().install()
        try:
            t = tenant()
            with tenancy.use(t):
                connect_calendar(wire); settings.put("live_calendar_enabled", True, "test"); connect_crm(True); hub.set_live("booking", True, OWNER)
                from operator_ai import agent
                threads.init(); th = threads.create(OWNER, "goal A")
                plan = agent.plan(ASK_A, th, dict(OWNER)); call = plan[0]["calls"][0]; assert call["tool"] == "goal_engine_intake", plan
                turn = FakeTurn(th, ASK_A); gid = GE.TOOLS_CHAT["goal_engine_intake"](turn, "s1", call, dict(OWNER))["goal_id"]
                assert "Nothing is sent" in turn.said[-1] and db.q("SELECT COUNT(*) n FROM queue", one=True)["n"] == 0 and wire.ghl.posts() == []
                v = GE.view(OWNER, gid); assert v["status"] == "needs_input" and v["questions"][0]["id"] == "q_offer" and v["plan"]["state"] == "draft_needs_input" and v["version"] == 0   # (a draft of the plan, no version yet) asks what only the member knows
                v = GE.answer(OWNER, gid, "q_offer", text="Initial physio assessment"); assert v["plan"]["version"] == 1 and v["adapter"]["controlled"] is False
                assert v["plan"]["strategy"]["chosen"] and v["plan"]["binding"]["calendar"]["account"] and v["plan"]["cost_envelope"]["external_spend"]["authority"] == "none"
                assert not [s for s in v["plan"]["steps"] if "video" in (s["kind"] + s["label"]).lower() or "vsl" in (s["kind"] + s["label"]).lower()]   # no forced video gate
                GE.approve_plan(OWNER, gid, 1); GE.drive(gid); v = GE.view(OWNER, gid); st = steps(v)
                assert st["slots"] == "done" and [r for r in wire.ghl.requests if r["method"] == "GET"] and wire.ghl.posts() == []   # inspected real CRM and calendar state, wrote nothing
                card = next(n for n in v["approvals_needed"] if n["kind"] == "item")["queue_id"]; db.decide(card, "approved", by="boss")
                GE.drive(gid, at=GE.now() + 61); fields = [p["json"]["name"] for p in wire.ghl.posts()]; assert fields and len(fields) == len(set(fields))
                assert len(tagged_flows(gid, "qualification")) == 1 and tagged_flows(gid, "qualification")[0]["state"] == "disabled"
                secret = db.q("SELECT secret FROM ge_goals WHERE id=?", (gid,), one=True)["secret"]; real = {s["start_utc"] for s in GE._item(gid, "slots")["slots"]}; assert real
            # a signed event arrives through the public route, once
            anon = _client(app); data = {"contact": {"email": SAM, "first_name": "Sam", "consent_marketing": "yes"}, "answers": {"body_area": "knee", "budget": "65", "ready": "Yes please, I'd like an assessment"}}
            assert _signed_http(anon, t, gid, secret, "ev-1", "enquiry", data).json()["status"] == "accepted"
            assert _signed_http(anon, t, gid, secret, "ev-1", "enquiry", data).json()["status"] == "duplicate"
            with tenancy.use(t):
                GE.drive(gid, at=GE.now() + 122)
                assert _lead_state(gid, SAM)["state"] == "qualified" and J.state_of(GE._subject(gid, SAM)) == "qualified"
                offers = _offers(); assert len(offers) == 1 and offers[0]["recipient"] == SAM
                slots = json.loads(offers[0]["meta"])["slots"]; assert slots and {s["start_utc"] for s in slots} <= real                   # actual availability, nothing invented
                assert B.list_bookings() == []                                                                                             # an offer is not a booking
                # under its own approval card the booking is created through the executor, then read back
                start = slots[0]["start_utc"]
                # The success fixture must attest to availability on the connected calendar. Missing
                # calendars now have a separate regression asserting that the invite is never attempted.
                net.on("POST", "oauth2.googleapis.com/token", {"access_token": "AT"})
                net.on("POST", "/freeBusy", {"calendars": {"primary": {"busy": []}}})
                net.on("POST", "/events", {"id": "EV-A", "status": "confirmed", "htmlLink": "https://cal/a"})
                a_ = BK.propose_book({"email": SAM, "start": start, "minutes": 45, "title": "Initial physio assessment"}, OWNER)
                assert a_["status"] == "awaiting" and not [c for c in net.calls if c["url"].endswith("/events")]
                done = hub.decide(a_["id"], "approved", OWNER); assert done["status"] == "done", done
                rec = B.get(done["result"]["booking_id"]); assert rec["state"] == "confirmed" and rec["provider_event_id"] == "EV-A" and rec["readback"]["id"] == "EV-A" and rec["start_utc"] == start
                ics = B.confirmed_ics(rec); stamp = dt.datetime.fromisoformat(start.replace("Z", "+00:00")).strftime("%Y%m%dT%H%M%SZ"); assert "STATUS:CONFIRMED" in ics and stamp in ics and B.reminders_allowed(rec["id"])
                acct = v["plan"]["binding"]["calendar"]
            # the calendar's signed update for that same event settles the goal without a second booking
            hook = {"email": SAM, "signal": "webhook_signature", "event_id": "EV-A", "start": start, "account": acct["account"], "generation": acct["generation"], "minutes": 45}
            assert _signed_http(anon, t, gid, secret, "ev-2", "booking", hook, source="calendar").json()["status"] == "accepted"
            with tenancy.use(t):
                GE.drive(gid, at=GE.now() + 183)
                assert len(B.list_bookings()) == 1 and J.state_of(GE._subject(gid, SAM)) == "booking_confirmed" and GE._a_counts(GE._goal(gid))["booked_confirmed"] == 1
                assert GE.view(OWNER, gid)["status"] != "completed"                                                                         # 1 of 12 is not "met"
                # a later correction moves the same booking on the same workflow: one goal, one flow, one booking
                moved = (dt.datetime.fromisoformat(start.replace("Z", "+00:00")) + dt.timedelta(days=1)).astimezone(dt.timezone.utc).isoformat().replace("+00:00", "Z")
            assert _signed_http(anon, t, gid, secret, "ev-3", "booking", {**hook, "start": moved}, source="calendar").json()["status"] == "accepted"
            with tenancy.use(t):
                GE.drive(gid, at=GE.now() + 244)
                bks = B.list_bookings(); assert len(bks) == 1 and bks[0]["id"] == rec["id"] and bks[0]["start_utc"] == moved and bks[0]["state"] == "rescheduled"
                assert "STATUS:CONFIRMED" in B.ics(bks[0]) and J.state_of(GE._subject(gid, SAM)) == "booking_confirmed"
                assert [g["id"] for g in GE.list_goals(OWNER)] == [gid] and len(tagged_flows(gid, "qualification")) == 1
                assert len([p for p in wire.ghl.posts()]) == len(fields) and wire.stray == []                                                # nothing written twice, no unknown host
            # a signed cancellation is recorded as one, never read as a confirmation; reminders stop and the count falls
            assert _signed_http(anon, t, gid, secret, "ev-4", "booking", {**hook, "start": moved, "status": "cancelled"}, source="calendar").json()["status"] == "accepted"
            with tenancy.use(t):
                GE.drive(gid, at=GE.now() + 305)
                assert B.get(rec["id"])["state"] == "cancelled" and not B.reminders_allowed(rec["id"]) and "METHOD:CANCEL" in B.ics(B.get(rec["id"]))
                c_ = GE._a_counts(GE._goal(gid)); assert c_["booked_confirmed"] == 0 and c_["false_confirmations"] == 0
        finally:
            Wire.uninstall()

    def test_unanswered_refused_vague_and_not_ready_never_become_a_qualified_offer(self):
        with tenancy.use(tenant()):
            _, gid = _ready_a(); t0 = _noon()
            _enquiry(gid, "ana.demo@example.test", "n1", {"budget": "£2k-5k", "body_area": "back"}, at=t0)                                  # budget given, readiness asked but unanswered
            _enquiry(gid, "bea.demo@example.test", "n2", {"ready": "prefer not to say"}, at=t0)
            _enquiry(gid, "cal.demo@example.test", "n3", {"ready": "maybe, depends on the price"}, at=t0)
            _enquiry(gid, "dan.demo@example.test", "n4", {"ready": "not ready yet"}, at=t0)
            _enquiry(gid, "eli.demo@example.test", "n5", {"ready": "   "}, at=t0)
            _enquiry(gid, "fay.demo@example.test", "n6", {"ready": "yes"}, consent="no", at=t0)
            GE.drive(gid, at=t0)
            st = {e: _lead_state(gid, e + ".demo@example.test").get("state") for e in ("ana", "bea", "cal", "dan", "eli", "fay")}
            assert st["ana"] == "awaiting_answer" and st["eli"] == "awaiting_answer" and st["dan"] == "not_qualified" and st["fay"] == "no_consent", st
            assert st["bea"].startswith("person") and st["cal"].startswith("person"), st                                                       # a person reads these, never a guess
            assert _offers() == [] and B.list_bookings() == []
            GE.drive(gid, at=t0 + 49 * 3600)
            assert _lead_state(gid, "ana.demo@example.test")["state"] == "person_no_answer"                                                    # silence is never a yes or a no
            # the same normaliser the money answers go through: a refusal is unknown, a range keeps both ends
            assert SALES.parse_money("prefer not to say")["status"] == "unknown" and SALES.parse_money("£2k-5k")["low"] == 2000 and SALES.parse_money("£2k-5k")["high"] == 5000

    def test_collision_and_dst_ambiguity_hold_and_availability_is_never_fabricated(self):
        with tenancy.use(tenant()):
            a, gid = _ready_a(); slots = GE._item(gid, "slots"); t0 = _noon(); all_ = slots["slots"]; assert len(all_) >= 4
            first = dt.datetime.fromisoformat(all_[0]["start_utc"].replace("Z", "+00:00"))
            B.request_window("other.demo@example.test", first, 45, "Europe/London", "Held", account_id=slots["account"], generation=slots["generation"], mode="live")
            _enquiry(gid, "ola.demo@example.test", "c1", at=t0); GE.drive(gid, at=t0)
            offered = json.loads(_offers()[0]["meta"])["slots"]; assert all_[0]["start_utc"] not in [s["start_utc"] for s in offered] and offered     # a held time is busy
            for s in all_:
                st = dt.datetime.fromisoformat(s["start_utc"].replace("Z", "+00:00"))
                if not B.holds(st, st + dt.timedelta(minutes=s["minutes"]), account=slots["account"]): B.request_window("h" + uuid.uuid4().hex[:6] + "@example.test", st, s["minutes"], "Europe/London", "Held", account_id=slots["account"], generation=slots["generation"], mode="live")
            _enquiry(gid, "pia.demo@example.test", "c2", at=t0 + 1); GE.drive(gid, at=t0 + 1)
            assert _lead_state(gid, "pia.demo@example.test")["offer"] == "no_free_times" and len(_offers()) == 1
            # a booking update with a clock time that happens twice is not guessed at: no confirmation and no journey move
            b = GE.view(OWNER, gid)["plan"]["binding"]["calendar"]; _enquiry(gid, "qas.demo@example.test", "c3", at=t0 + 2)
            send(gid, "booking", {"email": "qas.demo@example.test", "signal": "webhook_signature", "event_id": "dst-1", "start": "2027-10-31T01:30", "tz": "Europe/London", "account": b["account"], "generation": b["generation"]}, "c4", source="calendar", at=t0 + 3)
            GE.drive(gid, at=t0 + 3)
            assert "AmbiguousLocalTime" in db.q("SELECT outcome FROM ge_events WHERE event_id='c4'", one=True)["outcome"]
            assert not [x for x in B.list_bookings(attendee="qas.demo@example.test")] and J.state_of(GE._subject(gid, "qas.demo@example.test")) != "booking_confirmed"
            for start in ("2027-03-28T01:30",):
                with pytest.raises(B.NonexistentLocalTime): B.request_window("r.demo@example.test", start, 30, "Europe/London", "x", account_id="a", generation="g", mode="live")
        with tenancy.use(tenant()):                                                                                                             # no calendar: an owner call-back, no invented times
            fx = physio(); fx["calendar"]["connected"] = False
            a, gid = _ready_a(fx); assert steps(GE.view(OWNER, gid))["slots"] == "blocked" and GE._item(gid, "slots") is None
            _enquiry(gid, "tom.demo@example.test", "d1", at=_noon()); GE.drive(gid, at=_noon())
            assert _offers() == [] and _lead_state(gid, "tom.demo@example.test").get("offer") == "owner_callback"

    def test_revoked_integration_changed_generation_and_changed_price_all_hold(self):
        with tenancy.use(tenant()):
            a, gid = _ready_a(); t0 = _noon()
            a.fx["calendar"]["connected"] = False                                                                                               # revoked between the plan and the lead
            _enquiry(gid, "uma.demo@example.test", "r1", at=t0); GE.drive(gid, at=t0)
            assert _offers() == [] and B.list_bookings() == [] and GE.view(OWNER, gid)["version"] > 1 and GE.view(OWNER, gid)["plan"]["state"] == "proposed"
        with tenancy.use(tenant()):
            a, gid = _ready_a(); t0 = _noon(); v1 = GE.view(OWNER, gid)["version"]; b1 = GE.view(OWNER, gid)["plan"]["binding"]["calendar"]
            a.reconnect_calendar("g2")
            _enquiry(gid, "vic.demo@example.test", "r2", at=t0); GE.drive(gid, at=t0); v = GE.view(OWNER, gid)
            assert v["version"] > v1 and v["plan"]["binding"]["calendar"]["generation"] == "g2" and v["plan"]["state"] == "proposed"               # the old grant did not carry
            assert _offers() == []
            send(gid, "booking", {"email": "vic.demo@example.test", "signal": "webhook_signature", "event_id": "old-gen", "start": _iso(_day(2, 9)), "account": b1["account"], "generation": b1["generation"]}, "r3", source="calendar", at=t0 + 1)
            GE.drive(gid, at=t0 + 1); assert B.list_bookings() == []
            GE.approve_plan(OWNER, gid, GE.view(OWNER, gid)["version"]); GE.drive(gid, at=t0 + 1)                                                 # only the owner's new approval lets the held events apply
            assert B.list_bookings() == [] and "refused" in db.q("SELECT outcome FROM ge_events WHERE event_id='r3'", one=True)["outcome"]
            assert all(json.loads(o["meta"])["generation"] == "g2" for o in _offers())
            n_offers = len(_offers()); a.fx["offer"]["price"] = "75.00"
            _enquiry(gid, "zed.demo@example.test", "r4", at=t0 + 2); GE.drive(gid, at=t0 + 2); v = GE.view(OWNER, gid)                             # the next lead after the price moved
            assert len(_offers()) == n_offers
            assert v["plan"]["binding"]["price"] == "75.00" and v["plan"]["state"] == "proposed" and any("offer price changed" in e["summary"] for e in events(gid))

    def test_opt_out_reply_or_signed_event_withdraws_the_open_offer_and_suppresses(self):
        """Regression: a signed opt_out event was accepted and then ignored on goal A, and an opt-out or not-ready reply left the drafted offer open for approval."""
        with tenancy.use(tenant()):
            _, gid = _ready_a(); t0 = _noon()
            for who, eid in (("wes", "o1"), ("xan", "o2"), ("yan", "o3")): _enquiry(gid, f"{who}.demo@example.test", eid, at=t0)
            GE.drive(gid, at=t0); assert len(_offers("pending")) == 3
            send(gid, "reply", {"email": "wes.demo@example.test", "text": "stop emailing me"}, "o4", at=t0 + 1)
            send(gid, "opt_out", {"email": "xan.demo@example.test"}, "o5", at=t0 + 1)
            send(gid, "reply", {"email": "yan.demo@example.test", "text": "not ready yet"}, "o6", at=t0 + 1)
            GE.drive(gid, at=t0 + 1)
            assert _lead_state(gid, "wes.demo@example.test")["state"] == "opted_out" and _lead_state(gid, "xan.demo@example.test")["state"] == "opted_out"
            assert _lead_state(gid, "yan.demo@example.test")["state"] == "not_qualified" and _offers("pending") == []
            assert {o["status"] for o in _offers()} == {"rejected"}
            # an approval tap that arrives afterwards cannot revive it, and a later reply does not reopen an opted-out person
            assert db.decide(_offers()[0]["id"], "approved", by="boss")["status"] == "rejected"
            send(gid, "reply", {"email": "wes.demo@example.test", "text": "yes please"}, "o7", at=t0 + 2); GE.drive(gid, at=t0 + 2)
            assert _lead_state(gid, "wes.demo@example.test")["state"] == "opted_out" and _offers("pending") == []
            # an opt-out for someone with no enquiry is recorded so a later enquiry cannot reach an offer
            send(gid, "opt_out", {"email": "zed.demo@example.test"}, "o8", at=t0 + 3); _enquiry(gid, "zed.demo@example.test", "o9", at=t0 + 4); GE.drive(gid, at=t0 + 4)
            assert _lead_state(gid, "zed.demo@example.test")["state"] == "opted_out" and _offers("pending") == []

    def test_quiet_hours_duplicate_and_out_of_order_events_hold_correctly(self):
        with tenancy.use(tenant()):
            _, gid = _ready_a(); night = _day(1, 23, 15).timestamp()
            for _x in range(2): _enquiry(gid, "nia.demo@example.test", "q1", at=night)
            GE.drive(gid, at=night); GE.drive(gid, at=night + 30)
            offers = _offers(); assert len(offers) == 1
            hold = json.loads(offers[0]["meta"])["hold_until"]; assert hold and dt.datetime.fromtimestamp(hold, LON).hour == 8
            # out of order: the calendar's signed booking arrives before the enquiry that led to it; a reply with no enquiry is ignored
            b = GE.view(OWNER, gid)["plan"]["binding"]["calendar"]; t0 = _noon()
            assert send(gid, "reply", {"email": "oli.demo@example.test", "text": "yes"}, "q2", at=t0)[1]["status"] == "accepted"
            hook = {"email": "oli.demo@example.test", "signal": "webhook_signature", "event_id": "ooo-1", "start": _iso(_day(3, 9)), "account": b["account"], "generation": b["generation"]}
            send(gid, "booking", hook, "q3", source="calendar", at=t0); GE.drive(gid, at=t0)
            assert "not an open enquiry" in db.q("SELECT outcome FROM ge_events WHERE event_id='q2'", one=True)["outcome"] or "ignored" in db.q("SELECT outcome FROM ge_events WHERE event_id='q2'", one=True)["outcome"]
            bk = B.list_bookings(attendee="oli.demo@example.test"); assert len(bk) == 1 and B.is_confirmed(bk[0])
            assert J.state_of(GE._subject(gid, "oli.demo@example.test")) == "booking_confirmed" and _lead_state(gid, "oli.demo@example.test")["state"] == "booked"
            _enquiry(gid, "oli.demo@example.test", "q4", at=t0 + 1); send(gid, "booking", hook, "q5", source="calendar", at=t0 + 1); GE.drive(gid, at=t0 + 1)
            assert len(B.list_bookings(attendee="oli.demo@example.test")) == 1 and _lead_state(gid, "oli.demo@example.test")["state"] == "booked"     # the late enquiry cannot undo or duplicate it
            assert not [o for o in _offers("pending") if o["recipient"] == "oli.demo@example.test"]                                                 # nor offer times to someone already booked
            # a client-reported "I booked" is a claim, not a booking
            send(gid, "booking", {"email": "pat.demo@example.test", "signal": "self_reported"}, "q6", source="crm", at=t0 + 2); GE.drive(gid, at=t0 + 2)
            assert B.list_bookings(attendee="pat.demo@example.test") == []
            # a bad signature and a stale timestamp never reach the event table
            raw = json.dumps({"event_id": "q7", "type": "enquiry", "data": {}}).encode(); ts = str(int(GE.now()))
            assert GE.ingest(gid, raw, {"X-Goal-Timestamp": ts, "X-Goal-Signature": "0" * 64})[0] == 401 and not db.q("SELECT 1 FROM ge_events WHERE event_id='q7'", one=True)

    def test_unknown_post_and_a_killed_worker_never_duplicate_a_crm_effect_or_a_flow(self):
        with tenancy.use(tenant()):                                                                                                             # answer lost before the write
            a = adapter("physio-A", physio()); gid = GE.intake(OWNER, A_GOAL)["id"]; GE.drive(gid); GE.approve_plan(OWNER, gid, 1)
            db.decide(db.q("SELECT id FROM queue WHERE kind='goal-external-change'", one=True)["id"], "approved", by="boss")
            a.fail_next_write = "timeout_before"; GE.drive(gid)
            for _x in range(2): GE._READY.clear(); goals._INFLIGHT.clear(); GE.drive(gid)                                                        # restart twice while the outcome is unknown
            eff = [e for e in GE.effects(gid) if e["kind"] == "crm_field"]; assert a.writes == [] and [e["state"] for e in eff] == ["unknown"] and "outcome_unknown" in kinds(gid)
            GE.resolve_effect(OWNER, gid, eff[0]["key"], "did_not_happen"); GE.drive(gid); assert len(a.writes) == 1
        with tenancy.use(tenant()):                                                                                                             # answer lost after the write, then a restart
            a = adapter("physio-A", physio()); gid = GE.intake(OWNER, A_GOAL)["id"]; GE.drive(gid); GE.approve_plan(OWNER, gid, 1)
            db.decide(db.q("SELECT id FROM queue WHERE kind='goal-external-change'", one=True)["id"], "approved", by="boss")
            a.fail_next_write = "timeout"; GE.drive(gid); GE._READY.clear(); goals._INFLIGHT.clear(); GE.drive(gid); GE.drive(gid)
            assert len(a.writes) == 1 and steps(GE.view(OWNER, gid))["crm_fields"] == "done"
        with tenancy.use(tenant()):                                                                                                             # a worker died holding the flow-build claim
            a = adapter("physio-A", physio()); gid = GE.intake(OWNER, A_GOAL)["id"]; rid = run_id(gid); stp = _dead_claim(rid, "ge_build_flow")
            GE._READY.clear(); goals._INFLIGHT.clear(); GE.drive(gid)
            assert steps(GE.view(OWNER, gid))["flow"] == "unknown" and tagged_flows(gid, "qualification") == []
            goals.control(rid, "resolve_unknown", OWNER, stp["id"], "retry"); GE.drive(gid); assert len(tagged_flows(gid, "qualification")) == 1
            GE.approve_plan(OWNER, gid, 1); db.decide(db.q("SELECT id FROM queue WHERE kind='goal-external-change'", one=True)["id"], "approved", by="boss"); GE.drive(gid)
            _enquiry(gid, "kim.demo@example.test", "w1", at=_noon()); GE.drive(gid, at=_noon()); GE._READY.clear(); goals._INFLIGHT.clear(); GE.drive(gid, at=_noon() + 1)
            assert len(_offers()) == 1                                                                                                            # restart after the draft: no second message

    def test_an_approved_offer_is_sent_once_through_the_executor_and_only_as_approved(self):
        with tenancy.use(tenant()):
            _, gid = _ready_a(); t0 = _noon(); _enquiry(gid, SAM, "s1", at=t0); GE.drive(gid, at=t0)
            assert not _ex("payload LIKE ?", f"%{SAM}%")    # drafted: nothing goes out
            q = _offers()[0]; db.decide(q["id"], "approved", by="boss"); GE.drive(gid, at=t0 + 60); GE.drive(gid, at=t0 + 120)
            rows = _ex("area='email_send' AND payload LIKE ?", f"%{SAM}%")
            assert len(rows) == 1 and rows[0]["op"] == "send"                                                         # once, through the guarded executor
            p = json.loads(rows[0]["payload"]); assert p["to"] == [SAM] and p["body"] == q["body"]                    # exactly what the owner saw
            ld = _lead_state(gid, SAM); assert ld["offer"] in ("sent", "send_failed") and ld["offer_action"] == rows[0]["id"]
            if ld["offer"] == "sent": assert rows[0]["mode"] == "practice"                                            # a fake provider never reads as a live send

    def test_an_approved_offer_stops_if_the_lead_opts_out_or_a_time_has_gone(self):
        with tenancy.use(tenant()):
            _, gid = _ready_a(); t0 = _noon(); _enquiry(gid, SAM, "s1", at=t0); GE.drive(gid, at=t0)
            db.decide(_offers()[0]["id"], "approved", by="boss")
            send(gid, "opt_out", {"email": SAM}, "o1", at=t0 + 30); GE.drive(gid, at=t0 + 60)
            assert _lead_state(gid, SAM)["state"] == "opted_out" and not _ex("area='email_send' AND payload LIKE ?", f"%{SAM}%")
        with tenancy.use(tenant()):
            _, gid = _ready_a(); t0 = _noon(); _enquiry(gid, SAM, "s1", at=t0); GE.drive(gid, at=t0)
            q = _offers()[0]; db.decide(q["id"], "approved", by="boss"); m = json.loads(q["meta"]); first = dt.datetime.fromisoformat(m["slots"][0]["start_utc"].replace("Z", "+00:00"))
            B.request_window("other.demo@example.test", first, 45, "Europe/London", "Held", account_id=m["account"], generation=m["generation"], mode="live"); GE.drive(gid, at=t0 + 60)
            assert _lead_state(gid, SAM)["offer"] == "held_times_changed" and not _ex("area='email_send' AND payload LIKE ?", f"%{SAM}%")

    def test_a_lead_choosing_a_time_makes_one_gated_booking_request_and_books_nothing_yet(self):
        with tenancy.use(tenant()):
            _, gid = _ready_a(); t0 = _noon(); _enquiry(gid, SAM, "s1", at=t0); GE.drive(gid, at=t0)
            s = json.loads(_offers()[0]["meta"])["slots"]; label = s[0]["label"]
            send(gid, "reply", {"email": SAM, "text": f"Yes, {label} works for me"}, "s2", at=t0 + 60); GE.drive(gid, at=t0 + 60)
            send(gid, "reply", {"email": SAM, "text": f"Yes, {label} works for me"}, "s3", at=t0 + 90); GE.drive(gid, at=t0 + 90)
            rows = _ex("area='booking' AND payload LIKE ?", f"%{SAM}%")
            assert len(rows) == 1 and rows[0]["status"] == "awaiting" and json.loads(rows[0]["payload"])["start"].startswith(s[0]["start_utc"][:16])
            assert not B.list_bookings(attendee=SAM) and _lead_state(gid, SAM)["state"] == "qualified"     # a request is not a booking
            send(gid, "opt_out", {"email": SAM}, "o9", at=t0 + 120); GE.drive(gid, at=t0 + 120)
            assert db.q("SELECT status FROM ex_actions WHERE id=?", (rows[0]["id"],), one=True)["status"] == "rejected"   # opting out withdraws the pending booking

    def test_two_times_or_a_refusal_never_become_a_booking(self):
        with tenancy.use(tenant()):
            _, gid = _ready_a(); t0 = _noon(); _enquiry(gid, SAM, "s1", at=t0); GE.drive(gid, at=t0)
            s = json.loads(_offers()[0]["meta"])["slots"]
            send(gid, "reply", {"email": SAM, "text": f"Either {s[0]['label']} or {s[1]['label']}"}, "s2", at=t0 + 60); GE.drive(gid, at=t0 + 60)
            assert _lead_state(gid, SAM)["state"] == "person"
            _enquiry(gid, "kim.demo@example.test", "k1", at=t0); GE.drive(gid, at=t0)
            send(gid, "reply", {"email": "kim.demo@example.test", "text": f"not ready, {s[0]['label']} is no good"}, "k2", at=t0 + 60); GE.drive(gid, at=t0 + 60)
            assert not _ex("area='booking' AND payload LIKE ?", "%kim.demo%")

    def test_qualified_answers_reach_the_crm_contact_only_under_their_own_approved_card(self):
        with tenancy.use(tenant()):
            a, gid = _ready_a(); t0 = _noon(); before = len(a.writes)
            _enquiry(gid, SAM, "s1", {"body_area": "knee", "pain_duration": "3 weeks", "ready": "Yes please", "budget": ""}, at=t0); GE.drive(gid, at=t0)
            assert len(a.writes) == before                                                                              # nothing written before the tap
            card = db.q("SELECT * FROM queue WHERE kind='goal-crm-contact'", one=True); assert "knee" in card["body"] and SAM in card["body"] and "budget" not in card["body"]
            db.decide(card["id"], "approved", by="boss"); GE.drive(gid, at=t0 + 60); GE.drive(gid, at=t0 + 120)
            w = [x for x in a.writes if x["op"] == "update_contact"]
            assert len(w) == 1 and w[0]["email"] == SAM and set(w[0]["fields"].values()) >= {"knee", "3 weeks"} and "" not in w[0]["fields"].values()
            assert _lead_state(gid, SAM)["crm_write"] == "done"

    def test_a_crm_contact_write_with_an_unclear_outcome_is_held_not_repeated(self):
        with tenancy.use(tenant()):
            a, gid = _ready_a(); t0 = _noon(); _enquiry(gid, SAM, "s1", {"body_area": "knee", "ready": "Yes please"}, at=t0); GE.drive(gid, at=t0)
            db.decide(db.q("SELECT id FROM queue WHERE kind='goal-crm-contact'", one=True)["id"], "approved", by="boss")
            a.fail_next_write = "timeout_before"; GE.drive(gid, at=t0 + 60); GE.drive(gid, at=t0 + 120)
            assert _lead_state(gid, SAM)["crm_write"] == "unknown" and not [x for x in a.writes if x["op"] == "update_contact"]

    def test_no_official_integration_plans_a_browser_step_that_asks_for_the_site_and_never_fakes_it(self, monkeypatch):
        from operator_ai.agentpc import browser_session as bsn
        with tenancy.use(tenant()):
            fx = physio(); fx["crm"] = {"connected": False}
            adapter("physio-A", fx); v = GE.intake(OWNER, A_GOAL)
            assert any(s["kind"] == "browser_fallback" for s in v["plan"]["steps"])
            GE.drive(v["id"]); GE.approve_plan(OWNER, v["id"], 1); GE.drive(v["id"])
            assert steps(GE.view(OWNER, v["id"]))["crm_browser"] == "blocked"                                           # no address given: asked for, not invented
        started = []
        class S:
            def public(self): return {"id": "br1"}
        monkeypatch.setattr(bsn.MANAGER, "start", lambda *a, **k: started.append(k) or S())
        monkeypatch.setattr(bsn, "capabilities", lambda *a, **k: {"state": "available"})
        with tenancy.use(tenant()):
            fx = physio(); fx["crm"] = {"connected": False}
            adapter("physio-B", fx); v = GE.intake(OWNER, {**A_GOAL, "adapter": "physio-B", "resources": {**(A_GOAL.get("resources") or {}), "crm_url": "https://crm.example.test/login"}})
            GE.drive(v["id"]); GE.approve_plan(OWNER, v["id"], 1); GE.drive(v["id"])
            assert not started                                                                                          # waits for the owner's approval of the exact site
            card = next(r for r in db.q("SELECT * FROM queue WHERE kind='goal-external-change'") if "crm.example.test" in r["subject"])
            db.decide(card["id"], "approved", by="boss"); GE.drive(v["id"], at=time.time() + 70)   # the waiting step rechecks its approval a minute later
            assert len(started) == 1 and started[0]["start_url"].startswith("https://crm.example.test") and steps(GE.view(OWNER, v["id"]))["crm_browser"] == "done"


# ==================================================================================================================
# Scenario 5: education-business full goal B and webinar
#
# EXERCISED HERE: goal_engine with a labelled ControlledAdapter, generated artifacts, webinar_system (event, registration, room HTML and /w routes, segments, series rollover) and
# webinarrun (hosted register / room / replay routes, publish gate, cancel, offer deadlines). Attendees are DEMO rows; the "room" is the app's own slide showing.
# NEEDS A REAL EXTERNAL STEP: a real owned business and its rights, real mail and calendar links to nominated attendees, a real broadcast with real media and staffed Q&A, real payment or
# entitlement updates, an approved public domain. Zoom and YouTube adapters report unsupported here and the test asserts that; nothing below is a broadcast.
# Goal B publish and the content-hash binding are built; the tests below assert them with stand-in adapters (CONTROLLED).
# ==================================================================================================================
WB_ASK = "run a webinar on overcoming dental anxiety for nervous adult patients for my offer: sedation-first check-up"


def _b_event(gid): return json.loads(db.q("SELECT data FROM ge_items WHERE goal_id=? AND key='event'", (gid,), one=True)["data"])["eid"]
def _wb_build(text="run a webinar for busy dads over 35 on losing 10 kg without living in the gym"):
    from tests.test_webinar_states import _build
    return _build(text)
@pytest.fixture()
def wb_offline(monkeypatch):
    monkeypatch.setattr(llm, "budget_zero", lambda: True)
    from operator_ai import oauth_connect
    monkeypatch.setattr(oauth_connect, "public_base", lambda r=None: "https://pub.example")
    monkeypatch.setattr(WR, "sms_ok", lambda: False)


class TestScenario5EducationGoal:
    def test_a_different_business_gets_its_own_webinar_goal_register_room_replay_segments_and_rollover(self, app, wb_offline):
        # goal A ran in another workspace; none of it may colour goal B
        ta = tenant()
        with tenancy.use(ta): _ready_a()
        tb = tenant(); now = time.time()
        with tenancy.use(tb):
            a = adapter("pottery-B", pottery()); v = GE.intake(OWNER, b_goal()); gid = v["id"]
            assert v["questions"] == [] and v["plan"]["outcome"] == "webinar_funnel" and v["plan"]["strategy"]["chosen"]["id"] == "warm_recorded_showing"      # inventory selects warm, not live
            rej = {r["id"]: r["why"] for r in v["plan"]["strategy"]["rejected"]}; assert "no supported live hosting" in rej["live_with_live_qa"] and "0.00" in rej["cold_paid_traffic"]
            assert not {s["kind"] for s in v["plan"]["steps"]} & {"qualify_design", "crm_mapping", "crm_field", "prepare_slots", "follow_updates"} and "physio" not in json.dumps(v).lower() and "riverside" not in json.dumps(v).lower()
            v = GE.view(OWNER, GE.drive(gid)["id"]); assert v["status"] == "completed" and "no webinar broadcast or attendance" in v["evaluation"]["not_claimed"]
            eid = _b_event(gid); ev = WS.load(eid); assert ev["plan"]["variant"] == "recorded" and ev["plan"]["live_qa"] is False and "DEMO" in ev["label"]
            d = GE.artifact_dir(gid); assert {"register.html", "confirm.html", "deck.html", "event.ics", "replay.html"} <= {x.name for x in d.iterdir()} and GE.validate_artifacts(gid, eid, v["deadline"]) == []
            assert WS.people(eid) == {} and WS.stats(eid)["attended"] == 0                                                                                     # no fabricated attendees
            assert WS.adapters()["zoom_webinar"]["supported"] is False                                                                                        # no broadcast claim
            # real follow-through through signed events: registration, one row per person, a purchase separates them
            assert send(gid, "registration", {"email": "jo.demo@example.test", "name": "Jo (DEMO)"}, "r1")[1]["status"] == "accepted"
            assert send(gid, "registration", {"email": "jo.demo@example.test", "name": "Jo (DEMO)"}, "r1")[1]["status"] == "duplicate"
            send(gid, "registration", {"email": "max.demo@example.test", "name": "Max (DEMO)"}, "r2"); send(gid, "registration", {"email": "lia.demo@example.test", "name": "Lia (DEMO)"}, "r3")
            GE.tick(); ppl = WS.people(eid); assert set(ppl) == {"jo.demo@example.test", "max.demo@example.test", "lia.demo@example.test"}
            jo = ppl["jo.demo@example.test"]["token"]; mx = ppl["max.demo@example.test"]["token"]
            c = _client(app)
            before = c.get(f"/w/{eid}/room?r={jo}").text; assert "STARTS SOON" in before and not re.search(r"\bLIVE\b", before)                               # a recording is never called live
            assert c.get(f"/w/{eid}/chat").json()["messages"] == []                                                                                            # no planted questions
            ics = c.get(f"/w/{eid}/event.ics"); assert ics.headers["content-type"].startswith("text/calendar") and dt.datetime.fromtimestamp(ev["when"]["starts"], dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ") in ics.text
            ev = WS.load(eid); ev["when"]["starts"] = time.time() - 60; WS.save(ev)                                                                             # the showing has started
            during = c.get(f"/w/{eid}/room?r={jo}").text; assert "NOW SHOWING" in during and not re.search(r"\bLIVE\b", during)
            assert c.post(f"/w/{eid}/ping", json={"r": jo, "s": 15}).json()["ok"] and c.post(f"/w/{eid}/ping", json={"r": mx, "s": 15}).json()["ok"] and c.post(f"/w/{eid}/offer", json={"r": jo}).json()["ok"]
            c.post(f"/w/{eid}/chat", json={"r": "not-a-registrant", "text": "from a visitor"})                                                                 # the room's open chat: labelled Guest, never counted as an attendee
            assert [m["name"] for m in c.get(f"/w/{eid}/chat").json()["messages"] if m["text"] == "from a visitor"] == ["Guest"] and "not-a-registrant" not in json.dumps(WS.people(eid))
            send(gid, "purchase", {"email": "max.demo@example.test"}, "r4"); GE.tick()
            seg = WS.segments(eid); assert [r["email"] for r in seg["attended"]] == ["jo.demo@example.test"] and [r["email"] for r in seg["no_show"]] == ["lia.demo@example.test"] and [r["email"] for r in seg["bought"]] == ["max.demo@example.test"]
            s = WS.stats(eid); assert s["attended"] == 2 and s["offer_clicks"] == 1 and s["no_show"] == 1
            assert "REPLAY" in c.get(f"/w/{eid}/room?r={jo}&replay=1").text
            # the replay page generated for goal B is the slides when there is no recording, said plainly
            assert "<video" not in (d / "replay.html").read_text(encoding="utf-8")
            # next event: one rollover however many workers retry, old links stay honest, registrants stay with the old event
            sr = WS.series_create(WB_ASK, OWNER, {"type": "warm", "template": "warm", "tz": "Europe/London", "time": "19:00", "cadence": "twice_weekly", "weekdays": [1, 5]}, now=now)
            cur = sr["current"]; reg = WS.register(cur["id"], "DEMO Series", "series.demo@example.test")
            r1, r2 = WS.rollover(sr["id"], now=cur["starts"] + 60), WS.rollover(sr["id"], now=cur["starts"] + 61); assert r1["version"] == r2["version"] == 2 and r1["current"]["id"] != cur["id"]
            old = WS.load(cur["id"]); assert old["status"] == "superseded" and "This showing has finished" in WS.room_html(old, reg["token"]) and "NOW SHOWING" not in WS.room_html(old, reg["token"])
            assert WS.people(r1["current"]["id"]) == {}                                                                                                         # the next event starts empty
            assert a.writes == [] and db.q("SELECT COUNT(*) n FROM queue WHERE kind LIKE 'goal-%' AND NOT (kind='goal-publish' AND status='pending')", one=True)["n"] == 0 and not _ex("area='publish_site'")                                          # goal B took no external action

    def test_no_host_staff_or_license_broken_link_and_fake_live_claims_fail_honestly(self):
        with tenancy.use(tenant()):
            adapter("pottery-B", pottery(staffing={"hosts": 0, "moderators": 0}))
            v = GE.intake(OWNER, b_goal())                                                                                                                    # regression: this raised TransitionError at intake
            assert v["status"] == "incomplete" and v["plan"] is None and any(e["kind"] == "blocker" and "No strategy fits" in e["summary"] for e in events(v["id"]))
            assert db.q("SELECT COUNT(*) n FROM queue", one=True)["n"] == 0
            p = WS.plan(WB_ASK, OWNER, owner=True, variant="live", qa_staffed=False); assert not p["live_qa"] and "live Q&A" not in json.dumps(p["slides"])       # no staff, no promise
            assert WS.plan(WB_ASK, OWNER, owner=True, variant="live", qa_staffed=True)["live_qa"]
        with tenancy.use(tenant()):
            adapter("pottery-B", pottery()); gid = GE.intake(OWNER, b_goal())["id"]; GE.drive(gid); eid = _b_event(gid); d = GE.artifact_dir(gid)
            (d / "event.ics").unlink(); reg = d / "register.html"; reg.write_text(reg.read_text(encoding="utf-8").replace("</body>", "<p>Join us live! Only 3 spots left.</p></body>"), encoding="utf-8")
            f = GE.validate_artifacts(gid, eid); assert any("event.ics" in x for x in f) and any("calls a recorded session live" in x for x in f) and any("scarcity" in x for x in f)
        with tenancy.use(tenant()):                                                                                                                             # inaccessible media blocks only its branch
            adapter("pottery-B", pottery(recording={"url": "https://media.example.test/private.mp4", "accessible_urls": []}))
            gid = GE.intake(OWNER, b_goal())["id"]; v = GE.view(OWNER, GE.drive(gid)["id"]); assert steps(v)["replay"] == "blocked" and v["status"] == "partial"
        assert WS.adapters()["zoom_webinar"]["supported"] is False                                                                                             # a license we don't have stays unsupported

    def test_late_signup_no_past_due_blast_reschedule_cancel_and_consent(self, app, wb_offline):
        with tenancy.use(tenant()):
            ev = WS.create(WB_ASK, OWNER, starts=time.time() + 2 * 3600); r = WS.register(ev["id"], "DEMO Late", "late.demo@example.test")
            WS.queue_person(ev["id"], r, base="https://pub.example")
            rows = db.q("SELECT meta FROM queue WHERE agent='webinar_system'"); whens = [json.loads(x["meta"])["when"] for x in rows]
            assert "24h before" not in whens and "confirm" in whens and all(json.loads(x["meta"]).get("send_at", time.time()) >= time.time() - 60 or json.loads(x["meta"])["when"] == "confirm" for x in rows)
            before = db.q("SELECT id FROM queue WHERE agent='webinar_system' AND status='pending'")
            new = time.time() + 5 * 86400; res = WS.reschedule(ev["id"], new, by="boss"); assert res["withdrawn"] == len(before)
            assert WS.load(ev["id"])["schedule_version"] == 1 and len(WS.people(ev["id"])) == 1
            # an opt-out sticks, a cancelled event never shows a running room, past-due no-show drafts are not sent late
            assert WS.opt_out(ev["id"], r["token"]) >= 1 and WS.queue_person(ev["id"], WS.people(ev["id"])[r["email"]]) == 0
            e3 = WS.load(ev["id"]); e3["status"] = "cancelled"; WS.save(e3); h = WS.room_html(e3, r["token"]); assert "Cancelled" in h and "NOW SHOWING" not in h and WS.suppress_reason(e3, {"token": "x"}) == "event cancelled"
        # DST and timezone: a clock time that does not exist or happens twice is flagged, not converted
        se = {"type": "cold", "tz": "Europe/London", "cadence": "twice_weekly", "weekdays": [6], "time": "01:30"}
        assert sum(o["nonexistent"] for o in WS.occurrences(se, 2026, 3)) == 1 and sum(o["ambiguous"] for o in WS.occurrences(se, 2026, 10)) == 1
        # hosted run: text reminders need the registrant's consent and a compliant sender; a cancelled run has no room and no late drafts
        t, m = _wb_build()
        with tenancy.use(t):
            slug = m["slug"]; WR.request_publish(slug, OWNER); m = WR.load(slug)
            tok = WR.register(m, {"name": "Demo Reg", "email": "demo.reg@example.test", "phone": "+447700900123"}, {})
            assert WR.queue_sms(m, WR._reg(m, tok)) == [] and not db.q("SELECT 1 FROM queue WHERE channel='sms'", one=True)
            WR.cancel(m, OWNER["username"], "host unwell"); m = WR.load(slug)
            assert m["cancelled"]["withdrawn_drafts"] >= 1 and WR.run_one(m, now=m["event"]["starts"] + 600) == 0 and WR.queue_post(m, WR._reg(m, tok), now=m["event"]["starts"] + 7200) == []
        c = _client(app); h = c.get(f"/s/{slug}/room?r={tok}").text; assert "cancelled" in h.lower() and "badge live" not in h and "Starts in" not in h

    def test_publish_gate_recorded_label_and_a_deadline_that_refresh_cannot_reset(self, app, wb_offline):
        t, m = _wb_build(); slug = m["slug"]; c = _client(app)
        pre = c.get(f"/s/{slug}/register"); assert not m.get("published") and "noindex" in pre.headers["x-robots-tag"]                                         # before approval it is only a private preview
        with tenancy.use(t): assert WR.run_one(WR.load(slug)) == 0                                                                                             # and nothing runs
        with tenancy.use(t):
            WR.request_publish(slug, OWNER); m = WR.load(slug); assert m["published"]["url"].startswith("https://pub.example/s/") and m["lifecycle"]["state"] == "approved_publication"
            st = m["event"]["starts"]; end = st + 80 * 60; tok = WR.register(m, {"name": "Demo View", "email": "demo.view@example.test"}, {})
            WR.settings_(slug, OWNER, {"offer_expiry": {"kind": "per_viewer", "hours": 48, "shared_at": end + 72 * 3600}}); m = WR.load(slug)
            WR.ping(m, WR._reg(m, tok), "room", now=st + 60, tz="America/New_York")
            m["run"]["offer_shown"] = True; m["event"]["starts"] = time.time() - 50 * 60; WR._save(m); m = WR.load(slug)
            s1 = WR.room_state(m, WR._reg(m, tok)); assert s1["offer"] and s1["offer_deadline"]["kind"] == "per_viewer"; anchor = WR._reg(m, tok)["offer_anchor"]
            for _x in range(2): WR.room_state(WR.load(slug), WR._reg(m, tok))                                                                                     # refresh
            assert WR._reg(m, tok)["offer_anchor"] == anchor
        again = c.post(f"/s/{slug}/submit", data={"_page": "register", "name": "Demo View", "email": "DEMO.view@example.test"}, follow_redirects=False)            # public route, no ambient workspace, as in production
        assert tok in again.headers["location"]
        with tenancy.use(t):
            assert WR._reg(m, tok)["offer_anchor"] == anchor                                                                                                      # a new session or re-registration too
            assert WR.offer_deadline(WR.load(slug), WR._reg(m, tok), now=anchor + 49 * 3600)["expired"]                                                           # expired stays expired, no extension
            WR.revoke_publish(m, OWNER["username"], "approval revoked"); m = WR.load(slug); assert not m.get("published") and WR.suppressed(m)                     # revoked: back to private
        reg = c.get(f"/s/{slug}/room?r={tok}").text; assert "badge live" not in reg

    def test_goal_b_publishes_only_the_approved_hash_and_refuses_an_edit(self, monkeypatch):
        from operator_ai import exec_hub as hub
        monkeypatch.setattr(hub, "SYNC", True)
        with tenancy.use(tenant()):
            adapter("pottery-B", pottery()); v = GE.intake(OWNER, b_goal())
            assert any(s["kind"] == "publish_request" for s in v["plan"]["steps"])
            GE.drive(v["id"])                                                                                            # goal B needs no plan approval: it prepares, then asks
            card = db.q("SELECT * FROM queue WHERE kind='goal-publish'", one=True); assert card and card["status"] == "pending"
            assert not _ex("area='publish_site'")                                        # nothing goes out on the plan approval
            (GE.artifact_dir(v["id"]) / "register.html").write_text("edited after approval", encoding="utf-8")
            db.decide(card["id"], "approved", by="boss")
            rec = GE._item(v["id"], "publish"); assert rec["published"] is False and "changed" in rec["refused"]
            assert not _ex("area='publish_site'")
        with tenancy.use(tenant()):
            adapter("pottery-B", pottery()); v = GE.intake(OWNER, b_goal()); GE.drive(v["id"])
            card = db.q("SELECT * FROM queue WHERE kind='goal-publish'", one=True); db.decide(card["id"], "approved", by="boss")
            rows = _ex("area='publish_site' AND op='publish_files'"); assert len(rows) == 1
            rec = GE._item(v["id"], "publish"); assert rec["content_hash"] == json.loads(rows[0]["payload"])["content_hash"]
            if rec["published"]: assert rec["mode"] == "practice" and rec["public_readback"] is None                     # submitted is not reachable

    def test_publication_is_bound_to_a_hash_and_an_edit_after_approval_unpublishes(self, wb_offline):
        t, m = _wb_build()
        with tenancy.use(t):
            WR.request_publish(m["slug"], OWNER); m = WR.load(m["slug"])
            assert m["published"]["content_hash"] == WR.content_hash(m) and not WR.suppressed(m)
            m["copy"]["web"]["title"] = "A different promise"; WR._save(m); m = WR.load(m["slug"])
            assert not m.get("published") and "changed" in m["unpublished"]["reason"] and WR.suppressed(m)


# ==================================================================================================================
# Scenario 6: challenge, book, checkout and money truth
#
# EXERCISED HERE: ecommerce disclosure and order states, the challenge ledger on a sqlite file, book_funnel order states, refund_triage and refund_executor through exec_hub against a FakeStripe
# that keeps its own totals at the requests boundary, rev_share settlement. The readbacks are labelled fakes and the key is a test key, so even the provider mode reads "test".
# NEEDS A REAL EXTERNAL STEP: an exactly approved small live transaction and refund on an owner-controlled account, real payment and refund readback, real ticket or book delivery, real mail.
# A sandbox transaction is CONTROLLED provider acceptance, not live-mode proof; this file does not even reach a sandbox.
# ==================================================================================================================
SCOPE = "customer_event"


def _ticket_manifest(price="497.00", version=1):
    from decimal import Decimal
    gen = E.Variant("ticket_general", Decimal(price), "GBP", "in_stock", None, "DEMO-GEN", "General ticket", price_version=version)
    vip = E.Variant("ticket_vip", Decimal("997.00"), "GBP", "in_stock", None, "DEMO-VIP", "VIP ticket", price_version=version)
    p = E.Product(product_id="demo_challenge", title="DEMO 3-day challenge", variants=(gen, vip))
    terms = E.Terms(no_shipping=True, tax_inclusive=True, returns="Full refund within 14 days (DEMO)", contract_version="challenge-terms-v1")
    return E.CatalogManifest(tenant_id="t-money", account_id="acct-money", store_id="s-money", catalog_id="c-money", provider="stripe", products=(p,), terms=terms, demo=True, label="DEMO challenge")


def _readback(d, pid="ch_DEMO1", **kw):
    return {"kind": "payment_readback", "verified": True, "amount_minor": d["total_minor"], "currency": d["currency"], "disclosure_hash": d["disclosure_hash"], "payment_id": pid, **kw}


def _ledger_pay(L, pid, person, product, amount, kind="full", status="succeeded", currency="gbp"):
    rb = {"id": pid, "status": status, "amount_minor": amount, "currency": currency, "label": "DEMO readback"}
    return L.record_payment(pid, person, product, amount, currency, rb, kind=kind)


def _refund_case(charge="ch_DEMO1", amount=None, charged=49700, person="cust-demo", terms=TERMS, product="ticket_general"):
    RT.bind_charge(SCOPE, charge, person, charged, "gbp", contract_ref="contract:demo", product_ref=product, paid_at=time.time() - 3 * 86400)
    c = RT.request(OWNER, SCOPE, person, charge_ref=charge, reason="Please refund, this was not for me")
    RT.set_entitlement(SCOPE, person, product); RT.assess(c["id"], OWNER, SCOPE, terms); RT.propose(c["id"], COACH, SCOPE, amount_minor=amount); RT.approve(c["id"], OWNER, SCOPE, confirm=True)
    return c["id"]


def _run_refund(cid):
    out = RX.start(cid, OWNER, SCOPE); assert out["action"]["status"] == "awaiting"
    hub.decide(out["action"]["id"], "approved", OWNER)
    return RX.settle(cid, OWNER, SCOPE)


@pytest.fixture
def stripe(monkeypatch):
    s = FakeStripe(); s.charge()
    monkeypatch.setattr(requests, "request", s); monkeypatch.setattr(hub, "SYNC", True); monkeypatch.setattr(hub, "SLEEP", lambda x: None)
    return s


class TestScenario6MoneyTruth:
    def test_price_to_payment_to_access_to_refund_reconciles_everywhere(self, tmp_path, stripe):
        # what the buyer saw: price, currency, recurrence and contract, all bound by a hash
        m = _ticket_manifest(); d = E.checkout_disclosure(m, "demo_challenge", "ticket_general")
        assert d["can_commit"] and d["total_minor"] == 49700 and d["currency"] == "GBP" and d["contract_version"] == "challenge-terms-v1" and d["price_version"] == 1 and d["returns"]
        order = E.Order("ord-acc-1", "cust-demo", d)
        for k in ("thank_you_page", "client_success"): assert order.apply({"kind": k, "verified": True})["changed"] is False and order.entitlement == "none"
        assert order.apply(_readback(d))["state"] == "paid" and order.counts_as_revenue and not order.cash_settled
        # the same readback drives the right ticket and only the right rooms; a duplicate event grants nothing more
        L = C.ChallengeLedger(tmp_path / "c.db", "evt-acc", offer={"price_minor": 1_000_000, "currency": "gbp"})
        for p in ("cust-demo", "vip-demo", "dep-demo"): L.register(p, "Europe/London")
        _ledger_pay(L, "ch_DEMO1", "cust-demo", "ticket_general", d["total_minor"])
        assert L.process_payment("ch_DEMO1", "w1")["granted"] and L.process_payment("ch_DEMO1", "w2")["state"] == "already_granted" and len(L.entitlements("cust-demo")) == 1
        assert L.can_enter("cust-demo", "general")[0] and not L.can_enter("cust-demo", "vip")[0]
        _ledger_pay(L, "ch_VIP", "vip-demo", "ticket_vip", 99700); L.process_payment("ch_VIP", "w1"); assert L.can_enter("vip-demo", "vip")[0] and L.can_enter("vip-demo", "general")[0]
        # a deposit is collected plus receivable, never settled, until the balance arrives
        _ledger_pay(L, "ch_DEP", "dep-demo", "main_offer", 200_000, kind="deposit"); L.process_payment("ch_DEP", "w1")
        pos = L.offer_position(); assert (pos["collected_minor"], pos["receivable_minor"], pos["settled_in_full"]) == (200_000, 800_000, [])
        assert C.deposit_split(10000, 2000)["settled"] is False
        # the rev-share base is what was actually collected, the retainer is credited and nothing is paid out
        terms = RS.new_terms("DEMO Client", basis="gross", percentage=10, retainer=100, attributable_revenue="challenge sales", currency="GBP", attribution_window_days=30)
        s = RS.settle(terms, {"period": "2026-10", "receipts": [{"id": "ch_DEP", "amount": 2000, "date": "2026-10-15", "attributed_at": "2026-10-01", "received": "2026-10-15"}, {"id": "ch_DEMO1", "amount": 497, "date": "2026-10-15", "attributed_at": "2026-10-01", "received": "2026-10-15"}]})
        assert s["percentage_fee"] == "249.70" and s["fee_total"] == "249.70" and s["retainer_credit"] == "100.00" and s["executed"] is False and s["no_payment_or_fee_executed"] is True and "charge_id" not in s
        # a physical book and a digital book each need their own evidence
        ph = BF.BookOrder("b1", "cust-demo", "physical", 2900, "gbp", contact_consent=True); ph.advance("paid", {"payment_readback": {"id": "pi_b1", "status": "succeeded", "amount_minor": 2900, "currency": "gbp"}})
        with pytest.raises(BF.FulfilmentError): ph.advance("digital_delivered", {"access_readback": {"event": "download", "at": "x", "order_id": "b1"}})            # not a phantom download
        ph.advance("shipped", {"carrier": "DEMO post", "tracking": "T1"}); ph.advance("delivered", {"carrier_readback": {"status": "delivered", "tracking": "T1"}}); assert ph.delivered
        # refund: approval card, provider write once, receipt, ledger, access and communications all agree, and the test key is labelled
        with tenancy.use(tenant("stripe_pay", KEY, live=True, practice=False)):
            cid = _refund_case(); out = RX.start(cid, OWNER, SCOPE); assert stripe.posts == [] and stripe.moved() == 0
            hub.decide(out["action"]["id"], "approved", OWNER); s = RX.settle(cid, OWNER, SCOPE)
            assert s["state"] == "reconciled" and s["reconciliation"]["result"] == "full_refund_settled" and s["provider_mode"] == "test" and s["case"]["receipt"]["source"] == "executor_stripe_test_mode"
            assert len(stripe.posts) == 1 and stripe.moved() == 49700 and [r["provider_refund_id"] for r in RT.ledger("ch_DEMO1")] == ["re_DEMO1"]
            assert RT.entitlement(SCOPE, "cust-demo", "ticket_general")["status"] != "active"
            assert RX.settle(cid, OWNER, SCOPE)["state"] == "reconciled" and len(RT.ledger("ch_DEMO1")) == 1 and len(stripe.posts) == 1                             # the duplicate settles to the same thing
            out_ = C.apply_refund_outcome(L, s["case"], "ticket_general")
        assert set(out_["removed_from_rooms"]) == {"general"} and not L.can_enter("cust-demo", "general")[0]
        assert L.process_payment("ch_DEMO1", "w3")["state"] == "already_granted" and not L.can_enter("cust-demo", "general")[0]                                     # a replayed payment event does not restore access
        assert order.apply({"kind": "refund_readback", "verified": True, "refund_id": "re_DEMO1"})["state"] == "refunded"
        rec = E.reconcile_refund(order, [{"member_id": "cust-demo", "steps": [{"n": 1, "status": "pending"}]}]); assert rec["entitlement"] == "revoked" and rec["communications"] == "suppressed" and rec["stopped_proposals"] == 1

    def test_stale_price_wrong_variant_and_unverified_or_unknown_payments_grant_nothing(self, tmp_path):
        m = _ticket_manifest(); d1 = E.checkout_disclosure(m, "demo_challenge", "ticket_general")
        d2 = E.checkout_disclosure(_ticket_manifest("597.00", 2), "demo_challenge", "ticket_general"); dv = E.checkout_disclosure(m, "demo_challenge", "ticket_vip")
        assert d1["disclosure_hash"] != d2["disclosure_hash"]
        o = E.Order("o-stale", "m1", d2)
        assert not o.apply(_readback(d1))["changed"] and o.state == "initiated" and o.entitlement == "none"                                                          # paid the old price
        v = E.Order("o-var", "m1", d1); assert not v.apply(_readback(dv))["changed"] and v.entitlement == "none"                                                     # another variant's payment
        assert not v.apply({**_readback(d1), "currency": "USD"})["changed"] and not v.apply({**_readback(d1), "verified": False})["changed"]
        # a canceled order cannot be paid into access; a double event on a paid order is one payment
        k = E.Order("o-can", "m1", d1); assert k.apply({"kind": "cancel"})["state"] == "canceled" and not k.apply(_readback(d1))["changed"] and k.entitlement == "none" and k.communications == "suppressed"
        p = E.Order("o-dup", "m1", d1); p.apply(_readback(d1)); hist = len(p.history); assert not p.apply(_readback(d1))["changed"] and len(p.history) == hist
        assert not p.apply({"kind": "cancel"})["changed"] and p.state == "paid"                                                                                      # paid is refunded, not canceled
        L = C.ChallengeLedger(tmp_path / "c.db", "evt-neg", offer={"price_minor": 100_000, "currency": "gbp"}); L.register("ann", "Europe/London")
        _ledger_pay(L, "p_pending", "ann", "ticket_general", 4900, status="pending"); assert L.process_payment("p_pending", "w")["state"] == "unverified"
        L.record_payment("p_short", "ann", "ticket_general", 4900, "gbp", {"id": "p_short", "status": "succeeded", "amount_minor": 100, "currency": "gbp"}); assert L.process_payment("p_short", "w")["state"] == "unverified"
        assert L.process_payment("p_unknown", "w")["state"] == "unknown_payment" and L.can_enter("ann", "general") == (False, "no active ticket")
        # another person's link and a revoked member open nothing
        for pid, who in (("t1", "ann"), ("t2", "bob")):
            L.register(who, "Europe/London"); _ledger_pay(L, pid, who, "ticket_general", 4900); L.process_payment(pid, "w")
        link = L.room_link("ann", "general"); assert link and L.verify_link(link, "ann")[0] and L.verify_link(link, "bob") == (False, "not this person's link")
        L.revoke("ann", "revoked"); assert not L.can_enter("ann", "general")[0] and L.room_link("ann", "general") is None and not L.verify_link(link, "ann")[0] and L.roster("general") == ["bob"]

    def test_unknown_charge_dispute_partial_and_duplicate_refunds_cannot_double_pay_or_grant_wrong_access(self, tmp_path, stripe):
        with tenancy.use(tenant("stripe_pay", KEY, live=True, practice=False)):
            cid = _refund_case(charge="ch_NOSUCH"); s = _run_refund(cid)
            assert s["state"] == "needs_human" and stripe.posts == [] and not s["case"].get("receipt")                                                               # unknown charge: nothing posted
        stripe.charges["ch_DEMO1"]["disputed"] = True
        with tenancy.use(tenant("stripe_pay", KEY, live=True, practice=False)):
            s = _run_refund(_refund_case()); assert s["state"] == "disputed" and stripe.posts == [] and RT.entitlement(SCOPE, "cust-demo", "ticket_general")["status"] == "hold"
        stripe.charges["ch_DEMO1"]["disputed"] = False
        L = C.ChallengeLedger(tmp_path / "c.db", "evt-part", offer={"price_minor": 100_000, "currency": "gbp"}); L.register("cust-demo", "Europe/London")
        _ledger_pay(L, "ch_DEMO1", "cust-demo", "ticket_general", 49700); L.process_payment("ch_DEMO1", "w")
        with tenancy.use(tenant("stripe_pay", KEY, live=True, practice=False)):
            cid = _refund_case(terms={"policy": "prorata", "term_days": 30, "source": "contract:monthly", "agreed_at": 0}); s = _run_refund(cid); amt = s["case"]["approval"]["amount_minor"]
            assert 0 < amt < 49700 and stripe.moved() == amt and s["reconciliation"]["result"] == "partial_refund_settled" and s["reconciliation"]["entitlement"]["status"] == "active"
            # a partial refund keeps the paid access unless the case says otherwise; only the amount left can ever move
            assert s["reconciliation"]["refunded_total_minor"] == amt and RX.settle(cid, OWNER, SCOPE)["state"] == "reconciled" and len(stripe.posts) == 1
            with pytest.raises(RT.TransitionError): RX.start(cid, OWNER, SCOPE)                                                                               # a settled case cannot be started again
            assert len(stripe.posts) == 1 and stripe.moved() == amt
        assert L.can_enter("cust-demo", "general")[0]
        # another workspace can neither see nor settle this case
        with tenancy.use(tenant("stripe_pay", KEY, live=True, practice=False)):
            with pytest.raises(Exception): RX.settle(cid, OWNER, SCOPE)
            assert len(stripe.posts) == 1

    def test_buyers_get_no_abandoned_cart_or_nonbuyer_reminders_and_the_mini_outcome_stands_alone(self, tmp_path):
        L = C.ChallengeLedger(tmp_path / "c.db", "evt-rem", offer={"price_minor": 1_000_000, "currency": "usd"})
        for i, p in enumerate(("buyer", "maybe", "refunded")):
            L.register(p, "Europe/London"); _ledger_pay(L, f"t{i}", p, "ticket_general", 4900, currency="usd"); L.process_payment(f"t{i}", "w")
        L.queue_reminders([{"day": 1, "local": "2026-05-04T18:00", "tz": "Europe/London", "mode": "live"}], (60,), now="2026-05-01T00:00Z", offer_followups=[{"day": 3, "send_at": "2026-05-08T10:00Z", "body": "Doors close Friday 17:00 UK."}])
        _ledger_pay(L, "m", "buyer", "main_offer", 1_000_000, currency="usd"); L.process_payment("m", "w"); L.revoke("refunded", "refunded")
        due = L.due_drafts("2026-05-09T00:00Z"); assert [x["person"] for x in due if x["reminder_kind"] == "offer_followup"] == ["maybe"] and not any(x["person"] == "refunded" for x in due)
        # refunding the upsell does not take the paid challenge away
        L.revoke("buyer", "refunded", ["main_offer"]); assert L.can_enter("buyer", "general")[0] and not L.has("buyer", "main_offer")
        # the plan is refused if the mini-outcome depends on buying
        days = [{"day": 1, "mini_outcome_delivered": True, "homework": {"task": "x", "minutes": 20}}, {"day": 2, "homework_review": True, "content": "y", "pitch": {"disclosed": True, "qa": True, "returns_to_content": True}},
                {"day": 3, "content": "z", "fulfils_mini_outcome": False}]
        out = C.day_plan("three_day", days, "beginner"); assert out["state"] == "refused" and any("whether or not anyone buys" in w for w in out.get("reasons", out.get("why", [])))
        days[2]["fulfils_mini_outcome"] = True; assert C.day_plan("three_day", days, "beginner")["state"] == "ready_for_review"


def test_the_apps_background_timers_are_not_running_in_this_file(app):   # last in the file: by now the app has been opened many times
    assert not [t.name for t in threading.enumerate() if t.name in ("goal-runner", "exec-hub-tick", "agent-schedules")]
