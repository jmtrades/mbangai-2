"""Package 42: authoritative spend ledger (operator_ai/ai_ledger.py) and its llm.py gate, which is now MANDATORY.
Everything here is offline: the key is a FAKE test value, httpx is monkeypatched, no provider is reached. Ledgers, pricing copies
and activation records live in tmp_path only (tests/_spend_fixture.py), never in the real data dir."""
import importlib
import json
import time

import pytest

from operator_ai import ai_ledger as L
from operator_ai import config, llm
from tests import _spend_fixture as F

FAKE_KEY = F.FAKE_KEY


@pytest.fixture
def fresh(tmp_path, monkeypatch):
    """Own data dir + verified-in-test pricing copy + an initialised ledger, but NO activation record yet."""
    F.setup(tmp_path, monkeypatch, activate=False)
    monkeypatch.setattr(llm, "_ST", {"last_ok": None, "last_err": None, "last_err_at": None, "kind": None, "fails": 0})
    return tmp_path


def _activate(tmp_path, monkeypatch, **over):
    return F.write_activation(tmp_path, monkeypatch, **over)


def _verified_supplier(monkeypatch):
    F.verified_supplier(monkeypatch)


def _reserve(purpose, est, meta=None):
    return L.reserve(purpose, est, meta, tenant="owner", member="owner")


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


def test_identity_is_never_created_implicitly(tmp_path, monkeypatch):
    F.setup(tmp_path, monkeypatch, init=False)
    with pytest.raises(L.LedgerHeld, match="not set up") as ei:
        L.identity()
    assert ei.value.code == "ledger_missing"
    assert L.summary()["health"] == "ledger_missing"
    assert not (tmp_path / "data" / "ai_ledger").exists(), "reading status must never create a ledger"


def test_no_reset_topup_or_delete_api_exists():
    banned = ("reset", "topup", "top_up", "delete", "clear", "truncate", "wipe", "rewind", "rollback")
    names = [n for n in dir(L) if not n.startswith("__")] + [n for n in dir(L.Charge) if not n.startswith("__")]
    offenders = [n for n in names if any(b in n.lower() for b in banned)]
    assert offenders == [], offenders
    assert set(L.ENTRY_OPS) == {"identity", "reserve", "commit", "release", "unknown", "reconcile", "hold", "note"}


# ---------------------------------------------------------------- activation / HELD
def test_held_when_no_activation_and_nothing_can_be_reserved(fresh, monkeypatch):
    _verified_supplier(monkeypatch)
    act = L.activation()
    assert act["state"] == "HELD" and act["reasons"]
    assert L.allowed(0.01, "chat", tenant="owner", member="owner") is False
    with pytest.raises(L.LedgerHeld) as ei:
        _reserve("chat", 0.01)
    assert ei.value.code == "not_activated"
    s = L.summary()
    assert s["activation"] == "HELD" and s["reserved_usd"] == 0 and s["remaining_usd"] == 40.0


def test_mismatched_candidate_model_pricing_rubric_is_held_with_mismatch_list(fresh, monkeypatch):
    _verified_supplier(monkeypatch)
    _activate(fresh, monkeypatch, candidate_commit="cand-OTHER", model="some-unpriced-model", pricing_version="stale-v0")
    act = L.activation()
    assert act["state"] == "HELD"
    joined = "\n".join(act["reasons"])
    assert "candidate_commit" in joined and "model" in joined and "pricing_version" in joined
    assert L.allowed(0.01, "chat", tenant="owner", member="owner") is False
    mm = L.verify_requirements(F.CANDIDATE, config.LLM_MODEL, "xai", L.pricing_version(), "rubric-test-v1")
    assert any(m.startswith("candidate_commit") for m in mm) and any(m.startswith("model") for m in mm) and any(m.startswith("pricing_version") for m in mm)
    _activate(fresh, monkeypatch)   # fully matching record
    assert L.activation()["state"] == "ACTIVE"
    assert L.verify_requirements(F.CANDIDATE, config.LLM_MODEL, "xai", L.pricing_version(), "rubric-test-v1") == []
    assert L.verify_requirements(F.CANDIDATE, config.LLM_MODEL, "xai", L.pricing_version(), "rubric-OTHER") == [
        "rubric_id: activation='rubric-test-v1' actual='rubric-OTHER'"]


def test_activation_binds_pricing_hash_and_this_ledger(fresh, monkeypatch):
    _activate(fresh, monkeypatch, pricing_sha256="0" * 64)
    assert any("pricing_sha256" in r for r in L.activation()["reasons"])
    _activate(fresh, monkeypatch, ledger_id="ldg-a-different-ledger")
    assert any("ledger_id" in r for r in L.activation()["reasons"])
    _activate(fresh, monkeypatch, approvals=[])
    assert any("no approvals" in r for r in L.activation()["reasons"])
    _activate(fresh, monkeypatch, approvals=[{"id": "a", "tenant": "*", "member": "*", "purpose": "*", "provider": "xai",
                                              "model": "*", "max_cost_usd": 1, "max_total_usd": 2}])
    assert any("must be named" in r for r in L.activation()["reasons"])
    _activate(fresh, monkeypatch)
    assert L.activation()["state"] == "ACTIVE"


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
    assert L.allowed(0.01, "chat", tenant="owner", member="owner") is False
    with pytest.raises(L.LedgerHeld, match="supplier"):
        _reserve("chat", 0.01)
    assert L.allowed(0.01, "probe", tenant="owner", member="owner") is True, "the probe is how a supplier becomes verified"
    llm._ST.update(last_ok=time.time() - 10, last_err_at=time.time())
    assert L.supplier()["verified"] is False
    llm._ST.update(last_ok=time.time() + 1)
    assert L.supplier()["verified"] is True and L.allowed(0.01, "chat", tenant="owner", member="owner") is True


# ---------------------------------------------------------------- caps
def test_total_40_includes_smoke_15_and_outstanding_reservations_count(fresh, monkeypatch):
    _verified_supplier(monkeypatch)
    _activate(fresh, monkeypatch, approvals=[
        {"id": "apr-smoke", "tenant": "*", "member": "*", "purpose": "smoke-*", "provider": "xai", "model": config.LLM_MODEL, "max_cost_usd": 40, "max_total_usd": 40},
        {"id": "apr-eval", "tenant": "*", "member": "*", "purpose": "eval-*", "provider": "xai", "model": config.LLM_MODEL, "max_cost_usd": 40, "max_total_usd": 40}])
    assert L.TOTAL_CAP_USD == 40.0 and L.SMOKE_CAP_USD == 15.0 and L.summary()["smoke_included_in_total"] is True
    r1 = _reserve("smoke-run-1", 15.0, {"note": "whole smoke slice"})
    with pytest.raises(L.LedgerOverCap, match="smoke cap"):
        _reserve("smoke-run-2", 0.01)
    r2 = _reserve("eval-main", 25.0)                      # 15 + 25 = 40: exactly the ceiling
    assert L.summary()["remaining_usd"] == 0.0
    with pytest.raises(L.LedgerOverCap, match="over cap"):
        _reserve("eval-extra", 0.01)                      # outstanding reservations already fill the cap
    L.commit(r1, 9.5, {"prompt_tokens": 1000, "completion_tokens": 500})
    assert L.summary()["committed_usd"] == 9.5 and L.summary()["remaining_usd"] == 5.5
    L.release(r2, "never sent (test)")
    s = L.summary()
    assert s["reserved_usd"] == 0 and s["remaining_usd"] == 30.5 and s["smoke_used_usd"] == 9.5
    with pytest.raises(L.LedgerOverCap):
        _reserve("eval-big", 30.51)                       # the smoke slice came out of the same 40, not on top of it
    assert _reserve("eval-fits", 30.5)


def test_per_call_max_and_approval_total_are_enforced(fresh, monkeypatch):
    _verified_supplier(monkeypatch)
    _activate(fresh, monkeypatch, approvals=[{"id": "apr-c", "tenant": "owner", "member": "*", "purpose": "chat", "provider": "xai",
                                              "model": config.LLM_MODEL, "max_cost_usd": 0.5, "max_total_usd": 1.0}])
    with pytest.raises(L.LedgerOverCap) as ei:
        _reserve("chat", 0.6)
    assert ei.value.code == "over_call_max"
    _reserve("chat", 0.5); _reserve("chat", 0.5)
    with pytest.raises(L.LedgerOverCap) as ei:
        _reserve("chat", 0.01)
    assert ei.value.code == "over_approval" and L.summary()["by_approval_usd"]["apr-c"] == 1.0


def test_unknown_outcome_stays_counted_until_human_reconciles_with_evidence(fresh, monkeypatch):
    _verified_supplier(monkeypatch); _activate(fresh, monkeypatch)
    rid = _reserve("eval-1", 5.0)
    L.unknown(rid, "ReadTimeout after request was sent")
    s = L.summary()
    assert s["unknown_usd"] == 5.0 and s["reserved_usd"] == 0 and s["remaining_usd"] == 35.0 and rid in s["unknown"]
    assert [p["rid"] for p in L.pending_reconciliation()] == [rid]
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
    rid = _reserve("eval-1", 2.0); L.commit(rid, 1.0)
    assert L.verify()["ok"] and L.verify()["entries"] == 3
    p = fresh / "data" / "ai_ledger" / "ledger.jsonl"
    lines = p.read_text(encoding="utf-8").splitlines()
    e = json.loads(lines[2]); e["actual_usd"] = 0.0          # "make it cheaper" after the fact
    lines[2] = json.dumps(e, sort_keys=True, separators=(",", ":"))
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    v = L.verify()
    assert v["ok"] is False and v["broken_at"] == 3 and "rewritten" in v["reason"]
    assert L.allowed(0.01, "chat", tenant="owner", member="owner") is False
    with pytest.raises(L.LedgerHeld, match="broken"):
        L.note("anything")
    with pytest.raises(L.LedgerHeld):
        _reserve("eval-2", 0.01)
    p.write_text("\n".join(lines[:1] + lines[2:]) + "\n", encoding="utf-8")   # deleting a line (seq gap) is caught too
    assert L.verify()["ok"] is False


def test_ledger_never_stores_the_key(fresh, monkeypatch):
    _verified_supplier(monkeypatch); _activate(fresh, monkeypatch)
    rid = _reserve("eval-key", 0.5, {"api_key": FAKE_KEY, "Authorization": "Bearer " + FAKE_KEY, "model": "m"})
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
    assert L.cost_from_usage(config.LLM_MODEL, {}) is None, "a reply without usage cannot be priced (stays UNKNOWN)"
    assert L.estimate_request(config.LLM_MODEL, [{"content": "x" * 4000}], 100) > 0
    assert L.estimate_units("grok-imagine-image", 2) == round(2 * pr["models"]["grok-imagine-image"]["per_unit"], 6)


OWNER_VERIFIED = {"grok-4.20-0309-non-reasoning", "grok-4.20-0309-reasoning"}   # Junior, 17 Nov 2026 (docs.x.ai, checked 16 Nov)
HIGGSFIELD_VERIFIED = {
    "higgsfield:/marketing-studio/image/flare",
    "higgsfield:/marketing-studio/image/sunburst",
    "higgsfield:/kling-video/v3.0/std/text-to-video",
    "higgsfield:/kling-video/v3.0/std/image-to-video",
    "higgsfield:/kling-video/v3.0/4k/text-to-video",
    "higgsfield:/kling-video/v3.0/pro/text-to-video",
    "higgsfield:/kling-video/v3.0/std/text-to-video#presenter",
    "higgsfield:/kling-video/v3.0/std/image-to-video#presenter",
    "higgsfield:/kling-video/v3.0/pro/image-to-video",
    "higgsfield:/kling-video/v3.0/4k/image-to-video",
}

# Independent snapshot. New models or prices require a reviewed change to both files.
HIGGSFIELD_QUOTES_20261221 = {
    "higgsfield:/alibaba/happy-horse/image-to-video": 4.2,
    "higgsfield:/alibaba/happy-horse/reference-to-video": 4.2,
    "higgsfield:/alibaba/happy-horse/text-to-video": 4.2,
    "higgsfield:/alibaba/happy-horse/v1.1/image-to-video": 2.7,
    "higgsfield:/alibaba/happy-horse/v1.1/reference-to-video": 2.7,
    "higgsfield:/alibaba/happy-horse/v1.1/text-to-video": 2.7,
    "higgsfield:/alibaba/happy-wan-prime/image-to-video": 7.965,
    "higgsfield:/alibaba/happy-wan-prime/reference-to-video": 7.965,
    "higgsfield:/alibaba/happy-wan-prime/text-to-video": 7.965,
    "higgsfield:/alibaba/happy-wan/image-to-video": 3.0,
    "higgsfield:/alibaba/happy-wan/reference-to-video": 3.0,
    "higgsfield:/alibaba/happy-wan/text-to-video": 3.0,
    "higgsfield:/alibaba/wan-3.0-prime/image-to-video": 3.15,
    "higgsfield:/alibaba/wan-3.0-prime/reference-to-video": 6.5115,
    "higgsfield:/alibaba/wan-3.0-prime/text-to-video": 3.15,
    "higgsfield:/alibaba/wan-3.0/image-to-video": 2.25,
    "higgsfield:/alibaba/wan-3.0/reference-to-video": 4.5165,
    "higgsfield:/alibaba/wan-3.0/text-to-video": 2.25,
    "higgsfield:/bytedance/seedance-2.0/image-to-video": 13.3605,
    "higgsfield:/bytedance/seedance-2.0/reference-to-video": 16.0035,
    "higgsfield:/bytedance/seedance-2.0/text-to-video": 13.3605,
    "higgsfield:/bytedance/seedance-2.5/image-to-video": 16.578,
    "higgsfield:/bytedance/seedance-2.5/reference-to-video": 18.4635,
    "higgsfield:/bytedance/seedance-2.5/text-to-video": 16.578,
    "higgsfield:/kling-video/o3/first-last-frame": 1.6125,
    "higgsfield:/kling-video/o3/image-reference": 1.6125,
    "higgsfield:/kling-video/v2.6/pro/image-to-video": 1.332,
    "higgsfield:/kling-video/v2.6/pro/text-to-video": 1.332,
    "higgsfield:/kling-video/v3.0-turbo/image-to-video": 1.5735,
    "higgsfield:/kling-video/v3.0-turbo/text-to-video": 1.5735,
    "higgsfield:/kling-video/v4.5-preview/image-to-video": 2.955,
    "higgsfield:/kling-video/v4.5-preview/text-to-video": 2.955,
    "higgsfield:/minimax/hailuo-2.3/standard/image-to-video": 0.336,
    "higgsfield:/recraft/v4.1/pro/text-to-image": 0.21,
    "higgsfield:/recraft/v4.1/utility/pro/text-to-image": 0.21,
    "higgsfield:/wan/v2.6/image-to-video": 1.6935,
    "higgsfield:/wan/v2.6/reference-to-video": 1.129,
    "higgsfield:/wan/v2.7/image-to-video": 1.6875,
    "higgsfield:/wan/v2.7/reference-to-video": 1.125,
    "higgsfield:/wan/v2.7/text-to-video": 1.6875,
    "higgsfield:/z-image/turbo": 0.015
}

def test_shipped_pricing_table_is_unverified_except_the_owner_checked_rows():
    """The real table must not claim verification nobody did: only rows a human checked (named, dated, sourced) are verified."""
    monkeypatch_free = L._pricing_path() == L.PRICING_FILE
    assert monkeypatch_free, "this test must read the shipped table"
    shipped = json.loads(L.PRICING_FILE.read_text(encoding="utf-8"))["models"]
    assert HIGGSFIELD_VERIFIED | set(HIGGSFIELD_QUOTES_20261221) <= set(shipped)
    for k, row in shipped.items():
        v = row["verification"]
        if k in OWNER_VERIFIED:
            assert v["verified"] is True and "Junior" in v["verified_by"] and v["verified_at"] and "docs.x.ai" in v["source"], k
            assert L.price_problem(k) is None, k
        elif k == "grok-voice-transcribe-2.0#rest":
            assert v["verified"] is True and v["verified_at"] == "2026-12-22"
            assert v["source"] == "https://docs.grok.com/developers/pricing"
            assert row["per_unit"] * 3600 == pytest.approx(0.10)
            assert L.price_problem(k, "audio_second") is None
        elif k in HIGGSFIELD_QUOTES_20261221:
            assert v["verified"] is True and v["verified_by"] and v["verified_at"] == "2026-12-21", k
            assert "dash.higgsfield.ai/api/v2/pricing/models" in v["source"], k
            assert row["per_unit"] == HIGGSFIELD_QUOTES_20261221[k], k
            assert L.price_problem(k) is None, k
        elif k in HIGGSFIELD_VERIFIED:
            assert v["verified"] is True and v["verified_by"] and v["verified_at"] == "2026-12-20", k
            assert "dash.higgsfield.ai/api/v2/pricing/models" in v["source"], k
            assert L.price_problem(k) is None, k
        else:
            assert v["verified"] is False and not v["verified_by"], k
            assert L.price_problem(k)[0] == "pricing_unverified", k


# ---------------------------------------------------------------- llm.py gate
@pytest.fixture
def llm_live(monkeypatch):
    F.llm_reachable(monkeypatch)


def test_chat_held_raises_before_any_network_call(fresh, monkeypatch, llm_live):
    def forbidden(*a, **k): pytest.fail("httpx was called while the ledger is HELD")
    monkeypatch.setattr(llm.httpx, "post", forbidden)
    monkeypatch.setattr(llm.httpx, "stream", forbidden)
    with pytest.raises(llm.SpendBlocked, match="AI spend blocked") as ei:
        llm.chat("sys", "hello")
    assert ei.value.code == "not_activated"
    with pytest.raises(llm.SpendBlocked, match="not activated"):
        list(llm.stream("sys", "hello"))
    with pytest.raises(llm.SpendBlocked):
        llm.vision("sys", "what is this", [(b"\x89PNG fake", "image/png")])
    st = llm.status(probe=False)
    assert st["state"] == "spend_blocked" and st["label"].startswith("AI spend blocked:")
    assert st["ledger"]["state"] == "HELD" and st["ledger"]["remaining_usd"] == 40.0
    assert FAKE_KEY not in json.dumps(st)
    assert L.summary()["reserved_usd"] == 0


def test_chat_active_reserves_then_commits_actual_usage(fresh, monkeypatch, llm_live):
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
    assert F.ops(fresh / "data") == ["identity", "reserve", "commit"]
    reserve = json.loads((fresh / "data" / "ai_ledger" / "ledger.jsonl").read_text().splitlines()[1])
    assert reserve["binding"]["approval_id"] == "apr-chat" and reserve["binding"]["model"] == config.LLM_MODEL
    assert reserve["binding"]["tenant"] and reserve["binding"]["member"] and reserve["purpose"] == "chat"


def test_chat_timeout_after_send_is_unknown_and_not_retried(fresh, monkeypatch, llm_live):
    _activate(fresh, monkeypatch); llm._ST.update(last_ok=time.time(), last_err_at=None)
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    calls = []
    def boom(*a, **k): calls.append(1); raise llm.httpx.ReadTimeout("timed out after send")
    monkeypatch.setattr(llm.httpx, "post", boom)
    with pytest.raises(llm.LLMError, match="outcome unknown"):
        llm.chat("sys", "hello", max_tokens=100)
    assert calls == [1], "an unknown outcome must never be blindly retried"
    s = L.summary()
    assert s["unknown_usd"] > 0 and s["reserved_usd"] == 0 and len(s["unknown"]) == 1
    ops = F.ops(fresh / "data")
    assert "release" not in ops and ops.count("unknown") == 1
    # the failure un-verified the supplier. Round on 53d72055, C-1: the next call re-checks the provider itself, once (a 1-token call,
    # reserved like any other; here it times out too, so it is UNKNOWN), and the member's call is still refused BEFORE send...
    with pytest.raises(llm.SpendBlocked, match="supplier unverified"):
        llm.chat("sys", "hello", max_tokens=100)
    ops2 = F.ops(fresh / "data")
    assert ops2 == ops + ["reserve", "unknown"] and len(calls) == 2, (ops2, calls)
    # ...and while the provider stays down, later calls inside the wait are refused with no new entry and no request
    with pytest.raises(llm.SpendBlocked, match="supplier unverified"):
        llm.chat("sys", "hello", max_tokens=100)
    assert F.ops(fresh / "data") == ops2 and len(calls) == 2
    ops = ops2
    # a 402 rejection (after the supplier is verified again), by contrast, was never billed and is released
    llm._ST.update(last_ok=time.time() + 1)
    class R402:
        status_code = 402; text = "credits"
        def json(self): return {}
    monkeypatch.setattr(llm.httpx, "post", lambda *a, **k: R402())
    with pytest.raises(llm.LLMError):
        llm.chat("sys", "hello", max_tokens=100)
    assert F.ops(fresh / "data")[-1] == "release"


def test_connect_error_never_sent_is_released_and_may_retry_once(fresh, monkeypatch, llm_live):
    _activate(fresh, monkeypatch); llm._ST.update(last_ok=time.time(), last_err_at=None)
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    class R:
        status_code = 200; text = ""
        def json(self): return {"usage": {"prompt_tokens": 10, "completion_tokens": 5}, "choices": [{"message": {"content": "ok (fake)"}}]}
    seq = [llm.httpx.ConnectError("refused"), R()]
    def post(*a, **k):
        x = seq.pop(0)
        if isinstance(x, Exception): raise x
        return x
    monkeypatch.setattr(llm.httpx, "post", post)
    assert llm.chat("sys", "hello", max_tokens=50)[0] == "ok (fake)"
    assert F.ops(fresh / "data") == ["identity", "reserve", "release", "reserve", "commit"]


def test_5xx_is_unknown_and_not_retried(fresh, monkeypatch, llm_live):
    _activate(fresh, monkeypatch); llm._ST.update(last_ok=time.time(), last_err_at=None)
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    calls = []
    class R503:
        status_code = 503; text = "busy"
        def json(self): return {}
    monkeypatch.setattr(llm.httpx, "post", lambda *a, **k: (calls.append(1), R503())[1])
    with pytest.raises(llm.LLMError, match="outcome unknown"):
        llm.chat("sys", "hello", max_tokens=50)
    assert calls == [1] and F.ops(fresh / "data")[-1] == "unknown"


def test_no_env_var_still_enforces_and_writes_the_reservation(fresh, monkeypatch, llm_live):
    """Replaces the old 'enforce off changes nothing' test: OPERATOR_AI_LEDGER is gone as a switch. Unset, '0' or '1', the
    same gate runs: HELD -> denied before I/O; ACTIVE -> reserve + commit."""
    class R:
        status_code = 200; text = ""
        def json(self): return {"usage": {"prompt_tokens": 10, "completion_tokens": 5}, "choices": [{"message": {"content": "ok (fake)"}}]}
    calls = []
    monkeypatch.setattr(llm.httpx, "post", lambda *a, **k: (calls.append(1), R())[1])
    for v in (None, "0", "1"):
        if v is None: monkeypatch.delenv("OPERATOR_AI_LEDGER", raising=False)
        else: monkeypatch.setenv("OPERATOR_AI_LEDGER", v)
        assert L.enforce() is True
        with pytest.raises(llm.SpendBlocked):
            llm.chat("sys", "hello")
    assert calls == []
    _activate(fresh, monkeypatch); llm._ST.update(last_ok=time.time(), last_err_at=None)
    monkeypatch.delenv("OPERATOR_AI_LEDGER", raising=False)
    assert llm.chat("sys", "hello")[0] == "ok (fake)" and calls == [1]
    assert F.ops(fresh / "data") == ["identity", "reserve", "commit"]
    assert "ledger" in llm.status(probe=False)
