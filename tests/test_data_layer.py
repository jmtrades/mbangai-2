import os, subprocess, sys, time, sqlite3, importlib
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

def test_retention_gfs(tmp_path):
    now = time.time()
    for i in range(60):                       # one archive a day for 60 days, plus 30 within the last hour
        f = tmp_path / f"data_{i:03d}.tgz"; f.write_bytes(b"x"); os.utime(f, (now - i * 86400, now - i * 86400))
    for i in range(30):
        f = tmp_path / f"data_h{i:02d}.tgz"; f.write_bytes(b"x"); os.utime(f, (now - i * 60, now - i * 60))
    (tmp_path / "other.txt").write_text("keep")
    subprocess.run([sys.executable, os.path.join(ROOT, "scripts/backup_retention.py"), str(tmp_path)], check=True, capture_output=True)
    left = sorted(p.name for p in tmp_path.glob("data_*.tgz"))
    assert 20 < len(left) < 60 and "data_h00.tgz" in left
    assert min(os.path.getmtime(p) for p in tmp_path.glob("data_*.tgz")) < now - 40 * 86400   # monthly grandfather kept
    assert (tmp_path / "other.txt").exists()

def test_migrate_and_check(tmp_path, monkeypatch):
    monkeypatch.setenv("OPERATOR_DATA_DIR", str(tmp_path))
    from operator_ai import data_layer as L
    db = tmp_path / "x.db"; sqlite3.connect(db).execute("CREATE TABLE leads(id INTEGER PRIMARY KEY, source TEXT)")
    L.migrate_db(str(db), "app"); L.migrate_db(str(db), "app")           # idempotent
    v = sqlite3.connect(db).execute("SELECT MAX(version) FROM _schema_version").fetchone()[0]
    assert v == 2
    assert "leads_source" in [r[0] for r in sqlite3.connect(db).execute("SELECT name FROM sqlite_master WHERE type='index'")]
    info = L._sqlite_info(str(db)); assert info
