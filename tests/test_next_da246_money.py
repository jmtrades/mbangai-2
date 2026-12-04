"""CLAUDE_NEXT_da246b4c P0 money honesty (offline, no AI).
F-06: Billing, Credits and the API carry ONE figure per action (fixed, or "up to N" where N is the enforced cap); a metered ad review in
      chat is capped at the published review cap. F-05: no internal text in any member ledger row (old rows too). F-07: one rollover
      sentence on Credits, Billing and /pricing. F-04: billing currency is labelled; lead revenue carries the offer symbol."""
import re, uuid
from pathlib import Path
import pytest
from operator_ai import tenancy, db, credits, price_book, usage, billing_view, public_pages, settings

PW = "correct-horse-battery-1"
ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def ws(monkeypatch):
    monkeypatch.delenv("OPERATOR_BILLING_V2", raising=False)
    with db.use(db.DB): db.init()
    t = f"nd{uuid.uuid4().hex[:8]}"
    tenancy.provision(t, "Next da246 Money Co (TEST DELETE ME)", "client", owner_username="boss", owner_password=PW)
    with tenancy.use(t):
        credits.set_plan("growth"); credits._wallet()
        yield t


def test_f06_billing_credits_and_api_show_the_same_figure_for_every_action(ws):
    bill = billing_view.summary()
    charges, costs = bill["charges"], credits.action_costs()
    assert charges and costs
    for k, r in charges.items():
        assert k in costs, k
        assert costs[k]["mode"] == r["mode"], (k, costs[k], r)
        if k == "coach_answer": continue   # Credits shows "up to answer_max" (the same cap) plus the member's own average
        assert costs[k]["credits"] == r["credits"], (k, costs[k], r)
    # the Billing payload's own action list is the same function
    assert bill["actions"] == costs
    # the metered three the E2E saw differ no more: each is an "up to" figure on both pages
    for k in ("ad_review", "funnel_review", "vsl_script"):
        assert costs[k]["mode"] == "up_to" and costs[k]["credits"] < price_book.DEFAULT_BOOK["actions"][k]["credits"]


def test_f06_credits_view_renders_up_to_from_the_mode():
    src = (ROOT / "web/src/views/Credits.tsx").read_text(encoding="utf-8")
    assert "priceText(" in src   # RESUME 1g: Credits and Billing share lib/billing priceText (behaviour: test_resume_f630_lb01_price)
    assert 'mode === "up_to"' in (ROOT / "web/src/lib/billing.ts").read_text(encoding="utf-8")


def test_f06_a_metered_ad_review_in_chat_never_exceeds_the_displayed_cap(ws):
    cap = credits.action_costs()["ad_review"]["credits"]
    before = credits.balance()["balance"]
    with usage.one_charge("AI chat", label='AI chat: "review my ad"', cap=usage.chat_cap()):
        usage.cap_open(usage.review_cap()); usage.relabel("Ad review")
        usage.record_llm({"total_tokens": 10_000_000})   # a raw meter far above any cap
    taken = round(before - credits.balance()["balance"], 4)
    assert 0 < taken <= cap, (taken, cap)
    row = [r for r in credits.history(20) if float(r["amount"]) < 0][0]
    assert row["label"] == "Ad review" or row["detail"].startswith("Ad review"), row


INTERNAL = ["6 browser_minute browser session", "AI chat: hi (after the reply)", "settled at 70 of 420 held 1 min, closed",
            'AI chat: "hi" (thread 5, message 24)', "agent reviewer run 7", "4036 tokens AI chat", "x (over_cap: full=3 cap=2)",
            "Coach answer (held)", "browser session"]
BAD = re.compile(r"browser session|browser_minute|settled at|\bheld\b|after the reply|thread \d+|message \d+|\brun \d+|over_cap|tokens", re.I)


def test_f05_no_internal_text_reaches_member_history_even_on_old_rows(ws):
    for d in INTERNAL:
        ref = "browser_minute" if "browser" in d else "tokens"
        credits._ledger("debit", -1, "allowance", ref, d, "system")
    rows = credits.history(100)
    assert len([r for r in rows if r["kind"] == "debit"]) >= len(INTERNAL)
    for r in rows:
        assert not BAD.search(r["detail"] or ""), r["detail"]
        assert not BAD.search(r["label"] or ""), r["label"]
    assert any(r["label"] == "Web research" for r in rows)


def test_f07_one_rollover_sentence_on_credits_billing_and_pricing(ws):
    paid, free = price_book.rollover_text(True), price_book.rollover_text(False)
    assert paid == "Unused plan credits roll over once, up to half." and free == "Free credits don't roll over."
    page = public_pages.pricing()
    body = page.body.decode() if hasattr(page, "body") else str(page)
    assert paid in body and free.replace("'", "&#x27;") not in body   # v6: /pricing has no free plan to describe (copy brief t914ua0)
    assert credits.balance()["rollover_text"] == paid               # growth plan
    assert billing_view.summary()["rollover_text"] == paid
    credits.set_plan("free")
    assert credits.balance()["rollover_text"] == free
    assert billing_view.summary()["rollover_text"] == free


def test_f04_billing_currency_is_labelled_and_lead_revenue_uses_the_offer_symbol(ws):
    settings.put("business", {"currency": "USD", "price": "$2,000"})
    lab = credits.billing_label()
    assert lab["billing_currency"] == "GBP" and lab["offer_currency"] == "USD"
    assert "$297" in lab["currency_note"] and "$2,497" in lab["currency_note"] and "50,000" in lab["currency_note"]
    assert "£79" not in lab["currency_note"] and "Starter" not in lab["currency_note"] and "use USD" in lab["currency_note"]
    b = credits.balance(); assert b["billing_currency"] == "GBP" and b["currency_note"] == lab["currency_note"]
    assert billing_view.summary()["currency_note"] == lab["currency_note"]
    from operator_ai.agents import sales
    sc = sales.score_lead({"revenue": "8000 a month", "capital": "yes", "timeline": "now", "decision": "me", "bottleneck": "leads"},
                          asked=["revenue", "capital", "timeline", "decision", "bottleneck"])
    txt = " ".join(sc["breakdown"])
    assert "$8,000" in txt and "£" not in txt, txt


def test_new03_currency_note_uses_the_workspace_brand(ws, monkeypatch):
    """NEW-03: a white-label workspace's billing note names its own brand, never a hard-coded product name."""
    monkeypatch.setattr(credits, "_brand", lambda: "Acme Studio")
    note = credits.billing_label()["currency_note"]
    assert note.startswith("Acme Studio membership") and "MBang" not in note and "£79" not in note and "Starter" not in note
