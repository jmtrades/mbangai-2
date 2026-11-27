"""MASTER_FINAL C16: every debit says what it bought ("Webinar build: script", "Coach answer", "Chat answer"), never "Used 4,036 tokens",
and /api/credits outcomes are counted from the ledger so they move with real builds and answers. No model calls."""
import uuid
import pytest
from operator_ai import tenancy, db, credits, price_book, usage

PW = "correct-horse-battery-1"


@pytest.fixture
def ws(monkeypatch):
    monkeypatch.delenv("OPERATOR_BILLING_V2", raising=False)
    with db.use(db.DB): db.init()
    t = f"c16{uuid.uuid4().hex[:8]}"
    tenancy.provision(t, "C16 Labels Co (TEST DELETE ME)", "client", owner_username="boss", owner_password=PW)
    with tenancy.use(t):
        assert price_book.v2_enabled() and credits._charged()
        credits.set_plan("growth"); credits._wallet()
        yield t


def _row(label=None, what="AI chat", relabel=None, tokens=4036):
    with usage.one_charge(what, label=label) as box:
        if relabel: assert usage.relabel(relabel)
        usage.record_llm({"total_tokens": tokens})
    return box


def _debits(): return [r for r in credits.history(200) if float(r["amount"]) < 0]


@pytest.mark.parametrize("det,want", [
    ('4036 tokens AI chat: "how do I price it" (thread 1, message 2)', "Chat answer"),
    ("4036 tokens coach run 12", "Coach answer"),
    ('4036 tokens Webinar build: script (AI chat: "build my webinar" (thread 1, message 2))', "Webinar build: script"),
    ("900 tokens Ad pack (AI chat)", "Ad pack"),
    ("900 tokens agent marketer", "Agent work"),
])
def test_metered_rows_are_named_by_what_they_paid_for(det, want):
    assert credits.row_label({"ref": "tokens", "kind": "debit", "amount": -4, "detail": det}) == want


def test_a_webinar_build_turn_is_one_row_named_webinar_build_script_with_no_token_count(ws):
    _row(label='AI chat: "build my webinar" (thread 1, message 2)', relabel="Webinar build: script")
    r = _debits()[0]
    assert r["label"] == "Webinar build: script"
    assert "tokens" not in r["detail"] and "4036" not in r["detail"] and "build my webinar" in r["detail"]


def test_relabel_first_call_wins_and_is_a_noop_outside_a_box():
    assert usage.relabel("Ad pack") is False
    with usage.one_charge("AI chat") as box:
        assert usage.relabel("Webinar build: script") and not usage.relabel("Ad pack")
        assert box["kind_label"] == "Webinar build: script"


def test_outcomes_count_from_the_ledger(ws):
    assert credits.used_for()["webinars"] == 0
    _row(label='AI chat: "build my webinar"', relabel="Webinar build: script")
    _row(what="coach"); _row(what="coach")
    _row(label='AI chat: "hi"')
    u = credits.used_for()
    assert u["webinars"] == 1 and u["coaching_answers"] == 2 and u["chat_answers"] == 1
    b = credits.balance()
    assert b["used_for"]["coaching_answers"] == 2 and b["used_for_all_time"]["webinars"] == 1
    assert b["outcomes"]["webinars"] == 1 and "can_buy" in b   # outcomes = what was done; can_buy = what the balance still buys


def test_chat_build_relabels_its_row():
    import inspect
    from operator_ai import agent
    # Corrected under R14 (corrections 67849aa4 item 3): this pinned the old source string `usage.relabel(BUILD_ROW.get(sk)`. v4 N-7
    # changed the call on purpose (the row names the built deliverable), so the behaviour is asserted instead.
    dls = [{"id": 9, "title": "3-email welcome sequence for new leads"}]
    assert agent._build_row_label("onboarding", "Client onboarding plan", dls) == "Build: 3-email welcome sequence for new leads"   # a rebuild names what was built
    assert agent._build_row_label("webinar", "Webinar", []) == "Webinar build: script" == agent.BUILD_ROW["webinar"]             # no titled deliverable: the skill's row
    assert agent._build_row_label("webinar", "Webinar", [{"id": 3}, {"id": 4, "title": ""}]) == "Webinar build: script"            # an untitled deliverable is not a title
    assert "usage.relabel(_build_row_label(sk, title, dls))" in inspect.getsource(agent.t_build)   # and t_build writes that label on its row


def test_credits_page_shows_the_label_and_the_used_line():
    from pathlib import Path
    src = Path(__file__).resolve().parents[1].joinpath("web/src/views/Credits.tsx").read_text(encoding="utf-8")
    assert "h.label ||" in src and "usedLine(d.used_for)" in src
