"""CONTROLLED TEST FIXTURE for the mandatory spend gate (Package 42). Not a test module (leading underscore).

Builds, inside a pytest tmp_path only:
  * a fresh data dir with an initialised spend ledger (never the real data/ dir, never the real ledger or its identity);
  * a COPY of operator_ai/ai_pricing.json in which the chosen entries are marked verified by "TEST FIXTURE" (this is NOT a
    real price verification; the real table stays unverified) plus a FAKE provider/model ("fake-test" / "fake-model-DEMO")
    used by the multiprocess tests;
  * an activation record bound to that ledger id, that pricing table's version + sha256, a fake candidate commit and
    approvals for the purposes under test.
Every key used with it is a fake test value. Nothing here reaches a network.
"""
import json
import time
from pathlib import Path

from operator_ai import ai_ledger as L
from operator_ai import config

FAKE_KEY = "test-key-not-real-DEMO"
CANDIDATE = "cand-test-DEMO"
FAKE_PROVIDER, FAKE_MODEL = "fake-test", "fake-model-DEMO"
TEST_VERIFICATION = {"verified": True, "verified_by": "TEST FIXTURE (not a real price verification)",
                     "verified_at": "2026-11-08", "source": "tests/_spend_fixture.py (controlled fake)"}


def default_approvals(model=None):
    m = model or config.LLM_MODEL
    aps = [{"id": f"apr-{p}", "tenant": "*", "member": "*", "purpose": p, "provider": "xai", "model": m,
            "max_cost_usd": 5.0, "max_total_usd": 40.0} for p in ("chat", "stream", "vision", "probe", "eval-*", "smoke-*")]
    aps += [{"id": "apr-image", "tenant": "*", "member": "*", "purpose": "image*", "provider": "xai", "model": "grok-imagine-image",
             "max_cost_usd": 1.0, "max_total_usd": 5.0},
            {"id": "apr-fake", "tenant": "t1", "member": "m1", "purpose": "conc", "provider": FAKE_PROVIDER, "model": FAKE_MODEL,
             "max_cost_usd": 1.0, "max_total_usd": 5.0}]
    # video and Higgsfield jobs: one exact-model approval per priced model (the ledger binds approvals to the exact model)
    try:
        tab = json.loads(L.PRICING_FILE.read_text(encoding="utf-8"))["models"]
    except Exception: tab = {}
    for n, (k, row) in enumerate(sorted(tab.items())):
        if row.get("provider") == "xai" and row.get("unit") == "video_second":
            aps.append({"id": f"fx-video-{n}", "tenant": "*", "member": "*", "purpose": "video", "provider": "xai", "model": k,
                        "max_cost_usd": 2.0, "max_total_usd": 5.0})
        elif row.get("provider") == "higgsfield":
            for kind in ("image", "video"):
                aps.append({"id": f"fx-hf-{kind}-{n}", "tenant": "*", "member": "*", "purpose": kind, "provider": "higgsfield", "model": k,
                            "max_cost_usd": 1.0, "max_total_usd": 5.0})
    return aps


def write_pricing(tmp_path, monkeypatch, verified=None):
    """verified: iterable of model keys to mark verified (None = all); the fake model is always present and verified."""
    tab = json.loads(L.PRICING_FILE.read_text(encoding="utf-8"))
    tab["version"] = tab["version"] + "+TESTFIXTURE"
    for k, row in tab["models"].items():
        if verified is None or k in verified:
            row["verification"] = dict(TEST_VERIFICATION)
            if row.get("unit") != "tokens" and row.get("per_unit") is None:
                row["per_unit"] = 0.01   # fake figure, only in this temp copy
        else:   # 17 Nov: the shipped table now has owner-verified rows (grok-4.20); a test that names its verified set gets ONLY that set
            row["verification"] = {"verified": False, "verified_by": None, "verified_at": None, "source": row.get("verification", {}).get("source")}
    tab["models"][FAKE_MODEL] = {"provider": FAKE_PROVIDER, "unit": "call", "per_unit": 1.0, "verification": dict(TEST_VERIFICATION)}
    p = Path(tmp_path) / "pricing.test.json"
    p.write_text(json.dumps(tab, indent=1), encoding="utf-8")
    monkeypatch.setenv("OPERATOR_AI_PRICING_FILE", str(p))
    return p


def write_activation(tmp_path, monkeypatch, approvals=None, **over):
    rec = {"approver": "Builder (TEST FIXTURE)", "candidate_commit": CANDIDATE, "model": config.LLM_MODEL, "provider": "xai",
           "pricing_version": L.pricing_version(), "pricing_sha256": L.pricing_sha256(), "rubric_id": "rubric-test-v1",
           "cap_usd": 40.0, "ledger_id": L._ledger_id_on_disk(), "approvals": default_approvals() if approvals is None else approvals}
    rec.update(over)
    p = Path(tmp_path) / "activation.test.json"
    p.write_text(json.dumps(rec), encoding="utf-8")
    monkeypatch.setenv("OPERATOR_AI_LEDGER_ACTIVATION", str(p))
    return rec


def setup(tmp_path, monkeypatch, *, verified=None, approvals=None, init=True, activate=True, **over):
    """Fresh temp data dir + verified-in-test pricing + (optionally) an initialised ledger and activation. Returns the data dir."""
    data = Path(tmp_path) / "data"
    data.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(config, "DATA_DIR", data)
    monkeypatch.setenv("OPERATOR_AI_CANDIDATE_COMMIT", CANDIDATE)
    monkeypatch.delenv("OPERATOR_AI_LEDGER", raising=False)
    monkeypatch.delenv("OPERATOR_AI_LEDGER_ACTIVATION", raising=False)
    write_pricing(tmp_path, monkeypatch, verified)
    if init:
        L.init_ledger()
    if init and activate:
        write_activation(tmp_path, monkeypatch, approvals, **over)
    return data


def verified_supplier(monkeypatch):
    from operator_ai import llm
    monkeypatch.setattr(llm, "_load_key", lambda *a, **k: FAKE_KEY)
    monkeypatch.setattr(llm, "KEY_SOURCE", "env")
    llm._ST.update(last_ok=time.time(), last_err_at=None)


def llm_reachable(monkeypatch):
    """The LLM looks reachable (fake key, not disabled, budget gate open); the caller monkeypatches httpx itself."""
    from operator_ai import llm
    monkeypatch.setattr(config, "DISABLE_LLM", False)
    monkeypatch.setattr(llm, "budget_zero", lambda: False)
    monkeypatch.setattr(llm, "_meter_over", lambda: False)
    monkeypatch.setattr(llm, "_load_key", lambda *a, **k: FAKE_KEY)
    monkeypatch.setattr(llm, "KEY_SOURCE", "env")
    monkeypatch.delenv("OPERATOR_LLM_STUB", raising=False)
    monkeypatch.delenv("OPERATOR_LLM_CACHE", raising=False)
    monkeypatch.setattr(llm, "_ST", {"last_ok": None, "last_err": None, "last_err_at": None, "kind": None, "fails": 0})


def ops(data_dir):
    return [json.loads(x)["op"] for x in (Path(data_dir) / "ai_ledger" / "ledger.jsonl").read_text(encoding="utf-8").splitlines()]
