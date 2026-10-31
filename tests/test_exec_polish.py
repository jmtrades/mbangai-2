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
