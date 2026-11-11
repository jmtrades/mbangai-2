"""P6 step 2: structured teardown (acceptance #4 on the R-001 fixture) and blueprint (F5.6)."""
import json, os
import pytest
from operator_ai.funnel_engine import teardown as T, blueprint as B
from operator_ai.funnel_engine.providers import house

FIX = os.path.join(os.path.dirname(os.path.dirname(__file__)), "fixtures", "refs", "r001")


def _read(n):
    with open(os.path.join(FIX, n), encoding="utf-8") as f: return f.read()


@pytest.fixture(scope="module")
def td():
    return T.teardown([{"role": "register", "html": _read("register.html")}, {"role": "confirm", "html": _read("thanks.html")}], "R-001",
                      evidence={"days_active": 129, "ads": 12})


def test_r001_registration_sequence(td):
    reg = td["pages"][0]
    assert T.sequence(reg) == house.get("R-001")["registration"]["sequence"]
    assert reg["sections"][0]["parts"] == ["authority", "countdown"]
    assert reg["cta_total"] == 4
    assert reg["form"] == {"fields": ["first", "last", "email", "phone_cc"], "two_step_modal": True}
    assert reg["urgency"]["countdown_to_real_event"] and not reg["urgency"]["evergreen_timer"]
    assert reg["urgency"]["replay_policy"] == "no guaranteed replay"


def test_r001_thank_you(td):
    conf = td["pages"][1]
    assert T.sequence(conf) == ["progress", "countdown", "steps", "disclaimer"]


def test_r001_design_tokens_match_house(td):
    t = td["design_tokens"]
    assert t["mode"] == "dark" and t["head_font"] == "Inter" and t["head_weight"] == 800 and t["accent_treatment"] == "chrome-gradient-text"
    for k, v in house.get("R-001")["registration"]["tokens"].items():
        assert t[k] == v, k


def test_r001_hero_framework_and_formula(td):
    hero = td["pages"][0]["sections"][0]
    assert hero["copy_framework"] == "outcome+number+timeframe+mechanism+proof_figure"
    for e in ("eyebrow_date", "h1", "emph_phrase", "third_party_screenshot", "countdown", "cta", "microcopy"):
        assert e in hero["elements"]
    assert td["headline_formulas"] == ["[specific outcome+number] in [timeframe] using [named system] behind [proof figure]"]
    assert td["tracking"]["custom_events"] == ["WebinarRegistration"] and td["tracking"]["meta_pixel"] is False


def test_teardown_stores_no_reference_sentences(td):
    blob = json.dumps(td).lower()
    for phrase in ("northwind", "receipts", "guess your way", "whitelist our email", "save my seat"):
        assert phrase not in blob
    raw = " ".join(T.raw_text(_read("register.html"))).lower()
    assert "northwind" in raw                       # raw text exists only for the internal originality file


def test_evergreen_timer_detected():
    html = '<body><header><h1>Get it</h1><div class="countdown" data-evergreen="1">15:00</div><a class="cta">Get access</a></header></body>'
    p = T.teardown([{"role": "register", "html": html}], "X")["pages"][0]
    assert p["urgency"]["evergreen_timer"] and not p["urgency"]["countdown_to_real_event"]


def test_light_page_and_nav_ctas_ignored():
    html = ('<html><head><style>body{background:#ffffff;font-family:Lora,serif}h1{font-weight:700}.btn{background:#1d4ed8}</style></head><body>'
            '<nav><a class="cta">Get started</a></nav><header><h1>Plan</h1><a class="btn cta">Book a call</a></header>'
            '<section><h2>Frequently asked questions</h2><p>q</p></section><footer>Results vary.</footer></body></html>')
    td = T.teardown([{"role": "register", "html": html}], "Y")
    p = td["pages"][0]
    assert T.sequence(p) == ["hero", "faq", "disclaimer"] and p["cta_total"] == 1
    assert td["design_tokens"]["mode"] == "light" and td["design_tokens"]["button"] == "solid" and td["design_tokens"]["head_font"] == "Lora"


# ---- blueprint ----

INTAKE = {"niche": "business coaching for agency owners", "offer": "agency growth programme", "brand": "Brightpath", "brand_colour": "#0f766e"}


def test_blueprint_keeps_structure_swaps_identity(td):
    bp = B.build(td, intake=INTAKE, tenant_id="t1")
    st, idt = bp["tokens"]["structure"], bp["tokens"]["identity"]
    for k in ("mode", "head_weight", "tracking_em", "label_style", "container_px", "section_pad_px", "radius_px", "button"):
        assert st[k] == td["design_tokens"][k]
    assert idt["head_font"] != "inter" and idt["head_font"] in B.SANS          # similar class, not the reference font
    assert idt["palette"]["bg"] != td["design_tokens"]["bg"] and idt["palette_source"] == "named"
    assert bp["emphasis"] in B.EMPHASIS["chrome-gradient-text"]
    assert [s["type"] for s in bp["pages"][0]["sections"]] == house.get("R-001")["registration"]["sequence"]


def test_blueprint_proof_omitted_without_verified_items(td):
    bp = B.build(td, intake=INTAKE, tenant_id="t1", proof_items=[{"kind": "screenshot", "verified": False}])
    proof = [s for s in bp["pages"][0]["sections"] if s.get("requires_proof")]
    assert proof and all(s.get("omitted") == "no_verified_proof" for s in proof)
    assert "Add 3 real results to unlock the proof wall." in bp["todos"]
    bp2 = B.build(td, intake=INTAKE, tenant_id="t1", proof_items=[{"kind": "screenshot", "verified": True}])
    assert not any(s.get("omitted") for s in bp2["pages"][0]["sections"])


def test_blueprint_sop_additions_on_confirm(td):
    bp = B.build(td, intake=INTAKE, tenant_id="t1")
    conf = [s["type"] for s in bp["pages"][1]["sections"]]
    assert conf[:3] == ["progress", "countdown", "steps"] and conf[-1] == "disclaimer"
    assert "survey" in conf and "video" in conf
    vid = next(s for s in bp["pages"][1]["sections"] if s["type"] == "video")
    assert vid.get("optional") and vid.get("hidden_until_supplied")


def test_seed_changes_variants_between_members(td):
    a = B.build(td, intake=INTAKE, tenant_id="t1")
    b = B.build(td, intake={**INTAKE, "brand": "Northstar Ops", "brand_colour": None}, tenant_id="t2")
    assert a["seed"] != b["seed"]
    assert a["variant_vector"] != b["variant_vector"] or a["emphasis"] != b["emphasis"] or a["tokens"]["identity"]["head_font"] != b["tokens"]["identity"]["head_font"]
    assert B.build(td, intake=INTAKE, tenant_id="t1")["variant_vector"] == a["variant_vector"]    # deterministic


def test_ten_members_mostly_distinct_variants(td):
    vecs = {tuple(B.build(td, intake={**INTAKE, "brand": f"Brand {i}"}, tenant_id=f"t{i}")["variant_vector"]) for i in range(10)}
    assert len(vecs) == 10


def test_secondary_supplies_missing_vsl(td):
    sec = {"ref_id": "R-X", "pages": [{"role": "register", "sections": [{"type": "hero"}, {"type": "video"}]}]}
    bp = B.build(td, [sec], intake=INTAKE, tenant_id="t1")
    s = bp["pages"][0]["sections"][1]
    assert s["type"] == "video" and s["source"] == "secondary:R-X" and s["hidden_until_supplied"]


def test_select_primary_by_type(td):
    vsl = {"ref_id": "V", "pages": [{"role": "register", "sections": [{"type": "hero", "elements": ["h1"]}, {"type": "video", "elements": ["video"]}]}]}
    p, rest = B.select([{"teardown": vsl, "score": 0.9}, {"teardown": td, "score": 0.8}], ftype="webinar")
    assert p["teardown"]["ref_id"] == "R-001" and rest[0]["teardown"]["ref_id"] == "V"
    assert B.infer_type(td) == "webinar" and B.infer_type(vsl) == "vsl"


def test_from_house_matches_fixture_teardown(td):
    h = B.from_house("R-001")
    assert T.sequence(h["pages"][0]) == T.sequence(td["pages"][0])
    assert h["pages"][0]["cta_total"] == td["pages"][0]["cta_total"]
    assert sum(s["cta"]["count_in_section"] for s in h["pages"][0]["sections"]) == 4
    assert h["design_tokens"]["accent_treatment"] == td["design_tokens"]["accent_treatment"]
