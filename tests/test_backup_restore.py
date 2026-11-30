"""backup.sh / restore.sh round trip in a temp data dir (never the live one): operator.db AND tenant DBs are captured,
archives are private, --check changes nothing, restore keeps a pre_restore copy, a corrupt archive restores nothing."""
import os, sqlite3, subprocess, sys, tarfile
from pathlib import Path
import pytest
ROOT = Path(__file__).resolve().parent.parent
# The scripts look for <repo>/.venv, then python3 / python on PATH. A checkout with no .venv run on the suite's minimal PATH has
# neither (exit 127), so the test hands them the interpreter it is running under.
_PY = os.environ.get("OPERATOR_PY") or sys.executable

def _db(p, v):
    p.parent.mkdir(parents=True, exist_ok=True); c = sqlite3.connect(p)
    c.execute("CREATE TABLE IF NOT EXISTS t(v TEXT)"); c.execute("DELETE FROM t"); c.execute("INSERT INTO t VALUES(?)", (v,)); c.commit(); c.close()
def _v(p):
    c = sqlite3.connect(p)   # closed before returning: a restore refuses while any connection still holds the database open
    try: return c.execute("SELECT v FROM t").fetchone()[0]
    finally: c.close()

def _env(tmp_path, data, bk):
    """These tests are about the databases, so they run with NO knowledge store: an empty folder of their own, never the checkout's
    store (a bare clone has none, a hydrated one has 1.9 GB). A backup refuses a store with no ledger; recording its absence is an
    explicit choice (OPERATOR_BACKUP_ALLOW_NO_KS=1), made here and nowhere in the scripts. The refusal has its own test below."""
    ks = tmp_path / "no_ks"; ks.mkdir(exist_ok=True)
    return {**os.environ, "OPERATOR_PY": _PY, "OPERATOR_DATA_DIR": str(data), "OPERATOR_BACKUP_DIR": str(bk),
            "OPERATOR_KNOWLEDGE_STORE": str(ks), "OPERATOR_BACKUP_ALLOW_NO_KS": "1"}

def test_backup_refuses_a_store_with_no_ledger(tmp_path):
    """The rule for a real store stays: no ledger and no explicit allow = no archive (exit 1, the reason on stderr). And an archive
    that recorded no store is not restored, or even passed by --check, without --allow-no-ks."""
    data, bk = tmp_path / "data", tmp_path / "bk"
    _db(data / "operator.db", "one")
    env = _env(tmp_path, data, bk); allow = env.pop("OPERATOR_BACKUP_ALLOW_NO_KS")
    r = subprocess.run(["bash", str(ROOT / "scripts/backup.sh")], env=env, capture_output=True, text=True)
    assert r.returncode != 0 and "backup refused: no knowledge store ledger" in r.stderr, r.stderr[-500:]
    assert not list(bk.glob("data_*.tgz"))
    r = subprocess.run(["bash", str(ROOT / "scripts/backup.sh")], env={**env, "OPERATOR_BACKUP_ALLOW_NO_KS": "0"}, capture_output=True, text=True)
    assert r.returncode != 0 and not list(bk.glob("data_*.tgz"))   # only the exact value 1 allows it
    subprocess.run(["bash", str(ROOT / "scripts/backup.sh")], env={**env, "OPERATOR_BACKUP_ALLOW_NO_KS": allow}, check=True, capture_output=True)
    (arc,) = list(bk.glob("data_*.tgz"))
    _db(data / "operator.db", "two")
    for extra in ([], ["--check"]):
        r = subprocess.run(["bash", str(ROOT / "scripts/restore.sh"), str(arc), *extra], env=env, capture_output=True, text=True)
        assert r.returncode != 0 and "--allow-no-ks" in r.stdout and _v(data / "operator.db") == "two", r.stdout[-500:]

@pytest.mark.skipif(sys.platform == "win32", reason="POSIX file modes: an archive cannot be made owner-only (0o600) with chmod / umask on Windows (stat reports 0o666)")
def test_backup_archive_is_private(tmp_path):
    """Split out of test_backup_restore_round_trip (same assertion) so the round trip itself also runs on Windows."""
    data, bk = tmp_path / "data", tmp_path / "bk"
    _db(data / "operator.db", "one")
    subprocess.run(["bash", str(ROOT / "scripts/backup.sh")], env=_env(tmp_path, data, bk), check=True, capture_output=True)
    (arc,) = list(bk.glob("data_*.tgz"))
    assert oct(arc.stat().st_mode & 0o777) == "0o600"

def test_backup_restore_round_trip(tmp_path):
    data, bk = tmp_path / "data", tmp_path / "bk"
    _db(data / "operator.db", "one"); _db(data / "tenants/registry.db", "reg1"); _db(data / "tenants/acme/tenant.db", "acme1")
    env = _env(tmp_path, data, bk)
    subprocess.run(["bash", str(ROOT / "scripts/backup.sh")], env=env, check=True, capture_output=True)
    (arc,) = list(bk.glob("data_*.tgz"))
    names = set(tarfile.open(arc).getnames())
    assert {"./operator.db", "./tenants/registry.db", "./tenants/acme/tenant.db"} <= names
    _db(data / "operator.db", "two"); _db(data / "tenants/acme/tenant.db", "acme2")
    r = subprocess.run(["bash", str(ROOT / "scripts/restore.sh"), str(arc), "--check", "--allow-no-ks"], env=env, capture_output=True, text=True)
    assert r.returncode == 0 and "nothing restored" in r.stdout and _v(data / "operator.db") == "two"
    subprocess.run(["bash", str(ROOT / "scripts/restore.sh"), str(arc), "--allow-no-ks"], env=env, check=True, capture_output=True)
    assert _v(data / "operator.db") == "one" and _v(data / "tenants/acme/tenant.db") == "acme1" and _v(data / "tenants/registry.db") == "reg1"
    assert [_v(p) for p in data.glob("operator.db.pre_restore_*")] == ["two"]

def test_corrupt_backup_restores_nothing(tmp_path):
    data = tmp_path / "data"; _db(data / "operator.db", "keep")
    src = tmp_path / "src"; src.mkdir(); (src / "operator.db").write_bytes(b"SQLite format 3\x00" + b"\xff" * 5000)
    arc = tmp_path / "bad.tgz"
    with tarfile.open(arc, "w:gz") as t: t.add(src / "operator.db", arcname="./operator.db")
    r = subprocess.run(["bash", str(ROOT / "scripts/restore.sh"), str(arc)], env={**os.environ, "OPERATOR_PY": _PY,"OPERATOR_DATA_DIR": str(data)}, capture_output=True, text=True)
    assert r.returncode != 0 and _v(data / "operator.db") == "keep"
