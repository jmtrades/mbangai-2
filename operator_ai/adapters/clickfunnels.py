"""Mock ClickFunnels adapter (DEMO only). Same shape a real CF connector would implement.
Writes are proposed into the approval queue — never sent live from chat."""
import json, time, uuid
from .. import db

SCHEMA = [
    "CREATE TABLE IF NOT EXISTS cf_contacts(id TEXT PRIMARY KEY, email TEXT, name TEXT, tags TEXT, updated REAL, demo INTEGER DEFAULT 1)",
    "CREATE TABLE IF NOT EXISTS cf_orders(id TEXT PRIMARY KEY, contact_id TEXT, product TEXT, amount REAL, status TEXT, updated REAL)",
    "CREATE TABLE IF NOT EXISTS cf_funnels(id TEXT PRIMARY KEY, name TEXT, url TEXT, steps TEXT, demo INTEGER DEFAULT 1)",
]

class MockClickFunnels:
    name = "mock-clickfunnels"
    mode = "mock"
    def __init__(self):
        for s in SCHEMA: db.x(s)
        if not db.q("SELECT 1 FROM cf_funnels LIMIT 1", one=True):
            db.x("INSERT INTO cf_funnels VALUES(?,?,?,?,1)",
                 ("cf_fun_demo", "DEMO Webinar Funnel", "https://example.com/demo-funnel",
                  json.dumps(["optin", "confirm", "watch", "apply"])))
    def list_funnels(self): return db.q("SELECT * FROM cf_funnels")
    def upsert_contact(self, email, name="", tags=None):
        ex = db.q("SELECT * FROM cf_contacts WHERE email=?", (email,), one=True)
        if ex:
            db.x("UPDATE cf_contacts SET name=?, tags=?, updated=? WHERE id=?",
                 (name or ex["name"], json.dumps(tags or []), time.time(), ex["id"]))
            return self.get_contact(ex["id"])
        cid = "cf_DEMO_" + uuid.uuid4().hex[:8]
        db.x("INSERT INTO cf_contacts VALUES(?,?,?,?,?,1)", (cid, email, name, json.dumps(tags or ["DEMO"]), time.time()))
        return self.get_contact(cid)
    def get_contact(self, cid): return db.q("SELECT * FROM cf_contacts WHERE id=?", (cid,), one=True)
    def record_order(self, contact_id, product, amount, status="pending"):
        oid = "cf_ord_DEMO_" + uuid.uuid4().hex[:6]
        db.x("INSERT INTO cf_orders VALUES(?,?,?,?,?,?)", (oid, contact_id, product, float(amount), status, time.time()))
        return db.q("SELECT * FROM cf_orders WHERE id=?", (oid,), one=True)
