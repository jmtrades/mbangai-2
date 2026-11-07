"""Package 42: authoritative paid-evaluation ledger (operator_ai/ai_ledger.py) and its llm.py gate.
Everything here is offline: the key is a FAKE test value, httpx is monkeypatched, no provider is reached."""
import importlib
import json
import os
import time

import pytest

from operator_ai import ai_ledger as L
from operator_ai import config, llm


FAKE_KEY = "test-key-not-real-DEMO"


@pytest.fixture
def fresh(tmp_path, monkeypatch):
    """Each test gets its own data dir (so its own single ledger) and no activation file."""
    monkeypatch.setattr(config, "DATA_DIR", tmp_path / "data")
    monkeypatch.delenv("OPERATOR_AI_LEDGER_ACTIVATION", raising=False)
    monkeypatch.delenv("OPERATOR_AI_LEDGER", raising=False)
    monkeypatch.setenv("OPERATOR_AI_CANDIDATE_COMMIT", "cand-abc123")
    monkeypatch.setattr(llm, "_ST", {"last_ok": None, "last_err": None, "last_err_at": None, "kind": None, "fails": 0})
    return tmp_path


def _activate(tmp_path, monkeypatch, **over):
    rec = {"approver": "Builder (test fixture)", "candidate_commit": "cand-abc123", "model": config.LLM_MODEL, "provider": "xai",
           "pricing_version": L.pricing_version(), "rubric_id": "rubric-eval-v1", "cap_usd": 40.0}
    rec.update(over)
    p = tmp_path / "activation.json"
    p.write_text(json.dumps(rec), encoding="utf-8")
    monkeypatch.setenv("OPERATOR_AI_LEDGER_ACTIVATION", str(p))
    return rec


def _verified_supplier(monkeypatch):
    monkeypatch.setattr(llm, "_load_key", lambda *a, **k: FAKE_KEY)
    monkeypatch.setattr(llm, "KEY_SOURCE", "env")
    llm._ST.update(last_ok=time.time(), last_err_at=None)


# ---------------------------------------------------------------- identity
def test_identity_persists_across_reload_and_second_ledger_cannot_be_created(fresh):
    a = L.identity()
    assert a["ledger_id"].startswith("ldg-") and (fresh / "data" / "ai_ledger" / "ledger_id.json").exists()
    assert L.identity()["ledger_id"] == a["ledger_id"]
    mod = importlib.reload(L)
    assert mod.identity()["ledger_id"] == a["ledger_id"], "identity must survive a module reload (read from disk, not memory)"
    with pytest.raises(L.LedgerExists):
        L.init_ledger()
    # an alternate identity file pointing at another ledger is rejected rather than adopted
    idp = fresh / "data" / "ai_ledger" / "ledger_id.json"
    idp.write_text(json.dumps({"ledger_id": "ldg-someone-else", "created": "x", "h": "0" * 64}), encoding="utf-8")
    with pytest.raises(L.LedgerHeld):
        L.identity()
    assert not L.verify()["ok"]


def test_no_reset_topup_or_delete_api_exists():
    banned = ("reset", "topup", "top_up", "delete", "clear", "truncate", "wipe", "rewind", "rollback")
    names = [n for n in dir(L) if not n.startswith("__")]
    offenders = [n for n in names if any(b in n.lower() for b in banned)]
    assert offenders == [], offenders
    assert set(L.ENTRY_OPS) == {"identity", "reserve", "commit", "release", "unknown", "reconcile", "hold", "note"}


# ---------------------------------------------------------------- activation / HELD
def test_held_when_no_activation_and_nothing_can_be_reserved(fresh, monkeypatch):
    _verified_supplier(monkeypatch)
    act = L.activation()
    assert act["state"] == "HELD" and act["reasons"]
    assert L.allowed(0.01) is False
    with pytest.raises(L.LedgerHeld):
        L.reserve("eval", 0.01, {})
    s = L.summary()
    assert s["activation"] == "HELD" and s["reserved_usd"] == 0 and s["remaining_usd"] == 40.0


def test_mismatched_candidate_model_pricing_rubric_is_held_with_mismatch_list(fresh, monkeypatch):
    _verified_supplier(monkeypatch)
    _activate(fresh, monkeypatch, candidate_commit="cand-OTHER", model="some-unpriced-model", pricing_version="stale-v0")
    act = L.activation()
    assert act["state"] == "HELD"
    joined = "\n".join(act["reasons"])
    assert "candidate_commit" in joined and "model" in joined and "pricing_version" in joined
    assert L.allowed(0.01) is False
    # verify_requirements is the caller-side check: rubric mismatch shows up by name
    mm = L.verify_requirements("cand-abc123", config.LLM_MODEL, "xai", L.pricing_version(), "rubric-eval-v1")
    assert any(m.startswith("candidate_commit") for m in mm) and any(m.startswith("model") for m in mm) and any(m.startswith("pricing_version") for m in mm)
    _activate(fresh, monkeypatch)   # fully matching record
    assert L.activation()["state"] == "ACTIVE"
    assert L.verify_requirements("cand-abc123", config.LLM_MODEL, "xai", L.pricing_version(), "rubric-eval-v1") == []
    assert L.verify_requirements("cand-abc123", config.LLM_MODEL, "xai", L.pricing_version(), "rubric-OTHER") == [
        f"rubric_id: activation='rubric-eval-v1' actual='rubric-OTHER'"]


def test_activation_cap_above_40_or_unknown_model_is_held(fresh, monkeypatch):
    _verified_supplier(monkeypatch)
    _activate(fresh, monkeypatch, cap_usd=55.0)
    assert L.activation()["state"] == "HELD" and any("cap_usd" in r for r in L.activation()["reasons"])
    _activate(fresh, monkeypatch)
    monkeypatch.setattr(config, "LLM_MODEL", "grok-unlisted-model")
    assert L.estimate("grok-unlisted-model", 1000, 1000) is None
    assert L.activation()["state"] == "HELD" and any("pricing table" in r for r in L.activation()["reasons"])


def test_unverified_supplier_fails_closed_even_when_active(fresh, monkeypatch):
    _activate(fresh, monkeypatch)
    monkeypatch.setattr(llm, "_load_key", lambda *a, **k: FAKE_KEY)
    llm._ST.update(last_ok=None, last_err_at=None)
    assert L.supplier()["verified"] is False and L.supplier()["fingerprint"] and FAKE_KEY not in json.dumps(L.supplier())
    assert L.allowed(0.01) is False
    with pytest.raises(L.LedgerHeld, match="supplier"):
        L.reserve("eval", 0.01)
    # a failure newer than the last success un-verifies again
    llm._ST.update(last_ok=time.time() - 10, last_err_at=time.time())
    assert L.supplier()["verified"] is False
    llm._ST.update(last_ok=time.time() + 1)
    assert L.supplier()["verified"] is True and L.allowed(0.01) is True


# ---------------------------------------------------------------- caps
def test_total_40_includes_smoke_15_and_outstanding_reservations_count(fresh, monkeypatch):
    _verified_supplier(monkeypatch); _activate(fresh, monkeypatch)
    assert L.TOTAL_CAP_USD == 40.0 and L.SMOKE_CAP_USD == 15.0 and L.summary()["smoke_included_in_total"] is True
    r1 = L.reserve("smoke-run-1", 15.0, {"note": "whole smoke slice"})
    with pytest.raises(L.LedgerOverCap, match="smoke cap"):
        L.reserve("smoke-run-2", 0.01)
    r2 = L.reserve("eval-main", 25.0)                     # 15 + 25 = 40: exactly the ceiling
    assert L.summary()["remaining_usd"] == 0.0
    with pytest.raises(L.LedgerOverCap, match="over cap"):
        L.reserve("eval-extra", 0.01)                     # outstanding reservations already fill the cap
    assert L.allowed(0.01) is False
    L.commit(r1, 9.5, {"prompt_tokens": 1000, "completion_tokens": 500})
    assert L.summary()["committed_usd"] == 9.5 and L.summary()["remaining_usd"] == 5.5
    L.release(r2, "never sent (test)")
    s = L.summary()
    assert s["reserved_usd"] == 0 and s["remaining_usd"] == 30.5 and s["smoke_used_usd"] == 9.5
    # the smoke slice came out of the same 40, not on top of it
    with pytest.raises(L.LedgerOverCap):
        L.reserve("eval-big", 30.51)
    assert L.reserve("eval-fits", 30.5)


def test_unknown_outcome_stays_counted_until_human_reconciles_with_evidence(fresh, monkeypatch):
    _verified_supplier(monkeypatch); _activate(fresh, monkeypatch)
    rid = L.reserve("eval-1", 5.0)
    L.unknown(rid, "ReadTimeout after request was sent")
    s = L.summary()
    assert s["unknown_usd"] == 5.0 and s["reserved_usd"] == 0 and s["remaining_usd"] == 35.0 and rid in s["unknown"]
    with pytest.raises(L.LedgerError):
        L.release(rid, "oops")                            # an unknown can never be released
    with pytest.raises(L.LedgerError):
        L.commit(rid, 1.0)
    with pytest.raises(L.LedgerError, match="evidence"):
        L.reconcile(rid, 3.2, "")
    L.reconcile(rid, 3.2, "xAI console usage export 2026-11-07, line 3 (test evidence)")
    s = L.summary()
    assert s["unknown_usd"] == 0 and s["committed_usd"] == 3.2 and s["remaining_usd"] == 36.8 and s["unknown"] == []
    with pytest.raises(L.LedgerError):
        L.reconcile(rid, 1.0, "second reconcile must not be possible")


# ---------------------------------------------------------------- append-only in practice
def test_rewriting_a_line_breaks_the_chain_and_blocks_further_writes(fresh, monkeypatch):
    _verified_supplier(monkeypatch); _activate(fresh, monkeypatch)
    rid = L.reserve("eval-1", 2.0); L.commit(rid, 1.0)
    assert L.verify()["ok"] and L.verify()["entries"] == 3
    p = fresh / "data" / "ai_ledger" / "ledger.jsonl"
    lines = p.read_text(encoding="utf-8").splitlines()
    e = json.loads(lines[2]); e["actual_usd"] = 0.0          # "make it cheaper" after the fact
    lines[2] = json.dumps(e, sort_keys=True, separators=(",", ":"))
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    v = L.verify()
    assert v["ok"] is False and v["broken_at"] == 3 and "rewritten" in v["reason"]
    assert L.allowed(0.01) is False
    with pytest.raises(L.LedgerHeld, match="broken"):
        L.note("anything")
    with pytest.raises(L.LedgerHeld):
        L.reserve("eval-2", 0.01)
    # deleting a line (seq gap) is caught too
    p.write_text("\n".join(lines[:1] + lines[2:]) + "\n", encoding="utf-8")
    assert L.verify()["ok"] is False


def test_ledger_never_stores_the_key(fresh, monkeypatch):
    _verified_supplier(monkeypatch); _activate(fresh, monkeypatch)
    rid = L.reserve("eval", 0.5, {"api_key": FAKE_KEY, "Authorization": "Bearer " + FAKE_KEY, "model": "m"})
    L.commit(rid, 0.1, {"token": FAKE_KEY, "prompt_tokens": 10})
    L.note("note mentioning nothing secret")
    raw = (fresh / "data" / "ai_ledger" / "ledger.jsonl").read_text(encoding="utf-8")
    assert FAKE_KEY not in raw and "api_key" not in raw and "Authorization" not in raw


# ---------------------------------------------------------------- pricing
def test_estimate_uses_pricing_table_and_unknown_model_is_none():
    pr = L.pricing()
    assert pr["version"] and config.LLM_MODEL in pr["models"], "the configured model must be priceable"
    row = pr["models"][config.LLM_MODEL]
    assert L.estimate(config.LLM_MODEL, 1000, 1000) == round(row["prompt"] + row["completion"], 6)
    assert L.estimate("no-such-model", 1000, 1000) is None
    assert L.cost_from_usage(config.LLM_MODEL, {"cost": 0.0123}) == 0.0123
    assert L.estimate_request(config.LLM_MODEL, [{"content": "x" * 4000}], 100) > 0


# ---------------------------------------------------------------- llm.py gate
@pytest.fixture
def llm_live(monkeypatch):
    """LLM looks reachable (fake key, not disabled, budget on) but every HTTP call is intercepted."""
    monkeypatch.setattr(config, "DISABLE_LLM", False)
    monkeypatch.setattr(llm, "budget_zero", lambda: False)
    monkeypatch.setattr(llm, "_meter_over", lambda: False)
    monkeypatch.setattr(llm, "_load_key", lambda *a, **k: FAKE_KEY)
    monkeypatch.setattr(llm, "KEY_SOURCE", "env")
    monkeypatch.delenv("OPERATOR_LLM_STUB", raising=False)
    monkeypatch.delenv("OPERATOR_LLM_CACHE", raising=False)


def test_chat_with_enforce_on_and_held_raises_before_any_network_call(fresh, monkeypatch, llm_live):
    monkeypatch.setenv("OPERATOR_AI_LEDGER", "1")
    def forbidden(*a, **k): pytest.fail("httpx.post was called while the ledger is HELD")
    monkeypatch.setattr(llm.httpx, "post", forbidden)
    monkeypatch.setattr(llm.httpx, "stream", forbidden)
    with pytest.raises(llm.LLMError, match="HELD"):
        llm.chat("sys", "hello")
    with pytest.raises(llm.LLMError, match="HELD"):
        list(llm.stream("sys", "hello"))
    st = llm.status(probe=False)
    assert st["ledger"]["state"] == "HELD" and st["ledger"]["remaining_usd"] == 40.0
    assert FAKE_KEY not in json.dumps(st)
    # nothing was reserved
    assert L.summary()["reserved_usd"] == 0


def test_chat_with_enforce_on_and_active_reserves_then_commits_actual_usage(fresh, monkeypatch, llm_live):
    monkeypatch.setenv("OPERATOR_AI_LEDGER", "1")
    _activate(fresh, monkeypatch); llm._ST.update(last_ok=time.time(), last_err_at=None)
    class R:
        status_code = 200; text = ""
        def json(self): return {"usage": {"prompt_tokens": 1000, "completion_tokens": 1000}, "choices": [{"message": {"content": "ok (fake)"}}]}
    calls = []
    monkeypatch.setattr(llm.httpx, "post", lambda *a, **k: (calls.append(1), R())[1])
    text, _ = llm.chat("sys", "hello", max_tokens=100)
    assert text == "ok (fake)" and calls == [1]
    s = L.summary()
    row = L.pricing()["models"][config.LLM_MODEL]
    assert s["committed_usd"] == round(row["prompt"] + row["completion"], 6) and s["reserved_usd"] == 0 and s["open"] == []
    ops = [json.loads(l)["op"] for l in (fresh / "data" / "ai_ledger" / "ledger.jsonl").read_text().splitlines()]
    assert ops == ["identity", "reserve", "commit"]


def test_chat_exception_after_send_marks_unknown_never_release(fresh, monkeypatch, llm_live):
    monkeypatch.setenv("OPERATOR_AI_LEDGER", "1")
    _activate(fresh, monkeypatch); llm._ST.update(last_ok=time.time(), last_err_at=None)
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    def boom(*a, **k): raise llm.httpx.ReadTimeout("timed out after send")
    monkeypatch.setattr(llm.httpx, "post", boom)
    with pytest.raises(llm.LLMError):
        llm.chat("sys", "hello", max_tokens=100)
    s = L.summary()
    assert s["unknown_usd"] > 0 and s["reserved_usd"] == 0 and len(s["unknown"]) == 2   # one per attempt, both kept
    ops = [json.loads(l)["op"] for l in (fresh / "data" / "ai_ledger" / "ledger.jsonl").read_text().splitlines()]
    assert "release" not in ops and ops.count("unknown") == 2
    # the failure un-verified the supplier: the next call is refused BEFORE send, with no new entry
    with pytest.raises(llm.LLMError, match="supplier unverified"):
        llm.chat("sys", "hello", max_tokens=100)
    assert len((fresh / "data" / "ai_ledger" / "ledger.jsonl").read_text().splitlines()) == len(ops)
    # a 402 rejection (after the supplier is verified again), by contrast, was never billed and is released
    llm._ST.update(last_ok=time.time() + 1)
    class R402:
        status_code = 402; text = "credits"
        def json(self): return {}
    monkeypatch.setattr(llm.httpx, "post", lambda *a, **k: R402())
    with pytest.raises(llm.LLMError):
        llm.chat("sys", "hello", max_tokens=100)
    ops = [json.loads(l)["op"] for l in (fresh / "data" / "ai_ledger" / "ledger.jsonl").read_text().splitlines()]
    assert ops[-1] == "release"


def test_enforce_off_changes_nothing_and_writes_no_ledger(fresh, monkeypatch, llm_live):
    assert L.enforce() is False
    class R:
        status_code = 200; text = ""
        def json(self): return {"usage": {"prompt_tokens": 10, "completion_tokens": 5}, "choices": [{"message": {"content": "ok (fake)"}}]}
    monkeypatch.setattr(llm.httpx, "post", lambda *a, **k: R())
    assert llm.chat("sys", "hello")[0] == "ok (fake)"
    assert not (fresh / "data" / "ai_ledger").exists()
    assert "ledger" not in llm.status(probe=False)
