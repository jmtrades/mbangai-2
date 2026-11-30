"""A database replaced at the same path (a restore, or a reset file) must get its tables back in the running process.
These modules remember "this path is prepared"; that memory must not outlive the tables it describes. Temp files only."""
import importlib, os, sqlite3
import pytest
from operator_ai import db, goal_engine as GE

MODULES = [("goal_engine", "init", "ge_goals"), ("goal_engine", "init", "ge_chat_intake"), ("task_events", "_ensure", "task_events"),
           ("usage", "_init", "usage_events"), ("automation", "_init", "automation_pending"), ("office", "_deals_init", "office_deals"),
           ("agent", "_cid_init", "agent_client_msgs"), ("agentpc.browser_session", "_db_ensure", "browser_sessions")]
OWNER = {"username": "replace-owner", "role": "owner"}


def _tables(p):
    c = sqlite3.connect(p)
    try: return {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    finally: c.close()


def _close_cached():
    """Windows can't replace an open file; a restore runs with the app's connections closed, so do the same here."""
    cache = getattr(db._TL, "c", None) or {}
    for _, hit in list(cache.items()):
        try: hit[1].close()
        except Exception: pass
    cache.clear()


def _blank(p):
    _close_cached()
    for suffix in ("-wal", "-shm"):
        if os.path.exists(str(p) + suffix): os.remove(str(p) + suffix)
    new = str(p) + ".new"; sqlite3.connect(new).close(); os.replace(new, p)


def _emptied_in_place(p):
    """Same file, same inode, no tables: a file-identity check can't see this one."""
    _close_cached(); c = sqlite3.connect(p)
    for t in [r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]: c.execute(f"DROP TABLE '{t}'")
    c.commit(); c.close()


@pytest.mark.parametrize("how", [_blank, _emptied_in_place], ids=["replaced_file", "emptied_in_place"])
@pytest.mark.parametrize("mod,fn,table", MODULES, ids=[f"{m[0]}-{m[2]}" for m in MODULES])
def test_tables_return_after_the_database_is_replaced(tmp_path, mod, fn, table, how):
    p = tmp_path / "op.db"; m = importlib.import_module("operator_ai." + mod)
    with db.use(p):
        getattr(m, fn)(); assert table in _tables(p)
        how(p); assert table not in _tables(p)
        getattr(m, fn)(); assert table in _tables(p), f"{mod}.{fn} trusted its memory of a database that has since been replaced"


def test_sandbox_job_table_returns_after_the_owner_database_is_replaced(tmp_path, monkeypatch):
    from operator_ai.agentpc import sandbox
    p = tmp_path / "owner.db"; monkeypatch.setattr(sandbox, "_owner_db", lambda: p)
    sandbox._init(); assert "agentpc_jobs" in _tables(p)
    _blank(p); sandbox._init(); assert "agentpc_jobs" in _tables(p)


def _goal(p):
    with db.use(p):
        db.init()
        return GE.intake(OWNER, GE.chat_intake_body(GE.parse_chat_goal("Get me 12 booked discovery calls a month for my physio clinic by 31 March")))["id"]


def _copy_db(src, dst):
    """SQLite's own backup API: a consistent copy, and it works while another connection still has the file open (Windows can't delete it then)."""
    a, b = sqlite3.connect(src), sqlite3.connect(dst)
    try: a.backup(b)
    finally: a.close(); b.close()


def test_goal_reads_work_across_a_real_restore_in_the_same_process(tmp_path):
    p = tmp_path / "op.db"; gid = _goal(p); backup = tmp_path / "backup.db"
    with db.use(p): assert GE.view(OWNER, gid)["id"] == gid
    _copy_db(p, backup)
    with db.use(p):
        v = GE.answer(OWNER, gid, "q_offer", text="Initial physio assessment"); assert v["plan"]["version"] == 1     # work done after the backup
    _copy_db(backup, p)
    with db.use(p):
        v = GE.view(OWNER, gid); assert v["id"] == gid and v["status"] == "needs_input"     # the restored state, not the newer one
        pl = v.get("plan") or {}     # since 03dc0521 an open question shows a DRAFT of the plan; a plan version exists only once it is answered
        assert not pl.get("version") and (not pl or pl.get("state") == "draft_needs_input")


def test_goal_engine_after_a_restart_keeps_its_rows(tmp_path):
    p = tmp_path / "op.db"; gid = _goal(p); GE._READY.clear()
    with db.use(p): assert GE.view(OWNER, gid)["id"] == gid


def test_goal_engine_on_a_blank_replacement_says_not_found_rather_than_crashing(tmp_path):
    p = tmp_path / "op.db"; gid = _goal(p)
    with db.use(p):
        _emptied_in_place(p)
        with pytest.raises(GE.NotFound): GE.view(OWNER, gid)
