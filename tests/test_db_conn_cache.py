"""Scale: q()/x() reuse a per-thread connection, and never keep using a file that was deleted or replaced."""
import os, sqlite3, sys, threading
import pytest
from operator_ai import db, settings

# Windows refuses to replace or delete a file that a SQLite connection still has open (WinError 5 / 32), so "the file was swapped or
# removed under a cached connection" cannot happen there; on Windows the restore tool refuses instead (state_backup: "open in another process").
OPEN_FILE_SWAP = pytest.mark.skipif(sys.platform == "win32", reason="POSIX-only case: Windows cannot replace or delete a database file while a connection has it open")

@OPEN_FILE_SWAP
def test_reuse_and_replaced_file(tmp_path):
    a = tmp_path / "a.db"
    with db.use(a):
        db.x("CREATE TABLE t(v)"); db.x("INSERT INTO t VALUES(1)")
        c1 = db._cached(); assert db._cached() is c1                       # reused
        assert db.q("SELECT v FROM t") == [{"v": 1}]
        # another process/connection writes: visible
        o = sqlite3.connect(a); o.execute("INSERT INTO t VALUES(2)"); o.commit(); o.close()
        assert len(db.q("SELECT v FROM t")) == 2
        # file replaced (restore) -> new data, not the old inode
        b = tmp_path / "b.db"; s = sqlite3.connect(b); s.execute("CREATE TABLE t(v)"); s.execute("INSERT INTO t VALUES(9)"); s.commit(); s.close()
        os.replace(b, a)
        assert db.q("SELECT v FROM t") == [{"v": 9}]
        # file deleted (tenant purge) -> recreated fresh, never written into the deleted inode
        os.remove(a)
        for ext in ("-wal", "-shm"):
            try: os.remove(str(a) + ext)
            except OSError: pass
        assert db.q("SELECT name FROM sqlite_master") == []

def test_failed_write_rolls_back(tmp_path):
    with db.use(tmp_path / "c.db"):
        db.x("CREATE TABLE t(v UNIQUE)"); db.x("INSERT INTO t VALUES(1)")
        try: db.x("INSERT INTO t VALUES(1)")
        except sqlite3.IntegrityError: pass
        db.x("INSERT INTO t VALUES(2)")
        assert [r["v"] for r in db.q("SELECT v FROM t ORDER BY v")] == [1, 2]

def test_threads_and_lru(tmp_path):
    paths = [tmp_path / f"{i}.db" for i in range(6)]
    for p in paths:
        with db.use(p): db.x("CREATE TABLE t(v)")
    assert len(db._TL.c) <= db._KEEP
    out = []
    def w(p):
        with db.use(p):
            for i in range(50): db.x("INSERT INTO t VALUES(?)", (i,))
            out.append(db.q("SELECT count(*) n FROM t", one=True)["n"])
    ts = [threading.Thread(target=w, args=(paths[i % 2],)) for i in range(8)]
    [t.start() for t in ts]; [t.join() for t in ts]
    with db.use(paths[0]): assert db.q("SELECT count(*) n FROM t", one=True)["n"] == 200

@OPEN_FILE_SWAP
def test_settings_init_once_and_after_replace(tmp_path):
    p = tmp_path / "s.db"
    with db.use(p):
        assert settings.get("nope", 5) == 5
        os.remove(p)
        assert settings.get("nope", 6) == 6                                 # recreated file: table re-created
