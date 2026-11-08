"""The demo-column migration changes the default only: every existing row keeps its label, and any mismatch rolls back. Temp databases only."""
import sqlite3, sys
from pathlib import Path
import pytest
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import migrate_demo_default as M

OLD_DDL = ["CREATE TABLE students(id INTEGER PRIMARY KEY, name TEXT, email TEXT, demo INTEGER DEFAULT 1, profile TEXT, coach TEXT)",
           "CREATE TABLE checkins(id INTEGER PRIMARY KEY, student_id INTEGER, week TEXT, demo INTEGER DEFAULT 1)",
           "CREATE TABLE leads(id INTEGER PRIMARY KEY, name TEXT, email TEXT, status TEXT, demo INTEGER DEFAULT 1)",
           "CREATE TABLE clients(id INTEGER PRIMARY KEY, student_id INTEGER, name TEXT, demo INTEGER DEFAULT 1)",
           "CREATE INDEX checkins_sid ON checkins(student_id, week)", "CREATE INDEX leads_email ON leads(email)"]

def _old_db(tmp):
    data = tmp / "data"; data.mkdir(); p = data / "operator.db"; c = sqlite3.connect(p)
    for s in OLD_DDL: c.execute(s)
    c.execute("INSERT INTO leads(id,name,email,status,demo) VALUES(7,'Fictional','a@example.com','new',1)")
    c.execute("INSERT INTO leads(id,name,email,status,demo) VALUES(9,'Real','b@example.com','new',0)")
    c.execute("INSERT INTO leads(id,name,email,status) VALUES(12,'Omitted, labelled demo by the old default','c@example.com','new')")
    c.execute("INSERT INTO students(id,name,email,demo) VALUES(3,'Student','s@example.com',0)")
    c.commit(); c.close()
    return data, p

def _rows(p, t="leads"):
    c = sqlite3.connect(p); r = c.execute(f"SELECT * FROM {t} ORDER BY id").fetchall(); c.close(); return r

def test_dry_run_changes_nothing(tmp_path):
    _, p = _old_db(tmp_path); before = p.read_bytes()
    assert M.migrate(p, apply=False) == {"students": 1, "checkins": 0, "leads": 3, "clients": 0}
    assert p.read_bytes() == before

def test_apply_changes_the_default_only_and_keeps_rows_and_indexes(tmp_path):
    data, p = _old_db(tmp_path); rows = _rows(p); backup = data / "backups" / "x"
    assert M.migrate(p, True, backup)["leads"] == 3
    assert _rows(p) == rows   # no row relabelled, including the one the old default marked as demo
    c = sqlite3.connect(p)
    assert not M.pending(c)
    assert {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='index' AND sql IS NOT NULL")} == {"checkins_sid", "leads_email"}
    c.execute("INSERT INTO leads(name,email,status) VALUES('New real','d@example.com','new')")
    assert c.execute("SELECT demo FROM leads WHERE name='New real'").fetchone()[0] == 0
    c.close()
    assert _rows(backup / "data_operator.db") == rows   # the backup was taken first
    assert M.migrate(p, True, backup) == {}             # safe to re-run

def test_a_row_change_during_the_rebuild_rolls_back(tmp_path, monkeypatch):
    _, p = _old_db(tmp_path); rows = _rows(p); real = M.fingerprint; calls = {"n": 0}
    def flaky(c, t):
        calls["n"] += 1
        n, h = real(c, t)
        return (n, h + "x") if t == "leads" and calls["n"] % 2 == 0 else (n, h)
    monkeypatch.setattr(M, "fingerprint", flaky)
    with pytest.raises(RuntimeError): M.migrate(p, True)
    assert _rows(p) == rows
    c = sqlite3.connect(p); assert set(M.pending(c)) == set(M.TABLES); c.close()   # everything rolled back, not half migrated

def test_new_databases_default_to_real():
    from operator_ai import db
    for t in M.TABLES:
        i = db.SCHEMA.index(f"CREATE TABLE IF NOT EXISTS {t}("); line = db.SCHEMA[i:db.SCHEMA.index("\n", i)]
        assert "demo INTEGER DEFAULT 0" in line and not M.OLD.search(line), t
