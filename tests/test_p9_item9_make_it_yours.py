"""P9 #9: onboarding's "Make it yours" step saves the fields the builders read (niche, offer type, currency, deliverables, pain, method,
stage, clients, revenue, lead-gen channels, competitors, objections), mirrors them to memory, uses the member's currency (no assumed
£/$), counts completeness over every builder field, and positioning "Save to my profile" writes niche/mechanism/messaging with
provenance. A member who finished both steps gets no 'people like you' / 'this' in builder output."""
import json, uuid
import pytest
from fastapi import HTTPException
from operator_ai import tenancy, db, workers, member_onboard as MO, member_memory as mm, positioning as PO, ops_features as F

PW = "correct-horse-battery-1"
BUSINESS = {"business_name": "Hablamos", "offer": "1:1 conversational Spanish lessons", "price": "300"}
AUDIENCE = {"avatar": "professionals moving to Spain", "result": "hold a real conversation in 90 days"}
YOURS = {"niche": "Spanish for expats", "offer_type": "coaching", "currency": "eur", "deliverables": "weekly 1:1 calls, a phrase bank",
         "pain": "freezing up when someone replies in Spanish", "mechanism": "", "stage": "first", "clients": "2", "monthly_revenue": "900",
         "lead_gen": ["dms", "content"], "competitors": "https://example.invalid/a", "objections": "no time; tried apps before"}


@pytest.fixture
def u():
    with db.use(db.DB): db.init()
    t = f"my{uuid.uuid4().hex[:8]}"; email = f"{t}@example.invalid"
    tenancy.provision(t, f"Yours Co {t} (TEST DELETE ME)", "client", owner_username=email, owner_password=PW)
    with tenancy.use(t):
        db.init(); workers.init()
        yield {"username": email, "role": "owner", "display": "Sam"}


def _onboard(u):
    MO.post_onboard({"step": "business", "data": BUSINESS}, u=u)
    MO.post_onboard({"step": "audience", "data": AUDIENCE}, u=u)
    return MO.post_onboard({"step": "yours", "data": YOURS}, u=u)


def test_make_it_yours_step_exists_and_is_skippable(u):
    st = MO.state(u)
    step = next(s for s in st["steps"] if s["id"] == "yours")
    ids = [f["id"] for f in step["fields"]]
    for k in ("niche", "offer_type", "currency", "deliverables", "pain", "mechanism", "stage", "clients", "monthly_revenue", "lead_gen", "competitors", "objections"):
        assert k in ids, k
    assert not any(f["required"] for f in step["fields"])
    stage = next(f for f in step["fields"] if f["id"] == "stage")
    assert [o["label"] for o in stage["options"]][1:] == ["No clients yet", "1–3 clients", "Steady clients", "Scaling with a team"]
    assert next(f for f in step["fields"] if f["id"] == "mechanism")["hint"].startswith("Leave blank")


def test_fields_saved_mirrored_and_currency_used(u):
    _onboard(u)
    d = workers.get_profile(u["username"])["data"]
    assert d["currency"] == "EUR" and d["stage"] == "first" and d["offer_type"] == "coaching" and d["lead_gen"] == "dms, content"
    assert d["clients"] == 2 and d["monthly_revenue"] == 900 and d["niche"] == "Spanish for expats"
    mem = " ".join(r["text"] for r in mm.list_(u["username"]))
    assert "Spanish for expats" in mem and "freezing up" in mem
    assert workers.money(d, 300) == "€300" and workers.money({}, 300) == "300"   # no assumed £/$
    assert PO._money(PO.member_facts(u["username"]), 300) == "€300"
    assert PO._money({}, 300) == "300"


def test_bad_choice_is_rejected(u):
    MO.post_onboard({"step": "business", "data": BUSINESS}, u=u)
    with pytest.raises(HTTPException): MO.post_onboard({"step": "yours", "data": {"stage": "unicorn"}}, u=u)
    with pytest.raises(HTTPException): MO.post_onboard({"step": "yours", "data": {"lead_gen": ["carrier pigeon"]}}, u=u)


def test_completeness_counts_builder_fields(u):
    st = MO.post_onboard({"step": "business", "data": BUSINESS}, u=u)
    assert st["total"] == len(MO.BUILDER_FIELDS) and st["total"] > 23
    miss = {m["id"]: m for m in st["builder_missing"]}
    for k in ("niche", "mechanism", "pain", "deliverables", "monthly_revenue", "clients", "close_rate", "show_rate", "ad_spend"):
        assert k in miss and miss[k]["unlocks"], k
    st2 = _onboard(u)
    assert st2["filled"] > st["filled"] and "niche" not in {m["id"] for m in st2["builder_missing"]}


def test_positioning_save_to_profile_with_provenance(u):
    _onboard(u)
    workers.put_profile(u["username"], {"mechanism": "Speak-First Method"}, "test")
    out = F.pos_cpo(u, {"member": {}})
    saved = F.pos_save(u, {})
    assert saved["provenance"].startswith("positioning:") and saved["saved"]
    d = workers.get_profile(u["username"])["data"]
    for k in saved["saved"]: assert d["_prov"][k] == saved["provenance"]
    assert "mechanism" in saved["saved"] and "niche" in saved["saved"]


def test_no_generic_fallbacks_after_both_steps(u):
    from operator_ai import creative_brief as CB, growth_systems as GS
    _onboard(u)
    prof = workers.get_profile(u["username"])["data"]
    member = {"profile": prof, "testimonials": [], "buying_reasons": [], "demo": False}
    br = CB.brief(member)
    txt = json.dumps(br).lower()
    assert "people like you" not in txt and "for this." not in txt and " this," not in txt.replace("this week", "")
    if hasattr(GS, "_who_line"): assert "people like you" not in str(GS._who_line(prof))
