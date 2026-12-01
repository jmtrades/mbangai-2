"""S6 [HIGH] (sandbox wiring run, 1 Dec 2026): qualification no longer breaks on GoHighLevel standard fields.

At 596beae5 the approved "create CRM field(s) consent_marketing, email, injury_area, pain_duration" card created consent_marketing
(as TEXT), then POST {"name":"email"} got HTTP 400 "You cannot create a Custom Field with the same name as an existing Standard
Field ...": the step went "blocked", injury_area and pain_duration were never created and the goal waited forever."""
import time
import pytest
from operator_ai import db, tenancy, goals, goal_engine as GE, goal_adapters as GA
from tests import sbx_kit as K
from tests.exec_fakes import tenant, OWNER


@pytest.fixture
def env(monkeypatch, standins):
    K.sandbox_env(monkeypatch); K.real_owner(); K.connect_ghl()
    yield standins


def _card(a, payload, by="sbx-owner"):
    ph = GE._h(payload); stamp = a.stamps()
    qid = db.enqueue(None, "goal:test", GA.SystemAdapter.APPROVAL_KIND, "crm", str(stamp["crm"]["account"]), "create CRM field(s)",
                     "MBANG-TEST approval card for one CRM change", meta={"payload_hash": ph, "stamp": stamp, "prospect_facing": False, "opener": False})
    db.x("UPDATE queue SET status='approved', decided=?, decided_by=? WHERE id=?", (time.time(), by, qid))
    return ph


def test_qualification_maps_standard_fields(env):
    from operator_ai.adapters import ghl
    g = env.ghl
    with db.use(db.DB):
        from operator_ai import connections
        connections.set_identity("ghl", "ghl", K.SANDBOX_LOC, True)
        a = GA.get("system"); live = a._live_crm(); assert live is not None
        have = a._crm_fields(live)
        # the form's fields map onto GoHighLevel's standard contact fields: nothing standard is ever "missing"
        mapping = {f: next((c for c in GE.SYN[f] if c in have), None) for f in GE.FORM_FIELDS}
        assert mapping["email"] == "email" and mapping["first_name"] and mapping["phone"] == "phone", mapping
        missing = [f for f in GE.FORM_FIELDS if not mapping[f] and (f in GE.REQUIRED or f in ("injury_area", "pain_duration"))]
        assert missing == ["consent_marketing", "injury_area", "pain_duration"], missing
        assert a.crm_field_exists("email") and a.crm_field_exists("firstName") and a.crm_field_exists("postal_code")
        # even if a plan asks for "email" (as the 596beae5 card did), no custom field with a standard name is ever POSTed
        fields = ["consent_marketing", "email", "injury_area", "pain_duration"]
        ph = _card(a, {"create_fields": fields, "account": a.stamps()["crm"]["account"]})
        g.fail("POST", "/customFields", 400, {"statusCode": 400, "message": "Custom field limit reached for MBANG-TEST"})   # one field is refused ...
        out = {}
        for f in ["consent_marketing", "injury_area", "email", "pain_duration"]:
            try: out[f] = a.create_crm_field(f, "text", ph)
            except ghl.CrmRefused as e: out[f] = e
        posts = g.bodies("POST", "/customFields")
        assert [p["name"] for p in posts] == ["consent_marketing", "injury_area", "pain_duration"], posts          # no POST for "email"
        assert out["email"]["state"] == "standard" and out["email"]["standard"] == "email"
        assert isinstance(out["consent_marketing"], ghl.CrmRefused) and "Custom field limit reached" in str(out["consent_marketing"])   # GoHighLevel's own words
        assert out["injury_area"]["id"] and out["pain_duration"]["id"]                                              # ... the others are still created
        assert posts[0]["dataType"] == "CHECKBOX" and posts[1]["dataType"] == "TEXT" and posts[2]["dataType"] == "TEXT"   # a yes/no consent is a checkbox
        # read back after creation
        assert a.crm_field_exists("injury_area") and a.crm_field_exists("pain_duration") and not a.crm_field_exists("consent_marketing")
        # the real 400 GoHighLevel gives for a standard name, should anything ever send one
        with pytest.raises(Exception) as ei: live._req("POST", f"/locations/{live.loc}/customFields", json={"name": "email", "dataType": "TEXT"})
        assert "same name as an existing Standard Field" in ghl.provider_message(ei.value)
    assert env.violations == []


def test_field_types_are_inferred_from_the_name():
    from operator_ai.adapters.ghl import field_type as ft, standard_field as sf
    assert ft("consent_marketing") == "CHECKBOX" and ft("marketing_opt_in") == "CHECKBOX" and ft("ready_to_book", "bool") == "CHECKBOX"
    assert ft("preferred_date") == "DATE" and ft("number_of_sessions") == "NUMERICAL" and ft("injury_notes") == "LARGE_TEXT"
    assert ft("injury_area") == "TEXT" and ft("pain_duration") == "TEXT" and ft("budget_band") == "TEXT"
    assert sf("email") == "email" and sf("First Name") == "firstName" and sf("postal_code") == "postalCode" and sf("injury_area") is None


def test_one_refused_field_does_not_block_the_others():
    """The goal engine's own loop (controlled adapter): the CRM refuses one field; the rest are created, the step finishes and the
    refusal is a blocker that names the field."""
    from operator_ai.adapters.ghl import CrmRefused
    from tests.test_goal_scenarios import physio, steps, events, A_GOAL

    class Refusing(GA.ControlledAdapter):
        def create_crm_field(self, name, kind, payload_hash):
            if name == "injury_area": raise CrmRefused("You cannot create a Custom Field with the same name as an existing Standard Field.", 400)
            return super().create_crm_field(name, kind, payload_hash)

    goals._INFLIGHT.clear()
    with tenancy.use(tenant()):
        a = Refusing("physio-S6", physio(crm={"fields": ["first_name", "email", "phone"]})); GA.register("physio-S6", a)
        try:
            v = GE.intake(OWNER, {**A_GOAL, "adapter": "physio-S6"}); gid = v["id"]
            for q in v.get("questions") or []: v = GE.answer(OWNER, gid, q["id"], "offer_record")
            v = GE.view(OWNER, GE.drive(gid)["id"])
            card = db.q("SELECT * FROM queue WHERE kind='goal-external-change'", one=True)
            assert card and all(f in card["subject"] for f in ("consent_marketing", "injury_area", "pain_duration")), card
            GE.approve_plan(OWNER, gid, v["version"]); db.decide(card["id"], "approved", by="boss")
            v = GE.view(OWNER, GE.drive(gid)["id"])
            assert sorted(w["name"] for w in a.writes) == ["consent_marketing", "pain_duration"], a.writes          # the other two were still created
            assert steps(v)["crm_fields"] == "done", steps(v)                                                       # the goal moves on
            blockers = [e for e in events(gid) if e["kind"] == "blocker"]
            assert any("injury_area" in str(e) and "Standard Field" in str(e) for e in blockers), blockers          # shown, in the provider's words
        finally: GA.unregister("physio-S6")
