"""Row 25 Drive source sync (22 Oct / local folder 23 Oct): mock folder in the pitch demo; owner without Google key uses LocalFolder
(data/drive_inbox/); real Google adapter is read-only (GET only) behind the vault key.
list > diff > fetch > content policy + guardrail screen > staged (source_unconfirmed, licence_pending) > one internal queue item."""
from pathlib import Path
import pytest
from fastapi.testclient import TestClient

@pytest.fixture(scope="module")
def env():
    from operator_ai import db
    db.DEMO_DB = Path(db.DB).with_name("drive_demo.db")
    from operator_ai.app import app
    from operator_ai import auth
    TestClient(app).__enter__()
    with db.use(db.DB): auth.create_user("drive-owner", "owner", "Owner", pw="test-only-pw", demo=False)
    o = TestClient(app); o.__enter__(); assert o.post("/api/auth/login", json={"username": "drive-owner", "password": "test-only-pw"}).status_code == 200
    d = TestClient(app); d.__enter__(); assert d.post("/api/auth/demo", json={"role": "owner"}).status_code == 200
    return {"o": o, "d": d}

def test_mock_sync_stages_clean_files_and_holds_the_rest(env):
    from operator_ai import db, drive_sync
    with db.use(db.DEMO_DB):
        r = drive_sync.sync("demo-owner")
        assert r["adapter"] == "mock" and r["listed"] == 4 and r["new"] == 3 and r["staged"] == 2 and r["held"] == 1 and len(r["skipped"]) == 1
        st = {s["file_id"]: s for s in drive_sync.staged()}
        assert st["mock-doc-3"]["status"] == "held" and "guardrail" in st["mock-doc-3"]["reason"]
        assert all(s["provenance"] == "source_unconfirmed" and s["licence"] == "licence_pending" for s in st.values())
        q = db.q("SELECT * FROM queue WHERE kind='kb-source review' ORDER BY id DESC LIMIT 1", one=True); assert q and q["channel"] == "internal"
        again = drive_sync.sync("demo-owner"); assert again["unchanged"] == 3 and again["new"] == 0 and again["staged"] == 0

def test_real_owner_without_key_uses_local_folder(env):
    from operator_ai import config, drive_sync
    inbox = Path(config.DATA_DIR) / "drive_inbox"
    inbox.mkdir(parents=True, exist_ok=True)
    sample = inbox / "practice-notes.txt"
    sample.write_text("Ask one question per message and earn the next step. No price in the first DM.\n", encoding="utf-8")
    j = env["o"].get("/api/owner/drive").json()
    assert j["connected"] is False and j["adapter"] == "local_folder" and "drive_inbox" in (j.get("local_inbox") or "")
    r = env["o"].post("/api/owner/drive/sync"); assert r.status_code == 200, r.text
    body = r.json(); assert body["adapter"] == "local_folder" and body["listed"] >= 1
    # clean up sample so later runs stay deterministic
    sample.unlink(missing_ok=True)

def test_real_adapter_only_reads(env, monkeypatch):
    import requests
    from operator_ai import db, drive_sync
    calls = []
    class Resp:
        def __init__(self, url): self.url = url; self.status_code = 200; self.text = "Ask one question per message and earn the next step."
        def json(self): return {"files": [{"id": "d1", "name": "Notes", "mimeType": "application/vnd.google-apps.document", "modifiedTime": "2026-10-22T01:00:00Z"}]}
    monkeypatch.setattr(requests, "get", lambda url, **k: calls.append(("GET", url, k.get("headers", {}).get("Authorization", "")[:7])) or Resp(url))
    for m in ("post", "put", "patch", "delete"): monkeypatch.setattr(requests, m, lambda *a, **k: (_ for _ in ()).throw(AssertionError("write attempted")))
    o = env["o"]; assert o.post("/api/owner/connections/drive", json={"values": {"access_token": "test-only-token", "folder_id": "f1"}}).status_code == 200
    r = o.post("/api/owner/drive/sync"); assert r.status_code == 200, r.text
    j = r.json(); assert j["adapter"] == "google-drive" and j["staged"] == 1
    assert all(c[0] == "GET" and c[2] == "Bearer " for c in calls) and any("/export" in c[1] for c in calls)
    assert "test-only-token" not in r.text and "test-only-token" not in o.get("/api/owner/drive").text
    o.delete("/api/owner/connections/drive")
