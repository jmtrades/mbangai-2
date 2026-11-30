import os, subprocess, sys
from pathlib import Path
import pytest
from operator_ai import db, index, evaluation, actions
from operator_ai.adapters import ads as ads_mod
from operator_ai.adapters.crm import MockCRM

@pytest.fixture(scope="module", autouse=True)
def setup():
    from operator_ai import seed
    db.init(); seed.seed(); index.get_index(); evaluation.init()

def test_eval_set_size():
    assert len(evaluation.load_gold()) + len(evaluation.load_nc()) + len(evaluation.load_audits()) >= 50

def test_retrieval_hit_rate_bm25_vs_hybrid():
    """Before/after: hybrid (BM25 + local embeddings, RRF) must not be worse than BM25 and must clear 0.9 hit@5."""
    b, _ = evaluation.retrieval_eval("bm25")
    assert b["hit@5"] >= 0.85
    from operator_ai import embeddings
    if not embeddings.ready():
        pytest.skip("embedding cache not built in this data dir")
    h, _ = evaluation.retrieval_eval("hybrid_local")
    assert h["hit@5"] >= b["hit@5"] and h["hit@5"] >= 0.9

def test_meta_adapter_refuses_by_default():
    assert ads_mod.ALLOWLIST == set() and ads_mod.MODE == "mock"
    with pytest.raises(ads_mod.RealAdsDisabled):
        ads_mod.MetaGraphAdapter("act_494548479654484")
    assert isinstance(ads_mod.get_adapter("act_494548479654484"), ads_mod.MockAdsAdapter)

def test_creates_are_paused_and_auto_on_mock_but_live_changes_need_approval_and_rollback():
    a = actions.propose("ads", "create_campaign", {"name": "T DEMO", "objective": "LEADS", "status": "ACTIVE"}, "test")
    assert a["status"] == "executed" and a["result"]["status"] == "PAUSED"
    ad = ads_mod.MockAdsAdapter()
    live = next(o for o in ad.list_objects("adset") if o["status"] == "ACTIVE" and o["daily_budget"])
    b = actions.propose("ads", "set_budget", {"daily_budget": 999}, "test scale", target=live["id"])
    assert b["status"] == "awaiting_approval" and ad.get(live["id"])["daily_budget"] != 999
    with pytest.raises(PermissionError): actions.execute(b["id"])
    db.decide(b["queue_id"], "approved")
    assert actions.get(b["id"])["status"] == "executed" and ad.get(live["id"])["daily_budget"] == 999
    actions.rollback(b["id"])
    assert ad.get(live["id"])["daily_budget"] == live["daily_budget"]
    actions.rollback(a["id"]); assert ad.get(a["result"]["id"]) is None
    acts = [x["action"] for x in db.q("SELECT action FROM audit")]
    assert {"ads_action_proposed", "ads_action_executed", "ads_action_rolled_back"} <= set(acts)

def test_crm_mock_roundtrip():
    a = actions.propose("crm", "upsert_contact", {"name": "C (DEMO)", "email": "c@example.invalid"}, "test", account="crm")
    assert a["status"] == "executed"
    actions.rollback(a["id"]); assert MockCRM().get(a["result"]["id"]) is None

@pytest.mark.skipif(sys.platform == "win32", reason="runs scripts/backup.sh and restore.sh directly as executables (shebang + exec bit), which Windows cannot do (WinError 193); tests/test_backup_restore.py runs the same round trip through bash")
def test_backup_restore_roundtrip(tmp_path):
    root = Path(__file__).resolve().parent.parent
    d = tmp_path / "data"; d.mkdir()
    import sqlite3
    c = sqlite3.connect(d / "operator.db"); c.execute("CREATE TABLE t(x)"); c.execute("INSERT INTO t VALUES (42)"); c.commit(); c.close()
    # its own empty store, absence recorded on purpose: the checkout's store is not this test's business (tests/test_backup_restore.py _env)
    ks = tmp_path / "no_ks"; ks.mkdir()
    env = {**os.environ, "OPERATOR_DATA_DIR": str(d), "OPERATOR_BACKUP_DIR": str(tmp_path / "bk"),
           "OPERATOR_KNOWLEDGE_STORE": str(ks), "OPERATOR_BACKUP_ALLOW_NO_KS": "1"}
    subprocess.run([str(root / "scripts/backup.sh")], env=env, check=True, capture_output=True)
    bk = sorted((tmp_path / "bk").glob("data_*.tgz"))[-1]
    c = sqlite3.connect(d / "operator.db"); c.execute("DELETE FROM t"); c.commit(); c.close()
    subprocess.run([str(root / "scripts/restore.sh"), str(bk), "--allow-no-ks"], env=env, check=True, capture_output=True)
    c = sqlite3.connect(d / "operator.db"); assert c.execute("SELECT x FROM t").fetchall() == [(42,)]
