"""Launch package G: the readiness check is read-only, owner-only, reports the open items, and is NOT READY while any legal
placeholder remains. It never reports a gated switch as flipped."""
import os
import pytest
from operator_ai import launch_readiness as LR, legal


def test_not_ready_while_legal_placeholders_remain(monkeypatch):
    for k in ("OPERATOR_LEGAL_ENTITY", "OPERATOR_LEGAL_ADDRESS", "OPERATOR_PUBLIC_URL", "OPERATOR_ENV", "OPERATOR_CREDITS_STRIPE_LIVE"): monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(legal, "_env", lambda k, d="": os.environ.get(k, d))
    r = LR.report()
    assert r["ready"] is False and r["flipped"] is False
    keys = {i["key"]: i for i in r["items"]}
    assert not keys["legal_details"]["ok"] and "OPERATOR_LEGAL_ENTITY" in keys["legal_details"]["detail"] and "OPERATOR_LEGAL_ADDRESS" in keys["legal_details"]["detail"]
    assert not keys["legal_reviewed"]["ok"] and keys["stripe_account"]["detail"].startswith("unknown")
    assert r["gated_names"]["OPERATOR_ENV"] == "not production" and r["gated_names"]["OPERATOR_CREDITS_STRIPE_LIVE"] == "unset"
    assert "Legal entity, address and public https URL set" in r["blockers"]


def test_everything_signed_off_and_set_can_be_ready(monkeypatch):
    monkeypatch.setattr(legal, "readiness", lambda: {"ready": True, "missing_env": [], "solicitor_reviewed": True, "optional_missing": []})
    monkeypatch.setattr(LR, "_setting", lambda n: 1)
    from operator_ai import ai_ledger
    monkeypatch.setattr(ai_ledger, "budget_status", lambda: {"state": "ACTIVE", "cap_usd": 40.0})
    monkeypatch.setattr(LR, "_latest_backup", lambda: ("b.tgz", 2.0))
    monkeypatch.setattr(LR, "_open_errors", lambda: ([], ["E-008"]))
    monkeypatch.setattr(LR, "_e2e", lambda: {"all_green": True, "passed": 16})
    r = LR.report(); assert r["ready"], r["blockers"]


def test_values_never_appear(monkeypatch):
    monkeypatch.setenv("OPERATOR_SENTRY_DSN", "https://secretvalue123@o1.ingest.example/1")
    import json
    assert "secretvalue123" not in json.dumps(LR.report())


def test_route_is_owner_only():
    from tests.test_parity_v3 import client
    assert client("owner").get("/api/owner/launch/readiness").status_code == 200
    assert client(None).get("/api/owner/launch/readiness").status_code in (401, 403)


def test_script_exits_nonzero_when_not_ready(capsys):
    import importlib.util
    from pathlib import Path
    spec = importlib.util.spec_from_file_location("pr", Path(__file__).resolve().parents[1] / "scripts" / "prod_readiness.py")
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    assert m.main([]) == 1 and "NOT READY" in capsys.readouterr().out
