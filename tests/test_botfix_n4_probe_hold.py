"""Bot fix on 0811935b, N-4 (HIGH): the boot key check (max_tokens=1, purpose 'probe') always settled above its hold on real xAI
(held $0.000075, cost $0.000242, x3.23 in 3/3 runs). overrun.json kept the ratio, so every later hold was inflated x3.2 and an
ai_overrun owner alert fired on each fresh deploy. Real ledger in a temp dir; no network."""
import json

import pytest

from operator_ai import ai_ledger, config
from tests import _spend_fixture as F
from tests.audit596_kit import client  # noqa: F401  (initialises the test database, as test_fix53_ledger does)

PROBE = {"model": config.LLM_MODEL, "max_tokens": 1, "temperature": 0.2,
         "messages": [{"role": "system", "content": "Reply with OK."}, {"role": "user", "content": "OK"}]}
CHAT = {"model": config.LLM_MODEL, "max_tokens": 1800, "messages": [{"role": "system", "content": "You write short notes."}, {"role": "user", "content": "One line please."}]}
REAL_PROBE_USAGE = {"prompt_tokens": 160, "completion_tokens": 1, "total_tokens": 161}   # what xAI bills for the key check (framing added)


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


def test_real_shaped_key_check_is_not_an_overrun(ledger, tmp_path, monkeypatch):
    _activate(tmp_path, monkeypatch, 1.0)
    rid = ai_ledger.begin(PROBE, "probe")
    held = float(ai_ledger._state()[rid]["est_usd"])
    cost = float(ai_ledger.cost_from_usage(PROBE["model"], REAL_PROBE_USAGE))
    assert held >= cost, (held, cost)                                  # the probe's hold now covers what xAI really bills
    ai_ledger.finish(rid, PROBE, REAL_PROBE_USAGE)
    assert ai_ledger.overrun_state() == {"ratio": 1.0, "count": 0, "last": None}
    assert ai_ledger.budget_status()["overrun"] is None
    # the next real call is held at the plain worst case, not x3.2
    worst = float(ai_ledger.worst_case_request(CHAT["model"], CHAT["messages"], CHAT["max_tokens"]))
    rid2 = ai_ledger.begin(CHAT, "chat")
    assert float(ai_ledger._state()[rid2]["est_usd"]) == pytest.approx(worst, rel=1e-6)


def test_probe_overrun_never_feeds_the_ratio_or_alerts(ledger, tmp_path, monkeypatch):
    _activate(tmp_path, monkeypatch, 1.0)
    rid = ai_ledger.begin(PROBE, "probe")
    held = float(ai_ledger._state()[rid]["est_usd"])
    ai_ledger.finish(rid, PROBE, {"cost_usd": held * 19, "prompt_tokens": 900, "completion_tokens": 250})   # the fake provider's x19
    assert ai_ledger.overrun_state()["ratio"] == 1.0 and ai_ledger.overrun_state()["count"] == 0
    from operator_ai import db, metrics
    db.init()
    assert not db.q("SELECT id FROM audit WHERE action='ai_overrun'", one=True)
    assert not [a for a in metrics.system({}).get("alerts") or [] if a.get("key") == "ai_overrun"]


def test_legacy_key_check_overrun_file_is_ignored(ledger, tmp_path, monkeypatch):
    _activate(tmp_path, monkeypatch, 1.0)
    (ledger / "overrun.json").write_text(json.dumps({"ratio": 3.2266, "count": 1, "last": {
        "rid": "r-old", "held_usd": 0.000075, "cost_usd": 0.000242, "model": config.LLM_MODEL, "at": "2026-12-02T08:50:00Z"}}))
    assert ai_ledger.overrun_state()["ratio"] == 1.0
    worst = float(ai_ledger.worst_case_request(CHAT["model"], CHAT["messages"], CHAT["max_tokens"]))
    rid = ai_ledger.begin(CHAT, "chat")
    assert float(ai_ledger._state()[rid]["est_usd"]) == pytest.approx(worst, rel=1e-6)


def test_provider_500_after_a_key_check_does_not_lock_a_one_dollar_cap(ledger, tmp_path, monkeypatch):
    """The cascade the tester saw: probe overrun x19 -> every hold x19 -> one 500 left $0.55 unknown -> the $1 cap locked."""
    _activate(tmp_path, monkeypatch, 1.0)
    rid = ai_ledger.begin(PROBE, "probe")
    held = float(ai_ledger._state()[rid]["est_usd"])
    ai_ledger.finish(rid, PROBE, {"cost_usd": held * 19, "prompt_tokens": 900, "completion_tokens": 250})
    r1 = ai_ledger.begin(CHAT, "chat")
    ai_ledger.failed(r1, 500)                          # a 5xx stays UNKNOWN (it may have been billed), at the plain hold
    s = ai_ledger.summary()
    worst = float(ai_ledger.worst_case_request(CHAT["model"], CHAT["messages"], CHAT["max_tokens"]))
    assert s["unknown_usd"] == pytest.approx(worst, rel=1e-6) and s["unknown_usd"] < 0.05, s
    r2 = ai_ledger.begin(CHAT, "chat")                 # the next turn still reserves under the $1 cap
    assert r2


def test_real_overruns_still_tighten(ledger, tmp_path, monkeypatch):
    _activate(tmp_path, monkeypatch, 1.0)
    rid = ai_ledger.begin(CHAT, "chat")
    held = float(ai_ledger._state()[rid]["est_usd"])
    ai_ledger.finish(rid, CHAT, {"cost_usd": held * 2, "prompt_tokens": 10, "completion_tokens": 10})
    ov = ai_ledger.overrun_state()
    assert ov["count"] == 1 and ov["ratio"] == pytest.approx(2.0, rel=1e-3) and ov["last"]["purpose"] == "chat"
