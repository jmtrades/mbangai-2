"""Addendum section 9: the member computer beside chat. Full lifecycle, viewer/control security, the desktop runtime, restart
honesty, retention and the typed progress each transition writes (operator_ai/agentpc/browser_session.py, desktop_runtime.py,
viewer_auth.py, api_browser.py, task_events.py).

Layers, labelled honestly:
- CONTROLLED fakes: FakeBrowser (a page model) and FakeDesktop (a real pixel framebuffer rendered with Pillow: typed text and clicks
  change the pixels the viewer gets) stand in for the runtimes in the state-machine and route tests. They are not native capability.
- REAL browser: headless Edge/Chrome through Playwright against TEST-OWNED fixture pages on 127.0.0.1 (skips with the exact launch
  error only when no browser can start).
- REAL Linux desktop: runs only on a Linux host with Xvfb/xdotool/xwd and OPERATOR_DESKTOP_REAL=1; on this host it skips with the
  exact missing binaries. The desktop capability flag on such a host says `unsupported` with the same list.
Two members in one tenant (alice/bob), a second tenant (beta), DEMO fixture values only. Nothing leaves the machine."""
import http.server, io, json, os, re, socketserver, struct, sys, threading, time, urllib.parse
from pathlib import Path
import pytest
from operator_ai import auth, db, browser_service as bs, notifications, task_events as te
from operator_ai.agentpc import browser_session as bsn, desktop_runtime as dr, viewer_auth as va


# ================================================================== controlled fakes
class FakeBrowser:
    """Page model: /start -> (click #next) /login (sign-in) -> /form -> (click #submit, a consequential step) /thanks."""
    def __init__(self, profile):
        self.profile = Path(profile); self.u = "https://fixture.example/start"; self.kinds = []; self.closed = False; self.dead = False
        self.gotos, self.clicks, self.fills, self.typed = [], [], [], []; self.text = "Start page"; self.title = "Fixture"
    def alive(self): return not self.closed and not self.dead
    def url(self): return self.u
    def goto(self, url): bsn.guard(url); self.gotos.append(url); self.u = url; return url
    def detect(self): return list(self.kinds)
    def observe(self): return {"url": bsn._safe_url_for_log(self.u), "title": self.title, "text": self.text, "fields": []}
    def masked_png(self): return b"\x89PNG\r\n\x1a\nFAKE-MASKED"
    def student_jpeg(self): return b"\xff\xd8\xffFAKE-LIVE"
    def focused_sensitive(self): return False
    def agent_fill(self, sel, val): self.fills.append((sel, val))
    def agent_click(self, sel):
        self.clicks.append(sel)
        if sel == "#next": self.u = "https://fixture.example/login"; self.kinds = ["password"]
        if sel == "#submit": self.u = "https://fixture.example/thanks"; self.text = "Thanks DEMO Co, request received"; self.title = "Thanks"
    def wait_url(self, contains, timeout_ms=4000): return contains in self.u
    def s_click(self, x, y): self.clicks.append((x, y))
    def s_type(self, t): self.typed.append(t)
    def s_key(self, k):
        if k == "Enter" and "/login" in self.u: self.u = "https://fixture.example/form"; self.kinds = []; self.text = "Signed in as demo-alice@example.invalid. Form"
    def s_scroll(self, dx, dy): pass
    def s_back(self): pass
    def close(self): self.closed = True


class FakeDesktop:
    """A controlled stand-in for LinuxDesktopDriver: a real 1280x800 framebuffer (Pillow) of a one-window text editor. Typing and
    clicks change its pixels; the window title drives sensitive-window detection exactly like the real driver."""
    runtime = "desktop"
    def __init__(self, profile, app="editor"):
        from PIL import Image, ImageDraw
        self._I, self._D = Image, ImageDraw
        self.app = app; self.buf = ""; self.title_s = "Untitled - Editor"; self.closed = False; self.dead = False; self.cursor = (40, 60); self.events = []
        self.channel = "FAKE-desktop (controlled test double)"
    def alive(self): return not self.closed and not self.dead
    def close(self): self.closed = True
    def _img(self):
        im = self._I.new("RGB", dr.VIEWPORT, (250, 250, 250)); d = self._D.Draw(im)
        d.rectangle((0, 0, dr.VIEWPORT[0], 30), fill=(40, 40, 60)); d.text((10, 8), self.title_s, fill=(255, 255, 255))
        for i, line in enumerate(self.buf.split("\n")[-30:]): d.text((40, 60 + 18 * i), line, fill=(0, 0, 0))
        x, y = self.cursor; d.rectangle((x - 3, y - 3, x + 3, y + 3), fill=(200, 0, 0))
        return im
    def url(self): return ""
    def title(self): return self.title_s
    def detect(self): return ["password"] if dr.SENSITIVE_TITLE.search(self.title_s) else []
    def observe(self): return {"url": "", "title": self.title_s, "text": "", "fields": [], "runtime": "desktop", "app": self.app}
    def masked_png(self):
        if self.detect(): return dr.solid_mask_png()
        return dr._png(self._img())
    def student_jpeg(self): return dr._jpeg(self._img())
    def focused_sensitive(self): return bool(self.detect())
    def _guard(self):
        if self.detect(): raise bsn.BrowserError("sensitive_field", "sensitive window", 403)
    def agent_type(self, t): self._guard(); self.buf += t; self.events.append(("type", len(t)))
    def agent_key(self, k):
        self._guard(); self.events.append(("key", k))
        if k in ("Return", "Enter"): self.buf += "\n"
        if k == "ctrl+s": self.title_s = self.title_s.replace("Untitled", "notes.txt")
    def agent_click_at(self, x, y): self._guard(); self.cursor = (int(x), int(y)); self.events.append(("click", x, y))
    def goto(self, url): raise bsn.BrowserError("unsupported", "no address bar", 400)
    def s_click(self, x, y): self.cursor = (int(x), int(y))
    def s_type(self, t): self.buf += t
    def s_key(self, k):
        if k == "Enter":
            self.buf += "\n"
            if "Unlock" in self.title_s: self.title_s = "notes.txt - Editor"   # the member finished the unlock prompt
    def s_scroll(self, dx, dy): pass
    def s_back(self): pass


PLAN = [{"do": "goto", "url": "https://fixture.example/start"}, {"do": "fill", "selector": "#company", "value": "DEMO Co"},
        {"do": "click", "selector": "#next"}, {"do": "wait_url", "contains": "/form"},
        {"do": "click", "selector": "#submit", "confirm": True, "label": "Submit the DEMO request form"},
        {"do": "expect_text", "text": "request received"}]


@pytest.fixture()
def mgr(tmp_path, monkeypatch, web):
    monkeypatch.setattr(bs, "_resolve", lambda host: {"93.184.216.34"})   # fixture.example "resolves" to a public address; no DNS
    m = bsn.Manager(); m.driver_factory = FakeBrowser; m.desktop_factory = FakeDesktop
    yield m
    m.reset()


def start(m, tmp_path, user="alice", tenant="acme", plan=None, **kw):
    return m.start({"username": user}, tenant, start_url="https://fixture.example/start", plan=plan or PLAN, goal="Send the DEMO request form",
                   root=tmp_path, run=False, **kw)


def evs(tenant, user, task_id=None): return te.events(tenant, user, task_id=task_id, limit=500)
def kinds(tenant, user, task_id=None): return [e["kind"] for e in evs(tenant, user, task_id)]


# ================================================================== every state and transition
def test_full_lifecycle_with_permission_takeover_handback_and_verified_outcome(mgr, tmp_path):
    s = start(mgr, tmp_path); d = s.driver
    assert [h["to"] for h in s.history] == ["created", "starting", "running"]
    assert mgr.run_agent(s) == "login_required" and s.cursor == 3
    lease = mgr.take_control(s, "alice")
    mgr.student_input(s, lease, {"kind": "type", "text": "DEMO-pw"}); mgr.student_input(s, lease, {"kind": "key", "key": "Enter"})
    mgr.handback(s, "alice", lease, run=False)
    assert s.state == "resumed"
    # the consequential step waits for an explicit go-ahead: nothing is clicked before it
    assert mgr.run_agent(s) == "permission_required" and "#submit" not in d.clicks
    assert s.needs["step"] == 4 and s.needs["label"] == "Submit the DEMO request form" and s.needs["host"] == "fixture.example"
    assert any(n["kind"] == "browser_permission" for n in notifications.items("alice"))
    with pytest.raises(bsn.BrowserError): mgr.permit(s, "alice", 3, run=False)          # a different step can't be approved
    with pytest.raises(bsn.BrowserError): mgr.permit(s, "bob", 4, run=False)            # nor by another member
    mgr.permit(s, "alice", 4, run=False)
    assert mgr.run_agent(s) == "completed"
    assert d.clicks.count("#submit") == 1 and d.gotos == ["https://fixture.example/start"]   # once, and nothing replayed from step 0
    assert [h["to"] for h in s.history] == ["created", "starting", "running", "login_required", "student_control", "handback_pending", "resumed",
                                            "running", "permission_required", "resumed", "running", "completed"]
    ks = kinds("acme", "alice", s.task_id)
    for k in ("action_started", "intervention_needed", "milestone", "approval_requested", "observation", "outcome_verified"): assert k in ks, k
    ver = [e for e in evs("acme", "alice", s.task_id) if e["kind"] == "outcome_verified"]
    assert ver[0]["effect"] == "verified" and ver[0]["evidence"]["expected"] == "request received" and ver[-1]["final"]
    # the submitted step is only called "Submitted ... not confirmed" until the page shows the expected text
    sub = [e for e in evs("acme", "alice", s.task_id) if e["effect"] == "submitted"][0]
    assert sub["seq"] < ver[0]["seq"] and "Not confirmed yet" in sub["summary"]
    p = [t for t in te.tasks("acme", "alice") if t["task_id"] == s.task_id][0]
    assert p["final_kind"] == "outcome_verified" and p["display"]["label"] == "Confirmed"
    # durable history row by row
    assert [h["to"] for h in mgr.history(s.id, "acme", "alice")] == [h["to"] for h in s.history]


def test_permission_is_bound_to_the_site(mgr, tmp_path):
    s = start(mgr, tmp_path, plan=[{"do": "goto", "url": "https://fixture.example/form"}, {"do": "click", "selector": "#submit", "confirm": True}])
    mgr.run_agent(s); mgr.permit(s, "alice", 1, run=False)
    s.driver.u = "https://other.example/form"                                         # the page moved to another site meanwhile
    assert mgr.run_agent(s) == "permission_required" and "#submit" not in s.driver.clicks


def test_completion_without_verification_is_outcome_unknown(mgr, tmp_path):
    s = start(mgr, tmp_path, plan=[{"do": "goto", "url": "https://fixture.example/form"}, {"do": "click", "selector": "#submit", "confirm": True, "label": "Send it"}])
    mgr.run_agent(s); mgr.permit(s, "alice", 1, run=False)
    assert mgr.run_agent(s) == "completed"
    last = evs("acme", "alice", s.task_id)[-1]
    assert last["kind"] == "outcome_unknown" and last["final"] and "nothing on the page confirmed" in last["summary"]
    assert not any(e["kind"] == "outcome_verified" for e in evs("acme", "alice", s.task_id))


def test_cancel_reports_submitted_but_unconfirmed_effects(mgr, tmp_path):
    plan = [{"do": "goto", "url": "https://fixture.example/form"}, {"do": "click", "selector": "#submit", "confirm": True, "label": "Pay DEMO invoice"},
            {"do": "wait_url", "contains": "/never"}]
    s = start(mgr, tmp_path, plan=plan); mgr.run_agent(s); mgr.permit(s, "alice", 1, run=False)
    orig = s.driver.wait_url
    def slow(contains, timeout_ms=4000):
        mgr.cancel(s, "alice"); return orig(contains)
    s.driver.wait_url = slow
    mgr.run_agent(s)
    assert s.state == "canceled"
    p = [t for t in te.tasks("acme", "alice") if t["task_id"] == s.task_id][0]
    assert p["display"]["label"] == "Cancelled" and "Pay DEMO invoice" in p["display"]["effects_note"] and "not confirmed" in p["display"]["effects_note"]


def test_crash_during_effect_is_unknown_not_success(mgr, tmp_path):
    s = start(mgr, tmp_path, plan=[{"do": "goto", "url": "https://fixture.example/form"}, {"do": "click", "selector": "#submit", "confirm": True, "label": "Book DEMO slot"}])
    mgr.run_agent(s); mgr.permit(s, "alice", 1, run=False)
    def boom(sel): raise bsn.BrowserError("timeout", "The page didn't answer in time.", 504)
    s.driver.agent_click = boom
    assert mgr.run_agent(s) == "failed"
    ks = [(e["kind"], e["effect"]) for e in evs("acme", "alice", s.task_id)]
    assert ("outcome_unknown", "unknown") in ks and not any(k == "outcome_verified" for k, _ in ks)


# ------------------------------------------------------------------ viewer vs student disconnect, reconnect, runtime death
def test_viewer_disconnect_does_not_pause_background_work(mgr, tmp_path):
    s = start(mgr, tmp_path, plan=[{"do": "goto", "url": "https://fixture.example/form"}, {"do": "observe"}])
    mgr.view_frame(s, viewer="tab1")
    assert s.public()["viewers"] == 1
    s.viewers["tab1"] = time.time() - 60                                              # the pane was closed a minute ago
    assert s.public()["viewers"] == 0
    assert mgr.run_agent(s) == "completed"                                            # permitted background work carried on


def test_student_disconnect_during_takeover_then_reconnect(mgr, tmp_path):
    s = start(mgr, tmp_path); mgr.run_agent(s)
    lease = mgr.take_control(s, "alice"); mgr.student_input(s, lease, {"kind": "type", "text": "half"})
    s.lease_expires = time.time() - 1; mgr.sweep()
    assert s.state == "disconnected" and s.controller is None and mgr.run_agent(s) == "disconnected"
    with pytest.raises(bsn.BrowserError): mgr.student_input(s, lease, {"kind": "type", "text": "x"})
    l2 = mgr.reconnect(s, "alice")
    assert s.state == "student_control" and [h["to"] for h in s.history][-2:] == ["reconnecting", "student_control"]
    assert s.driver.typed == ["half"]                                                  # nothing replayed on reconnect
    s.lease_expires = time.time() - 1; mgr.sweep(); s.since = time.time() - bsn.DISCONNECT_GRACE_S - 1; mgr.sweep()
    assert s.state == "paused" and s.reason == "student_disconnected"
    assert "blocker" in kinds("acme", "alice", s.task_id)


def test_reconnect_to_dead_runtime_fails_honestly(mgr, tmp_path):
    s = start(mgr, tmp_path); mgr.run_agent(s)
    lease = mgr.take_control(s, "alice"); s.lease_expires = time.time() - 1; mgr.sweep()
    s.driver.dead = True
    with pytest.raises(bsn.BrowserError) as e: mgr.reconnect(s, "alice")
    assert e.value.code in ("runtime_gone", "not_found", "bad_transition") and s.state == "failed" and s.reason == "runtime_terminated"


def test_runtime_termination_is_detected(mgr, tmp_path):
    s = start(mgr, tmp_path); s.driver.dead = True; mgr.sweep()
    assert s.state == "failed" and s.reason == "runtime_terminated" and s.driver is None
    assert evs("acme", "alice", s.task_id)[-1]["kind"] == "failed"


def test_agent_thread_crash_never_leaves_running(mgr, tmp_path):
    s = start(mgr, tmp_path)
    def bad(): raise RuntimeError("driver exploded")
    s.driver.detect = bad
    mgr.run_async(s).join(10)
    assert s.state == "failed" and s.reason.startswith("agent_error")


def test_competing_windows_single_controller(mgr, tmp_path):
    s = start(mgr, tmp_path); mgr.run_agent(s)
    l1 = mgr.take_control(s, "alice"); l2 = mgr.reconnect(s, "alice")
    with pytest.raises(bsn.BrowserError): mgr.student_input(s, l1, {"kind": "type", "text": "x"})
    mgr.student_input(s, l2, {"kind": "type", "text": "y"})
    with pytest.raises(bsn.BrowserError): mgr.agent_step(s, {"do": "observe"})


def test_expiry_states(mgr, tmp_path):
    s = start(mgr, tmp_path); mgr.run_agent(s)
    s.since = time.time() - bsn.HANDOFF_WAIT_S - 1; mgr.sweep()
    assert s.state == "expired" and s.reason == "handoff_timeout"
    s2 = start(mgr, tmp_path, plan=[{"do": "click", "selector": "#submit", "confirm": True}])
    mgr.run_agent(s2); s2.since = time.time() - bsn.HANDOFF_WAIT_S - 1; mgr.sweep()
    assert s2.state == "expired" and s2.reason == "permission_timeout"


def test_runtime_unavailable_is_failed_with_reason(mgr, tmp_path):
    def nope(profile): raise bsn.DriverUnavailable("no browser here: DEMO")
    mgr.driver_factory = nope
    with pytest.raises(bsn.BrowserError): start(mgr, tmp_path)
    s = mgr.current("acme", "alice")
    assert s.state == "failed" and s.reason == "runtime_unavailable" and [h["to"] for h in s.history] == ["created", "starting", "failed"]
    assert "no browser here" in evs("acme", "alice", s.task_id)[-1]["summary"]


# ------------------------------------------------------------------ renewal can't broaden authority; wrong account after login
def test_renewal_extends_time_only(mgr, tmp_path):
    s = start(mgr, tmp_path, ttl_s=600); mgr.run_agent(s)
    scope = s.approval["scope"]; steps = list(s.plan)
    mgr.renew_approval(s, "alice", ttl_s=10_000)
    assert s.approval["expires_at"] <= s.expires_at and s.approval["scope"] == scope and s.plan == steps
    mgr.renew_approval(s, "alice"); mgr.renew_approval(s, "alice")
    with pytest.raises(bsn.BrowserError) as e: mgr.renew_approval(s, "alice")
    assert e.value.code == "renewal_limit"
    s2 = start(mgr, tmp_path, user="bob"); mgr.run_agent(s2)
    s2.plan.append({"do": "goto", "url": "https://fixture.example/transfer"})
    with pytest.raises(bsn.BrowserError) as e: mgr.renew_approval(s2, "bob")
    assert e.value.code == "task_changed"


def test_login_on_wrong_account_blocks(mgr, tmp_path):
    s = start(mgr, tmp_path, expect_account="demo-bob@example.invalid"); mgr.run_agent(s)
    lease = mgr.take_control(s, "alice"); mgr.student_input(s, lease, {"kind": "key", "key": "Enter"})   # signs in as demo-alice
    mgr.handback(s, "alice", lease, run=False)
    assert s.state == "failed" and s.reason == "wrong_account" and s.driver is None   # closed; the consequential step never ran
    s2 = start(mgr, tmp_path, expect_account="demo-alice@example.invalid"); mgr.run_agent(s2)
    l2 = mgr.take_control(s2, "alice"); mgr.student_input(s2, l2, {"kind": "key", "key": "Enter"}); mgr.handback(s2, "alice", l2, run=False)
    assert s2.state == "resumed"


# ------------------------------------------------------------------ restart honesty + reconciliation
def test_restart_marks_orphans_failed_keeps_history_and_reports_inflight(mgr, tmp_path, monkeypatch):
    s = start(mgr, tmp_path, plan=[{"do": "goto", "url": "https://fixture.example/form"}, {"do": "click", "selector": "#submit", "confirm": True, "label": "Submit DEMO"}])
    mgr.run_agent(s); mgr.permit(s, "alice", 1, run=False)
    s.inflight = {"step": 1, "label": "Submit DEMO", "action_id": f"{s.id}:step1", "at": time.time()}; mgr._persist(s)   # the process dies mid-step
    hist = [h["to"] for h in s.history]
    db.x("UPDATE browser_sessions SET heartbeat=? WHERE id=?", (time.time() - bsn.ORPHAN_S - 5, s.id))
    monkeypatch.setattr(bsn, "BOOT", "rebooted")
    m2 = bsn.Manager()                                                                 # the new process: no live runtime for that session
    assert m2.current("acme", "alice") is None
    r = m2.find(s.id, "acme", "alice")
    assert r["state"] == "failed" and r["reason"] == "runtime_lost_restart" and r["live"] is False and "server restarted" in r["why"]
    assert [h["to"] for h in m2.history(s.id, "acme", "alice")] == hist + ["failed"]
    e = evs("acme", "alice", s.task_id)
    assert e[-2]["kind"] == "failed" and e[-1]["kind"] == "outcome_unknown" and e[-1]["effect"] == "unknown" and "Submit DEMO" in e[-1]["summary"]
    n = len(e)
    assert m2.reconcile_restart("acme", "alice") == 0 and len(evs("acme", "alice", s.task_id)) == n   # idempotent
    assert m2.find(s.id, "acme", "bob") is None and m2.find(s.id, "beta", "alice") is None
    p = [t for t in te.tasks("acme", "alice") if t["task_id"] == s.task_id][0]
    assert p["final"] and not p["display"]["working"]


def test_live_session_of_this_process_is_not_reconciled(mgr, tmp_path):
    s = start(mgr, tmp_path)
    db.x("UPDATE browser_sessions SET heartbeat=0 WHERE id=?", (s.id,))
    assert mgr.reconcile_restart("acme", "alice") == 0 and s.state == "running"


# ------------------------------------------------------------------ retention: deliberate, member-bound, deletable
def test_retention_and_deletion(mgr, tmp_path):
    s = start(mgr, tmp_path, plan=[{"do": "goto", "url": "https://fixture.example/form", "shot": True}])
    with pytest.raises(bsn.BrowserError): mgr.retain(s.id, "acme", "alice")          # only an ended session
    assert mgr.run_agent(s) == "completed" and s.shots
    with pytest.raises(bsn.BrowserError): mgr.retain(s.id, "acme", "bob")            # member-bound
    with pytest.raises(bsn.BrowserError): mgr.delete_artifacts(s.id, "beta", "alice")
    pub = mgr.retain(s.id, "acme", "alice", days=99)
    assert pub["state"] == "retained_for_review" and pub["retained_until"] <= time.time() + bsn.RETAIN_MAX_DAYS * 86400 + 5
    assert (s.artifacts / "shots").is_dir()
    pub = mgr.delete_artifacts(s.id, "acme", "alice")
    assert pub["state"] == "expired" and pub["artifacts"]["deleted"] and not (s.artifacts / "shots").exists() and not (s.artifacts / "transcript.jsonl").exists()
    # default: masked shots of an ended session are removed after the artifact window, without anyone asking
    s2 = start(mgr, tmp_path, plan=[{"do": "goto", "url": "https://fixture.example/form", "shot": True}]); mgr.run_agent(s2)
    s2.ended = time.time() - bsn.ARTIFACT_TTL_S - 1; mgr.sweep()
    assert s2.artifacts_deleted and not (s2.artifacts / "shots").exists() and s2.state == "completed"
    # a kept session ends its review window by itself
    s3 = start(mgr, tmp_path, plan=[{"do": "observe"}]); mgr.run_agent(s3); mgr.retain(s3.id, "acme", "alice", 1)
    s3.retained_until = time.time() - 1; mgr.sweep()
    assert s3.state == "expired" and s3.reason == "retention_ended"


# ================================================================== desktop runtime
def test_desktop_session_typing_clicking_and_display_updates(mgr, tmp_path):
    from PIL import Image, ImageChops
    plan = [{"do": "click_at", "x": 300, "y": 200}, {"do": "type", "text": "DEMO desktop note"}, {"do": "key", "key": "ctrl+s", "label": "Save the note"},
            {"do": "expect_title", "text": "notes.txt"}]
    s = mgr.start({"username": "alice"}, "acme", runtime="desktop", app="editor", plan=plan, goal="Write a DEMO note", root=tmp_path, run=False)
    assert s.runtime == "desktop" and s.public()["start_host"] == "desktop:editor"
    before = Image.open(io.BytesIO(mgr.view_frame(s)))
    assert mgr.run_agent(s) == "completed"
    assert s.driver is None   # closed at the end; check what it did through events + the last frame we took during the run
    ks = kinds("acme", "alice", s.task_id)
    assert "observation" in ks and ks[-1] == "outcome_verified"
    s2 = mgr.start({"username": "alice"}, "acme", runtime="desktop", app="editor", plan=[{"do": "type", "text": "hello"}], root=tmp_path, run=False)
    f0 = Image.open(io.BytesIO(mgr.view_frame(s2))); mgr.agent_step(s2, {"do": "type", "text": "DEMO typed by the agent"})
    f1 = Image.open(io.BytesIO(mgr.view_frame(s2)))
    assert ImageChops.difference(f0, f1).getbbox() is not None                       # the display changed where the text went
    assert before.size == dr.VIEWPORT
    mgr.cancel(s2, "alice")


def test_desktop_sensitive_window_masks_and_hands_over(mgr, tmp_path):
    from PIL import Image
    s = mgr.start({"username": "alice"}, "acme", runtime="desktop", app="editor", plan=[{"do": "type", "text": "a"}, {"do": "type", "text": "b"}], root=tmp_path, run=False)
    s.driver.title_s = "Unlock Keyring - password required"
    assert mgr.run_agent(s) == "login_required" and s.driver.buf == ""             # the agent typed nothing into the unlock prompt
    shot = Image.open(io.BytesIO((s.artifacts / "shots" / s.shots[-1]).read_bytes())).convert("RGB")
    assert set(shot.getdata()) == {(255, 0, 255)}                                    # the agent's view of it is a solid mask
    lease = mgr.take_control(s, "alice")
    assert mgr.student_frame(s, lease)[:3] == b"\xff\xd8\xff"                       # the student sees the real screen (not stored)
    mgr.student_input(s, lease, {"kind": "type", "text": "DEMO-keyring-pw"}); mgr.student_input(s, lease, {"kind": "key", "key": "Enter"})
    mgr.handback(s, "alice", lease, run=False)
    assert mgr.run_agent(s) == "completed"
    stored = b"".join(p.read_bytes() for p in tmp_path.rglob("*") if p.is_file())
    assert b"DEMO-keyring-pw" not in stored and b"DEMO-keyring-pw" not in json.dumps(evs("acme", "alice")).encode()


def test_two_members_desktops_are_isolated(mgr, tmp_path):
    a = mgr.start({"username": "alice"}, "acme", runtime="desktop", plan=[], root=tmp_path, run=False)
    b = mgr.start({"username": "bob"}, "acme", runtime="desktop", plan=[], root=tmp_path, run=False)
    assert a.driver is not b.driver and a.profile != b.profile and a.artifacts != b.artifacts
    with pytest.raises(bsn.BrowserError): mgr.get(a.id, "acme", "bob")
    with pytest.raises(bsn.BrowserError): mgr.take_control(a, "bob")


def test_desktop_plan_validation_and_app_allow_list(mgr, tmp_path):
    for bad in ([{"do": "goto", "url": "https://x.example"}], [{"do": "click_at", "x": 5000, "y": 1}], [{"do": "type"}]):
        with pytest.raises(bsn.BrowserError): mgr.start({"username": "zed"}, "acme", runtime="desktop", plan=bad, root=tmp_path, run=False)
    with pytest.raises(bsn.BrowserError) as e: mgr.start({"username": "zed"}, "acme", runtime="desktop", app="bash", plan=[], root=tmp_path, run=False)
    assert e.value.code == "bad_app"


def test_desktop_unsupported_here_is_honest(monkeypatch, tmp_path):
    """On a host without the X11 binaries the real driver refuses with the exact missing list; nothing is faked."""
    p = dr.probe(which=lambda b: None, platform="win32")
    assert p["state"] == "unsupported" and {"Xvfb", "xauth", "xdotool", "xwd|ffmpeg"} <= set(p["missing"]) and "win32" in p["why"]
    lp = dr.probe(which=lambda b: None, platform="linux")
    assert lp["state"] == "unsupported" and "apt-get install" in lp["why"] and "xvfb" in lp["why"]
    full = dr.probe(which=lambda b: "/usr/bin/" + b, platform="linux")
    assert full["state"] == "unverified" and not full["missing"]                    # present binaries are still not "available" until proven
    if not sys.platform.startswith("linux"):
        with pytest.raises(bsn.BrowserError) as e: dr.LinuxDesktopDriver(tmp_path)
        assert e.value.code == "browser_unavailable" and "Xvfb" in e.value.msg
        m = bsn.Manager()
        with pytest.raises(bsn.BrowserError): m.start({"username": "deskless"}, "acme", runtime="desktop", plan=[], root=tmp_path, run=False)
        s = m.current("acme", "deskless")
        assert s.state == "failed" and s.reason == "runtime_unavailable"
        caps = bsn.capabilities({"state": "available", "why": "x"})
        assert caps["native_desktop_apps"]["state"] == "unsupported" and "Xvfb" in caps["native_desktop_apps"]["missing"]


def test_xwd_frames_are_decoded_from_real_dump_layout():
    """XWD ZPixmap, 32 bpp, LSB first: the layout `xwd -root` writes for a 24-bit Xvfb screen."""
    w, h = 4, 2; name = b"xwdump\x00"; header_size = 100 + len(name)
    hdr = struct.pack(">25I", header_size, 7, 2, 24, w, h, 0, 0, 32, 0, 32, 32, w * 4, 4, 0xFF0000, 0xFF00, 0xFF, 8, 0, 0, w, h, 0, 0, 0)
    px = b"".join(int(0xFF0000 if (x + y) % 2 else 0x0000FF).to_bytes(4, "little") for y in range(h) for x in range(w))
    im = dr.parse_xwd(hdr + name + px)
    assert im.size == (w, h) and im.getpixel((0, 0)) == (0, 0, 255) and im.getpixel((1, 0)) == (255, 0, 0)
    with pytest.raises(ValueError): dr.parse_xwd(b"junk" * 30)


@pytest.mark.skipif(not (sys.platform.startswith("linux") and os.environ.get("OPERATOR_DESKTOP_REAL") == "1"),
                    reason="real Linux desktop runtime: needs Linux + Xvfb, xauth, xdotool, xwd|ffmpeg, mousepad and OPERATOR_DESKTOP_REAL=1 "
                           "(missing here: " + ", ".join(dr.probe()["missing"] or ["not linux / flag unset"]) + ")")
def test_linux_desktop_real(tmp_path):
    from PIL import Image, ImageChops
    d = dr.LinuxDesktopDriver(tmp_path, app="editor")
    try:
        f0 = Image.open(io.BytesIO(d.masked_png())); d.agent_click_at(400, 300); d.agent_type("DEMO real desktop typing")
        time.sleep(0.5); f1 = Image.open(io.BytesIO(d.masked_png()))
        assert ImageChops.difference(f0.convert("RGB"), f1.convert("RGB")).getbbox() is not None and d.alive()
    finally:
        d.close()
    assert not d.alive()


# ================================================================== HTTP: viewer tokens, origin checks, cross-member denial
PW = "member-computer-test-pw-1"

@pytest.fixture(scope="module")
def web():
    from fastapi.testclient import TestClient
    from operator_ai.app import app
    boot = TestClient(app); boot.__enter__()
    with db.use(db.DB):
        for name, role in (("mc-alice", "student"), ("mc-bob", "student"), ("mc-owner", "owner")):
            auth.create_user(name, role, name, pw=PW, demo=False)
    cs = {}
    def login(name):
        c = TestClient(app); c.__enter__()
        assert c.post("/api/auth/login", json={"username": name, "password": PW}).status_code == 200
        c.headers["Origin"] = "http://testserver"; return c
    for name in ("mc-alice", "mc-bob", "mc-owner"): cs[name] = login(name)
    cs["alice2"] = login("mc-alice")                                                  # the same member, a second sign-in
    yield cs


@pytest.fixture()
def fakes(monkeypatch):
    monkeypatch.setattr(bs, "_resolve", lambda host: {"93.184.216.34"})
    monkeypatch.setattr(bsn.MANAGER, "driver_factory", FakeBrowser); monkeypatch.setattr(bsn.MANAGER, "desktop_factory", FakeDesktop)
    bsn.MANAGER.reset(); yield bsn.MANAGER; bsn.MANAGER.reset()


def _wait(c, sid, states, t=20):
    end = time.time() + t
    while time.time() < end:
        s = c.get(f"/api/browser/sessions/{sid}").json()["session"]
        if s["state"] in states: return s
        time.sleep(0.05)
    raise AssertionError(f"never reached {states}: {s['state']}")


def test_viewer_tokens_scope_expiry_and_revocation(web, fakes, monkeypatch):
    A, A2, B, O = web["mc-alice"], web["alice2"], web["mc-bob"], web["mc-owner"]
    sid = A.post("/api/browser/sessions", json={"url": "https://fixture.example/start", "steps": PLAN, "goal": "DEMO"}).json()["session"]["id"]
    _wait(A, sid, {"login_required"})
    url = f"/api/browser/sessions/{sid}/frame"
    assert A.get(url).status_code == 401 and A.get(url).headers["x-browser-error"] == "viewer_missing"
    tok = A.post(f"/api/browser/sessions/{sid}/viewer-token").json()["token"]
    assert A.get(url, headers={"X-Viewer-Token": tok}).status_code == 200
    assert A.get(url + f"?vt={tok}").status_code == 200                                 # query form for <img>
    assert A2.get(url, headers={"X-Viewer-Token": tok}).status_code == 403             # same member, other sign-in: no
    assert B.get(url, headers={"X-Viewer-Token": tok}).status_code == 404               # another member: the session doesn't exist for them
    assert O.get(url, headers={"X-Viewer-Token": tok}).status_code == 404               # nor for the owner
    assert B.post(f"/api/browser/sessions/{sid}/viewer-token").status_code == 404
    body, sig = tok.split("."); forged = body + "." + sig[:-2] + ("AA" if not sig.endswith("AA") else "BB")
    assert A.get(url, headers={"X-Viewer-Token": forged}).status_code == 403
    assert A.get("/api/browser/sessions/guessed-id-123/frame", headers={"X-Viewer-Token": tok}).status_code == 404
    old, _ = va.mint("view", "owner", "mc-alice", sid, "some-other-signin", 0, now=time.time())
    assert A.get(url, headers={"X-Viewer-Token": old}).status_code == 403
    expired, _ = va.mint("view", "owner", "mc-alice", sid, A.cookies.get("opai_session"), 0, ttl_s=1, now=time.time() - 120)
    r = A.get(url, headers={"X-Viewer-Token": expired}); assert r.status_code == 401 and r.headers["x-browser-error"] == "viewer_expired"
    # B's own session: A's token never opens it
    sidb = B.post("/api/browser/sessions", json={"url": "https://fixture.example/start", "steps": PLAN[:1], "goal": "DEMO B"}).json()["session"]["id"]
    assert A.get(f"/api/browser/sessions/{sidb}/frame", headers={"X-Viewer-Token": tok}).status_code == 404
    tb = B.post(f"/api/browser/sessions/{sidb}/viewer-token")
    if tb.status_code == 200: assert B.get(f"/api/browser/sessions/{sidb}/frame", headers={"X-Viewer-Token": tok}).status_code == 403
    # ending the session revokes every token minted for it
    A.post(f"/api/browser/sessions/{sid}/cancel")
    assert A.get(url, headers={"X-Viewer-Token": tok}).status_code in (403, 404)
    assert A.post(f"/api/browser/sessions/{sid}/viewer-token").status_code in (404, 410)


def test_origin_and_referer_checks_on_control_routes(web, fakes):
    from fastapi.testclient import TestClient
    from operator_ai.app import app
    A = web["mc-alice"]
    sid = A.post("/api/browser/sessions", json={"url": "https://fixture.example/start", "steps": PLAN, "goal": "DEMO"}).json()["session"]["id"]
    _wait(A, sid, {"login_required"})
    cookie = A.cookies.get("opai_session")
    for hdrs in ({"Origin": "https://evil.example"}, {"Origin": "null"}, {}, {"Referer": "https://evil.example/page"}):
        c = TestClient(app); c.cookies.set("opai_session", cookie)
        for path in ("control", "cancel", "viewer-token", "handback", "approval/renew"):
            r = c.post(f"/api/browser/sessions/{sid}/{path}", json={}, headers=hdrs)
            assert r.status_code == 403 and r.headers["x-browser-error"] == "origin_denied", (hdrs, path, r.status_code)
        assert c.post("/api/browser/sessions", json={"url": "https://fixture.example/start"}, headers=hdrs).status_code == 403
        r = c.post(f"/api/browser/sessions/{sid}/input", json={"kind": "type", "text": "x"}, headers=hdrs); assert r.status_code == 403
    c = TestClient(app); c.cookies.set("opai_session", cookie)
    assert c.post(f"/api/browser/sessions/{sid}/viewer-token", headers={"Referer": "http://testserver/#/agent"}).status_code == 200   # same-site Referer
    tok = c.post(f"/api/browser/sessions/{sid}/viewer-token", headers={"Origin": "http://testserver"}).json()["token"]
    assert c.get(f"/api/browser/sessions/{sid}/frame", headers={"X-Viewer-Token": tok, "Origin": "https://evil.example"}).status_code == 403
    h = TestClient(app)                                                                   # API client with an explicit X-Session header: no cookie, no CSRF
    assert h.post(f"/api/browser/sessions/{sid}/viewer-token", headers={"X-Session": cookie}).status_code == 200
    assert A.post(f"/api/browser/sessions/{sid}/cancel").status_code == 200


def test_routes_permission_desktop_history_and_cross_member(web, fakes):
    A, B = web["mc-alice"], web["mc-bob"]
    sid = A.post("/api/browser/sessions", json={"url": "https://fixture.example/form", "goal": "DEMO submit",
                                                "steps": [{"do": "goto", "url": "https://fixture.example/form"}, {"do": "click", "selector": "#submit", "confirm": True, "label": "Submit DEMO"},
                                                          {"do": "expect_text", "text": "request received"}]}).json()["session"]["id"]
    s = _wait(A, sid, {"permission_required"})
    assert s["needs_you"]["label"] == "Submit DEMO"
    assert B.post(f"/api/browser/sessions/{sid}/permit", json={"step": 1}).status_code == 404
    assert A.post(f"/api/browser/sessions/{sid}/permit", json={"step": 0}).status_code == 409
    assert A.post(f"/api/browser/sessions/{sid}/permit", json={"step": 1}).status_code == 200
    done = _wait(A, sid, {"completed", "failed"})
    assert done["state"] == "completed" and done["effects"] == [{"step": 1, "label": "Submit DEMO", "state": "verified"}]
    h = A.get(f"/api/browser/sessions/{sid}/history").json()["history"]
    assert [x["to"] for x in h][:3] == ["created", "starting", "running"] and h[-1]["to"] == "completed"
    assert B.get(f"/api/browser/sessions/{sid}/history").status_code == 404
    assert A.post(f"/api/browser/sessions/{sid}/retain", json={"days": 3}).json()["session"]["state"] == "retained_for_review"
    assert B.post(f"/api/browser/sessions/{sid}/artifacts/delete").status_code == 404
    assert A.post(f"/api/browser/sessions/{sid}/artifacts/delete").json()["session"]["state"] == "expired"
    # desktop over HTTP (controlled fake runtime)
    r = A.post("/api/browser/sessions", json={"runtime": "desktop", "app": "editor", "goal": "DEMO note",
                                              "steps": [{"do": "type", "text": "DEMO via route"}, {"do": "expect_title", "text": "Editor"}]})
    assert r.status_code == 200 and r.json()["session"]["runtime"] == "desktop"
    assert _wait(A, r.json()["session"]["id"], {"completed", "failed"})["state"] == "completed"
    ev = A.get("/api/progress/events").json()["events"]
    assert any(e["kind"] == "outcome_verified" and "Submit DEMO" in e["summary"] for e in ev)
    assert not any(e["member"] != "mc-alice" for e in ev)
    caps = A.get("/api/browser/capabilities").json()
    assert set(caps["states"]) == set(bsn.STATES) and caps["runtimes"] == ["browser", "desktop"]


# ================================================================== REAL browser: two members, test-owned pages, permission + verify
class _Site(http.server.BaseHTTPRequestHandler):
    posts = []
    def log_message(self, *a): pass
    def _html(self, body):
        b = ("<!doctype html><html><head><meta charset=utf-8><title>DEMO Form</title><style>body{font:18px sans-serif;margin:24px}"
             "input{display:block;margin:8px 0;padding:6px;width:320px;font:20px monospace}</style></head><body>" + body + "</body></html>").encode()
        self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_GET(self):
        path = urllib.parse.urlsplit(self.path).path
        if path == "/form":
            return self._html("<h1>DEMO request</h1><form method=post action=/form><label for=name>Business</label><input id=name name=name>"
                              "<button id=submit type=submit>Send request</button></form>")
        if path.startswith("/thanks/"):
            return self._html(f"<h1>Thanks</h1><p>request received for {urllib.parse.unquote(path[8:])}</p>")
        self._html("nothing here")
    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0); f = urllib.parse.parse_qs(self.rfile.read(n).decode())
        name = f.get("name", [""])[0]; _Site.posts.append(name)
        self.send_response(303); self.send_header("Location", "/thanks/" + urllib.parse.quote(name)); self.send_header("Content-Length", "0"); self.end_headers()

class _Srv(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True

@pytest.fixture(scope="module")
def site():
    srv = _Srv(("127.0.0.1", 0), _Site); port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    hp = f"127.0.0.1:{port}"; bs.ALLOW_TEST_HOSTS.add(hp)
    yield f"http://{hp}"
    bs.ALLOW_TEST_HOSTS.discard(hp); srv.shutdown()

_REAL = {}
@pytest.fixture()
def real(monkeypatch):
    if "v" not in _REAL: _REAL["v"] = bsn.browser_probe()
    if _REAL["v"]["state"] != "available":
        pytest.skip("no member browser can launch on this host (channels " + ",".join(bsn._channels()) + "): " + _REAL["v"]["why"])
    monkeypatch.setattr(bsn.MANAGER, "driver_factory", bsn.PlaywrightDriver)
    bsn.MANAGER.reset(); yield bsn.MANAGER; bsn.MANAGER.reset()


def test_real_two_members_permission_submit_once_verified(web, site, real):
    from PIL import Image, ImageChops
    A, B = web["mc-alice"], web["mc-bob"]
    _Site.posts.clear()
    def plan(name): return [{"do": "goto", "url": site + "/form"}, {"do": "fill", "selector": "#name", "value": name},
                            {"do": "click", "selector": "#submit", "confirm": True, "label": f"Send the DEMO request for {name}"},
                            {"do": "expect_text", "text": "request received for " + name}]
    sa = A.post("/api/browser/sessions", json={"url": site + "/form", "steps": plan("Alpha Gym DEMO"), "goal": "DEMO request A"}).json()["session"]["id"]
    sb_ = B.post("/api/browser/sessions", json={"url": site + "/form", "steps": plan("Beta Bakery DEMO"), "goal": "DEMO request B"}).json()["session"]["id"]
    for c, sid in ((A, sa), (B, sb_)): assert _wait(c, sid, {"permission_required", "failed"}, 120)["state"] == "permission_required"
    assert _Site.posts == []                                                             # nothing submitted before the go-ahead
    ta = A.post(f"/api/browser/sessions/{sa}/viewer-token").json()["token"]
    f_a = A.get(f"/api/browser/sessions/{sa}/frame", headers={"X-Viewer-Token": ta}); assert f_a.status_code == 200
    img_typed = Image.open(io.BytesIO(f_a.content)).convert("RGB")
    assert B.get(f"/api/browser/sessions/{sa}/frame", headers={"X-Viewer-Token": ta}).status_code == 404
    # the student types visibly: take control, type into the field, and the live frame changes
    lease = A.post(f"/api/browser/sessions/{sa}/control").json()["lease"]
    s = real.get(sa, "owner", "mc-alice")
    box = s.driver.call(lambda d: d.page.locator("#name").bounding_box())
    A.post(f"/api/browser/sessions/{sa}/input", json={"lease": lease, "kind": "click", "x": box["x"] + 5, "y": box["y"] + 5})
    A.post(f"/api/browser/sessions/{sa}/input", json={"lease": lease, "kind": "key", "key": "End"})
    A.post(f"/api/browser/sessions/{sa}/input", json={"lease": lease, "kind": "type", "text": " X"})
    live = Image.open(io.BytesIO(A.get(f"/api/browser/sessions/{sa}/frame", headers={"X-Viewer-Token": ta, "X-Browser-Lease": lease}).content)).convert("RGB")
    assert ImageChops.difference(img_typed, live).getbbox() is not None
    A.post(f"/api/browser/sessions/{sa}/input", json={"lease": lease, "kind": "key", "key": "Backspace"})
    A.post(f"/api/browser/sessions/{sa}/input", json={"lease": lease, "kind": "key", "key": "Backspace"})
    assert A.post(f"/api/browser/sessions/{sa}/handback", json={"lease": lease}).status_code == 200
    assert _wait(A, sa, {"permission_required", "failed"}, 60)["state"] == "permission_required"   # still waits for the go-ahead
    assert A.post(f"/api/browser/sessions/{sa}/permit", json={"step": 2}).status_code == 200
    assert B.post(f"/api/browser/sessions/{sb_}/permit", json={"step": 2}).status_code == 200
    da = _wait(A, sa, {"completed", "failed"}, 120); db_ = _wait(B, sb_, {"completed", "failed"}, 120)
    assert da["state"] == db_["state"] == "completed", (da, db_)
    assert sorted(_Site.posts) == ["Alpha Gym DEMO", "Beta Bakery DEMO"]                  # each submitted exactly once
    ea = A.get("/api/progress/events").json()["events"]; eb = B.get("/api/progress/events").json()["events"]
    assert any(e["kind"] == "outcome_verified" and "Alpha Gym DEMO" in e["summary"] for e in ea)
    assert not any("Alpha Gym DEMO" in e["summary"] for e in eb) and not any("Beta Bakery DEMO" in e["summary"] for e in ea)
    # replaying the chat feed (a reconnect re-reading every event) never re-submits anything
    A.get("/api/progress/events?after=0"); A.get("/api/progress/stream?after=0&max_s=0.5")
    assert sorted(_Site.posts) == ["Alpha Gym DEMO", "Beta Bakery DEMO"]
