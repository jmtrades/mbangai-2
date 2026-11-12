"""scripts/ai_activate.py: writes a $5-capped activation bound to the ledger on disk; never spends or calls a provider."""
import importlib.util, json
from pathlib import Path

import pytest
from operator_ai import ai_ledger as L, config

ROOT = Path(__file__).resolve().parents[1]


def _script():
    spec = importlib.util.spec_from_file_location("ai_activate", ROOT / "scripts" / "ai_activate.py")
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m


def test_activation_is_capped_and_bound(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    for k in ("OPERATOR_AI_LEDGER_ACTIVATION", "OPERATOR_AI_PRICING_FILE", "OPERATOR_AI_CANDIDATE_COMMIT"): monkeypatch.delenv(k, raising=False)
    s = _script()
    with pytest.raises(SystemExit): s.main(["--approver", "TEST", "--price-verified-by", "TEST", "--candidate", "t"])   # no ledger yet
    lid = L.init_ledger()["ledger_id"]
    with pytest.raises(SystemExit): s.main(["--approver", "TEST", "--price-verified-by", "TEST", "--cap", "6", "--candidate", "t"])
    with pytest.raises(SystemExit): s.main(["--approver", "TEST", "--price-verified-by", "TEST", "--candidate", "t", "--expect-ledger", "ldg-other"])
    assert s.main(["--approver", "TEST", "--price-verified-by", "TEST", "--candidate", "t", "--expect-ledger", lid]) == 0
    rec = json.loads((tmp_path / "ai_activation" / "activation.json").read_text())
    assert rec["cap_usd"] == 5.0 and rec["ledger_id"] == lid and all(a["max_total_usd"] <= 5.0 and a["purpose"] != "*" for a in rec["approvals"])
    try:
        assert L.activation()["state"] == "ACTIVE" and L.summary()["cap_usd"] == 5.0
    finally:
        import os
        for k in ("OPERATOR_AI_LEDGER_ACTIVATION", "OPERATOR_AI_PRICING_FILE", "OPERATOR_AI_CANDIDATE_COMMIT"): os.environ.pop(k, None)


def test_backup_model_is_approved_under_the_same_cap(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    s = _script(); L.init_ledger()
    try:
        assert s.main(["--approver", "TEST", "--price-verified-by", "TEST", "--candidate", "t", "--backup-model", "grok-4"]) == 0
        rec = json.loads((tmp_path / "ai_activation" / "activation.json").read_text())
        assert {a["model"] for a in rec["approvals"]} == {config.LLM_MODEL, "grok-4"} and rec["cap_usd"] == 5.0
        assert L.activation()["state"] == "ACTIVE" and L.pricing_verified("grok-4")
    finally:
        import os
        for k in ("OPERATOR_AI_LEDGER_ACTIVATION", "OPERATOR_AI_PRICING_FILE", "OPERATOR_AI_CANDIDATE_COMMIT"): os.environ.pop(k, None)
