"""Harness self-tests (no operator_ai needed): ledger pricing, the shared $75 hard stop, the llm hook for trees without
operator_ai/eval_spend.py, resume, and the report gate. Run:  $CAPPED $PY -m pytest -q evals/test_harness.py"""
import json, os, sys, types, pytest

@pytest.fixture
def led(tmp_path, monkeypatch):
    p = tmp_path / "spend.jsonl"
    monkeypatch.setenv("OPERATOR_EVAL_SPEND_LEDGER", str(p)); monkeypatch.setenv("OPERATOR_EVAL_SPEND_CAP_USD", "0.01")
    monkeypatch.setenv("OPERATOR_EVAL_LANE", "selftest"); monkeypatch.delenv("OPERATOR_LLM_STUB", raising=False)
    return p

def test_pricing():
    from evals import ledger
    u = {"prompt_tokens": 100_000, "completion_tokens": 100_000, "prompt_tokens_details": {"cached_tokens": 50_000}}
    assert abs(ledger.usd(u, "grok-4.20-0309-non-reasoning") - (0.05 * 1.25 + 0.05 * 0.20 + 0.25)) < 1e-9
    assert abs(ledger.usd({"prompt_tokens": 200_000}, "x") - 0.5) < 1e-9
    assert ledger.usd({"cost_in_usd_ticks": 25_000_000}, "x") == 0.0025

def test_cap_shared_across_lanes(led):
    from evals import spend
    led.write_text(json.dumps({"lane": "other-lane", "usd": 0.006}) + "\n")
    spend.check()
    spend.record({"prompt_tokens": 1600, "completion_tokens": 800}, "grok-4.20-0309-non-reasoning")   # +$0.004 -> $0.010
    with pytest.raises(spend.CapReached): spend.check()
    assert spend.summary()["by_lane"] == {"other-lane": 0.006, "selftest": 0.004}

def _fake_llm():
    m = types.SimpleNamespace(calls=[], config=types.SimpleNamespace(LLM_MODEL="grok-4.20-0309-non-reasoning"))
    class LLMError(RuntimeError): pass
    m.LLMError = LLMError; m._stub_on = lambda: False
    m._add_usage = lambda u: None
    def chat(system, user, **k):
        m.calls.append(user); m._add_usage({"prompt_tokens": 2000, "completion_tokens": 1000}); return {"answer": "ok"}, 0.0
    m.chat = chat
    return m

def test_hook_records_and_hard_stops(led):
    from evals import spend
    m = _fake_llm()
    assert spend.install(m) == "hook"
    m.chat("s", "first")                              # $0.005
    assert len(led.read_text().splitlines()) == 1
    m.chat("s", "second")                             # $0.010 -> at cap
    with pytest.raises(m.LLMError, match="cap reached"): m.chat("s", "third")
    assert m.calls == ["first", "second"]             # the third call never reached the provider
    assert spend.install(m) == "hook" and len(led.read_text().splitlines()) == 2   # idempotent, no double wrap

def test_native_mode_detected():
    from evals import spend
    assert spend.install(types.SimpleNamespace(_eval_gate=lambda: None)) == "native"

def test_runner_resume_and_gate(tmp_path, monkeypatch):
    from evals import core
    mod = types.SimpleNamespace(scenarios=lambda n, seed: [{"id": f"x{i}"} for i in range(n)],
                                run_one=lambda s: {"checks": {"ok": s["id"] != "x3"}}, GATE={"ok_100": (["ok"], 1.0)})
    out = str(tmp_path / "r.jsonl")
    core.run(mod, out, 5, limit=2); assert len(open(out).read().splitlines()) == 2
    core.run(mod, out, 5); assert len(open(out).read().splitlines()) == 5        # resumed, no duplicates
    rep = core.report(out, mod.GATE)
    assert rep["n"] == 5 and "FAIL" in core.md(rep, "selftest")
