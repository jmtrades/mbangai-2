"""Junior's round on 53d72055, C-9 (audit item 23 leftovers).

1. budget_status() with no ledger still returned cap_usd = TOTAL_CAP_USD = 40.00, as if that were this deployment's budget.
2. A provider that reports more usage than the reservation held: the true cost was committed with only an OVERRUN log line and the
   next calls were held at the same too-small bound (fake provider: cap $0.30, used $0.3318).

Real ledger in a temp dir (tests/_spend_fixture.py); no network."""
import pytest

from operator_ai import ai_ledger, config, llm
from tests import _spend_fixture as F
from tests.audit596_kit import client

BODY = {"model": config.LLM_MODEL, "max_tokens": 200, "messages": [{"role": "system", "content": "You write short notes."}, {"role": "user", "content": "One line please."}]}


@pytest.fixture
def ledger(tmp_path, monkeypatch):
    led = tmp_path / "ai_ledger"; led.mkdir()
    monkeypatch.setattr(ai_ledger, "_dir", lambda: led)
    monkeypatch.setenv("OPERATOR_AI_CANDIDATE_COMMIT", F.CANDIDATE)
    monkeypatch.delenv("OPERATOR_AI_LEDGER", raising=False); monkeypatch.delenv("OPERATOR_AI_LEDGER_ACTIVATION", raising=False)
    return led


def _activate(tmp_path, monkeypatch, cap):
    aps = [{"id": f"apr-{p}", "tenant": "*", "member": "*", "purpose": p, "provider": "xai", "model": config.LLM_MODEL,
            "max_cost_usd": cap, "max_total_usd": cap} for p in ("chat", "stream", "probe")]
    F.write_pricing(tmp_path, monkeypatch); ai_ledger.init_ledger()
    F.write_activation(tmp_path, monkeypatch, aps, cap_usd=cap)
    F.verified_supplier(monkeypatch)


def test_budget_status_no_ledger_no_fake_cap(ledger, monkeypatch):
    b = ai_ledger.budget_status()
    assert b["cap_usd"] is None, b                                            # was 40.0 (TOTAL_CAP_USD)
    assert b["ledger"] == "none" and "no ledger" in b["reason"].lower() and b["state"] == "HELD" and b["health"] == "ledger_missing", b
    assert b["spent_usd"] is None and b["used_pct"] is None and all(v is None for v in b["thresholds"].values()), b
    assert not list(ledger.iterdir()), "reading the status must not create a ledger"
    assert ai_ledger.owner_panel()["cap_usd"] is None
    o = client("owner")
    r = o.get("/api/ops/ai-budget")
    if r.status_code == 200:                                                  # platform-owner route: the panel carries no made-up cap either
        assert r.json().get("cap_usd") is None and "40" not in str(r.json().get("cap_usd")), r.text
    from operator_ai import metrics
    s = metrics.system({})
    assert (s.get("tiles") or {}).get("ai_budget", {}).get("cap_usd") is None
    assert not [a for a in s.get("alerts") or [] if a.get("key") == "ai_budget"], s.get("alerts")


def test_overrun_tightens_next_hold(ledger, tmp_path, monkeypatch):
    _activate(tmp_path, monkeypatch, 0.30)
    b0 = ai_ledger.budget_status()
    assert b0["state"] == "ACTIVE" and b0["cap_usd"] == 0.30 and b0["ledger"] == "present" and b0["overrun"] is None, b0
    worst = ai_ledger.worst_case_request(BODY["model"], BODY["messages"], BODY["max_tokens"])
    rid = ai_ledger.begin(BODY, "chat")
    held = float(ai_ledger._state()[rid]["est_usd"])
    assert held == pytest.approx(float(worst), rel=1e-6)                      # no overrun yet: the hold is the worst case
    # the provider reports far more usage than the request could have used (what the tester's fake provider did)
    over = held * 3
    ai_ledger.finish(rid, BODY, {"cost_usd": over, "prompt_tokens": 10, "completion_tokens": 10})
    ov = ai_ledger.overrun_state()
    assert ov["count"] == 1 and ov["ratio"] == pytest.approx(3.0, rel=1e-3) and ov["last"]["rid"] == rid, ov
    assert ai_ledger.summary()["committed_usd"] == pytest.approx(over, rel=1e-3)   # the true cost is what is recorded
    # the next reservation is held at max(worst case, worst case x the observed overrun ratio)
    rid2 = ai_ledger.begin(BODY, "chat")
    held2 = float(ai_ledger._state()[rid2]["est_usd"])
    assert held2 == pytest.approx(float(worst) * 3.0, rel=1e-3) and held2 > held, (held, held2)
    assert ai_ledger.tightened_hold(worst) >= float(worst) and ai_ledger.tightened_hold(None) is None
    ai_ledger.finish(rid2, BODY, {"cost_usd": held * 0.5, "prompt_tokens": 10, "completion_tokens": 10})     # a normal call: the ratio never drops by itself
    assert ai_ledger.overrun_state()["ratio"] == pytest.approx(3.0, rel=1e-3)
    # the owner is told: the status block, an owner alert and an audit row
    b = ai_ledger.budget_status()
    assert b["overrun"] and b["overrun"]["count"] == 1, b
    from operator_ai import db, metrics
    s = metrics.system({})
    al = [a for a in s.get("alerts") or [] if a.get("key") == "ai_overrun"]
    assert al and al[0].get("level") == "red" and "cost more than was reserved" in al[0].get("text", ""), s.get("alerts")
    assert db.q("SELECT id FROM audit WHERE action='ai_overrun' AND target=?", (f"reservation:{rid}",), one=True)
    # and the cap holds: once the tightened hold no longer fits what is left, the call is refused before any I/O
    big = {**BODY, "max_tokens": 4000}
    refused = False
    for _ in range(400):
        try: r = ai_ledger.begin(big, "chat")
        except ai_ledger.LedgerError: refused = True; break
        ai_ledger.finish(r, big, {"cost_usd": float(ai_ledger._state()[r]["est_usd"]), "prompt_tokens": 10, "completion_tokens": 10})
    sm = ai_ledger.summary()
    assert refused and sm["committed_usd"] + sm["reserved_usd"] + sm["unknown_usd"] <= 0.30 + 1e-9, sm
