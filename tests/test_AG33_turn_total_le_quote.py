"""LAUNCH_MASTER P0-02 / AG-33 / NEW-16 and P0-03 receipt part / AG-26 (-> LT-37, LT-39).

Live (d15112ae): the quote said "Up to 30 credits for this reply, never more", then an image ad turn cost 75 (15 chat + a 60 render
hold), and the turn's receipt (meta.credits) said 15 while the ledger said 75.

Done here:
- the quote names the render cost when the message asks for a picture or video (cap + ad copy + render), and never for a script;
- inside a chat turn every side spend (render, browser minutes) is counted against the quote: a step that would go over is refused
  (the agent asks first, at 0), and the chat part is charged at most what is left;
- a render started by a turn is on that turn's receipt at once, and the receipt is corrected to the job's real spend when it finishes
  (failed or duplicate: given back, receipt down; done: copy + render).
DEMO client workspace; no network, no provider calls, no AI."""
import json
import time
import uuid

import pytest

from operator_ai import browser_meter, chat_quote, credits, db, price_book, tenancy, usage

PW = "correct-horse-battery-1"


@pytest.fixture
def ws(monkeypatch):
    monkeypatch.delenv("OPERATOR_BILLING_V2", raising=False)
    with db.use(db.DB): db.init()
    t = f"ag33{uuid.uuid4().hex[:8]}"
    tenancy.provision(t, "QA TEST Quote", "client", owner_username="boss", owner_password=PW)
    with tenancy.use(t):
        assert price_book.v2_enabled() and credits._charged()
        credits.set_plan("growth"); credits._wallet()
        yield t


def _spent():
    w = db.q("SELECT allowance_left, topup_left FROM credit_wallet WHERE id=1", one=True)
    return -(float(w["allowance_left"]) + float(w["topup_left"]))


def test_quote_names_the_render_for_a_picture_and_not_for_a_script(ws):
    rc = credits.cost("media_render", 1); cap = usage.chat_cap()
    q = chat_quote.quote("Make me a square Instagram image ad for my offer")
    assert q["credits_max"] >= cap + rc, q
    assert "render" in q["label"].lower() and f"{rc:g}" in q["label"], q
    v = chat_quote.quote("Enhance this photo of me and make it a square Instagram ad")
    assert v["credits_max"] >= cap + rc, v
    s = chat_quote.quote("Write a 30-second video ad script")
    assert s["credits_max"] == cap and "render" not in s["label"].lower(), s


def test_side_spend_over_the_quote_is_refused_inside_a_turn(ws):
    with usage.one_charge("AI chat", cap=usage.chat_cap()):
        usage.turn_budget(30)
        assert usage.turn_reserve(60, "render") is False   # would go past the 30 quoted: the agent must ask first
        assert usage.turn_reserve(10, "render") is True
        assert usage.turn_remaining() == pytest.approx(20)
    assert usage.turn_reserve(10, "outside a turn") is True     # no turn open: nothing to enforce


def test_chat_part_is_charged_at_most_what_the_side_spend_left(ws):
    before = _spent()
    with usage.one_charge("AI chat", cap=usage.chat_cap()) as box:
        usage.turn_budget(30)
        assert usage.turn_reserve(25, "render")
        box["tokens"] = 400000   # far past the 30 cap at the token rate
    assert box["credits"] <= 5 + 1e-6, box
    assert _spent() - before <= 5 + 1e-6


def test_browser_hold_never_exceeds_what_the_turn_has_left(ws):
    per = credits.cost(browser_meter.ACTION, 1)
    assert per > 0
    q = chat_quote.quote("Research this client: rrperformancegym.com / @rrperformancegym")
    assert q["credits_max"] >= usage.chat_cap() + per and "browser" in q["label"].lower(), q
    with usage.one_charge("AI chat", cap=usage.chat_cap()):
        usage.turn_budget(q["credits_max"])
        run = browser_meter.BrowserRun(detail="QA TEST browse").start()
        assert run.held_minutes * per <= q["credits_max"] + 1e-6, (run.held_minutes, per)
        run.stop("done")
    # a plain chat quote has no room for a browser minute: nothing is held, the step stops at 0
    with usage.one_charge("AI chat", cap=usage.chat_cap()):
        usage.turn_budget(30)
        with pytest.raises(browser_meter.Stop):
            browser_meter.BrowserRun(detail="QA TEST browse 2").start()
    assert not db.q("SELECT id FROM credit_holds WHERE detail LIKE '%browse 2%'")


def test_render_is_on_the_receipt_and_corrected_when_the_job_ends(ws):
    from operator_ai import agent, creative_jobs
    db.x("CREATE TABLE IF NOT EXISTS messages(id INTEGER PRIMARY KEY, thread_id INTEGER, role TEXT, text TEXT, run_id INTEGER, meta TEXT, created REAL)")
    mid = db.x("INSERT INTO messages (thread_id, role, text, meta, created) VALUES (?,?,?,?,?)",
               (1, "assistant", "QA TEST", json.dumps({"agent": 1, "status": "done", "credits": 15}), time.time()))
    if not isinstance(mid, int):
        mid = db.q("SELECT MAX(id) m FROM messages", one=True)["m"]
    rc = credits.cost("media_render", 1)
    # failed render: what was put on the receipt comes off again
    creative_jobs._set("ad-QA-fail", status="failed", charged=0, copy_credits=0, turn_mid=mid, turn_credits=rc + 16, user="boss")
    agent.receipt_adjust(mid, rc + 16)                     # put on the receipt when the turn started the render
    assert json.loads(db.q("SELECT meta FROM messages WHERE id=?", (mid,), one=True)["meta"])["credits"] == pytest.approx(15 + rc + 16)
    creative_jobs.reconcile_turn("ad-QA-fail")
    assert json.loads(db.q("SELECT meta FROM messages WHERE id=?", (mid,), one=True)["meta"])["credits"] == pytest.approx(15)
    # done render: receipt = turn + copy + render
    creative_jobs._set("ad-QA-ok", status="done", charged=1, copy_credits=4, turn_mid=mid, turn_credits=rc + 16, user="boss")
    agent.receipt_adjust(mid, rc + 16)
    creative_jobs.reconcile_turn("ad-QA-ok")
    assert json.loads(db.q("SELECT meta FROM messages WHERE id=?", (mid,), one=True)["meta"])["credits"] == pytest.approx(15 + rc + 4)
    creative_jobs.reconcile_turn("ad-QA-ok")   # twice is a no-op
    assert json.loads(db.q("SELECT meta FROM messages WHERE id=?", (mid,), one=True)["meta"])["credits"] == pytest.approx(15 + rc + 4)
