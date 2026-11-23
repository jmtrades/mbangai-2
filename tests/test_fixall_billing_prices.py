"""Fix-all P0-9: the Billing price list must match what is really charged (UK CMA/CRA: a published price must not mislead), and a
member's ledger rows never carry internal diagnostics. For every action in usage.ACTIONS the Billing row equals the settle price, or
says "up to N" with N >= the most a charge can take; no member ledger detail contains over_cap, tokens, "run <n>" or absorbed;
used_for counts every chat-type row; every ledger kind has a plain name. Offline, no AI."""
import re, uuid
from pathlib import Path
import pytest
from operator_ai import tenancy, db, credits, price_book, usage, billing_view

PW = "correct-horse-battery-1"
ROOT = Path(__file__).resolve().parent.parent
BAD = re.compile(r"over_cap|tokens|\brun \d|absorbed", re.I)
# how each metered action is really run (the call shapes in agent.py, agents/coach.py and runtime.launch)
BOX = {"AI chat": lambda: usage.one_charge("AI chat", label='AI chat: "hi" (thread 1, message 2)', cap=usage.chat_cap()),
       "coach": lambda: usage.one_charge("coach"),
       "agent reviewer": lambda: usage.one_charge("agent reviewer", cap=1e12)}


@pytest.fixture
def ws(monkeypatch):
    monkeypatch.delenv("OPERATOR_BILLING_V2", raising=False)
    with db.use(db.DB): db.init()
    t = f"fp{uuid.uuid4().hex[:8]}"
    tenancy.provision(t, "Fixall Prices Co (TEST DELETE ME)", "client", owner_username="boss", owner_password=PW)
    with tenancy.use(t):
        assert price_book.v2_enabled() and credits._charged()
        credits.set_plan("growth"); credits._wallet()
        yield t


def _bal(): return credits.balance()["balance"]
def _debits(): return [r for r in credits.history(500) if float(r["amount"]) < 0]


def _metered(what, tokens, ref=None):
    """One metered run of `what` that used `tokens`; returns the credits taken."""
    before = _bal()
    with BOX[what]() as box:
        if ref is not None: box["ref"] = ref
        usage.record_llm({"total_tokens": tokens})
    return round(before - _bal(), 4)


def test_every_billing_price_is_the_settle_price_or_an_honest_up_to(ws):
    charges = billing_view.summary()["charges"]
    assert set(charges) == set(usage.ACTIONS)
    for a in usage.ACTIONS:
        r = charges[a]
        if r["mode"] == "fixed":   # record_action / billed take exactly the price-book price
            assert r["credits"] == credits.cost(a, 1) == price_book.current()["actions"][a]["credits"], a
        elif r["mode"] == "up_to":
            took = _metered(usage.METERED[a], 2_000_000)          # far over any cap
            assert 0 < took <= r["credits"] + 1e-6, (a, took, r)
        else:
            assert r["mode"] == "free" and r["credits"] == 0
    # the live complaint: reviews charged 20 while Billing said 100 / 150; quick replies are metered, not a flat 12
    assert charges["ad_review"] == {**charges["ad_review"], "mode": "up_to", "credits": int(price_book.estimate("work_review")["credits"])}
    assert charges["funnel_review"]["mode"] == "up_to" and charges["chat_quick"]["mode"] == "up_to"
    assert charges["chat_quick"]["credits"] == int(usage.chat_cap()) and charges["coach_answer"]["credits"] == int(usage.answer_cap())


def test_a_small_metered_run_is_charged_what_it_used_not_the_cap(ws):
    took = _metered("AI chat", 2000)
    assert 0 < took < usage.chat_cap() and abs(took - credits.cost("tokens", 2000)) < 1e-6


def test_billing_page_shows_the_charge_rule_not_list_prices():
    src = (ROOT / "web/src/views/Billing.tsx").read_text(encoding="utf-8")
    # MASTER_f630 LB-01 (F-06): the "up to" wording now lives in the ONE shared formatter (lib/billing priceText) used by Billing and Credits
    lib = (ROOT / "web/src/lib/billing.ts").read_text(encoding="utf-8")
    assert "chargeOf(d, k)" in src and "priceText(r, true)" in src and '"up to "' in lib and "d.charges?.[k]" in src
    assert "const c = d.actions[k].credits" not in src                                 # the old list-price row


def test_member_ledger_rows_never_carry_internal_diagnostics(ws):
    _metered("coach", 2_000_000, ref=123)          # over the coach cap
    _metered("AI chat", 2_000_000)                 # over the chat cap
    _metered("agent reviewer", 2_000_000, ref=5)   # a work review ("agent reviewer run 5" before the fix)
    with usage.one_charge("agent marketer", cap=1e12) as box:
        box["ref"] = 77; usage.record_llm({"total_tokens": 3000})
    # a row written before this fix, read back through the same member views
    credits._v2_debit("tokens", 4036, "coach run 12 (over_cap: 45,856 tokens in 13 calls, 108 absorbed)")
    rows = _debits()
    assert len(rows) == 5
    for r in rows: assert not BAD.search(r["detail"]), r["detail"]
    labels = [r["label"] for r in rows]
    assert labels.count("Coach answer") == 2 and "Chat answer" in labels and "Work review" in labels and "Agent work" in labels
    csv = billing_view.history_csv()
    assert not BAD.search(csv.split("\n", 1)[1]), csv
    au = db.q("SELECT detail FROM audit WHERE action='answer_over_cap'")
    assert len(au) >= 2 and all("over_cap" in x["detail"] for x in au)                # the diagnostics live in the owner's audit only


def test_used_for_counts_every_chat_type_row(ws):
    _metered("AI chat", 2000)                                       # Chat answer
    credits.charge_action("chat_quick", 1, "quick reply")           # Quick reply
    credits._v2_debit("tokens", 1500, "")                            # AI answer (a metered row with no name)
    _metered("coach", 2000)                                         # Coach answer
    rows = [r for r in _debits()]
    labels = [r["label"] for r in rows]
    assert sorted(labels) == sorted(["Chat answer", "Quick reply", "AI answer", "Coach answer"]), labels
    u = credits.used_for()
    assert u["chat_answers"] == sum(l in ("Chat answer", "Quick reply", "AI answer") for l in labels) == 3
    assert u["coaching_answers"] == labels.count("Coach answer") == 1
    assert u["chat_answers"] + u["coaching_answers"] == len(rows)                   # every chat-type row counted once


@pytest.mark.parametrize("kind", sorted(set(usage.ACTIONS) | {"tokens", "hold", "settle", "release", "expire", "rollover", "grant", "topup",
                                                               "refund", "no_charge", "adjust", "plan", "welcome"}))
def test_every_ledger_kind_has_a_plain_name(kind):
    lab = credits.row_label({"ref": kind, "kind": "debit", "amount": -1, "detail": ""})
    assert lab and "_" not in lab and not re.search(r"\brun \d|\d{2,}", lab) and lab[0].isupper() and lab != kind, (kind, lab)


@pytest.mark.parametrize("det,want", [("4036 tokens agent reviewer run 5", "Work review"), ("900 tokens Work review", "Work review"),
                                      ("900 tokens agent fulfilment", "Agent work"), ("900 tokens Coach answer", "Coach answer")])
def test_metered_rows_are_named_plainly(det, want):
    r = {"ref": "tokens", "kind": "debit", "amount": -4, "detail": det}
    assert credits.row_label(r) == want and not BAD.search(credits.member_detail(credits._what(det)))
