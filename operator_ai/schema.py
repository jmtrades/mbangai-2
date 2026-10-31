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

def init_clients():
    """Schema for every client workspace in the registry (owner/legacy tenants are covered by db.each())."""
    from . import tenancy
    done = []
    for t in tenancy.all_tenants():
        if t.get("kind") != "client" or t.get("status") != "active": continue
        with tenancy.use(t): init_bound(); done.append(t["id"])
    return done
