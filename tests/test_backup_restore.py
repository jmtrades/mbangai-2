"""backup.sh / restore.sh round trip in a temp data dir (never the live one): operator.db AND tenant DBs are captured,
archives are private, --check changes nothing, restore keeps a pre_restore copy, a corrupt archive restores nothing."""
import os, sqlite3, subprocess, tarfile
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent

def _db(p, v):
    p.parent.mkdir(parents=True, exist_ok=True); c = sqlite3.connect(p)
    c.execute("CREATE TABLE IF NOT EXISTS t(v TEXT)"); c.execute("DELETE FROM t"); c.execute("INSERT INTO t VALUES(?)", (v,)); c.commit(); c.close()
def _v(p): return sqlite3.connect(p).execute("SELECT v FROM t").fetchone()[0]

def test_backup_restore_round_trip(tmp_path):
    data, bk = tmp_path / "data", tmp_path / "bk"
    _db(data / "operator.db", "one"); _db(data / "tenants/registry.db", "reg1"); _db(data / "tenants/acme/tenant.db", "acme1")
    env = {**os.environ, "OPERATOR_DATA_DIR": str(data), "OPERATOR_BACKUP_DIR": str(bk)}
    subprocess.run(["bash", str(ROOT / "scripts/backup.sh")], env=env, check=True, capture_output=True)
    (arc,) = list(bk.glob("data_*.tgz"))
    assert oct(arc.stat().st_mode & 0o777) == "0o600"
    names = set(tarfile.open(arc).getnames())
    assert {"./operator.db", "./tenants/registry.db", "./tenants/acme/tenant.db"} <= names
    _db(data / "operator.db", "two"); _db(data / "tenants/acme/tenant.db", "acme2")
    r = subprocess.run(["bash", str(ROOT / "scripts/restore.sh"), str(arc), "--check"], env=env, capture_output=True, text=True)
    assert r.returncode == 0 and "nothing restored" in r.stdout and _v(data / "operator.db") == "two"
    subprocess.run(["bash", str(ROOT / "scripts/restore.sh"), str(arc)], env=env, check=True, capture_output=True)
    assert _v(data / "operator.db") == "one" and _v(data / "tenants/acme/tenant.db") == "acme1" and _v(data / "tenants/registry.db") == "reg1"
    assert [_v(p) for p in data.glob("operator.db.pre_restore_*")] == ["two"]

def test_corrupt_backup_restores_nothing(tmp_path):
    data = tmp_path / "data"; _db(data / "operator.db", "keep")
    src = tmp_path / "src"; src.mkdir(); (src / "operator.db").write_bytes(b"SQLite format 3\x00" + b"\xff" * 5000)
    arc = tmp_path / "bad.tgz"
    with tarfile.open(arc, "w:gz") as t: t.add(src / "operator.db", arcname="./operator.db")
    r = subprocess.run(["bash", str(ROOT / "scripts/restore.sh"), str(arc)], env={**os.environ, "OPERATOR_DATA_DIR": str(data)}, capture_output=True, text=True)
    assert r.returncode != 0 and _v(data / "operator.db") == "keep"
