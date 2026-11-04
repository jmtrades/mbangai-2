"""ad_policy (Junior, 3 Nov 2026): pause / resume / spend never run without the owner's exact tap; allowed edits on a real
account still wait for one tap; only sandboxes write untapped; unknown = blocked; Ramsey account never written."""
import pytest
from operator_ai import ad_policy as P, actions, db

C = lambda op, p=None, **kw: P.classify(op, p or {}, audit=False, **kw)

@pytest.mark.parametrize("op,p,cls", [
    ("set_budget", {"daily_budget": 10}, "spend"), ("update", {"lifetime_budget": 900}, "spend"), ("update", {"bid_amount": 3}, "spend"),
    ("update", {"bid_strategy": "LOWEST_COST_WITH_BID_CAP"}, "spend"), ("update", {"amount_micros": 5000000}, "spend"),
    ("update", {"budget_schedule_specs": [{}]}, "spend"), ("update", {"end_time": "2026-12-01"}, "spend"), ("move_budget", {}, "spend"),
    ("duplicate", {"id": "c1"}, "spend"), ("copy_campaign", {"id": "c1"}, "spend"), ("scale", {}, "spend"),
    ("create_adset", {"name": "a", "daily_budget": 5, "status": "PAUSED"}, "spend"),
    ("set_status", {"status": "PAUSED"}, "pause"), ("update", {"configured_status": "PAUSED"}, "pause"), ("archive", {}, "pause"), ("delete_ad", {}, "pause"),
    ("set_status", {"status": "ACTIVE"}, "resume"), ("update", {"effective_status": "ACTIVE"}, "resume"), ("update", {"enabled": True}, "resume"),
    ("unpause", {}, "resume"), ("activate", {}, "resume"), ("launch_test", {}, "resume"), ("create_adset", {"name": "a", "status": "ACTIVE"}, "resume"),
    ("rename", {"name": "x", "status": "ACTIVE"}, "resume"), ("update", {"name": "PAUSED", "operation_status": "ENABLED"}, "resume"),
    ("batch", {"items": [{"name": "a"}, {"bid_cap": 2}]}, "spend"), ("bulk_edit", {"changes": [{"targeting": {}}, {"status": "PAUSED"}]}, "pause"),
    ("frobnicate", {}, "unknown"), ("update", {"zzz": 1}, "unknown"), ("", {}, "unknown"),
])
def test_blocked(op, p, cls):
    v = C(op, p, sandbox=True)
    assert not v["allowed"] and v["class"] == cls and v["needs_tap"] and not v["may_execute_without_tap"]

@pytest.mark.parametrize("op,p,cls", [
    ("perf", {}, "read"), ("insights", {"date_preset": "last_7d"}, "read"), ("report", {}, "report"), ("draft_changes", {}, "draft"),
    ("rename", {"name": "PAUSE ME - winners"}, "rename"), ("set_targeting", {"targeting": {"age_min": 25}}, "targeting"),
    ("update", {"headline": "New"}, "copy"), ("upload_creative", {"creative": {"h": 1}}, "copy"), ("add_labels", {"labels": ["q4"]}, "organize"),
    ("create_campaign", {"name": "T", "objective": "LEADS", "status": "PAUSED"}, "restructure"),
    ("create_adset", {"campaign_id": 1, "name": "a", "daily_budget": 0, "proposed_daily_budget": 20, "status": "PAUSED"}, "restructure"),
])
def test_allowed(op, p, cls):
    real, sand = C(op, p, sandbox=False), C(op, p, sandbox=True)
    assert real["allowed"] and real["class"] == cls and sand["may_execute_without_tap"]
    assert real["needs_tap"] == (cls not in P.NON_WRITE)   # every write to a real platform: one tap

def test_ramsey_read_only():
    for op, p in [("rename", {"name": "x"}), ("set_targeting", {"targeting": {}}), ("perf", {"bid_amount": 1})]:
        assert C(op, p, account="act_2947906705578457")["class"] == "protected"
    assert C("rename", {"name": "x", "account_id": "act_2947906705578457"})["class"] == "protected"
    assert C("perf", {"account": "act_2947906705578457"})["allowed"]

def test_classification_never_raises_and_audits():
    db.init()
    class Boom(dict):
        def items(self): raise RuntimeError("x")
    assert C("update", Boom())["class"] == "unknown"
    P.classify("set_budget", {"daily_budget": 1}, system="t", ref="t:1")
    assert db.q("SELECT 1 FROM audit WHERE action='ad_policy_blocked' AND target='t:1'", one=True)

def test_split_batch():
    ok, no = P.split("update", [{"name": "a"}, {"daily_budget": 9}, {"targeting": {}}])
    assert ok == [{"name": "a"}, {"targeting": {}}] and len(no) == 1 and no[0]["verdict"]["class"] == "spend"

def test_mock_pause_now_needs_tap_and_targeting_runs():
    camp = actions.propose("ads", "create_campaign", {"name": "DEMO T", "objective": "LEADS"}, "t")
    assert camp["status"] == "executed" and camp["params"]["status"] == "PAUSED"
    tgt = camp["result"].get("id") if isinstance(camp.get("result"), dict) else None
    p = actions.propose("ads", "set_status", {"status": "PAUSED"}, "t", target=tgt)
    assert p["status"] == "awaiting_approval" and p["needs_approval"]
    t = actions.propose("ads", "set_targeting", {"targeting": {"geo": ["GB"]}}, "t", target=tgt)
    assert t["status"] in ("executed", "awaiting_approval")
    b = actions.propose("ads", "create_adset", {"name": "DEMO", "daily_budget": 50}, "t")
    assert b["status"] in ("awaiting_approval", "failed") and b["needs_approval"]

def test_execute_refuses_untapped_blocked_write():
    a = actions.propose("ads", "create_campaign", {"name": "DEMO X", "objective": "LEADS"}, "t")
    db.x("UPDATE actions SET op='set_budget', params=?, status='approved', needs_approval=0 WHERE id=?", ('{"daily_budget": 99}', a["id"]))
    r = actions.execute(a["id"], by="auto")
    assert r["status"] == "failed" and "needs approval" in (r.get("error") or "")
