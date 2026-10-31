"""Polish: the chat reply under an approval card is rewritten after the tap; money is shown to 2 decimals."""
import json
from operator_ai import tenancy, exec_hub as hub, threads, db
from tests.exec_fakes import net, tenant, OWNER  # noqa: F401
from tests.test_exec_tiktok import LAUNCH, CONN

PEND = "Here's the plan. Tap Approve and I'll do it. Nothing has been sent or spent yet."

def _msg(a):
    threads.init()
    tid = threads.create(OWNER, "t")
    db.x("UPDATE ex_actions SET thread_id=? WHERE id=?", (tid, a["id"]))
    threads.add_message(tid, "assistant", PEND, meta={"events": [{"kind": "card", "card": {"kind": "ex_action", "action": {"id": a["id"]}}}]})
    return tid

def _text(tid): return [m for m in threads.messages(tid) if m["role"] == "assistant"][-1]["text"]

def test_reply_rewritten_on_done_reject_and_fail(net):
    with tenancy.use(tenant()):
        a = hub.propose("tiktok_ads", "launch", LAUNCH, OWNER); tid = _msg(a)
        hub.decide(a["id"], "approved", OWNER)
        assert _text(tid) == "Here's the plan. Approved and done."
        b = hub.propose("tiktok_ads", "launch", {**LAUNCH, "name": "n2"}, OWNER); tid = _msg(b)
        hub.decide(b["id"], "rejected", OWNER)
        assert _text(tid) == "Here's the plan. Not approved, so nothing was done."
    with tenancy.use(tenant("tiktok_ads", CONN, live=True)):
        c = hub.propose("tiktok_ads", "budget", {"adgroup_id": "G1", "was": 30, "daily_budget": 50}, OWNER); tid = _msg(c)
        assert hub.decide(c["id"], "approved", OWNER)["status"] == "failed"
        t = _text(tid); assert t.startswith("Here's the plan. Approved, but it stopped:") and "+20%" in t and "Tap Approve" not in t

def test_money_two_decimals(net):
    assert hub.fmt_money(97, "gbp") == "GBP 97.00" and hub.fmt_money("1234.5") == "1,234.50" and hub.fmt_money(None) == "None"
    with tenancy.use(tenant()):
        s = hub.propose("tiktok_ads", "launch", {**LAUNCH, "daily_budget": 20, "days": 7}, OWNER)["summary"]["text"]
        assert "20.00" in s and "140.00" in s, s
        p = hub.propose("stripe_pay", "payment_link", {"amount": 97, "currency": "gbp", "name": "Coaching"}, OWNER)
        assert "GBP 97.00" in json.dumps(p), p.get("summary")

def test_meta_launch_reply_settles():
    from operator_ai import meta_ads as ma
    pend = ("Here's the launch: 1 ad set at GBP 10.00 each. Tap Approve and I'll upload the creatives, build the campaign paused, check it, then switch it on. "
            "Nothing has been created or spent yet. PRACTICE mode.")
    with tenancy.use(tenant()):
        ma.init(); threads.init()
        for st, want in (("done", "Approved. Uploaded the creatives, built the campaign paused, checked it and switched it on (practice run"),
                         ("rejected", "Not approved, so nothing was created or spent."), ("failed", "Approved, but it stopped: Card declined. Fix it")):
            tid = threads.create(OWNER, "t"); aid = "ma_" + st
            db.x("INSERT INTO meta_actions(id,kind,status,mode,spec,summary,created,by,thread_id,progress,error) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                 (aid, "launch", st, "practice", "{}", "{}", 0, "boss", tid, "[]", json.dumps({"message": "Card declined.", "fix": "Fix it"})))
            threads.add_message(tid, "assistant", pend, meta={"events": [{"kind": "card", "card": {"kind": "meta_preview", "action": {"id": aid}}}]})
            ma.settle_message(aid); t = _text(tid)
            assert want in t and "Tap Approve" not in t and "Nothing has been created" not in t and t.endswith("PRACTICE mode."), t
