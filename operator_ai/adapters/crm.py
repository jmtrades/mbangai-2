"""Mock CRM adapter (DEMO only). Same shape a real CRM connector would implement. Writes are audited and reversible via actions.py."""
import json, time, uuid
from .. import db
SCHEMA = ["CREATE TABLE IF NOT EXISTS crm_contacts(id TEXT PRIMARY KEY, name TEXT, email TEXT, stage TEXT, owner TEXT, heat INTEGER, tags TEXT, updated REAL, demo INTEGER DEFAULT 1)",
          "CREATE TABLE IF NOT EXISTS crm_notes(id INTEGER PRIMARY KEY, contact_id TEXT, body TEXT, author TEXT, ts REAL)",
          "CREATE TABLE IF NOT EXISTS crm_tasks(id INTEGER PRIMARY KEY, contact_id TEXT, title TEXT, assignee TEXT, due TEXT, status TEXT DEFAULT 'open', ts REAL)"]
STAGES = ["new", "qualified", "booked", "showed", "won", "lost", "nurture"]
CAPABILITIES = {"mode": "DEMO", "mock": True, "live": False, "label": "DEMO/mock generic CRM storage (fictional data)",
                "live_export": False, "live_import": False, "migration_proof": False}

class MockCRM:
    name = "mock-crm"
    mode = "mock"
    capabilities = CAPABILITIES
    def __init__(self):
        for s in SCHEMA: db.x(s)
    def get(self, cid): return db.q("SELECT * FROM crm_contacts WHERE id=?", (cid,), one=True)
    def upsert_contact(self, name, email, stage="new", owner=None, heat=None, tags=None):
        ex = db.q("SELECT * FROM crm_contacts WHERE email=?", (email,), one=True)
        if ex:
            db.x("UPDATE crm_contacts SET name=?, stage=COALESCE(?,stage), owner=COALESCE(?,owner), heat=COALESCE(?,heat), updated=? WHERE id=?", (name, stage, owner, heat, time.time(), ex["id"]))
            return self.get(ex["id"])
        cid = "crm_DEMO_" + uuid.uuid4().hex[:8]
        db.x("INSERT INTO crm_contacts VALUES(?,?,?,?,?,?,?,?,1)", (cid, name, email, stage, owner, heat, json.dumps(tags or []), time.time())); return self.get(cid)
    def move_stage(self, cid, stage):
        assert stage in STAGES; db.x("UPDATE crm_contacts SET stage=?, updated=? WHERE id=?", (stage, time.time(), cid)); return self.get(cid)
    def set_fields(self, cid, **f):
        for k, v in f.items():
            if k in ("stage", "owner", "heat", "name"): db.x(f"UPDATE crm_contacts SET {k}=? WHERE id=?", (v, cid))
        return self.get(cid)
    def add_note(self, cid, body, author="agent"): return db.x("INSERT INTO crm_notes(contact_id,body,author,ts) VALUES(?,?,?,?)", (cid, body, author, time.time()))
    def create_task(self, cid, title, assignee, due): return db.x("INSERT INTO crm_tasks(contact_id,title,assignee,due,ts) VALUES(?,?,?,?,?)", (cid, title, assignee, due, time.time()))
    def delete_contact(self, cid): db.x("DELETE FROM crm_contacts WHERE id=?", (cid,))
