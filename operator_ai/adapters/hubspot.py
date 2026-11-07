"""Mock HubSpot CRM adapter (DEMO only). Contacts + deals mirror HubSpot's shapes; nothing leaves the box.

CAPABILITIES says exactly what this is: DEMO/mock storage. It is NOT a HubSpot connection, NOT a live export, and NOT proof
that a HubSpot -> GoHighLevel migration works against real accounts. operator_ai/migration.py consumes export_inventory()
as a CONTROLLED fixture; a licensed read-only export from a real source account belongs to the Builder (never raw logins)."""
import json, time, uuid
from .. import db

CAPABILITIES = {
    "mode": "DEMO", "mock": True, "live": False,
    "label": "DEMO/mock HubSpot-shaped contact + deal storage (fictional data); not a HubSpot connection",
    "live_export": False, "live_import": False, "read_only_inventory": True,
    "migration_proof": False, "evidence": "CONTROLLED fixture, not live HubSpot proof",
    "credentials": "none held; a real export needs Builder-held read-only credentials (reference only, never raw logins)",
}

SCHEMA = [
    "CREATE TABLE IF NOT EXISTS hs_contacts(id TEXT PRIMARY KEY, email TEXT, firstname TEXT, lastname TEXT, lifecycle TEXT, updated REAL, demo INTEGER DEFAULT 1)",
    "CREATE TABLE IF NOT EXISTS hs_deals(id TEXT PRIMARY KEY, contact_id TEXT, name TEXT, amount REAL, stage TEXT, updated REAL)",
]
STAGES = ["appointmentscheduled", "qualifiedtobuy", "presentationscheduled", "decisionmakerboughtin", "contractsent", "closedwon", "closedlost"]

class MockHubSpot:
    name = "mock-hubspot"
    mode = "mock"
    capabilities = CAPABILITIES
    def __init__(self):
        for s in SCHEMA: db.x(s)
    def upsert_contact(self, email, firstname="", lastname="", lifecycle="lead"):
        ex = db.q("SELECT * FROM hs_contacts WHERE email=?", (email,), one=True)
        if ex:
            db.x("UPDATE hs_contacts SET firstname=?, lastname=?, lifecycle=?, updated=? WHERE id=?",
                 (firstname or ex["firstname"], lastname or ex["lastname"], lifecycle, time.time(), ex["id"]))
            return self.get_contact(ex["id"])
        cid = "hs_DEMO_" + uuid.uuid4().hex[:8]
        db.x("INSERT INTO hs_contacts VALUES(?,?,?,?,?,?,1)", (cid, email, firstname, lastname, lifecycle, time.time()))
        return self.get_contact(cid)
    def get_contact(self, cid): return db.q("SELECT * FROM hs_contacts WHERE id=?", (cid,), one=True)
    def create_deal(self, contact_id, name, amount, stage="appointmentscheduled"):
        assert stage in STAGES
        did = "hs_deal_DEMO_" + uuid.uuid4().hex[:6]
        db.x("INSERT INTO hs_deals VALUES(?,?,?,?,?,?)", (did, contact_id, name, float(amount), stage, time.time()))
        return db.q("SELECT * FROM hs_deals WHERE id=?", (did,), one=True)
    def move_deal(self, did, stage):
        assert stage in STAGES
        db.x("UPDATE hs_deals SET stage=?, updated=? WHERE id=?", (stage, time.time(), did))
        return db.q("SELECT * FROM hs_deals WHERE id=?", (did,), one=True)
    def export_inventory(self):
        """Read-only inventory of this DEMO box in migration source-item shape. Reads only; never edits the source rows."""
        contacts = [{"kind": "contact", "id": r["id"], "email": r["email"], "firstname": r["firstname"], "lastname": r["lastname"],
                     "lifecycle": r["lifecycle"], "demo": bool(r["demo"])} for r in db.q("SELECT * FROM hs_contacts ORDER BY updated")]
        deals = [{"kind": "deal", "id": r["id"], "contact_id": r["contact_id"], "name": r["name"], "amount": r["amount"], "stage": r["stage"]}
                 for r in db.q("SELECT * FROM hs_deals ORDER BY updated")]
        return {"label": "DEMO", "controlled": True, "evidence": CAPABILITIES["evidence"], "source_platform": "hubspot",
                "source_account_id": "hs_DEMO_account", "stages": list(STAGES), "items": contacts + deals}
