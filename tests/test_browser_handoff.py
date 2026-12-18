"""Package 39: the member's embedded browser with human takeover and hand-back (operator_ai/agentpc/browser_session.py,
operator_ai/api_browser.py).

Two layers:
- State machine, leases, binding revalidation, timeouts, cancellation and cross-member denial run on a FakeDriver (no browser).
- The real journey runs headless Edge (fallback Chrome) through Playwright against FIXTURE pages served by a local http.server on
  127.0.0.1:<random port> (login page with password + one-time code, a fake CAPTCHA widget, a multi-step form). Nothing leaves
  the machine. Those tests skip with the exact launch error only when no browser can start here.
The fixture password and code are test values (DEMO), never real credentials."""
import glob, http.server, io, json, os, re, socketserver, sys, threading, time, urllib.parse
import pytest
from pathlib import Path
from operator_ai import db, auth, browser_service as bs, notifications
from operator_ai.agentpc import browser_session as bsn

FIXTURE_PW = "DEMO-fixture-Pw-7f3a9c!"     # DEMO: fixture password, only ever typed by the "student" in these tests
FIXTURE_OTP = "424242"                     # DEMO: fixture one-time code


# ================================================================== fake driver (state-machine tests)
class FakeDriver:
    """Stands in for PlaywrightDriver: a page model the tests steer. Records what was typed only in memory (never persisted)."""
    instances = []
    def __init__(self, profile):
        self.profile = Path(profile); self.u = "https://fixture.example/start"; self.kinds = []; self.closed = False
        self.typed = []; self.clicks = []; self.fills = []; self.gotos = []; self.sensitive = set()
        FakeDriver.instances.append(self)
    def url(self): return self.u
    def goto(self, url): bsn.guard(url); self.gotos.append(url); self.u = url; return url
    def detect(self): return list(self.kinds)
    def observe(self): return {"url": bsn._safe_url_for_log(self.u), "title": "Fixture", "text": "Fixture page", "fields": []}
    def masked_png(self): return b"\x89PNG\r\n\x1a\nFAKE-MASKED"
    def student_jpeg(self): return b"\xff\xd8\xffFAKE-LIVE"
    def focused_sensitive(self): return False
    def agent_fill(self, sel, val):
        if sel in self.sensitive: raise bsn.BrowserError("sensitive_field", "sensitive", 403)
        self.fills.append((sel, val))
    def agent_click(self, sel):
        self.clicks.append(sel)
        if sel == "#next": self.u = "https://fixture.example/login"; self.kinds = ["otp", "password"]
    def wait_url(self, contains, timeout_ms=4000): return contains in self.u
    def s_click(self, x, y): self.clicks.append((x, y))
    def s_type(self, t): self.typed.append(t)
    def s_key(self, k):
        if k == "Enter" and "/login" in self.u: self.u = "https://fixture.example/step2"; self.kinds = []
    def s_scroll(self, dx, dy): pass
    def s_back(self): pass
    def close(self): self.closed = True

PLAN = [{"do": "goto", "url": "https://fixture.example/start"}, {"do": "fill", "selector": "#company", "value": "DEMO Co"},
        {"do": "click", "selector": "#next"}, {"do": "wait_url", "contains": "/step2"}, {"do": "fill", "selector": "#email", "value": "demo@example.invalid"},
        {"do": "click", "selector": "#submit"}]

@pytest.fixture()
def mgr(tmp_path, monkeypatch, web):   # web: the app has started, so the workspace tables (audit, ...) exist
    monkeypatch.setattr(bs, "_resolve", lambda host: {"93.184.216.34"})   # fixture.example "resolves" to a public address; no DNS, no network
    m = bsn.Manager(); m.driver_factory = FakeDriver
    yield m
    m.reset()

def start(m, tmp_path, user="alice", tenant="owner", plan=None, **kw):
    s = m.start({"username": user}, tenant, start_url="https://fixture.example/start", plan=plan or PLAN, goal="Fill the DEMO form",
                root=tmp_path, run=False, **kw)
    return s


# ------------------------------------------------------------------ transitions table
@pytest.mark.parametrize("state", ["login_required", "permission_required"])
def test_prompt_visible_on_first_observation(mgr, tmp_path, monkeypatch, state):
    s = start(mgr, tmp_path)
    observations = []
    record = mgr._record

    def observe(session, old, new, by, reason):
        # This is when the waiting state first becomes visible. Reading here
        # reproduces a poll during history persistence without timing a thread.
        if new == state:
            observations.append(session.public())
        return record(session, old, new, by, reason)

    monkeypatch.setattr(mgr, "_record", observe)
    if state == "login_required":
        mgr._needs_human(s, s.driver, ["password"])
    else:
        mgr._ask_permission(s, s.driver, {"do": "click", "label": "Send enquiry"})
    assert len(observations) == 1 and observations[0]["state"] == state
    prompt = observations[0]["needs_you"]
    assert prompt and prompt["since"] == s.since and prompt["host"] == "fixture.example"
    if state == "permission_required":
        assert prompt["step"] == s.cursor and prompt["label"] == "Send enquiry"
        assert not s.permits and not s.driver.clicks
    else:
        assert prompt["kinds"] == ["password"]


def test_transition_table_is_explicit_and_terminals_are_final():
    assert set(bsn.TRANSITIONS) == set(bsn.STATES)
    # New policy (addendum s.9): a terminal state never returns to a live state; its only exit is the member's explicit choice to keep
    # it for review (retained_for_review), which itself can only end (expired). (Old assertion: terminal -> set().)
    live = set(bsn.STATES) - bsn.TERMINAL
    for st in bsn.TERMINAL: assert not (bsn.TRANSITIONS[st] & live), st
    assert bsn.TRANSITIONS["retained_for_review"] == {"expired"}
    for st, nxt in bsn.TRANSITIONS.items(): assert nxt <= set(bsn.STATES), st
    # the agent never takes the wheel straight from the student: student_control can only end in handback / disconnected / paused / a terminal
    assert bsn.TRANSITIONS["student_control"] == {"handback_pending", "disconnected", "paused", "canceled", "expired", "failed"}
    for st in ("paused", "disconnected", "reconnecting", "login_required"):
        assert "running" not in bsn.TRANSITIONS[st] and "resumed" not in bsn.TRANSITIONS[st], st
    assert bsn.CONTROLLER == {"running": "agent", "resumed": "agent", "student_control": "student"}

def test_illegal_transition_refused(mgr, tmp_path):
    s = start(mgr, tmp_path)
    with pytest.raises(bsn.BrowserError) as e: mgr._to(s, "handback", "x")
    assert e.value.code == "bad_transition" and s.state == "running"


# ------------------------------------------------------------------ notification -> takeover -> handback -> resumed from current state
def test_login_detected_notifies_member_and_agent_stops(mgr, tmp_path):
    s = start(mgr, tmp_path)
    assert mgr.run_agent(s) == "login_required"
    assert s.cursor == 3 and s.controller is None              # stopped right after the click that led to the sign-in page
    assert s.needs["kinds"] == ["otp", "password"] and s.needs["host"] == "fixture.example"
    n = notifications.items("alice")[-1]
    assert n["kind"] == "browser_handoff" and s.id in n["href"] and "Take control" in n["body"] and "never types passwords" in n["body"]
    assert s.shots and (s.artifacts / "shots" / s.shots[-1]).exists()   # masked agent shot of the sign-in page kept as an artifact
    # while waiting, the agent can't act
    with pytest.raises(bsn.BrowserError) as e: mgr.agent_step(s, {"do": "observe"})
    assert e.value.code == "not_in_control"

def test_takeover_handback_resumes_same_task_from_current_page(mgr, tmp_path):
    s = start(mgr, tmp_path); d = s.driver
    mgr.run_agent(s)
    lease = mgr.take_control(s, "alice")
    assert s.state == "student_control" and s.controller == "student" and s.lease_hash != lease
    mgr.student_input(s, lease, {"kind": "click", "x": 100, "y": 200})
    mgr.student_input(s, lease, {"kind": "type", "text": FIXTURE_PW})
    mgr.student_input(s, lease, {"kind": "key", "key": "Enter"})
    assert d.u.endswith("/step2")
    mgr.handback(s, "alice", lease, run=False)
    assert s.state == "resumed" and s.controller == "agent"
    assert mgr.run_agent(s) == "completed"
    # the same task continued: start page was opened ONCE (no replay from step 0), and the remaining steps ran on the current page
    assert d.gotos == ["https://fixture.example/start"]
    assert d.fills == [("#company", "DEMO Co"), ("#email", "demo@example.invalid")] and d.clicks[-1] == "#submit"
    assert [h["to"] for h in s.history] == ["created", "starting", "running", "login_required", "student_control", "handback_pending", "resumed", "running", "completed"]
    assert d.closed   # a finished session closes its browser

def test_student_keystrokes_never_stored(mgr, tmp_path):
    s = start(mgr, tmp_path); mgr.run_agent(s)
    lease = mgr.take_control(s, "alice")
    mgr.student_input(s, lease, {"kind": "type", "text": FIXTURE_PW}); mgr.student_input(s, lease, {"kind": "type", "text": FIXTURE_OTP})
    mgr.student_input(s, lease, {"kind": "key", "key": "Enter"})
    mgr.handback(s, "alice", lease, run=False); mgr.run_agent(s)
    blob = json.dumps(s.public()) + json.dumps(mgr.agent_context(s) if s.driver else {}) + json.dumps(notifications.items("alice"))
    for f in glob.glob(str(tmp_path / "**" / "*"), recursive=True):
        if os.path.isfile(f): blob += Path(f).read_bytes().decode("utf-8", "replace")
    blob += json.dumps(db.q("SELECT * FROM audit WHERE target LIKE ?", (f"browser:{s.id}",)))
    assert FIXTURE_PW not in blob and FIXTURE_OTP not in blob

def test_agent_refuses_sensitive_field(mgr, tmp_path):
    plan = [{"do": "goto", "url": "https://fixture.example/start"}, {"do": "fill", "selector": "#password", "value": "guess"}]
    s = start(mgr, tmp_path, plan=plan); s.driver.sensitive.add("#password")
    assert mgr.run_agent(s) == "login_required"   # refused to type, asked the member instead
    assert ("#password", "guess") not in s.driver.fills
    tr = (s.artifacts / "transcript.jsonl").read_text()
    assert '"step_refused"' in tr and "guess" not in tr


# ------------------------------------------------------------------ single controller, reconnect, disconnect, timeout, cancel, expiry
def test_single_controller_and_reconnect_rotates_lease(mgr, tmp_path):
    s = start(mgr, tmp_path); mgr.run_agent(s)
    l1 = mgr.take_control(s, "alice")
    with pytest.raises(bsn.BrowserError) as e: mgr.take_control(s, "alice")      # a second window can't grab it silently
    assert e.value.code == "already_controlled"
    l2 = mgr.reconnect(s, "alice")                                              # reload: same session, new lease
    assert l2 != l1 and s.state == "student_control"
    with pytest.raises(bsn.BrowserError) as e: mgr.student_input(s, l1, {"kind": "type", "text": "x"})
    assert e.value.code == "bad_lease"
    with pytest.raises(bsn.BrowserError): mgr.handback(s, "alice", l1, run=False)
    mgr.student_input(s, l2, {"kind": "type", "text": "x"})
    with pytest.raises(bsn.BrowserError) as e: mgr.agent_step(s, {"do": "observe"})  # the agent can't act while the student drives
    assert e.value.code == "not_in_control"
    assert mgr.student_frame(s, l2).startswith(b"\xff\xd8")
    with pytest.raises(bsn.BrowserError): mgr.student_frame(s, l1)
    with pytest.raises(bsn.BrowserError): mgr.view_frame(s)                     # no lease-free view of student-control frames

def test_lease_lapse_pauses_never_hands_to_agent(mgr, tmp_path):
    s = start(mgr, tmp_path); mgr.run_agent(s)
    lease = mgr.take_control(s, "alice"); mgr.student_input(s, lease, {"kind": "type", "text": "half-typ"})
    s.lease_expires = time.time() - 1                                           # the student's tab went away
    mgr.sweep()
    # new lifecycle: first `disconnected` (nobody controls), then `paused` after the grace window; never the agent
    assert s.state == "disconnected" and s.reason == "student_disconnected" and s.controller is None
    assert mgr.run_agent(s) == "disconnected" and s.cursor == 3                 # the agent does NOT take over a half-typed login
    s.since = time.time() - bsn.DISCONNECT_GRACE_S - 1; mgr.sweep()
    assert s.state == "paused" and s.reason == "student_disconnected" and s.controller is None
    assert mgr.run_agent(s) == "paused" and s.cursor == 3
    with pytest.raises(bsn.BrowserError): mgr.student_input(s, lease, {"kind": "type", "text": "x"})
    l2 = mgr.reconnect(s, "alice")                                              # the student comes back and finishes
    assert s.state == "student_control"
    mgr.student_input(s, l2, {"kind": "key", "key": "Enter"}); mgr.handback(s, "alice", l2, run=False)
    assert mgr.run_agent(s) == "completed"

def test_handoff_timeout_expires(mgr, tmp_path, monkeypatch):
    s = start(mgr, tmp_path); mgr.run_agent(s)
    s.since = time.time() - bsn.HANDOFF_WAIT_S - 1
    mgr.sweep()
    assert s.state == "expired" and s.reason == "handoff_timeout" and s.driver is None

def test_session_expiry(mgr, tmp_path):
    s = start(mgr, tmp_path); d = s.driver
    s.expires_at = time.time() - 1
    with pytest.raises(bsn.BrowserError): mgr.take_control(s, "alice")
    assert s.state == "expired" and s.reason == "session_expired" and d.closed
    assert mgr.run_agent(s) == "expired"

def test_cancel_stops_everything(mgr, tmp_path):
    s = start(mgr, tmp_path); mgr.run_agent(s)
    lease = mgr.take_control(s, "alice"); d = s.driver
    mgr.cancel(s, "alice")
    assert s.state == "canceled" and d.closed and s.controller is None
    for f in (lambda: mgr.student_input(s, lease, {"kind": "type", "text": "x"}), lambda: mgr.handback(s, "alice", lease, run=False),
              lambda: mgr.take_control(s, "alice")):
        with pytest.raises(bsn.BrowserError): f()
    s2 = start(mgr, tmp_path)   # a canceled session doesn't block the member's next task
    assert s2.state == "running"

def test_one_live_session_per_member(mgr, tmp_path):
    start(mgr, tmp_path)
    with pytest.raises(bsn.BrowserError) as e: start(mgr, tmp_path)
    assert e.value.code == "busy"
    assert start(mgr, tmp_path, user="bob").state == "running"


# ------------------------------------------------------------------ isolation
def test_cross_member_and_cross_tenant_denial(mgr, tmp_path):
    a = start(mgr, tmp_path, user="alice", tenant="acme-co")
    for t, u in (("acme-co", "bob"), ("beta-co", "alice"), ("owner", "alice")):
        with pytest.raises(bsn.BrowserError) as e: mgr.get(a.id, t, u)
        assert e.value.status == 404
    mgr.run_agent(a)
    with pytest.raises(bsn.BrowserError): mgr.take_control(a, "bob")
    lease = mgr.take_control(a, "alice")
    with pytest.raises(bsn.BrowserError): mgr.handback(a, "bob", lease, run=False)
    with pytest.raises(bsn.BrowserError): mgr.cancel(a, "bob")
    assert mgr.current("acme-co", "bob") is None and mgr.current("beta-co", "alice") is None

def test_profiles_and_artifacts_are_per_member(mgr, tmp_path, monkeypatch):
    monkeypatch.setattr(bsn, "MAX_LIVE", 3)   # launch-push: the 2 GB box runs 2 at once by default; this test needs three live
    a = start(mgr, tmp_path, user="alice", tenant="acme-co"); b = start(mgr, tmp_path, user="bob", tenant="acme-co")
    c = start(mgr, tmp_path, user="alice", tenant="beta-co")
    assert len({a.profile, b.profile, c.profile}) == 3 and len({a.artifacts, b.artifacts, c.artifacts}) == 3
    for s in (a, b, c):
        assert s.profile.is_dir() and str(s.profile).startswith(str(tmp_path / "profiles"))
        prefs = json.loads((s.profile / "Default" / "Preferences").read_text())
        assert prefs["credentials_enable_service"] is False and prefs["profile"]["password_manager_enabled"] is False and prefs["autofill"]["profile_enabled"] is False
    assert a.driver is not b.driver and a.driver.profile != b.driver.profile   # separate browser process + context per member


# ------------------------------------------------------------------ binding revalidation on every resume
def test_revoked_connection_generation_refuses_resume(mgr, tmp_path, monkeypatch):
    gen = {"v": 3, "st": "connected"}
    monkeypatch.setattr(bsn, "_conn_read", lambda cid: (gen["v"], gen["st"]))
    s = start(mgr, tmp_path, connection_id="slack"); mgr.run_agent(s)
    assert s.binding["connection_gen"] == 3
    lease = mgr.take_control(s, "alice")
    gen["v"] = 4                                                               # disconnected + reconnected while the student was signing in
    mgr.handback(s, "alice", lease, run=False)
    assert s.state == "failed" and s.reason == "connection_changed" and mgr.run_agent(s) == "failed"

def test_revoked_connection_state_refuses_resume(mgr, tmp_path, monkeypatch):
    gen = {"v": 2, "st": "connected"}
    monkeypatch.setattr(bsn, "_conn_read", lambda cid: (gen["v"], gen["st"]))
    s = start(mgr, tmp_path, connection_id="slack"); mgr.run_agent(s)
    lease = mgr.take_control(s, "alice"); gen["st"] = "revoked"
    mgr.handback(s, "alice", lease, run=False)
    assert s.state == "failed" and s.reason == "connection_revoked"

def test_real_connection_generation_binding(mgr, tmp_path):
    """Through connections' own public functions: a clear() after the task started bumps the generation and blocks the resume."""
    from operator_ai import connections
    connections.save("telegram", {"bot_token": "DEMO-not-a-real-token"}, by="test")
    s = start(mgr, tmp_path, connection_id="telegram"); mgr.run_agent(s)
    assert s.binding["connection_gen"] == connections.generation("telegram")
    lease = mgr.take_control(s, "alice")
    connections.clear("telegram", by="test")
    mgr.handback(s, "alice", lease, run=False)
    assert s.state == "failed" and s.reason in ("connection_revoked", "connection_changed")

def test_approval_revoked_or_expired(mgr, tmp_path):
    s = start(mgr, tmp_path); mgr.run_agent(s)
    lease = mgr.take_control(s, "alice"); s.approval["expires_at"] = time.time() - 1
    mgr.handback(s, "alice", lease, run=False)
    assert s.state == "paused" and s.reason == "approval_expired"             # fixable: renew, then hand back again
    mgr.renew_approval(s, "alice"); mgr.handback(s, "alice", run=False)
    assert s.state == "resumed"
    s2 = start(mgr, tmp_path, user="bob"); mgr.run_agent(s2)
    l2 = mgr.take_control(s2, "bob"); mgr.revoke_approval(s2, "bob")
    mgr.handback(s2, "bob", l2, run=False)
    assert s2.state == "failed" and s2.reason == "approval_revoked"

def test_tampered_plan_refuses_resume(mgr, tmp_path):
    s = start(mgr, tmp_path); mgr.run_agent(s)
    lease = mgr.take_control(s, "alice")
    s.plan.append({"do": "goto", "url": "https://fixture.example/transfer"})
    mgr.handback(s, "alice", lease, run=False)
    assert s.state == "failed" and s.reason == "task_changed"

def test_task_checker_hook(mgr, tmp_path):
    active = {"v": True}
    mgr.task_checkers.append(lambda tid, t, u: active["v"])
    s = start(mgr, tmp_path); mgr.run_agent(s)
    lease = mgr.take_control(s, "alice"); active["v"] = False
    mgr.handback(s, "alice", lease, run=False)
    assert s.state == "failed" and s.reason == "task_not_active"


# ------------------------------------------------------------------ protected sites + honest capability report
def test_blocked_urls_and_plans(mgr, tmp_path):
    for u in ("file:///C:/Windows/win.ini", "edge://settings", "chrome://version", "javascript:alert(1)", "http://127.0.0.1:1/api/me",
              "http://localhost/", "http://169.254.169.254/latest/meta-data/", "about:blank"):
        with pytest.raises(bsn.BrowserError) as e: bsn.guard(u)
        assert e.value.code == "blocked_url", u
    with pytest.raises(bsn.BrowserError): mgr.start({"username": "zed"}, "owner", start_url="http://127.0.0.1:1/", root=tmp_path, run=False)
    with pytest.raises(bsn.BrowserError) as e: start(mgr, tmp_path, user="zed", plan=[{"do": "download", "url": "https://fixture.example/x.exe"}])
    assert e.value.code == "bad_plan"
    s = start(mgr, tmp_path, user="zed2"); mgr.run_agent(s); lease = mgr.take_control(s, "zed2")
    with pytest.raises(bsn.BrowserError): mgr.student_input(s, lease, {"kind": "navigate", "url": "file:///C:/"})
    with pytest.raises(bsn.BrowserError): mgr.student_input(s, lease, {"kind": "key", "key": "Control+Shift+I"})

def test_capabilities_honest():
    caps = bsn.capabilities({"state": "unsupported", "why": "no browser"})
    for k in ("agent_password_entry", "captcha_solving", "anti_bot_bypass", "file_downloads", "restart_survival", "recordings"):
        assert caps[k]["state"] == "unsupported" and caps[k]["why"], k
    assert caps["multi_worker"]["state"] in ("unverified", "available") and "forwarded to the process holding the session" in caps["multi_worker"]["why"]
    # the desktop runtime is never claimed: unsupported with the exact missing binaries, or at most unverified on a Linux host with them
    nd = caps["native_desktop_apps"]
    assert nd["state"] in ("unsupported", "unverified") and nd["why"]
    if nd["state"] == "unsupported": assert nd["missing"] or "linux" not in sys.platform
    assert caps["member_browser"] == {"state": "unsupported", "why": "no browser"}
    from operator_ai.agentpc import sandbox as sb
    assert all(v["state"] in sb.STATES for v in caps.values())


def test_computer_tool_pauses_for_member_and_reports_state(web, monkeypatch, tmp_path):
    """The agent's computer tool (agentpc.tools.member_browser) starts the member's browser, stops at the sign-in page and says so."""
    from operator_ai.agentpc import tools as T
    monkeypatch.setattr(bs, "_resolve", lambda host: {"93.184.216.34"})
    monkeypatch.setattr(bsn.MANAGER, "driver_factory", FakeDriver); bsn.MANAGER.reset()
    class Ctx:
        tenant, username, user, text = "owner", "tool-user", {"username": "tool-user"}, "fill the DEMO form"
        def web_fail(self, s): self.failed = s
    try:
        out = T.TOOLS["member_browser"](Ctx(), {"url": "https://fixture.example/start", "steps": PLAN})
        assert out.startswith("Paused for the member") and "never type passwords" in out
        again = T.TOOLS["member_browser"](Ctx(), {})
        assert "login_required" in again and "Hand back" in again
        bad = T.TOOLS["member_browser"](Ctx(), {"url": "file:///C:/"})
        assert bad.startswith("Browser refused")
    finally:
        bsn.MANAGER.reset()

def test_agentpc_capabilities_include_member_browser():
    from operator_ai.agentpc import sandbox as sb
    c = sb.capabilities()["member_browser"]
    assert c["state"] in sb.STATES and "never done by the agent" in c["why"]


# ================================================================== HTTP routes (FakeDriver): auth + cross-member denial
PW = "browser-handoff-test-pw-1"

@pytest.fixture(scope="module")
def web():
    from fastapi.testclient import TestClient
    from operator_ai.app import app
    boot = TestClient(app); boot.__enter__()
    with db.use(db.DB):
        for name, role in (("bh-alice", "student"), ("bh-bob", "student"), ("bh-owner", "owner")):
            auth.create_user(name, role, name, pw=PW, demo=False)
    cs = {}
    for name in ("bh-alice", "bh-bob", "bh-owner"):
        c = TestClient(app); c.__enter__()
        r = c.post("/api/auth/login", json={"username": name, "password": PW}); assert r.status_code == 200, r.text
        c.headers["Origin"] = "http://testserver"      # the app's own page (control routes refuse other / missing origins)
        cs[name] = c
    cs["anon"] = TestClient(app)
    yield cs

@pytest.fixture()
def fake_global(monkeypatch):
    monkeypatch.setattr(bs, "_resolve", lambda host: {"93.184.216.34"})
    monkeypatch.setattr(bsn.MANAGER, "driver_factory", FakeDriver)
    bsn.MANAGER.reset(); yield bsn.MANAGER; bsn.MANAGER.reset()

def _wait(c, sid, states, t=20):
    end = time.time() + t
    while time.time() < end:
        s = c.get(f"/api/browser/sessions/{sid}").json()["session"]
        if s["state"] in states: return s
        time.sleep(0.05)
    raise AssertionError(f"state never reached {states}: {s['state']}")

def _vt(c, sid):
    r = c.post(f"/api/browser/sessions/{sid}/viewer-token"); assert r.status_code == 200, r.text
    return r.json()["token"]

def test_routes_need_login(web):
    a = web["anon"]
    assert a.get("/api/browser/capabilities").status_code == 401 and a.get("/api/browser/session").status_code == 401
    assert a.post("/api/browser/sessions", json={"url": "https://fixture.example/"}).status_code == 401
    assert a.post("/api/browser/sessions/x/control").status_code == 401

def test_routes_flow_and_cross_member_denial(web, fake_global):
    A, B, O = web["bh-alice"], web["bh-bob"], web["bh-owner"]
    r = A.post("/api/browser/sessions", json={"url": "https://fixture.example/start", "steps": PLAN, "goal": "DEMO form"})
    assert r.status_code == 200, r.text
    sid = r.json()["session"]["id"]
    s = _wait(A, sid, {"login_required"})
    assert s["needs_you"]["kinds"] == ["otp", "password"] and '"lease":' not in json.dumps(s)
    notes = A.get("/api/mbang/agent/notifications").json()["items"]
    assert any(n["kind"] == "browser_handoff" and sid in n["href"] for n in notes)
    assert not any(n["kind"] == "browser_handoff" for n in B.get("/api/mbang/agent/notifications").json()["items"])
    # member B and the owner can't see, frame, control, input, hand back or cancel A's session
    for c in (B, O):
        assert c.get(f"/api/browser/sessions/{sid}").status_code == 404
        assert c.get(f"/api/browser/sessions/{sid}/frame").status_code == 404
        for p in ("control", "reconnect", "heartbeat", "handback", "cancel", "approval/revoke", "approval/renew"):
            assert c.post(f"/api/browser/sessions/{sid}/{p}", json={}).status_code == 404, p
        assert c.post(f"/api/browser/sessions/{sid}/input", json={"kind": "type", "text": "x"}).status_code == 404
        assert c.get("/api/browser/session").json()["session"] is None
    assert A.get(f"/api/browser/sessions/{sid}/frame").status_code == 401        # the sign-in cookie alone never opens a screen
    vt = _vt(A, sid)
    assert A.get(f"/api/browser/sessions/{sid}/frame", headers={"X-Viewer-Token": vt}).headers["x-browser-masked"] == "1"
    lease = A.post(f"/api/browser/sessions/{sid}/control").json()["lease"]
    assert O.get(f"/api/browser/sessions/{sid}/frame", headers={"X-Browser-Lease": lease, "X-Viewer-Token": vt}).status_code == 404   # even with a stolen lease + token
    assert A.get(f"/api/browser/sessions/{sid}/frame", headers={"X-Viewer-Token": vt}).status_code == 409                          # no lease: no live frame
    f = A.get(f"/api/browser/sessions/{sid}/frame", headers={"X-Browser-Lease": lease, "X-Viewer-Token": vt})
    assert f.status_code == 200 and f.headers["content-type"] == "image/jpeg" and "no-store" in f.headers["cache-control"]
    assert A.post(f"/api/browser/sessions/{sid}/control").status_code == 409            # single controller
    assert A.post(f"/api/browser/sessions/{sid}/input", json={"lease": lease, "kind": "type", "text": FIXTURE_PW}).status_code == 200
    l2 = A.post(f"/api/browser/sessions/{sid}/reconnect").json()["lease"]              # page reload
    assert A.post(f"/api/browser/sessions/{sid}/input", json={"lease": lease, "kind": "key", "key": "Enter"}).status_code == 409
    assert A.post(f"/api/browser/sessions/{sid}/input", json={"lease": l2, "kind": "key", "key": "Enter"}).status_code == 200
    assert A.post(f"/api/browser/sessions/{sid}/heartbeat", headers={"X-Browser-Lease": l2}, json={}).status_code == 200
    assert A.get("/api/browser/session").json()["session"]["id"] == sid
    assert A.post(f"/api/browser/sessions/{sid}/handback", json={"lease": l2}).status_code == 200
    done = _wait(A, sid, {"completed", "failed"})
    assert done["state"] == "completed" and done["step"] == len(PLAN)
    assert FIXTURE_PW not in json.dumps(done)


# ================================================================== real browser (Edge / Chrome) against local fixture pages
class _Fixture(http.server.BaseHTTPRequestHandler):
    log, sessions, cookies = [], {}, {}
    def log_message(self, *a): pass     # the fixture "site" logs nothing either
    def _sess(self):
        m = re.search(r"fsid=([a-f0-9]+)", self.headers.get("Cookie", "")); return m.group(1) if m else None
    def _html(self, body, code=200, extra=None):
        b = ("<!doctype html><html><head><meta charset=utf-8><title>Fixture</title><style>body{font:16px sans-serif;margin:20px}"
             "input{display:block;margin:8px 0;padding:6px;width:320px;font:20px monospace}</style></head><body>" + body + "</body></html>").encode()
        self.send_response(code); self.send_header("Content-Type", "text/html; charset=utf-8"); self.send_header("Content-Length", str(len(b)))
        for k, v in (extra or {}).items(): self.send_header(k, v)
        self.end_headers(); self.wfile.write(b)
    def _go(self, to, extra=None):
        self.send_response(303); self.send_header("Location", to)
        for k, v in (extra or {}).items(): self.send_header(k, v)
        self.send_header("Content-Length", "0"); self.end_headers()
    def do_GET(self):
        path = urllib.parse.urlsplit(self.path).path; _Fixture.log.append(("GET", path)); sid = self._sess(); st = _Fixture.sessions.get(sid, {})
        if path == "/start":
            return self._html("<h1>Step 1: your business</h1><form method=post action=/start><label for=company>Company</label>"
                              "<input id=company name=company><button id=next type=submit>Next</button></form>")
        if path == "/login":
            return self._html("<h1>Sign in to continue</h1><form method=post action=/login><label for=user>Email</label><input id=user name=user value='demo@example.invalid'>"
                              "<label for=password>Password</label><input id=password name=password type=password>"
                              "<button type=button id=reveal onclick=\"document.getElementById('password').type='text'\">Show password</button>"
                              "<label for=otp>One-time code</label><input id=otp name=otp autocomplete=one-time-code inputmode=numeric>"
                              "<button id=signin type=submit>Sign in</button></form>")
        if path == "/step2":
            if not st.get("in"): return self._go("/login")
            return self._html(f"<h1>Step 2: contact</h1><p>Company on file: {st.get('company','')}</p><form method=post action=/step2>"
                              "<label for=email>Contact email</label><input id=email name=email><button id=submit type=submit>Finish</button></form>")
        if path == "/done":
            return self._html(f"<h1>All done</h1><p>Company: {st.get('company','')}</p><p>Email: {st.get('email','')}</p>")
        if path == "/captcha":
            return self._html("<h1>Quick check</h1><p>Please verify you are human.</p><div class='g-recaptcha' data-sitekey='DEMO-sitekey' "
                              "style='width:300px;height:76px;border:1px solid #999'>I'm not a robot</div>")
        if path == "/setcookie":
            v = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).get("v", [""])[0]
            return self._html(f"<p>set {v}</p>", extra={"Set-Cookie": f"member={v}; Max-Age=3600; Path=/"})
        if path == "/whoami":
            m = re.search(r"member=([\w-]+)", self.headers.get("Cookie", ""))
            return self._html(f"<p id=who>member cookie: {m.group(1) if m else 'none'}</p>")
        self._html("<p>not found</p>", 404)
    def do_POST(self):
        path = urllib.parse.urlsplit(self.path).path; _Fixture.log.append(("POST", path))
        n = int(self.headers.get("Content-Length") or 0); form = urllib.parse.parse_qs(self.rfile.read(n).decode())
        sid = self._sess() or os.urandom(8).hex(); st = _Fixture.sessions.setdefault(sid, {})
        ck = {"Set-Cookie": f"fsid={sid}; Path=/; HttpOnly"}
        if path == "/start": st["company"] = form.get("company", [""])[0]; return self._go("/login", ck)
        if path == "/login":
            if form.get("password", [""])[0] == FIXTURE_PW and form.get("otp", [""])[0] == FIXTURE_OTP:
                st["in"] = True; return self._go("/step2", ck)
            return self._go("/login", ck)
        if path == "/step2": st["email"] = form.get("email", [""])[0]; return self._go("/done", ck)
        self._go("/start", ck)

class _Srv(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True

@pytest.fixture(scope="module")
def site():
    srv = _Srv(("127.0.0.1", 0), _Fixture); port = srv.server_address[1]
    th = threading.Thread(target=srv.serve_forever, daemon=True); th.start()
    hostport = f"127.0.0.1:{port}"; bs.ALLOW_TEST_HOSTS.add(hostport)
    yield f"http://{hostport}"
    bs.ALLOW_TEST_HOSTS.discard(hostport); srv.shutdown()

_REAL = {}
def _need_browser():
    if "v" not in _REAL: _REAL["v"] = bsn.browser_probe()
    if _REAL["v"]["state"] != "available":
        pytest.skip("no member browser can launch on this host (tried channels " + ",".join(bsn._channels()) + "): " + _REAL["v"]["why"])

@pytest.fixture()
def real(monkeypatch):
    _need_browser()
    monkeypatch.setattr(bsn.MANAGER, "driver_factory", bsn.PlaywrightDriver)
    bsn.MANAGER.reset(); yield bsn.MANAGER; bsn.MANAGER.reset()

def _box(s, sel): return s.driver.call(lambda d: d.page.locator(sel).bounding_box())

def _click(c, sid, lease, s, sel):
    b = _box(s, sel)
    r = c.post(f"/api/browser/sessions/{sid}/input", json={"lease": lease, "kind": "click", "x": b["x"] + b["width"] / 2, "y": b["y"] + b["height"] / 2})
    assert r.status_code == 200, r.text

def _magenta_share(png_bytes, box, pad=4):
    from PIL import Image
    im = Image.open(io.BytesIO(png_bytes)).convert("RGB")
    x0, y0, x1, y1 = int(box["x"]) + pad, int(box["y"]) + pad, int(box["x"] + box["width"]) - pad, int(box["y"] + box["height"]) - pad
    px = [im.getpixel((x, y)) for x in range(x0, x1, 2) for y in range(y0, y1, 2)]
    return sum(1 for p in px if p[0] > 230 and p[1] < 30 and p[2] > 230) / max(1, len(px))

def _stored_secrets(root):
    """Every file under the member-browser root (artifacts, state, transcript, masked shots and the member's browser profile)."""
    hits = []
    for f in glob.glob(str(Path(root) / "**" / "*"), recursive=True):
        if not os.path.isfile(f): continue
        try: data = Path(f).read_bytes()
        except OSError: continue   # a file the running browser holds locked: checked again after it closes
        for needle in (FIXTURE_PW.encode(), FIXTURE_PW.encode("utf-16-le")):
            if needle in data: hits.append(f)
        if not f.endswith((".png", ".jpg")) and FIXTURE_OTP.encode() in data: hits.append(f + " (otp)")
    return hits

def test_real_journey_login_handoff_mask_resume(web, site, real):
    """Agent fills step 1, hits the sign-in page (password + one-time code) -> login_required + notification. The student takes
    control over HTTP, types the password with it REVEALED as visible text, hands back without finishing: the agent's screenshot
    masks that field. The student takes control again, enters the code and signs in, hands back: the agent continues from step 2
    (the start page is not reopened) and completes. The password and code appear in no stored file, log, transcript or payload."""
    A = web["bh-alice"]
    _Fixture.log.clear()
    plan = [{"do": "goto", "url": site + "/start"}, {"do": "fill", "selector": "#company", "value": "DEMO Fixture Co"}, {"do": "click", "selector": "#next"},
            {"do": "wait_url", "contains": "/step2"}, {"do": "fill", "selector": "#email", "value": "demo@example.invalid"},
            {"do": "click", "selector": "#submit"}, {"do": "expect_text", "text": "All done"}]
    r = A.post("/api/browser/sessions", json={"url": site + "/start", "steps": plan, "goal": "DEMO fixture form"}); assert r.status_code == 200, r.text
    sid = r.json()["session"]["id"]; s = real.get(sid, "owner", "bh-alice")
    st = _wait(A, sid, {"login_required", "failed", "completed"}, 120)
    assert st["state"] == "login_required" and set(st["needs_you"]["kinds"]) >= {"password", "otp"}, st
    assert any(n["kind"] == "browser_handoff" and sid in n["href"] for n in A.get("/api/mbang/agent/notifications").json()["items"])
    vt = _vt(A, sid); view = A.get(f"/api/browser/sessions/{sid}/frame", headers={"X-Viewer-Token": vt}); assert view.status_code == 200 and view.content[:4] == b"\x89PNG"

    lease = A.post(f"/api/browser/sessions/{sid}/control").json()["lease"]
    _click(A, sid, lease, s, "#password")
    assert A.post(f"/api/browser/sessions/{sid}/input", json={"lease": lease, "kind": "type", "text": FIXTURE_PW}).status_code == 200
    _click(A, sid, lease, s, "#reveal")                                         # the password is now on screen as plain text
    live = A.get(f"/api/browser/sessions/{sid}/frame", headers={"X-Browser-Lease": lease, "X-Viewer-Token": vt})
    assert live.status_code == 200 and live.content[:3] == b"\xff\xd8\xff"
    shots_before = sorted(os.listdir(s.artifacts / "shots"))
    assert A.post(f"/api/browser/sessions/{sid}/handback", json={"lease": lease}).status_code == 200
    st = _wait(A, sid, {"login_required", "failed", "completed"}, 120)
    assert st["state"] == "login_required"                                      # not signed in yet: asked again, never typed by the agent
    new = sorted(set(os.listdir(s.artifacts / "shots")) - set(shots_before)); assert new, "the agent's masked shot was not stored"
    png = (s.artifacts / "shots" / new[-1]).read_bytes()
    box = _box(s, "#password")
    assert s.driver.call(lambda d: d.page.locator("#password").get_attribute("type")) == "text"
    raw = s.driver.call(lambda d: d.page.screenshot(type="png"))                 # control: without the mask the region has text pixels
    assert _magenta_share(png, box) > 0.95 and _magenta_share(raw, box) < 0.2
    assert _magenta_share(png, _box(s, "#otp")) > 0.95
    assert not _stored_secrets(s.artifacts.parent.parent)                      # nothing on disk while the browser is still open either

    lease = A.post(f"/api/browser/sessions/{sid}/control").json()["lease"]
    _click(A, sid, lease, s, "#otp")
    assert A.post(f"/api/browser/sessions/{sid}/input", json={"lease": lease, "kind": "type", "text": FIXTURE_OTP}).status_code == 200
    assert A.post(f"/api/browser/sessions/{sid}/input", json={"lease": lease, "kind": "key", "key": "Enter"}).status_code == 200
    for _ in range(100):
        if "/step2" in s.driver.url(): break
        time.sleep(0.1)
    assert "/step2" in s.driver.url(), (_Fixture.log, {k: {kk: (len(vv) if isinstance(vv, str) else vv) for kk, vv in v.items()} for k, v in _Fixture.sessions.items()})
    assert A.post(f"/api/browser/sessions/{sid}/handback", json={"lease": lease}).status_code == 200
    st = _wait(A, sid, {"completed", "failed"}, 120)
    assert st["state"] == "completed", st
    assert st["result"]["title"] == "Fixture"
    assert _Fixture.log.count(("GET", "/start")) == 1                            # resumed from the current page, not from scratch
    assert ("POST", "/step2") in _Fixture.log
    tr = (s.artifacts / "transcript.jsonl").read_text()
    assert '"expect_text"' in tr and '"ok": true' in tr

    # ---- secret non-leakage: every stored byte under the member-browser root (artifacts, state, transcript, shots, profile),
    # notifications, the audit log, the public status JSON, the agent payload and the app's error log
    assert not _stored_secrets(s.artifacts.parent.parent)
    other = json.dumps(st) + json.dumps(notifications.items("bh-alice")) + json.dumps(db.q("SELECT * FROM audit WHERE target=?", (f"browser:{sid}",)))
    other += json.dumps(A.get("/api/mbang/agent/notifications").json())
    from operator_ai import config
    errlog = Path(config.DATA_DIR) / "logs" / "errors.jsonl"
    if errlog.exists(): other += errlog.read_text(errors="replace")
    assert FIXTURE_PW not in other and FIXTURE_OTP not in other

def test_real_captcha_detected_and_never_touched(site, real, tmp_path):
    plan = [{"do": "goto", "url": site + "/captcha"}, {"do": "click", "selector": ".g-recaptcha"}]
    s = real.start({"username": "cap-user"}, "owner", start_url=site + "/captcha", plan=plan, root=tmp_path, run=False)
    assert real.run_agent(s) == "login_required" and "captcha" in s.needs["kinds"]
    assert s.cursor == 1                                                        # the CAPTCHA click step was never executed
    png = (s.artifacts / "shots" / s.shots[-1]).read_bytes()
    assert _magenta_share(png, _box(s, ".g-recaptcha")) > 0.95                  # the widget is masked in the agent's view
    with pytest.raises(bsn.BrowserError) as e: s.driver.agent_click(".g-recaptcha")
    assert e.value.code == "sensitive_field"
    # internal addresses stay unreachable from inside the browser: a navigation is refused, and a page's own fetch() is aborted by
    # the per-request guard before any connection is made (port 1 on loopback: nothing listens there either way)
    with pytest.raises(bsn.BrowserError): s.driver.goto("http://127.0.0.1:1/")
    got = s.driver.call(lambda d: d.page.evaluate("() => fetch('http://localhost:1/x').then(r => 'status ' + r.status).catch(() => 'blocked')"))
    assert got == "blocked" and any("localhost:1" in u for u in s.driver.blocked)
    real.cancel(s, "cap-user"); assert s.state == "canceled" and s.driver is None

def test_real_profiles_isolated_and_persistent(site, real, tmp_path):
    a = real.start({"username": "iso-a"}, "owner", start_url=site + "/setcookie?v=alpha", plan=[{"do": "goto", "url": site + "/setcookie?v=alpha"}],
                   root=tmp_path, run=False)
    assert real.run_agent(a) == "completed"
    b = real.start({"username": "iso-b"}, "owner", start_url=site + "/whoami", plan=[{"do": "goto", "url": site + "/whoami"}, {"do": "expect_text", "text": "member cookie: none"}],
                   root=tmp_path, run=False)
    assert real.run_agent(b) == "completed"                                    # B's browser never sees A's cookie
    a2 = real.start({"username": "iso-a"}, "owner", start_url=site + "/whoami", plan=[{"do": "goto", "url": site + "/whoami"}, {"do": "expect_text", "text": "member cookie: alpha"}],
                    root=tmp_path, run=False)
    assert real.run_agent(a2) == "completed"                                   # A's own profile kept its login cookie
    assert a.profile == a2.profile != b.profile
