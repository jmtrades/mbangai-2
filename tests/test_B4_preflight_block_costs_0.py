"""v4 B4 (26afd53e live, SW-2 / LT-61): "Launch a Google Ads search campaign for my offer with a $20/day budget." replied "Before I can
launch: The landing page must be an https:// link." and was charged 2 ("Chat answer"). The reply-text rule (CONNECT_OR_BLOCK + "nothing
ran") didn't match it.

Now the tool's step status decides: a turn whose tool steps all ended blocked (a pre-flight block or a connect state) and made nothing
costs 0, with the ledger label "Not connected or blocked, so nothing ran: not charged". The reply asks for the missing landing-page link.
CONTROLLED: no network, no AI."""
import pytest

from operator_ai import agent, agent_exec, credits, threads, usage

U = {"username": "qa-b4", "role": "owner"}


@pytest.fixture
def turn(monkeypatch):
    threads.init()
    tid = threads.create(U, "QA TEST gads pre-flight")
    threads.add_message(tid, "user", "Launch a Google Ads search campaign for my offer with a $20/day budget.")
    mid = threads.add_message(tid, "assistant", "", meta={"agent": 1, "status": "running"})
    t = agent.Turn(tid, mid, U); t.user_text = "Launch a Google Ads search campaign for my offer with a $20/day budget."
    monkeypatch.setattr(agent_exec, "gads_copy", lambda user, text: ("QA TEST Co", ["QA TEST headline"], ["QA TEST description"], ["qa test"], {}))
    monkeypatch.setattr(agent_exec.hub, "mode", lambda aid: "live")   # no practice link filled in
    from operator_ai import sites
    monkeypatch.setattr(sites, "landing_url", lambda user: "", raising=False)
    return t


def test_B4_gads_preflight_block_is_free_and_asks_for_the_link(turn, monkeypatch):
    charged, free = [], []
    monkeypatch.setattr(usage, "settle_now", lambda box: charged.append(box) or 2)
    monkeypatch.setattr(credits, "no_charge", lambda detail, username=None: free.append(detail))
    turn.charge_box = {}
    out = agent_exec.t_gads_run(turn, "s1", {}, U)
    assert out["status"] == "needs_fix"
    turn.finish()
    assert not charged, "a pre-flight block was charged"
    assert free and "not connected or blocked" in free[0].lower(), free
    assert "https://" in turn.text and "?" in turn.text and "link" in turn.text.lower(), turn.text   # asks for the landing page


def test_B4_a_turn_that_ran_a_step_and_was_then_blocked_is_still_charged_normally(turn, monkeypatch):
    charged = []
    monkeypatch.setattr(usage, "settle_now", lambda box: charged.append(box) or 2)
    monkeypatch.setattr(credits, "no_charge", lambda detail, username=None: None)
    turn.charge_box = {}
    turn.step("s0", label="Wrote the plan", tool="build", status="done"); turn.deliverables = [{"id": 1, "title": "QA TEST plan"}]
    agent_exec.t_gads_run(turn, "s1", {}, U)
    turn.finish()
    assert charged, "work that was made is still charged"
