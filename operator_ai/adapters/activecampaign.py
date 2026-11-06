"""Mock ActiveCampaign adapter (DEMO only). Contacts + lists + tags; nothing leaves the box."""
import json, time, uuid
from .. import db

SCHEMA = [
    "CREATE TABLE IF NOT EXISTS ac_contacts(id TEXT PRIMARY KEY, email TEXT, first_name TEXT, last_name TEXT, tags TEXT, updated REAL, demo INTEGER DEFAULT 1)",
    "CREATE TABLE IF NOT EXISTS ac_lists(id TEXT PRIMARY KEY, name TEXT, demo INTEGER DEFAULT 1)",
    "CREATE TABLE IF NOT EXISTS ac_list_members(list_id TEXT, contact_id TEXT, PRIMARY KEY(list_id, contact_id))",
]

class MockActiveCampaign:
    name = "mock-activecampaign"
    mode = "mock"
    def __init__(self):
        for s in SCHEMA: db.x(s)
        if not db.q("SELECT 1 FROM ac_lists LIMIT 1", one=True):
            db.x("INSERT INTO ac_lists VALUES(?,?,1)", ("ac_list_demo", "DEMO Webinar Registrants"))
    def upsert_contact(self, email, first_name="", last_name="", tags=None):
        ex = db.q("SELECT * FROM ac_contacts WHERE email=?", (email,), one=True)
        if ex:
            db.x("UPDATE ac_contacts SET first_name=?, last_name=?, tags=?, updated=? WHERE id=?",
                 (first_name or ex["first_name"], last_name or ex["last_name"], json.dumps(tags or []), time.time(), ex["id"]))
            return self.get_contact(ex["id"])
        cid = "ac_DEMO_" + uuid.uuid4().hex[:8]
        db.x("INSERT INTO ac_contacts VALUES(?,?,?,?,?, ?,1)", (cid, email, first_name, last_name, json.dumps(tags or ["DEMO"]), time.time()))
        return self.get_contact(cid)
    def get_contact(self, cid): return db.q("SELECT * FROM ac_contacts WHERE id=?", (cid,), one=True)
    def add_to_list(self, contact_id, list_id="ac_list_demo"):
        db.x("INSERT OR IGNORE INTO ac_list_members VALUES(?,?)", (list_id, contact_id))
        return {"list_id": list_id, "contact_id": contact_id}
    def list_contacts(self, list_id="ac_list_demo"):
        return db.q("SELECT c.* FROM ac_contacts c JOIN ac_list_members m ON m.contact_id=c.id WHERE m.list_id=?", (list_id,))
