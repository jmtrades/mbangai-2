"""F-141: one AI-chat turn = ONE labelled ledger row (every model call, nested coach run and retry inside it), capped per turn;
a failed turn charges nothing; the reply carries what it used ('Used N credits'); late work after the reply is its own labelled row."""
import uuid
import pytest
from operator_ai import tenancy, db, credits, price_book, usage, agent, threads

PW = "correct-horse-battery-1"


@pytest.fixture
def ws(monkeypatch):
    monkeypatch.delenv("OPERATOR_BILLING_V2", raising=False)
    with db.use(db.DB): db.init()
    t = f"cc{uuid.uuid4().hex[:8]}"
    tenancy.provision(t, "Chat Charge Co (TEST DELETE ME)", "client", owner_username="boss", owner_password=PW)
    with tenancy.use(t):
        assert price_book.v2_enabled() and credits._charged()
        credits.set_plan("growth"); credits._wallet(); threads.init()
        yield t


def _debits(): return [r for r in credits.history(500, member=False) if float(r["amount"]) < 0]   # stored detail (pointers kept)
USER = {"username": "boss", "role": "owner"}


def _fake_turn(calls, status="done", late=0):
    seen = {}
    def run_turn(tid, mid, user, text):
        turn = agent.live(mid) or agent.Turn(tid, mid, user)
        for n in calls: usage.record_llm({"total_tokens": n})            # router, answer, tool call, retry
        with usage.one_charge("coach") as inner:                            # a coach answer inside the chat turn: nested, no row of its own
            seen["inner"] = inner; usage.record_llm({"total_tokens": 500})
        turn.finish(status); seen["turn"] = turn
        if late: usage.record_llm({"total_tokens": late})                   # background work after the reply was marked done
        return turn
    return run_turn, seen


def test_one_labelled_row_per_chat_turn(ws, monkeypatch):
    fake, seen = _fake_turn([900, 1200, 300, 2000])
    monkeypatch.setattr(agent, "run_turn", fake)
    n0 = len(_debits())
    agent._run_gated(7, 9001, USER, "make me three Meta ads for my coaching offer please, short ones")
    rows = _debits()[: len(_debits()) - n0]
    assert len(rows) == 1, rows
    d = rows[0]["detail"]
    assert 'AI chat: "make me three Meta ads for my coaching o..."' in d and "(thread 7, message 9001)" in d
    assert seen["inner"] is None                                            # the nested coach run did not charge separately
    took = -float(rows[0]["amount"])
    assert took == pytest.approx(seen["turn"].cost_credits, abs=0.01) and took <= usage.chat_cap() + 1e-6
    assert all(r["detail"].strip() for r in credits.history(500))           # no empty details in the history


def test_turn_over_the_cap_is_capped_and_audited(ws, monkeypatch):
    fake, _ = _fake_turn([60000, 60000, 60000])
    monkeypatch.setattr(agent, "run_turn", fake)
    n0 = len(_debits())
    agent._run_gated(7, 9002, USER, "build everything")
    rows = _debits()[: len(_debits()) - n0]
    assert len(rows) == 1 and "over_cap" not in rows[0]["detail"] and -float(rows[0]["amount"]) <= usage.chat_cap() + 1e-6   # fix-all P0-9
    assert "over_cap" in db.q("SELECT detail FROM audit WHERE action='answer_over_cap' ORDER BY id DESC LIMIT 1", one=True)["detail"]


def test_failed_turn_charges_nothing(ws, monkeypatch):
    fake, _ = _fake_turn([3000], status="error")
    monkeypatch.setattr(agent, "run_turn", fake)
    n0 = len(_debits())
    agent._run_gated(7, 9003, USER, "hello")
    assert len(_debits()) == n0


def test_late_work_is_its_own_labelled_row(ws, monkeypatch):
    fake, _ = _fake_turn([800], late=4000)
    monkeypatch.setattr(agent, "run_turn", fake)
    n0 = len(_debits())
    agent._run_gated(7, 9004, USER, "write my webinar title")
    rows = _debits()[: len(_debits()) - n0]
    assert len(rows) == 2 and all("(thread 7, message 9004)" in r["detail"] for r in rows)
    assert any("after the reply" in r["detail"] for r in rows)


def test_chat_label_shape():
    assert agent.chat_label("  hi   there ", 3, 4) == 'AI chat: "hi there" (thread 3, message 4)'
    assert agent.chat_label("x" * 60, 1, 2).startswith('AI chat: "' + "x" * 40 + '..."')


def test_finished_hold_shows_as_a_charge_not_a_lingering_hold(ws):
    h1 = credits.reserve("media_render", 1, "inhouse video j1")
    h2 = credits.reserve("media_render", 1, "inhouse video j2")
    rows = {r["detail"]: r for r in credits.history(20) if "inhouse video" in r["detail"]}
    assert all(r["kind"] == "hold" and r["detail"].endswith("(in progress)") for r in rows.values()), rows
    credits.commit(h1); credits.release(h2, "render failed")
    rows = [r for r in credits.history(20) if "inhouse video" in (r["detail"] or "")]
    j1 = [r for r in rows if "j1" in r["detail"]]; j2 = [r for r in rows if "j2" in r["detail"] and float(r["amount"]) < 0]
    assert j1 and all(r["kind"] == "debit" and "(in progress)" not in r["detail"] for r in j1)
    assert j2 and j2[0]["detail"].endswith("(given back)")
