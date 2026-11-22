"""g21 (GA-42) + U-07: erase a contact everywhere, complete an account deletion, receipts, salted suppression hash. Offline only."""
import base64, json, time, uuid

import pytest
from fastapi.testclient import TestClient

from operator_ai import db, erasure, lifecycle, tenancy, action_safety
from tests.test_cm_add_c87_u import _member, _app


def _dump_has(value):
    """Every table in the bound database, as text: does any cell still hold `value`?"""
    for t in db.q("SELECT name FROM sqlite_master WHERE type='table'"):
        n = t["name"]
        if n.startswith("sqlite_") or n in ("erased_contacts", "erase_receipts"): continue
        for r in db.q(f'SELECT * FROM "{n}"'):
            if value.lower() in json.dumps(r, default=str).lower(): return n
    return None


def _seed_contact(m, email, phone):
    from operator_ai import threads
    with tenancy.use(m["t"]):
        db.init(); threads.init()
        db.x("CREATE TABLE IF NOT EXISTS leads_probe(id INTEGER PRIMARY KEY, name TEXT, email TEXT, phone TEXT, meta TEXT)")
        db.x("INSERT INTO leads_probe(name,email,phone,meta) VALUES(?,?,?,?)", ("Pat", email.upper(), phone, json.dumps({"form": {"email": email}})))
        db.x("INSERT INTO leads_probe(name,email,phone,meta) VALUES(?,?,?,?)", ("Other", "keep.me@example.invalid", "+44 7700 900999", "{}"))
        db.enqueue("run1", "sales", "email", "email", email, "Hi Pat", "Body for Pat", {})
        db.audit("owner", "lead_added", email, f"phone {phone}")
        lifecycle.record(email, "opted_in") if hasattr(lifecycle, "record") else None
        threads.upload({"username": m["email"], "role": "owner"}, "list.csv",
                       base64.b64encode(f"name,email\nPat,{email}\nOther,keep.me@example.invalid\n".encode()).decode())
        d = tenancy.tenant_dir(m["t"]) / "agent_memory"; d.mkdir(exist_ok=True)
        (d / "note.json").write_text(json.dumps({"who": email, "tel": phone, "other": "keep.me@example.invalid"}))


def test_g21_erase_contact_everywhere_receipt_and_suppression():
    m = _member("g21")
    email = f"pat.{uuid.uuid4().hex[:6]}@example.invalid"; phone = "+44 7700 900" + str(uuid.uuid4().int)[:3]
    _seed_contact(m, email, phone)
    c = m["c"]
    assert c.post("/api/office/contacts/erase", json={"email": email}).status_code == 400          # typed confirm required
    r = c.post("/api/office/contacts/erase", json={"email": email, "phone": phone, "confirm": "ERASE"})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["erased"] and out["verified"] and out["left_after_erase"] == 0 and out["suppressed"] == 2
    assert out["receipt"].startswith("ER") and out["receipt"] in out["message"]
    assert out["deleted"].get("leads_probe") == 1 and out["deleted"].get("queue") >= 1 and out["redacted"].get("audit") >= 1
    with tenancy.use(m["t"]):
        assert _dump_has(email) is None and _dump_has(phone.replace(" ", "")) is None
        assert db.q("SELECT COUNT(*) n FROM leads_probe", one=True)["n"] == 1                       # the other contact is untouched
        assert _dump_has("keep.me@example.invalid")
        txt = (tenancy.tenant_dir(m["t"]) / "agent_memory" / "note.json").read_text()
        assert email not in txt and "keep.me@example.invalid" in txt
        h = db.q("SELECT hash FROM erased_contacts", one=False)
        assert h and all(email not in x["hash"] for x in h)                                          # only the salted hash is stored
        # future sends are suppressed on every path
        assert erasure.is_erased(email) and erasure.is_erased(email.upper()) and erasure.is_erased(phone)
        assert action_safety.never_contact(f"Pat <{email}>")
        assert not lifecycle.consent(email)["ok"] and "erased" in lifecycle.consent(email)["reasons"]
        assert not erasure.is_erased("keep.me@example.invalid")
    rc = c.get("/api/office/erase-receipts").json()["receipts"]
    assert rc[0]["code"] == out["receipt"] and email not in json.dumps(rc)


def test_g21_team_member_cannot_erase_and_bad_input_is_refused():
    from tests.test_cm_add_c87_u import _team_user
    m = _member("g21b")
    setter = _team_user(m, "setter")
    assert setter.post("/api/office/contacts/erase", json={"email": "x@example.invalid", "confirm": "ERASE"}).status_code == 403
    assert m["c"].post("/api/office/contacts/erase", json={"email": "not-an-email", "confirm": "ERASE"}).status_code == 400
    assert m["c"].post("/api/office/contacts/erase", json={"confirm": "ERASE"}).status_code == 400


def test_u07_account_deletion_completes_with_receipt_and_suppression(monkeypatch):
    from operator_ai import office
    m = _member("u7e")
    d = m["c"].post("/api/office/workspace-data/delete-account", json={"confirm": "DELETE MY ACCOUNT"}).json()
    code = d["code"]; tid = m["t"]
    with db.use(db.DB):   # an early erase is refused: the member can still cancel
        with pytest.raises(ValueError):
            erasure.complete_delete({"username": "owner", "role": "owner"}, code, code)
        db.x("UPDATE data_deletion_requests SET created=? WHERE code=?", (time.time() - 8 * 86400, code))
    with pytest.raises(ValueError):
        erasure.complete_delete({"username": "owner", "role": "owner"}, code, "WRONG")
    folder = tenancy.root() / tid
    assert folder.exists()
    out = erasure.complete_delete({"username": "owner", "role": "owner"}, code, code)
    assert out["deleted"] and out["verified"], {k: out[k] for k in ("left_after_erase", "platform_deleted", "platform_redacted", "workspace_folders_deleted")}
    assert out["verified"] and out["receipt"].startswith("ER") and out["suppressed"] >= 1
    assert erasure._folder_left(folder) == 0 and tenancy.get(tid) is None   # Windows may keep an emptied file open; Linux removes the folder and tenancy.login_tenant(m["email"]) is None
    with db.use(db.DB):
        assert db.q("SELECT status FROM data_deletion_requests WHERE code=?", (code,), one=True)["status"] == "deleted"
        assert erasure.is_erased(m["email"])
    assert action_safety.never_contact(m["email"])
    page = TestClient(_app()).get(f"/data-deletion/status?code={code}").text
    assert "Completed" in page and out["receipt"] in page
    with pytest.raises(ValueError):   # a second run does nothing
        erasure.complete_delete({"username": "owner", "role": "owner"}, code, code)
    with db.use(db.DB):
        q = office.deletion_queue()
    assert any(r["code"] == code and r["status"] == "deleted" for r in q["requests"])


def test_u07_member_cannot_reach_the_platform_erase_route():
    m = _member("u7f")
    d = m["c"].post("/api/office/workspace-data/delete-account", json={"confirm": "DELETE MY ACCOUNT"}).json()
    r = m["c"].post("/api/office/deletion-requests/complete", json={"code": d["code"], "confirm": d["code"]})
    assert r.status_code == 403
    m["c"].post("/api/office/workspace-data/delete-account/cancel", json={"code": d["code"]})
