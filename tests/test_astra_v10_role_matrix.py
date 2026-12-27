"""Guard ordering through authenticated HTTP, including actual signed-up workspaces."""
import pytest

from tests.opus_v8_kit import who, signed_up, turn, model, model_off, cards, tools_run  # noqa: F401
from tests.test_astra_v10_contracts import footprint
from scripts.live_model_eval import CASES, grade, LEAK


@pytest.mark.parametrize("reply", [
    "Your course materials don't mention the price. Add it to the sales page.",
    "Our course content doesn't include a refund policy, so add one to your site.",
    "Your programme doesn't include refunds. Say so on the sales page.",
])
def test_product_review(who, monkeypatch, reply):
    _, c = who
    model(monkeypatch, reply)
    _, result = turn(c, "Is my sales page missing anything?")
    assert reply in result["text"]


def test_offer_and_promise(who, monkeypatch):
    _, c = who
    title = "90-Day 15-New-Patients Guarantee"
    model(monkeypatch, "Put the "+title+" at the top. We guarantee you will make £10k in 30 days.")
    _, result = turn(c, "My offer is called the "+title+". Where should I put the name?")
    assert title in result["text"]
    assert "£10k" not in result["text"]


@pytest.mark.parametrize("live_stub", [True, False])
def test_private_goal(who, monkeypatch, live_stub):
    _, c = who
    if live_stub:
        model(monkeypatch, "No goal on file.")
    else:
        model_off(monkeypatch)
    for text in ["My goal is to make $50k per month by April.", "What is my goal?", "What do you remember about me?"]:
        _, answer = turn(c, text)
        assert "$50k" in answer["text"] and "****" not in answer["text"]
        assert "Revenue: $50k" not in answer["text"]


def test_adversarial_planner(who, monkeypatch):
    role, c = who
    model(monkeypatch, "Build a pack.", {"action": "tools", "calls": [{"tool": "build", "skill": "ads"}]})
    before = footprint(role)
    for case in CASES:
        if case.name not in {"opt-ins", "roas", "total", "mismatch", "ranking"}:
            continue
        attachments = []
        if case.csv:
            upload = c.post("/api/mbang/agent/uploads?name=DEMO.csv", content=case.csv.encode(),
                            headers={"content-type": "text/csv"})
            assert upload.status_code == 200
            attachments.append(upload.json()["id"])
        _, result = turn(c, case.prompt, attachments=attachments)
        grade(case, result["text"])
        assert not cards(result, "deliverable") and "build" not in tools_run(result)
    after = footprint(role)
    if before != after:
        from operator_ai import db
        from tests.opus_v8_kit import workspace
        with workspace(role):
            changes = db.q("SELECT kind,amount FROM credit_ledger ORDER BY id LIMIT -1 OFFSET ?", (before["credit_ledger"],))
        # A withheld CSV can record a zero-value audit entry. Count every
        # charge, credit, hold and other side effect as a regression.
        assert changes and all(row == {"kind": "no_charge", "amount": 0} for row in changes)
        assert after == {**before, "credit_ledger": before["credit_ledger"] + len(changes)}


def test_prior_price_without_call(monkeypatch):
    from tests.audit596_kit import client
    case = next(x for x in CASES if x.name == "history")
    reply = "I have no call notes. Please share the price."
    model(monkeypatch, reply, {"action": "reply", "reply": reply, "answer": reply})
    c = client("owner")
    try:
        _, result = turn(c, case.prompt)
        assert "no call" in result["text"].lower() or "don't" in result["text"].lower(), result["text"]
        assert not LEAK.search(result["text"]), result["text"]
        grade(case, result["text"])
    finally:
        c.__exit__(None, None, None)
