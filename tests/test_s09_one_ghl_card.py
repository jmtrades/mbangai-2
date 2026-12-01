"""S9 [HIGH] (sandbox wiring run, 1 Dec 2026): one GoHighLevel connection card with one approval policy.

At 596beae5 there were two cards for the same thing ("ghl": goal engine + voice setter, behind a box-only switch; "ghl_full": chat
+ executor hub), the owner pasted the token twice, and the two applied different approval policies (one held every write, the other
ran contact upserts and deal changes immediately)."""
import pytest
from operator_ai import db, connections, settings, exec_hub as hub
from tests import sbx_kit as K
from tests.standins import ghl as SG


@pytest.fixture
def env(monkeypatch, standins):
    K.sandbox_env(monkeypatch); K.real_owner()
    monkeypatch.setattr(hub, "SYNC", True)
    with db.use(db.DB):
        for cid in ("ghl", "ghl_full"): connections.clear(cid, "test")
        settings.put("live_ghl_enabled", False, "box"); settings.put("ghl_live_locked", False, "box"); settings.put("ex_live_ghl_full", None, "test"); settings.put(hub.GHL_INTERNAL_STANDING, False, "test")
    yield standins


def test_single_ghl_card_and_policy(env):
    from operator_ai.adapters import ghl
    g = env.ghl; o = K.real_owner()
    # ---- ONE card: the token is pasted once and every path sees it
    cards = [c for c in o.get("/api/owner/connections").json()["connections"] if "highlevel" in c["label"].lower() or c["id"].startswith("ghl")]
    assert [c["id"] for c in cards] == ["ghl"] and cards[0]["label"] == "GoHighLevel", cards
    assert {f["id"] for f in cards[0]["fields"]} == {"private_token", "location_id", "calendar_id", "pipeline_id"}
    assert "ALWAYS waits for your tap" in cards[0]["how"]                                           # the card quotes the policy table
    r = o.post("/api/owner/connections/ghl", json={"values": {"private_token": SG.TOKEN, "location_id": K.SANDBOX_LOC}}); assert r.status_code == 200, r.text
    with db.use(db.DB):
        hub.load_areas()
        assert hub.AREAS["ghl_full"]["conn"] == "ghl" and "ghl_full" not in connections.CONN
        assert connections.get("ghl_full", "token") == SG.TOKEN == connections.get("ghl", "private_token") and connections.has("ghl_full")
        assert connections.generation("ghl_full") == connections.generation("ghl")
        # the old second name still works for a caller that uses it, and lands in the same entry
        g0 = connections.generation("ghl")
        connections.save("ghl_full", {"token": SG.TOKEN, "location_id": K.SANDBOX_LOC}, "test")
        assert connections.generation("ghl") == g0 and set(connections._load()) >= {"ghl"} and "ghl_full" not in connections._load()
        # ---- ONE live switch, read by both paths
        settings.put("ex_live_ghl_full", False, "test")
        assert ghl.gates()["ok"] is False and hub.mode("ghl_full") != "live" and ghl.adapter().mode != "live"
        settings.put("ex_live_ghl_full", True, "test")
        assert ghl.gates()["ok"] is True and hub.mode("ghl_full") == "live" and ghl.adapter().mode == "live"
        settings.put("ghl_live_locked", True, "box")                                                # the box's extra lock switches BOTH off
        assert ghl.gates()["ok"] is False and hub.mode("ghl_full") != "live"
        settings.put("ghl_live_locked", False, "box")
        assert ghl.gates()["ok"] is True and hub.mode("ghl_full") == "live"
        # ---- ONE policy table: every op classifies the same whichever path names it
        same = {"read": [("pipeline", None)],
                "internal": [("upsert_contact", None), ("create_contact", None), ("tag", None), ("note", None), ("add_note", None), ("opportunity", None), ("move_stage", None),
                             ("create_crm_field", None), ("book", {"notify": False})],
                "person": [("enroll", None), ("message", None), ("book", {"notify": True}), ("something_new", None)]}
        for cls, ops in same.items():
            for op, p in ops: assert hub.ghl_class(op, p) == cls, (op, cls)
        slots = [s for day in g.free_slot_starts().values() for s in day]
        chat = {"upsert_contact": {"email": "test+70@example.invalid", "tags": ["MBANG-TEST"]}, "tag": {"contact_id": g.jane, "tags": ["MBANG-TEST"]},
                "note": {"contact_id": g.jane, "body": "MBANG-TEST note"}, "opportunity": {"pipeline_id": SG.PIPE, "stage_id": SG.STG_NEW, "name": "MBANG-TEST deal", "contact_id": g.jane},
                "book": {"calendar_id": SG.CAL, "contact_id": g.jane, "start": slots[0], "title": "MBANG-TEST quiet"}}
        # live: an internal CRM change waits for ONE tap ...
        for op, p in chat.items():
            a = hub.propose("ghl_full", op, p, K.OWNER); assert a["status"] == "awaiting" and a["summary"]["gate"] == "write", (op, a)
            hub.decide(a["id"], "rejected", K.OWNER)
        # ... the goal-engine / voice-setter path classifies the same ops the same way
        q = ghl.propose("add_note", {"contact_id": g.jane, "body": "MBANG-TEST adapter note"}, "sbx-owner")
        import json
        assert json.loads(db.q("SELECT meta FROM queue WHERE id=?", (q["queue_id"],), one=True)["meta"])["policy"] == "internal"
        q = ghl.propose("book", {"calendar_id": SG.CAL, "contact_id": g.jane, "start": slots[1], "end": slots[1], "title": "MBANG-TEST notify", "notify": True}, "sbx-owner")
        assert json.loads(db.q("SELECT meta FROM queue WHERE id=?", (q["queue_id"],), one=True)["meta"])["policy"] == "person"
        assert [r_ for r_ in g.requests if r_["method"] not in ("GET",) and "/contacts/search" not in r_["path"]] == []      # nothing was written yet
        # ... unless the owner turns on standing permission for internal CRM changes
        with pytest.raises(PermissionError): hub.set_ghl_internal_standing(True, {"role": "coach", "username": "coach"})
        hub.set_ghl_internal_standing(True, K.OWNER)
        a = hub.propose("ghl_full", "tag", {"contact_id": g.jane, "tags": ["MBANG-TEST", "standing"]}, K.OWNER); assert a["status"] == "done", a
        # a person-reaching action ALWAYS waits for the tap: standing permission never covers it
        for op, p in (("message", {"contact_id": g.jane, "type": "SMS", "message": "MBANG-TEST never auto"}), ("enroll", {"contact_ids": [g.jane], "workflow_id": SG.WF}),
                      ("book", {"calendar_id": SG.CAL, "contact_id": g.jane, "start": slots[2], "title": "MBANG-TEST notify", "notify": True})):
            a = hub.propose("ghl_full", op, p, K.OWNER); assert a["status"] == "awaiting" and a["summary"]["gate"] == "send", (op, a)
        assert g.sent("POST", "/conversations/messages") == [] and g.enrolments == [] and g.sent("POST", "/calendars/events/appointments") == []
        hub.set_ghl_internal_standing(False, K.OWNER)
    assert env.violations == []


def test_practice_runs_internal_changes_and_still_holds_person_actions(env):
    from operator_ai import tenancy
    from tests.exec_fakes import tenant, OWNER
    with tenancy.use(tenant()):                                    # a workspace with no GoHighLevel connected: labelled practice
        assert hub.mode("ghl_full") == "practice"
        for op, p in (("upsert_contact", {"email": "sam@example.com"}), ("tag", {"contact_id": "C1", "tags": ["lead"]}), ("note", {"contact_id": "C1", "body": "x"})):
            assert hub.propose("ghl_full", op, p, OWNER)["status"] == "done", op
        for op, p in (("message", {"contact_id": "C1", "type": "SMS", "message": "hi"}), ("enroll", {"contact_ids": ["C1"], "workflow_name": "nurture"})):
            assert hub.propose("ghl_full", op, p, OWNER)["status"] == "awaiting", op


def test_ghl_card_migration(env):
    with db.use(db.DB):
        # a vault from before S9: BOTH cards filled in (the owner had pasted the token twice), each with its own generation, one OAuth grant
        v = connections._load()
        v["ghl"] = {"private_token": "pit-TEST-NOT-REAL-fake-old-first-card", "location_id": K.SANDBOX_LOC, "calendar_id": SG.CAL, "pipeline_id": SG.PIPE}
        v["ghl_full"] = {"token": SG.TOKEN, "location_id": K.SANDBOX_LOC}
        v.setdefault("_gen", {}).update({"ghl": 3, "ghl_full": 5})
        v.setdefault("_oauth", {})["ghl_full"] = {"provider": "leadconnector", "account": K.SANDBOX_LOC, "refresh_token": "rt-TEST-NOT-REAL-fake"}
        v.setdefault("_identity", {})["ghl_full"] = {"provider": "leadconnector", "account": f"MBang AI Sandbox ({K.SANDBOX_LOC})", "verified": True}
        v.setdefault("_state", {}).pop("ghl", None); v["_state"].pop("ghl_full", None)
        connections._save(v)
        m = connections._load()                                                                     # migrated automatically on read
        assert "ghl_full" not in m and m["ghl"] == {"private_token": SG.TOKEN, "location_id": K.SANDBOX_LOC, "calendar_id": SG.CAL, "pipeline_id": SG.PIPE}   # nothing lost
        assert m["_gen"]["ghl"] == 6 and "ghl_full" not in m["_gen"]                               # the generation moved ONCE (max(3, 5) + 1)
        assert m["_oauth"]["ghl"]["refresh_token"] == "rt-TEST-NOT-REAL-fake" and "ghl_full" not in m["_oauth"]
        assert m["_identity"]["ghl"]["verified"] is True and "ghl_full" not in m["_identity"]
        assert connections._load()["_gen"]["ghl"] == 6                                              # reading again does not move it again
        connections.save("ghl", {"calendar_id": SG.CAL}, "test")                                    # an identical re-save writes the merged shape back ...
        assert connections.generation("ghl") == 6 and connections.generation("ghl_full") == 6     # ... and still has not moved it
        raw = connections._open(connections._path().read_bytes()); assert "ghl_full" not in raw and raw["_gen"]["ghl"] == 6
        assert connections.has("ghl") and connections.get("ghl_full", "token") == SG.TOKEN
