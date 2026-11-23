"""Phase 2: funnel / webinar builds and browser runs at 0 credits pause (nothing lost) and resume after a top-up, with no double
charge. DEMO client workspaces; the real builders are replaced by a fake (no AI, no network, no Stripe)."""
import time, uuid
import pytest
from operator_ai import tenancy, db, credits, credit_lots as L, price_book, paused_builds as PB, browser_meter as BM, usage

PW = "correct-horse-battery-1"
BUILT = []


def fake_build(user, a, thread_id=None, **extra):
    BUILT.append((user["username"], a.get("topic"), extra))
    return {"slug": "s" + uuid.uuid4().hex[:6], "title": "built"}


@pytest.fixture
def ws(monkeypatch):
    monkeypatch.delenv("OPERATOR_BILLING_V2", raising=False)
    with db.use(db.DB): db.init()
    t = f"pr{uuid.uuid4().hex[:8]}"
    tenancy.provision(t, "Pause Co (TEST)", "client", owner_username="boss", owner_password=PW)
    BUILT.clear()
    monkeypatch.setattr(PB, "_build_fn", lambda action: fake_build)
    with tenancy.use(t):
        assert price_book.v2_enabled() and credits._charged()
        credits.set_plan("growth"); credits._wallet()
        yield t


def _bal(): return float(credits.balance()["balance"])
def _drain(leave=0):
    b = _bal()
    if b - leave > 0: credits.grant(-(b - leave), why="test drain")
def _charges(action):
    return db.q("SELECT COUNT(*) n FROM credit_holds WHERE action=? AND status='committed'", (action,), one=True)["n"]

U = {"username": "boss", "role": "client_owner", "token": "never-stored"}


def test_build_charges_its_fixed_price_once(ws):
    before = _bal()
    m = PB.billed_build("funnel_build", U, {"topic": "now"})
    assert m["slug"] and _bal() == before - 1100 and BUILT == [("boss", "now", {})]
    assert L.verify_ledger()["ok"]


def test_build_at_zero_credits_pauses_then_resumes_once_after_topup(ws):
    _drain(leave=50)
    with pytest.raises(PB.BuildPaused) as e: PB.billed_build("webinar_build", U, {"topic": "growth"}, extra={"demo": False})
    row = e.value.row
    assert row["status"] == "paused_for_credits" and row["need_credits"] == 1650 and "Paused, nothing lost" in row["message"]
    assert "1,650 credits to finish" in row["message"] and BUILT == [] and _bal() == 50          # nothing built, nothing charged
    stored = PB.get(row["id"])
    assert "never-stored" not in stored["user"] and '"growth"' in stored["answers"]            # answers kept; no session token kept
    assert db.q("SELECT 1 FROM audit WHERE action='build_paused_for_credits' AND target=?", (f"webinar_build:{row['id']}",), one=True)
    # asked again while paused (a retried goal step / double tap): the same row, so it can only be built once
    with pytest.raises(PB.BuildPaused) as e2: PB.billed_build("webinar_build", U, {"topic": "growth"}, extra={"demo": False})
    assert e2.value.row["id"] == row["id"] and len(PB.paused()) == 1
    assert PB.resume_paused(background=False) == []                                             # still short: stays paused
    credits.grant(2000, why="test top-up")
    assert PB.resume_paused(background=False) == [row["id"]]
    assert BUILT == [("boss", "growth", {"demo": False})] and PB.get(row["id"])["status"] == "done" and PB.get(row["id"])["slug"]
    assert _bal() == 50 + 2000 - 1650 and _charges("webinar_build") == 1
    assert PB.resume_paused(background=False) == [] and len(BUILT) == 1 and _charges("webinar_build") == 1   # no double charge
    assert db.q("SELECT 1 FROM audit WHERE action='build_resumed' AND target=?", (f"webinar_build:{row['id']}",), one=True)
    assert L.verify_ledger()["ok"]


def test_resume_that_is_short_again_goes_back_to_paused_without_charge(ws, monkeypatch):
    _drain(leave=0)
    with pytest.raises(PB.BuildPaused) as e: PB.billed_build("funnel_build", U, {"topic": "x"})
    pid = e.value.row["id"]
    monkeypatch.setattr(credits, "balance", lambda: {"charged": True, "balance": 99999})   # the read says yes, the hold then says no
    assert PB.resume_paused(background=False) == [pid]
    assert PB.get(pid)["status"] == "paused" and BUILT == [] and _charges("funnel_build") == 0


def test_claim_is_exactly_once(ws):
    _drain(leave=0)
    with pytest.raises(PB.BuildPaused) as e: PB.billed_build("funnel_build", U, {"topic": "y"})
    pid = e.value.row["id"]
    assert PB._claim(pid) is True and PB._claim(pid) is False


def test_dispute_is_not_a_pause(ws, monkeypatch):
    def frozen(*a, **k): raise usage.PaymentsFrozen("funnel_build")
    monkeypatch.setattr(credits, "reserve_action", frozen)
    with pytest.raises(usage.PaymentsFrozen): PB.billed_build("funnel_build", U, {"topic": "z"})
    assert PB.paused() == []


def test_topup_fulfil_resumes_paused_builds(ws, monkeypatch):
    called = []
    monkeypatch.setattr(PB, "resume_paused", lambda *a, **k: called.append(1) or [])
    credits._resume_jobs()
    assert called == [1]


def test_billing_view_lists_paused_builds(ws):
    _drain(leave=0)
    with pytest.raises(PB.BuildPaused): PB.billed_build("funnel_build", U, {"topic": "v"})
    from operator_ai import billing_view
    assert any(j["kind"] == "funnel" and j["status"] == "paused_for_credits" for j in billing_view._paused_jobs())


# ---------------------------------------------------------------- browser runs
class Clock:
    def __init__(self): self.t = 1_000_000.0
    def __call__(self): return self.t


def test_browser_run_holds_only_what_the_balance_covers_and_pauses(ws):
    _drain(leave=1000)                                   # 1,000 credits = 14 minutes at 70
    clk = Clock(); run = BM.BrowserRun(job_id="b-short", clock=clk).start()
    b = credits.balance()   # LB-07 part 2: a hold is reserved, not deducted; what can be spent drops by it
    assert run.held_minutes == 14 and run.short and float(b["available"]) == 1000 - 14 * 70
    assert float(b["balance"]) == 1000 and float(b["reserved"]) == 14 * 70
    for i in range(13):
        clk.t += 60; run.observe("step", {"i": i}); run.state(i)
    clk.t += 60
    with pytest.raises(BM.Stop) as e: run.observe("step", {"i": 99})
    assert e.value.why == "credits" and "Paused: out of credits after 14 minutes" in str(e.value)
    assert run.settled == 14 * 70 and _bal() == 1000 - 14 * 70 and L.verify_ledger()["ok"]


def test_browser_run_at_zero_is_refused_before_anything_is_spent(ws):
    _drain(leave=0)
    with pytest.raises(usage.OutOfCredits): BM.BrowserRun(job_id="b-zero", clock=Clock()).start()
    assert _bal() == 0


def test_browser_run_with_plenty_keeps_the_normal_cap(ws):
    run = BM.BrowserRun(job_id="b-full", clock=Clock()).start()
    assert run.held_minutes == 60 and not run.short
    run.stop("done")


# ---------------------------------------------------------------- cost confirmation (100+ credits)
from operator_ai import cost_confirm as CC


def test_confirm_required_for_100_plus_and_shows_balance_after(ws):
    bal = _bal()
    with pytest.raises(CC.ConfirmCost) as e: CC.require("funnel_build", what="Builds your funnel.")
    b = e.value.body()
    assert b["code"] == "confirm_cost" and b["credits"] == 1100 and b["balance"] == bal and b["balance_after"] == bal - 1100
    assert not b["short"] and b["what"] == "Builds your funnel." and "about 1,100 credits" in b["detail"]
    assert CC.require("chat_quick") == 12 and CC.require("coach_answer") == 45          # under 100: never asks
    tok = CC.set_header("1100")
    try: assert CC.require("funnel_build") == 1100
    finally: CC.reset(tok)
    tok = CC.set_header("1099")                                                          # confirming less than the price isn't enough
    try:
        with pytest.raises(CC.ConfirmCost): CC.require("funnel_build")
    finally: CC.reset(tok)
    assert _bal() == bal                                                                 # asking never holds or charges anything


def test_confirm_short_balance_is_flagged(ws):
    _drain(leave=500)
    with pytest.raises(CC.ConfirmCost) as e: CC.require("webinar_build")
    assert e.value.body()["short"] and e.value.body()["balance_after"] == 500 - 1650


def test_owner_workspace_never_asks():
    with db.use(db.DB): db.init()
    assert CC.require("webinar_build") == 0.0


def test_http_409_then_confirmed_resend(ws):
    from fastapi.testclient import TestClient
    from operator_ai.app import app
    ran = []
    def probe():
        with tenancy.use(ws):
            CC.require("webinar_build", what="probe"); ran.append(1); return {"ok": True}
    path = "/api/_test/confirm_probe_" + uuid.uuid4().hex[:6]
    app.add_api_route(path, probe, methods=["POST"])
    try:
        c = TestClient(app)
        r = c.post(path, json={})
        assert r.status_code == 409 and r.json()["code"] == "confirm_cost" and r.json()["credits"] == 1650 and ran == []
        r = c.post(path, json={}, headers={"X-Confirm-Credits": "1650"})
        assert r.status_code == 200 and ran == [1]
    finally:
        app.router.routes[:] = [rt for rt in app.router.routes if getattr(rt, "path", "") != path]


def test_upgrade_event_resumes_paused_work(ws, monkeypatch):
    called = []
    monkeypatch.setattr(credits, "_resume_jobs", lambda: called.append(1) or [])
    monkeypatch.setattr(credits, "_route", lambda ev: (ws, "subscription"))
    monkeypatch.setattr(credits, "apply_subscription", lambda obj, typ="": {"plan": "scale"})
    r = credits.on_stripe_event({"id": "evt_up_" + uuid.uuid4().hex[:6], "type": "customer.subscription.updated", "data": {"object": {"id": "sub_x"}}})
    assert r["plan"] == "scale" and called == [1]


def test_customer_tax_id_events_are_routed(monkeypatch):
    monkeypatch.setattr(credits, "_linked", lambda *keys: "ws-x" if "cus:cus_1" in keys else None)
    for typ in ("customer.tax_id.created", "customer.tax_id.updated", "customer.tax_id.deleted"):
        assert credits._route({"type": typ, "data": {"object": {"id": "txi_1", "customer": "cus_1"}}}) == ("ws-x", "logged")
    assert credits._route({"type": "customer.updated", "data": {"object": {"id": "cus_1"}}}) == ("ws-x", "logged")


# ---------------------------------------------------------------- builds asked for in words wait for Go ahead
class FakeTurn:
    def __init__(self): self.out = []; self.said = []
    def emit(self, ev): self.out.append(ev)
    def say(self, t): self.said.append(t)
    def step(self, *a, **k): pass


def test_chat_build_shows_cost_card_and_builds_nothing_until_go_ahead(ws):
    from operator_ai import webinarrun as W
    bal = _bal(); turn = FakeTurn()
    assert W._build_turn(turn, 4242, U, {"topic": "lose 10 kg", "who": "busy dads"}) is True
    card = [e for e in turn.out if e.get("kind") == "cost_confirm"][0]
    assert card["credits"] == 1650 and card["balance"] == bal and card["balance_after"] == bal - 1650 and not card["short"]
    assert card["status"] == "awaiting_confirm" and card["label"] == "webinar" and "1,650 credits" in turn.said[0]
    assert BUILT == [] and _bal() == bal and _charges("webinar_build") == 0                      # nothing built, nothing used
    assert PB.confirm(card["id"], U, background=False)["status"] == "done"
    assert len(BUILT) == 1 and _bal() == bal - 1650 and _charges("webinar_build") == 1
    assert PB.confirm(card["id"], U, background=False)["status"] == "done" and len(BUILT) == 1   # a second tap does nothing
    assert db.q("SELECT 1 FROM audit WHERE action='build_confirmed' AND target=?", (f"webinar_build:{card['id']}",), one=True)


def test_build_for_from_start_ask_or_goal_waits_for_confirmation(ws):
    from operator_ai import vslfunnel as V
    with pytest.raises(PB.NeedsConfirm) as e: V.build_for(U, "build my VSL funnel for my 3,000 coaching for busy dads")
    row = e.value.row
    assert isinstance(e.value, PB.BuildPaused) and row["status"] == "awaiting_confirm" and "Nothing is used until you do" in row["message"]
    assert BUILT == [] and _charges("funnel_build") == 0
    from operator_ai import billing_view
    assert any(j["id"] == row["id"] and j["status"] == "awaiting_confirm" for j in billing_view._paused_jobs())   # on the Credits page too
    assert PB.resume_paused(background=False) == []                                         # a top-up never builds an unconfirmed one


def test_cancel_uses_nothing_and_blocks_a_later_confirm(ws):
    row = PB.request_confirm("funnel_build", U, {"topic": "c"})
    assert PB.cancel(row["id"], U)["status"] == "cancelled"
    assert PB.confirm(row["id"], U, background=False)["status"] == "cancelled" and BUILT == [] and _charges("funnel_build") == 0


def test_go_ahead_when_short_waits_for_a_top_up(ws):
    _drain(leave=100)
    row = PB.request_confirm("webinar_build", U, {"topic": "short"})
    assert PB.card(row)["short"] and PB.card(row)["balance_after"] == 100 - 1650
    assert PB.confirm(row["id"], U, background=False)["status"] == "paused_for_credits" and BUILT == []
    credits.grant(2000, why="test top-up")
    assert PB.resume_paused(background=False) == [row["id"]] and len(BUILT) == 1 and _charges("webinar_build") == 1


def test_someone_elses_build_cant_be_confirmed(ws):
    row = PB.request_confirm("funnel_build", U, {"topic": "mine"})
    assert PB.confirm(row["id"], {"username": "setter2", "role": "setter"}) is None
    assert PB.get(row["id"])["status"] == "confirm"


def test_owner_workspace_builds_without_asking():
    with db.use(db.DB): db.init()
    assert PB.needs_confirm("webinar_build") == 0.0
