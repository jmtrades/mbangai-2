"""agentichard: no test/smoke/eval process may write LIVE ad_safety.json, spend_guard state or Meta config
(incident: a hardening3-smoke run unfroze the live kill switch). Live writes come only from the owner screen/CLI, audited."""
import json, os, sys
from pathlib import Path
import pytest
from operator_ai import config, db, live_guard as LG, spend_guard as SG, settings

REAL_LIVE = Path("/workspace/operator-ai/data")

@pytest.fixture
def fake_live(tmp_path, monkeypatch):
    live = tmp_path / "live"; live.mkdir()
    monkeypatch.setenv("OPERATOR_LIVE_DATA_DIRS", str(live))
    monkeypatch.setattr(config, "DATA_DIR", live)
    (live / "ad_safety.json").write_text(json.dumps({"frozen": True, "caps": {}, "tenants": {}}))
    SG._CFG.update(mt=None, v=None)
    yield live
    SG._CFG.update(mt=None, v=None)

def test_this_process_is_detected_as_test():
    assert LG.test_reasons(), "pytest must be detected"

def test_real_live_files_are_live_and_refused_here():
    for f in ("ad_safety.json", "ad_safety_audit.jsonl", "operator.db", "tenants/x/operator.db"):
        assert LG.is_live_path(REAL_LIVE / f)
        assert LG.refuse_reason(REAL_LIVE / f, "x", via="owner_ui", need_owner_via=True)
    assert not LG.is_live_path("/workspace/stage-agentichard/x/ad_safety.json")

def test_unfreeze_refused_and_file_unchanged(fake_live):
    raw = (fake_live / "ad_safety.json").read_bytes()
    for via in (None, "owner_ui", "owner_cli"):
        with pytest.raises(LG.LiveWriteRefused): SG.set_config("hardening3-smoke", via=via, frozen_all=False)
    assert (fake_live / "ad_safety.json").read_bytes() == raw and SG.frozen()
    assert not (fake_live / "ad_safety_audit.jsonl").exists()   # no audit appended to live from a test either

def test_spend_guard_db_and_meta_settings_refused_on_live_db(fake_live):
    tok = db.bind(fake_live / "operator.db")
    try:
        with pytest.raises(LG.LiveWriteRefused): SG.register("meta", "r1", "update_budget", {"daily_budget": 9}, risk="spend")
        for k in ("meta_read_only", "live_meta_enabled", "meta_allowlist"):
            with pytest.raises(LG.LiveWriteRefused): settings.put(k, False, "smoke")
        from operator_ai import connections
        with pytest.raises(LG.LiveWriteRefused): connections.save("meta_ads", {"access_token": "x" * 30}, "smoke")
    finally: db.unbind(tok)

def test_staging_writes_still_work(tmp_path, monkeypatch):
    st = tmp_path / "stage"; st.mkdir(); monkeypatch.setattr(config, "DATA_DIR", st); SG._CFG.update(mt=None, v=None)
    try:
        SG.set_config("tester", frozen_all=True); assert SG.frozen()
        SG.set_config("tester", frozen_all=False); assert not SG.frozen()
        assert (st / "ad_safety_audit.jsonl").exists()
    finally: SG._CFG.update(mt=None, v=None)

def test_policy_outside_tests(fake_live, monkeypatch):
    """Without test markers: only the live server (owner screen for the kill switch) or the owner CLI may write."""
    monkeypatch.setattr(LG, "test_reasons", lambda: [])
    p = fake_live / "ad_safety.json"
    monkeypatch.setattr(sys, "argv", ["python", "hardening3_run.py"])
    assert LG.refuse_reason(p, "k", via="owner_ui", need_owner_via=True)          # random script: refused
    assert LG.refuse_reason(p, "k", via="owner_cli", need_owner_via=True)         # claiming CLI from another script: refused
    monkeypatch.setattr(sys, "argv", ["/x/scripts/ad_safety_cli.py", "freeze"])
    assert LG.refuse_reason(p, "k", via="owner_cli", need_owner_via=True) is None  # the owner CLI
    monkeypatch.setattr(sys, "argv", [".venv/bin/uvicorn", "operator_ai.app:app", "--port", "8850"])
    assert LG.refuse_reason(p, "k", via=None, need_owner_via=True)                 # server, but not the owner route
    assert LG.refuse_reason(p, "k", via="owner_ui", need_owner_via=True) is None   # owner kill-switch route
    assert LG.refuse_reason(fake_live / "operator.db", "spend_guard state") is None  # live server approvals still work
    monkeypatch.setattr(config, "DATA_DIR", fake_live.parent / "stage")             # server on a non-live dir pointing at live: refused
    assert LG.refuse_reason(p, "k", via="owner_ui", need_owner_via=True)

def test_env_markers(monkeypatch):
    monkeypatch.setattr(sys, "modules", {k: v for k, v in sys.modules.items() if k not in ("pytest", "_pytest")})
    monkeypatch.setattr(sys, "argv", [".venv/bin/uvicorn", "operator_ai.app:app"])
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    for k in ("OPERATOR_TEST", "OPERATOR_EVAL"):
        monkeypatch.setenv(k, "1"); assert k in LG.test_reasons(); monkeypatch.delenv(k)
    monkeypatch.setenv("PYTEST_CURRENT_TEST", "x"); assert "PYTEST_CURRENT_TEST" in LG.test_reasons()

def test_owner_route_passes_owner_ui():
    src = Path(__file__).resolve().parents[1].joinpath("operator_ai/owner_command.py").read_text()
    assert 'SG.set_config(u.get("username") or "owner", via="owner_ui"' in src
