"""live-fixes-3 (#2): live check on 04f06593. The composer said "Each reply costs up to 30 credits", then a live web question took 89 credits,
the member's whole balance (the 120-credit web-turn quote was applied inside the turn but never shown).
Now: a live-web message in a charged workspace is confirmed before it is sent (409 confirm_cost: up to 120, balance, balance after);
a balance below the quote is refused at that step (nothing saved, nothing charged); a web turn that wasn't confirmed for the full quote
is charged at the plain chat cap; Credits/composer show web_max. CONTROLLED: no network, no AI."""
import uuid

import pytest

from operator_ai import chat_quote, cost_confirm, credits, db, grok_web, tenancy, usage
from tests.test_buyer_isolation import env, signup  # noqa: F401
from tests.test_member_office_cards import A

NEWS = "What's the latest OpenAI news this week?"
PLAIN = "write me 3 emails for my coaching offer"
PW = "correct-horse-battery-1"


@pytest.fixture
def ws(monkeypatch):
    monkeypatch.delenv("OPERATOR_BILLING_V2", raising=False)
    monkeypatch.setattr(grok_web, "enabled", lambda: True)
    with db.use(db.DB): db.init()
    t = f"lf3{uuid.uuid4().hex[:8]}"
    tenancy.provision(t, "QA TEST Web Quote (TEST DELETE ME)", "client", owner_username="boss", owner_password=PW)
    with tenancy.use(t):
        credits.set_plan("growth"); credits._wallet()
        assert credits._charged() and credits._v2()
        yield t


def _bal():
    b = credits.balance() or {}
    return float(b.get("available", b.get("balance")) or 0)


def _set_balance(n):
    have = _bal()
    if abs(have - n) > 1e-9: credits.grant(n - have, by="test", why="TEST balance")
    assert abs(_bal() - n) < 1e-6


def test_web_question_asks_first_with_up_to_120(ws):
    _set_balance(1000)
    with pytest.raises(cost_confirm.ConfirmCost) as e:
        chat_quote.confirm_web(NEWS)
    b = e.value.body()
    assert b["code"] == "confirm_cost" and b["credits"] == 120 and b["upto"] is True and b["short"] is False and b["balance_after"] == 880, b


def test_confirmed_header_lets_it_through(ws):
    _set_balance(1000)
    tok = cost_confirm.set_header("120")
    try: q = chat_quote.confirm_web(NEWS)
    finally: cost_confirm.reset(tok)
    assert q and q["credits_max"] == 120


def test_short_balance_is_refused_before_anything_runs_even_if_confirmed(ws):
    """The live case: 89 credits left. Warned with the plain reason; never drained to 0."""
    _set_balance(89)
    tok = cost_confirm.set_header("120")
    try:
        with pytest.raises(cost_confirm.ConfirmCost) as e:
            chat_quote.confirm_web(NEWS)
    finally: cost_confirm.reset(tok)
    b = e.value.body()
    assert b["short"] is True and b["upto"] is False and "89" in b["short_text"] and "Nothing was sent or charged" in b["short_text"], b


def test_plain_message_and_web_off_need_no_confirmation(ws, monkeypatch):
    _set_balance(50)
    assert chat_quote.confirm_web(PLAIN) is None
    monkeypatch.setattr(grok_web, "enabled", lambda: False)
    assert chat_quote.confirm_web(NEWS) is None


def test_owner_workspace_never_asks(monkeypatch):
    monkeypatch.setattr(grok_web, "enabled", lambda: True)
    monkeypatch.setattr(credits, "_charged", lambda: False)
    assert chat_quote.confirm_web(NEWS) is None


def test_unconfirmed_web_turn_is_charged_at_the_chat_cap(ws, monkeypatch):
    """Any caller that skipped the dialog (schedules, calls, API) cannot be charged above the 30 shown in the composer."""
    q = chat_quote.quote(NEWS)
    assert q["web"] and q["credits_max"] == 120
    assert chat_quote.turn_budget_for(q, None) == usage.chat_cap() == 30
    assert chat_quote.turn_budget_for(q, 100) == 30
    assert chat_quote.turn_budget_for(q, 120) == 120
    assert chat_quote.turn_budget_for(chat_quote.quote(PLAIN), None) == 30
    debits = []
    monkeypatch.setattr(credits, "debit", lambda kind, qty, detail="": debits.append(credits.cost("tokens", qty)) or credits.cost("tokens", qty))
    monkeypatch.setattr(usage.db, "audit", lambda *a, **k: None)
    for conf, cap in ((None, 30), (120, 120)):
        with usage.one_charge("AI chat", cap=usage.chat_cap()):
            usage.turn_budget(chat_quote.turn_budget_for(q, conf))
            usage.mark_web_turn(); usage.record("tokens", 5_000_000)
        assert abs(debits[-1] - cap) < 0.01, (conf, debits)


def test_credits_rules_carry_web_max(ws):
    out = credits._rules("growth")
    assert out.get("chat_max") == 30 and out.get("web_max") == 120


def test_send_routes_ask_first_and_save_nothing_until_confirmed(env, monkeypatch):
    """Over HTTP: 409 confirm_cost with no chat created; the same send with X-Confirm-Credits: 120 goes through."""
    from operator_ai import agent, buyer
    monkeypatch.setattr(grok_web, "enabled", lambda: True)
    monkeypatch.setattr(agent, "_run_gated", lambda *a, **k: None)   # the turn itself is not under test here
    code = buyer.new_invite("test", 7, "test")
    c, tn = signup(env, code, "Web Quote DEMO", f"lf3-{uuid.uuid4().hex[:6]}")
    with tenancy.use(tenancy.get(tn)):
        credits._wallet(); _set_balance(1000)
        n0 = db.q("SELECT COUNT(*) n FROM threads", one=True)["n"]
    r = c.post(f"{A}/threads", json={"text": NEWS, "client_id": "lf3-a"})
    assert r.status_code == 409 and r.json()["code"] == "confirm_cost" and r.json()["credits"] == 120, r.text
    with tenancy.use(tenancy.get(tn)):
        assert db.q("SELECT COUNT(*) n FROM threads", one=True)["n"] == n0
    r = c.post(f"{A}/threads", json={"text": NEWS, "client_id": "lf3-a"}, headers={"X-Confirm-Credits": "120"})
    assert r.status_code == 200 and r.json().get("message_id"), r.text
    fresh = lambda: c.post(f"{A}/threads", json={}).json()["id"]   # an empty chat (the stubbed turn above never finishes)
    r = c.post(f"{A}/threads/{fresh()}/messages", json={"text": NEWS + " Include links.", "client_id": "lf3-b"})
    assert r.status_code == 409 and r.json()["code"] == "confirm_cost", r.text
    r = c.post(f"{A}/threads/{fresh()}/messages", json={"text": PLAIN, "client_id": "lf3-c"})
    assert r.status_code == 200, r.text
    with tenancy.use(tenancy.get(tn)):
        _set_balance(89)
    r = c.post(f"{A}/threads/{fresh()}/messages", json={"text": NEWS + " Sources please.", "client_id": "lf3-d"}, headers={"X-Confirm-Credits": "120"})
    assert r.status_code == 409 and r.json()["short"] is True and "89" in r.json()["short_text"], r.text
