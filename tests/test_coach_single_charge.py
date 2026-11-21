"""F-001: one coach question = ONE ledger debit, capped; a run that fails charges nothing; concurrent questions = one debit each."""
import contextvars, threading, uuid
import pytest
from operator_ai import tenancy, db, credits, price_book, usage
from operator_ai.agents import coach

PW = "correct-horse-battery-1"


@pytest.fixture
def ws(monkeypatch):
    monkeypatch.delenv("OPERATOR_BILLING_V2", raising=False)
    with db.use(db.DB): db.init()
    t = f"sc{uuid.uuid4().hex[:8]}"
    tenancy.provision(t, "Single Charge Co (TEST DELETE ME)", "client", owner_username="boss", owner_password=PW)
    with tenancy.use(t):
        assert price_book.v2_enabled() and credits._charged()
        credits.set_plan("growth"); credits._wallet()
        yield t


def _bal(): return credits.balance()["balance"]
def _debits(): return [r for r in credits.history(500) if float(r["amount"]) < 0]


def _fake_answer(calls, rid=123):
    def run(*a, **k):
        for n in calls: usage.record_llm({"total_tokens": n})   # the real metering path every model call goes through
        return {"answer": "Do this.", "_run_id": rid}
    return run


def test_regeneration_is_one_debit_under_the_cap(ws, monkeypatch):
    monkeypatch.setattr(coach, "_run_gated", _fake_answer([380, 3800, 3900]))        # search wording + answer + a guard rewrite
    before, n0 = _bal(), len(_debits())
    out = coach.run("How do I fill my webinar?", [], "boss")
    rows = _debits()[: len(_debits()) - n0]
    assert len(rows) == 1, rows
    took = before - _bal()
    assert 0 < took <= usage.answer_cap() + 1e-6 and abs(took + float(rows[0]["amount"])) < 1e-6
    # fix-all P0-9: the member's row is plain ("Coach answer"); the over-cap diagnostics and run number are in the owner's audit only
    assert rows[0]["detail"] == "Coach answer" and rows[0]["label"] == "Coach answer" and "over_cap" not in rows[0]["detail"]
    au = db.q("SELECT detail FROM audit WHERE action='answer_over_cap' ORDER BY id DESC LIMIT 1", one=True)
    assert au and "over_cap" in au["detail"] and "run=123" in au["detail"] and "absorbed=" in au["detail"]
    assert out["cost_credits"] == int(round(took)) and out["answer"] == "Do this."


def test_normal_answer_is_one_row_at_its_true_cost(ws, monkeypatch):
    monkeypatch.setattr(coach, "_run_gated", _fake_answer([362, 3440], rid=124))
    separate = credits.cost("tokens", 362) + credits.cost("tokens", 3440)
    before, n0 = _bal(), len(_debits())
    coach.run("q", [], "boss")
    rows = _debits()[: len(_debits()) - n0]
    assert len(rows) == 1 and "over_cap" not in rows[0]["detail"] and rows[0]["detail"] == "Coach answer" and "run" not in rows[0]["detail"]
    assert before - _bal() <= separate + 1e-6            # never more than the two old debits added together


def test_failed_run_charges_nothing(ws, monkeypatch):
    def boom(*a, **k):
        usage.record_llm({"total_tokens": 3000}); raise RuntimeError("model went away mid-answer")
    monkeypatch.setattr(coach, "_run_gated", boom)
    monkeypatch.setattr(coach, "_run", lambda *a, **k: {"answer": "Closest lines from the lessons.", "mode": "rules", "_run_id": 9})
    before, n0 = _bal(), len(_debits())
    out = coach.run("q", [], "boss")
    assert out["mode"] == "rules" and _bal() == before and len(_debits()) == n0 and out.get("cost_credits", 0) == 0   # P9 #36: fallbacks say 0
    assert not usage.one_charge_active()


def test_concurrent_questions_are_one_debit_each(ws, monkeypatch):
    monkeypatch.setattr(coach, "_run_gated", _fake_answer([300, 3000], rid=None))
    n0 = len(_debits()); N = 50; errs = []
    def one():
        try: coach.run("q", [], "boss")
        except Exception as e: errs.append(e)
    ts = [threading.Thread(target=contextvars.copy_context().run, args=(one,)) for _ in range(N)]
    for t in ts: t.start()
    for t in ts: t.join(120)
    assert not errs and len(_debits()) - n0 == N


def test_nested_and_outside_metering_unchanged(ws):
    n0 = len(_debits())
    usage.record_llm({"total_tokens": 500})                       # outside any answer: charged as before
    assert len(_debits()) - n0 == 1
    with usage.one_charge("coach") as outer:
        with usage.one_charge("coach") as inner:
            assert inner is None; usage.record_llm({"total_tokens": 500})
        assert outer["tokens"] == 500
    assert len(_debits()) - n0 == 2


# ---- F-007: the welcome-credits reply reads cleanly and carries no internal reasons ----
def test_welcome_reply_has_no_doubled_words_or_internal_reasons():
    import re
    from operator_ai import api_credits as AC, app as A
    cases = [{"decision": "grant", "reasons": []}, {"decision": "review", "reasons": ["email not verified yet"]},
             {"decision": "deny", "reasons": ["open sign-up: welcome credits come with a programme invite"]},
             {"decision": "deny", "reasons": ["this workspace already had its welcome credits"]},
             {"decision": "deny", "reasons": ["the same device already received welcome credits", "too many welcome grants from this network today"]}]
    for d in cases:
        v = AC.welcome_view(d)
        assert set(v) == {"decision", "message"}
        for prog in (True, False):
            txt = A.member_json_text(v["message"], prog)        # the name scrubber members' JSON goes through
            assert not re.search(r"\b(\w+) \1\b", txt, re.I) and "an the" not in txt and "device" not in txt and "network" not in txt, txt
    assert AC.welcome_view(cases[0])["message"].startswith("Your ") and "welcome credits are ready." in AC.welcome_view(cases[0])["message"]
