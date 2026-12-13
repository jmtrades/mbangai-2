"""Real databases (owner + client tenants) never get fictional sample rows; the pitch demo keeps its labelled fixtures."""
import sqlite3, subprocess, sys, tempfile
from pathlib import Path
import pytest
from operator_ai import db, live_ops

@pytest.fixture()
def dbs(monkeypatch):
    d = Path(tempfile.mkdtemp(prefix="realify_"))
    monkeypatch.setattr(db, "DEMO_DB", d / "demo.db")
    for f in ("operator.db", "demo.db"):
        with db.use(d / f): db.init()
    return {"real": d / "operator.db", "demo": d / "demo.db", "dir": d}

def test_no_fakes_on_real_db_only(dbs):
    with db.use(dbs["real"]): assert live_ops.real() and live_ops.no_fakes()
    with db.use(dbs["demo"]): assert not live_ops.real() and not live_ops.no_fakes()

def test_workspace_has_no_sample_files_on_real(dbs):
    from operator_ai import workspace
    u = {"username": "owner"}
    with db.use(dbs["real"]):
        assert workspace.files(u) == []
        workspace.upload(u, "my.csv", "a,b\n1,2\n")
        assert [f["name"] for f in workspace.files(u)] == ["my.csv"]
    with db.use(dbs["demo"]):
        assert any(f["name"].startswith("DEMO ") for f in workspace.files(u))

def test_old_demo_rows_hidden_on_real(dbs):
    from operator_ai import workspace
    with db.use(dbs["real"]):
        workspace.init()
        db.x("INSERT INTO ws_files(owner,name,kind,text,created,demo) VALUES('*','DEMO old.csv','table','x',0,1)")
        assert workspace.files({"username": "owner"}) == []

def test_outreach_has_no_fictional_prospects_on_real(dbs):
    from operator_ai import outreach_loop
    with db.use(dbs["real"]):
        r = outreach_loop.practice_prospects()
        assert r["prospects"] == [] and r["empty"]
        with pytest.raises(ValueError):
            outreach_loop.start({})
    with db.use(dbs["demo"]):
        assert len(outreach_loop.practice_prospects()["prospects"]) == 3

def test_ghl_local_pipeline_is_real_and_empty(dbs):
    from operator_ai.adapters import ghl
    with db.use(dbs["real"]):
        a = ghl.adapter()
        assert a.contacts() == [] and a.verify()["mode"] == "local" and "DEMO" not in a.pipelines()[0]["name"]
        cid = a.create_contact("Real", "Lead", "real@lead.test")["id"]
        c = a.contacts()
        assert [x["id"] for x in c] == [cid] and "DEMO" not in c[0]["tags"]
        assert [o["name"] for o in a.opportunities()] == ["Real Lead"]
    with db.use(dbs["demo"]):
        assert len(ghl.adapter().contacts()) == 8

def test_purge_script_dry_run_then_apply(dbs):
    d = dbs["dir"]
    c = sqlite3.connect(d / "operator.db")
    c.executescript("CREATE TABLE ws_files(id INTEGER PRIMARY KEY, name TEXT, demo INTEGER);"
                    "INSERT INTO ws_files(name,demo) VALUES('DEMO a',1),('mine',0);"
                    "CREATE TABLE ghl_contacts(id TEXT PRIMARY KEY, demo INTEGER); INSERT INTO ghl_contacts VALUES('demo_ct_001',1),('local_ct_1',0);"
                    "CREATE TABLE ghl_opps(id TEXT PRIMARY KEY, contact_id TEXT); INSERT INTO ghl_opps VALUES('o1','demo_ct_001'),('o2','local_ct_1');")
    c.commit(); c.close()
    sqlite3.connect(d / "demo.db").executescript("CREATE TABLE ws_files(id INTEGER PRIMARY KEY, name TEXT, demo INTEGER); INSERT INTO ws_files(name,demo) VALUES('DEMO a',1);")
    script = Path(__file__).resolve().parent.parent / "scripts" / "purge_demo_rows.py"
    out = subprocess.run([sys.executable, str(script), "--data", str(d)], capture_output=True, text=True).stdout
    assert "Would delete 3" in out
    assert sqlite3.connect(d / "operator.db").execute("SELECT count(*) FROM ws_files").fetchone()[0] == 2
    out = subprocess.run([sys.executable, str(script), "--data", str(d), "--apply"], capture_output=True, text=True).stdout
    c = sqlite3.connect(d / "operator.db")
    assert [r[0] for r in c.execute("SELECT name FROM ws_files")] == ["mine"]
    assert [r[0] for r in c.execute("SELECT id FROM ghl_opps")] == ["o2"]
    assert sqlite3.connect(d / "demo.db").execute("SELECT count(*) FROM ws_files").fetchone()[0] == 1   # demo db untouched
    assert list((d / "backups").glob("purge_demo_*/operator.db"))

def test_exec_hub_real_never_simulates_silently(dbs):
    from operator_ai import exec_hub as hub
    hub.load_areas()
    owner = {"role": "owner", "username": "owner"}
    with db.use(dbs["real"]):
        assert hub.mode("google_ads") == "setup"
        a = hub.propose("google_ads", "perf", {"target_cpa": 40}, owner)
        assert a["status"] == "failed" and a["mode"] == "setup" and a["error"]["kind"] == "setup" and a["calls"] == []
        assert "NOT CONNECTED" in a["summary"]["mode_label"]
        hub.set_practice("google_ads", True, owner)
        assert hub.mode("google_ads") == "practice"
        b = hub.propose("google_ads", "perf", {"target_cpa": 40}, owner)
        assert b["mode"] == "practice" and "PRACTICE" in b["summary"]["mode_label"]
        with pytest.raises(PermissionError):
            hub.set_practice("google_ads", False, {"role": "coach", "username": "c"})
    with db.use(dbs["demo"]):
        assert hub.mode("google_ads") == "practice"

def test_exec_hub_real_connected_goes_live_unless_switched_off(dbs, monkeypatch):
    from operator_ai import exec_hub as hub, settings
    hub.load_areas()
    monkeypatch.setattr(hub, "connected", lambda aid: True)
    with db.use(dbs["real"]):
        assert hub.mode("sheets") == "live"
        settings.put("ex_live_sheets", False)
        assert hub.mode("sheets") == "setup" and "SWITCHED OFF" in hub.mode_label("sheets")
    with db.use(dbs["demo"]):
        assert hub.mode("sheets") == "live"   # t1043u: a connected area is live in the sample workspace too, until it is switched off

def test_google_ads_no_developer_token_needed():
    from operator_ai.areas import google_ads as GA
    from operator_ai import connections
    f = {x["id"]: x for x in connections.CONN["google_ads"]["fields"]}
    assert f["developer_token"].get("required") is False and f["refresh_token"].get("required", True)
    class H:
        def req(self, *a, **k): return {"access_token": "ya29.t"}
    hd = GA.headers(H(), {"client_id": "c", "client_secret": "s", "refresh_token": "r"})
    assert "developer-token" not in hd and hd["Authorization"] == "Bearer ya29.t"
    assert GA.headers(H(), {"developer_token": "d"})["developer-token"] == "d"
