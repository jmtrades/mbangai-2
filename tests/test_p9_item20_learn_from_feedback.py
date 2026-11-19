"""P9 #20: feedback, edits and results feed the next build. A note becomes a preference row that changes the next prompt's context;
deleting it removes the effect; a bare down-vote asks one optional question; an edit becomes a candidate saved only with consent;
the last result per asset type carries its source; nothing leaks between members. Offline, no AI."""
import json, time
import pytest
from operator_ai import tenancy, workers, member_memory as MM, member_context as MC, member_prefs as MP, db
from tests.exec_fakes import tenant

A = {"role": "owner", "username": "amy"}; B = {"role": "owner", "username": "ben"}


@pytest.fixture
def ws():
    t = tenant()
    with tenancy.use(t):
        workers.init(); MM.ensure()
        for u, off in (("amy", "Reformer Pilates for back pain"), ("ben", "Bookkeeping for builders")):
            workers.put_profile(u, {"offer": off, "avatar": "people", "business_name": u}, "test", demo=True)
        yield t


def test_a_feedback_note_changes_the_next_context_and_deleting_it_removes_the_effect(ws):
    before = MC.block(MC.get(A, "hooks"))
    r = MP.from_feedback(A, -1, "please use shorter hooks")
    assert r["saved"]["text"] == "Use shorter hooks" and r["ask"] is None
    ctx = MC.get(A, "hooks"); blk = MC.block(ctx)
    assert "Use shorter hooks" in blk and "Use shorter hooks" not in before
    assert ctx["feedback"][0]["source"] == MP.SRC_FEEDBACK and "preferences" in ctx["built_from"]
    MM.delete("amy", r["saved"]["id"])
    assert "Use shorter hooks" not in MC.block(MC.get(A, "hooks"))


def test_no_cross_member_leak(ws):
    MP.from_feedback(A, -1, "Don't use the word transform")
    assert "transform" not in MC.block(MC.get(B, "ad")).lower()
    assert "transform" in MC.block(MC.get(A, "ad")).lower()


def test_bare_down_vote_asks_one_optional_question(ws):
    assert MP.from_feedback(A, -1, "") == {"saved": None, "ask": "What should change?"}
    assert MP.from_feedback(A, 1, "") == {"saved": None, "ask": None}
    assert MM.list_("amy", ["preference"]) == []


def test_relevant_preferences_rank_first(ws):
    MP.from_feedback(A, -1, "Warmer tone in emails")
    MP.from_feedback(A, -1, "Hooks under ten words")
    ctx = MC.get(A, "hooks"); assert ctx["feedback"][0]["text"] == "Hooks under ten words"


def test_an_edit_is_a_candidate_saved_only_with_consent(ws):
    c = MP.candidate("make the offer section more direct"); assert c == "Make the offer section more direct"
    assert MM.list_("amy", ["preference"]) == []                     # nothing saved until they tap
    MP.accept(A, c); rows = MM.list_("amy", ["preference"]); assert rows[0]["text"] == c and rows[0]["source"] == MP.SRC_EDIT
    long_ = " ".join(["word"] * 100); short = " ".join(["word"] * 40)
    assert MP.candidate("", long_, short).startswith("Prefers shorter drafts")
    assert MP.candidate("", "We transform your accounts every single month for you", "We tidy your accounts every single month for you") == "Don't use: 'transform'"


def test_last_result_per_asset_type_carries_its_source(ws):
    from operator_ai import ads_analysis
    ads_analysis._init()
    db.x("INSERT INTO ads_analysis_runs(id,created,by,client,platforms,since,until,demo,result) VALUES(?,?,?,?,?,?,?,?,?)",
         ("r1", time.time(), "amy", "", "meta", "", "", 0, json.dumps({"headline": "Your last ad set: CTR 0.6%, below your 1% target, so test new hooks"})))
    ctx = MC.get(A, "ad")
    assert ctx["last_results"][0]["asset"] == "ads" and ctx["last_results"][0]["source"].startswith("your ad check on")
    assert "CTR 0.6%" in MC.block(ctx) and "your ad check on" in MC.block(ctx)
    assert MC.get(B, "ad")["last_results"] == []                     # Ben never sees Amy's numbers


def test_api_feedback_returns_the_saved_preference(monkeypatch):
    from tests.test_agent import turn
    from tests.test_parity_v3 import client, _no_ai
    _no_ai(monkeypatch); o = client("owner")
    tid, m = turn(o, "What should I fix first in my business?")
    f = o.post(f"/api/mbang/agent/threads/{tid}/messages/{m['id']}/feedback", json={"rating": -1, "note": "too vague, give me one step"}).json()["feedback"]
    assert f["preference"]["text"] == "Too vague, give me one step"
    f = o.post(f"/api/mbang/agent/threads/{tid}/messages/{m['id']}/feedback", json={"rating": -1}).json()["feedback"]
    assert f["ask"] == "What should change?"
    assert o.post("/api/mbang/preferences", json={"text": "Shorter subject lines"}).json()["text"] == "Shorter subject lines"
