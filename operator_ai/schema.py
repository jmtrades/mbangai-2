"""Every table the app needs, created in whichever database is bound (db.bind / tenancy.use). Used at startup for the owner and
demo databases and for every client workspace, and once more when a buyer's workspace is created (operator_ai/buyer.py)."""

def init_bound(full=True):
    from . import db, auth, evaluation, actions, jobs, api_v3, beyond, chain, api_v4 as v4
    db.init(); auth.init(); evaluation.init(); evaluation.backfill_fallback_share(); actions.init(); jobs.init(); api_v3.init()
    beyond.init(); v4.studio.init(); v4.drive_sync.init(); v4.departments.init(); chain.init()
    __import__('operator_ai.goals', fromlist=['init']).init()
    if full: init_v5_bound()

def init_v5_bound():
    from . import db, voice_agent, voice_clone, workspace, kb_bulk, channels_ext
    from .live import twilio
    voice_agent.init(); voice_clone.init(); workspace.init(); kb_bulk.init(); db.x(twilio.CALLS); channels_ext.init()

_STAMP = None
def stamp():
    """Fingerprint of every module whose init() creates tables: a workspace already initialised with this exact code is skipped at
    startup (5,000 workspaces took minutes of blocked startup; a matching stamp is one tiny read)."""
    global _STAMP
    if _STAMP is None:
        import hashlib, inspect, sys
        from . import db, auth, evaluation, actions, jobs, api_v3, beyond, chain, api_v4 as v4, voice_agent, voice_clone, workspace, kb_bulk, channels_ext
        from .live import twilio
        mods = [db, auth, evaluation, actions, jobs, api_v3, beyond, chain, v4, voice_agent, voice_clone, workspace, kb_bulk, channels_ext, twilio,
                sys.modules[__name__], __import__('operator_ai.goals', fromlist=['init'])]
        for o in (v4.studio, v4.drive_sync, v4.departments):
            m = inspect.getmodule(o)
            if m: mods.append(m)
        h = hashlib.sha256()
        for f in sorted({inspect.getfile(m) for m in mods}): h.update(open(f, "rb").read())
        _STAMP = h.hexdigest()[:16]
    return _STAMP

def _stamped(path):
    import sqlite3
    try:
        c = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)
        try: r = c.execute("SELECT v FROM _schema_stamp LIMIT 1").fetchone()
        finally: c.close()
        return bool(r) and r[0] == stamp()
    except Exception: return False

def _mark():
    from . import db
    db.x("CREATE TABLE IF NOT EXISTS _schema_stamp(v TEXT)"); db.x("DELETE FROM _schema_stamp"); db.x("INSERT INTO _schema_stamp(v) VALUES(?)", (stamp(),))

def init_clients(force=False):
    """Schema for every client workspace in the registry (owner/legacy tenants are covered by db.each()).
    Workspaces already stamped with the current schema code are skipped unless force."""
    from . import tenancy
    done = []
    for t in tenancy.all_tenants():
        if t.get("kind") != "client" or t.get("status") != "active": continue
        if not force and _stamped(tenancy.db_path(t)): continue
        with tenancy.use(t): init_bound(); _mark(); done.append(t["id"])
    return done
