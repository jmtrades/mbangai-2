"""Live web research is priced on its own cap (web_turn_max_credits, 160) instead of the 30-credit chat cap.
A measured live web turn cost $0.21 (about 315 credits uncapped at the fallback rate) and was held to 30. Rules tested:
- a turn that really used live web is capped at usage.web_cap(); any other chat turn keeps usage.chat_cap();
- chat_quote quotes the web cap before sending, only for a message that will search and only while live web is on;
- the charge never goes above the quote; nothing else in the price book changed.
Offline: no network, no AI."""
import random

import pytest

from operator_ai import agent_deep_research as ADR, chat_quote, credits, grok_web, price_book, usage

NEWS = "What's the latest OpenAI news this week?"
PLAIN = "write me 3 emails for my coaching offer"


def _debits(monkeypatch):
    out = []
    monkeypatch.setattr(credits, "debit", lambda kind, qty, detail="": out.append(credits.cost("tokens", qty)) or credits.cost("tokens", qty))
    monkeypatch.setattr(usage.db, "audit", lambda *a, **k: None)
    return out


def test_web_cap_is_160_and_chat_cap_is_still_30():
    assert usage.web_cap() == 160.0 and usage.chat_cap() == 30.0


def test_price_book_actions_unchanged_by_the_web_cap():
    a = price_book.DEFAULT_BOOK["actions"]
    assert a["chat_quick"]["credits"] == 12 and a["deep_research"]["credits"] == 490 and a["funnel_build"]["credits"] == 1100
    assert "web_research" not in a


def test_quote_web_turn_is_160_when_live_web_is_on(monkeypatch):
    monkeypatch.setattr(grok_web, "enabled", lambda: True)
    assert ADR.needs_web(NEWS)
    q = chat_quote.quote(NEWS)
    assert q["credits_max"] == 160 and q["asks_first"] is False and q.get("web") is True and "160" in q["label"], q


def test_quote_is_the_chat_cap_when_live_web_is_off_or_message_does_not_search(monkeypatch):
    monkeypatch.setattr(grok_web, "enabled", lambda: False)
    assert chat_quote.quote(NEWS)["credits_max"] == 30
    monkeypatch.setattr(grok_web, "enabled", lambda: True)
    q = chat_quote.quote(PLAIN)
    assert q["credits_max"] == 30 and not q.get("web"), q


def test_web_turn_charge_is_capped_at_web_cap_and_never_over_the_quote(monkeypatch):
    monkeypatch.setattr(grok_web, "enabled", lambda: True)
    debits = _debits(monkeypatch)
    q = chat_quote.quote(NEWS)["credits_max"]
    rnd = random.Random(5)
    for _ in range(100):
        box = {"tokens": rnd.randint(1, 3_000_000), "what": "AI chat", "calls": 3, "web": True, "budget": q}
        usage._settle_one(box, "AI chat")
    assert debits and max(debits) <= q + 1e-9 and max(debits) > 30, (max(debits), q)


def test_big_web_turn_takes_160_and_a_non_web_turn_stays_at_30(monkeypatch):
    debits = _debits(monkeypatch)
    usage._settle_one({"tokens": 5_000_000, "what": "AI chat", "calls": 3, "web": True}, "AI chat")
    usage._settle_one({"tokens": 5_000_000, "what": "AI chat", "calls": 3, "cap": usage.chat_cap()}, "AI chat")
    assert debits[0] == pytest.approx(160, abs=0.01) and debits[1] == pytest.approx(30, abs=0.01), debits


def test_budget_from_a_30_quote_still_bounds_a_web_turn(monkeypatch):
    """If the quote said 30 (router and quote disagreed), the turn budget keeps the charge at 30: never charged over the quote."""
    debits = _debits(monkeypatch)
    usage._settle_one({"tokens": 5_000_000, "what": "AI chat", "calls": 3, "web": True, "budget": 30.0}, "AI chat")
    assert debits[0] <= 30 + 1e-9, debits


def test_mark_web_turn_only_inside_a_chat_turn(monkeypatch):
    assert usage.mark_web_turn() is False
    with usage.one_charge("AI chat", cap=usage.chat_cap()) as box:
        assert usage.mark_web_turn() is True and box["web"] is True


def test_live_web_ask_marks_the_open_chat_turn(monkeypatch):
    from operator_ai import ai_ledger
    monkeypatch.setattr(ai_ledger, "reserve", lambda *a, **k: "rid1")
    monkeypatch.setattr(ai_ledger, "commit", lambda *a, **k: None)
    monkeypatch.setattr(ai_ledger, "cost_from_usage", lambda m, u: 0.01)
    resp = {"output": [{"type": "message", "content": [{"type": "output_text", "text": "Acme is X [[1]](https://acme.com/p).",
            "annotations": [{"type": "url_citation", "url": "https://acme.com/p", "title": "Acme"}]}]}],
            "usage": {"input_tokens": 100, "output_tokens": 10}}

    class R:
        status_code = 200; text = "{}"
        def json(self): return resp
    with usage.one_charge("AI chat", cap=usage.chat_cap()) as box:
        grok_web.ask("latest on Acme", post=lambda *a: R())
        assert box.get("web") is True
