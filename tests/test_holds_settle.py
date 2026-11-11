"""Billing v2 B3: holds cover the worst case, settle charges the actual (never more than the hold), failure releases everything,
the browser meter stops loops / idle runs / the per-run cap and settles, and every settle records the provider cost.
DEMO client workspaces; no network, no Stripe, no provider calls."""
import uuid
import pytest
from operator_ai import tenancy, db, credits, credit_lots as L, price_book, browser_meter as BM, media_providers as M

PW = "correct-horse-battery-1"


@pytest.fixture
def ws(monkeypatch):
    monkeypatch.delenv("OPERATOR_BILLING_V2", raising=False)
    with db.use(db.DB): db.init()
    t = f"hs{uuid.uuid4().hex[:8]}"
    tenancy.provision(t, "Holds Co (TEST)", "client", owner_username="boss", owner_password=PW)
    with tenancy.use(t):
        assert price_book.v2_enabled() and credits._charged()
        credits.set_plan("growth"); credits._wallet()
        yield t


def _left(): return credits._wallet()["allowance_left"]


def test_video_prices_match_the_book(ws):
    assert credits.cost("video_4k", 5) == 2250 and credits.cost("video_1080p", 5) == 500


def test_hold_covers_the_worst_case(ws):
    before = _left()
    h = credits.reserve_action("video_1080p", 5, job_id="j-worst")
    assert _left() == before - 500
    row = db.q("SELECT * FROM credit_holds WHERE id=?", (h,), one=True)
    assert row["status"] == "held" and row["amount"] == 500 and row["action"] == "video_1080p"


def test_settle_below_the_hold_refunds_the_difference(ws):
    before = _left()
    h = credits.reserve_action("browser_minute", 60, job_id="j-less")          # 4,200 held
    assert credits.settle(h, 7, provider_cost_usd=0.35) == 490
    assert _left() == before - 490 and credits.settle(h, 7) == 0              # second settle is a no-op
    assert L.verify_ledger()["ok"]


def test_settle_above_the_hold_is_refused(ws):
    h = credits.reserve_action("video_1080p", 5, job_id="j-more")
    with pytest.raises(ValueError, match="new hold"): credits.settle(h, 6)
    assert db.q("SELECT status FROM credit_holds WHERE id=?", (h,), one=True)["status"] == "held"


def test_failure_releases_everything(ws):
    before = _left()
    h = credits.reserve_action("video_4k", 5, job_id="j-fail"); assert _left() == before - 2250
    assert credits.release(h, "failed") == 2250 and _left() == before
    assert L.verify_ledger()["ok"]


def test_provider_cost_row_is_written_for_each_settle(ws):
    h = credits.reserve_action("image", 1, job_id="j-cost"); credits.settle(h, 1, provider_cost_usd=0.1)
    row = db.q("SELECT * FROM credit_ledger WHERE kind='settle' AND hold_id=?", (h,), one=True)
    assert row and abs(row["provider_cost_usd"] - 0.1) < 1e-9
    assert abs(db.q("SELECT provider_cost_usd FROM credit_holds WHERE id=?", (h,), one=True)["provider_cost_usd"] - 0.1) < 1e-9


def test_media_job_finish_settles_or_releases(ws):
    locked = {"mode": "std", "duration": 5, "profile": "1080p"}
    assert M.job_action("video", locked) == ("video_1080p", 5) and M.job_action("video", {"mode": "4k", "duration": 5}) == ("video_4k", 5)
    before = _left()
    ok = {"_hold": credits.reserve_action("video_1080p", 5, job_id="m1"), "_qty": 5, "_cost": 0.357, "request_id": "r1"}
    bad = {"_hold": credits.reserve_action("video_1080p", 5, job_id="m2"), "_qty": 5, "request_id": "r2"}
    assert M.finish_job(ok, True) == 500 and M.finish_job(bad, False, "nsfw") == 500
    assert _left() == before - 500 and L.verify_ledger()["ok"]


class Clock:
    def __init__(self): self.t = 1_000_000.0
    def __call__(self): return self.t


def test_browser_loop_detector_stops_and_settles(ws):
    before = _left(); clk = Clock()
    run = BM.BrowserRun(job_id="b-loop", clock=clk).start()
    assert run.held_minutes == 60 and _left() == before - 4200
    for i in range(BM.REPEAT_LIMIT - 1):
        clk.t += 20; run.observe("click", {"x": 1}); run.state(f"page {i}")
    clk.t += 20
    with pytest.raises(BM.Stop) as e: run.observe("click", {"x": 1})
    assert e.value.why == "loop" and run.stopped == "loop"
    assert _left() == before - 2 * 70                                    # 100 s = 2 started minutes, the rest went back
    assert db.q("SELECT status FROM credit_holds WHERE id=?", (run.hold,), one=True)["status"] == "committed"


def test_browser_idle_for_3_minutes_stops(ws):
    clk = Clock(); run = BM.BrowserRun(job_id="b-idle", clock=clk).start()
    run.observe("open", {"u": 1}); run.state("same page")
    clk.t += 60; run.observe("scroll", {"y": 1}); run.state("same page")
    clk.t += BM.IDLE_SECS
    with pytest.raises(BM.Stop) as e: run.observe("scroll", {"y": 2})
    assert e.value.why == "idle" and run.settled == 4 * 70


def test_browser_per_run_cap_is_enforced(ws, monkeypatch):
    monkeypatch.setattr(BM, "caps", lambda: {"minutes": 10, "credits": 4200})
    before = _left(); clk = Clock(); run = BM.BrowserRun(job_id="b-cap", clock=clk).start()
    assert run.held_minutes == 10 and _left() == before - 700
    for i in range(9):
        clk.t += 60; run.observe("step", {"i": i}); run.state(i)
    clk.t += 60
    with pytest.raises(BM.Stop) as e: run.observe("step", {"i": 99})
    assert e.value.why == "cap" and run.settled == 700 and _left() == before - 700


def test_browser_run_context_settles_started_minutes(ws):
    before = _left(); clk = Clock()
    with BM.BrowserRun(job_id="b-ctx", clock=clk) as run:
        clk.t += 61; run.observe("open", {}); run.state("a")
    assert run.settled == 140 and _left() == before - 140 and L.verify_ledger()["ok"]


def test_owner_workspace_is_never_held():
    with db.use(db.DB): db.init()
    assert not credits._charged() and credits.reserve_action("video_4k", 5, job_id="owner") is None
    assert BM.BrowserRun(job_id="owner-b").start().hold is None


def test_billed_action_holds_big_and_charges_small_on_success(ws):
    from operator_ai import usage
    before = _left()
    with usage.billed("funnel_build") as h:
        assert h and _left() == before - 1100 and usage.current_action()["action"] == "funnel_build"
        with usage.billed("coach_answer") as inner: assert inner is None        # nested: metered only, never a second charge
        assert credits.cost("tokens", 5000) == 0                                # tokens inside an action are cost-only
    assert _left() == before - 1100 and not usage.action_active()
    with usage.billed("coach_answer") as h2: assert h2 is None                  # 45 credits: charged on success, no hold
    assert _left() == before - 1145


def test_billed_action_failure_charges_nothing(ws):
    from operator_ai import usage
    before = _left()
    with pytest.raises(RuntimeError):
        with usage.billed("webinar_build"): raise RuntimeError("model failed")
    with pytest.raises(RuntimeError):
        with usage.billed("chat_quick"): raise RuntimeError("model failed")
    assert _left() == before and not usage.action_active() and L.verify_ledger()["ok"]
