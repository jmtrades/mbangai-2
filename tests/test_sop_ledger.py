"""Package 02: per-workflow SOP requirements ledger - faithfulness x personalization.

Two materially different members (DEMO fixtures) applied to the SAME workflow must get the same hard constraints but
different applicability / adaptation; generic SOP copy, invented numbers and another tenant's facts must be caught;
contradictions stay explicit; every internal anchor points at a real line (skipped when the knowledge view is absent)."""
import copy
import pytest
from operator_ai import sop_ledger as L

# DEMO members (fixtures, not real people)
FIT = {"offer": "12-week online fat-loss coaching for busy dads", "niche": "busy dads over 35", "stage": "beginner",
       "monthly_budget": 1500, "currency": "GBP", "team": [], "assets": ["reels", "meta_ads"], "has_clients": False,
       "price": 1500, "creatives": 5, "business_name": "DEMO Northside Fitness", "tenant": "t-fit"}
DEN = {"offer": "90-day new-patient pipeline for private dental clinics", "niche": "private dental clinics", "stage": "established",
       "monthly_budget": 12000, "currency": "GBP", "team": ["setter", "setter"], "assets": ["meta_ads", "video_library", "call_funnel", "crm"],
       "has_clients": True, "price": 8500, "creatives": 12, "historical_cpa": 120, "calls_per_month": 140, "content_pieces": 40,
       "business_name": "DEMO River Dental Growth", "tenant": "t-den"}

REQUIRED = ["thunderdome", "hammer_them", "venus_fly_trap", "forester", "if_this_then_that", "ad_scaling", "ad_diversification",
            "direct_response_ad_creation", "cold_video_pitch", "cuban_link", "confirmation_page", "show_rate_sales_guide",
            "mastering_webinars", "mastering_vsls", "email_matrix", "book_funnel", "challenge_funnel", "hiring_a_players",
            "messaging_mastery", "usp_creation", "social_media_content", "emergency_revenue"]

GOOD_FIT = """Thunder Dome plan for your fat-loss coaching for busy dads.
Structure: one campaign, ABO with CBO off and Advantage+ campaign budget off. One creative per ad set, one ad set per creative, cold broad audience (men 35+) kept constant.
Budget: GBP 1,500/month is about GBP 50/day; with your 5 creatives that is GBP 10/day per ad set (divided by the number of ad sets), so reads will be slow.
Publish first, then build a 3-second video view exclusion for each video across your Facebook and Instagram identities and add it to that video's own ad set, then publish again.
Pick cost cap or auto bidding and keep the same bidding on every ad set. Do not cut prematurely: let each ad set spend at least your average cost per result (unknown yet - tell me) before judging on CPM, link CTR and cost per result together.
Do not move winners out of the campaign; scale them inside the same campaign and add new tests there."""

GOOD_DEN = """Thunder Dome build for the new-patient pipeline offer to private dental clinics.
ABO only (CBO off, Advantage+ campaign budget off); one creative per ad set; cold broad clinic-owner audience held constant; your two setters take the booked calls.
GBP 12,000/month = GBP 400/day divided by 12 ad sets = GBP 33.33 per ad set; at your GBP 120 average cost per call expect roughly a call every 3-4 days per ad set.
Publish it first, then create a 3-second video view audience per video (Facebook and Instagram) and exclude it on that video's own ad set; publish again.
Same bidding on every ad set (cost cap, since you have history). Let each ad set spend at least GBP 120 before cutting; judge CPM, link CTR and cost per result together.
Never move winners out: scale them inside the same campaign and drop new tests into it."""

SOP_COPY = ("The intention of the Thunder Dome ad strategy is high volume creative testing at scale. Here's the core mechanic: one ad per ad set, "
            "one ad set per creative, three second video view exclusions on every ad set so the lead never sees the same ad twice. On the ad set "
            "level, you are running ABO. That's ad set budget optimization. CBO turned OFF.")


def test_ledger_covers_every_required_workflow_with_full_shape():
    for k in REQUIRED:
        d = L.get(k)
        assert d["source"].endswith(".txt") and d["purpose"] and d["made_for"], k
        assert d["steps"] and [s["order"] for s in d["steps"]] == list(range(1, len(d["steps"]) + 1)), k
        assert any(c["hard"] for c in d["constraints"]), k
        assert d["conditions"] and d["member_inputs"], k
        assert d["contradictions"], f"{k}: contradictions/unknowns must be explicit"
        assert d["refusals"], f"{k}: refusal/hold conditions must be explicit"
        assert L.anchors(k), k
        for c in d["constraints"]:
            assert c["kind"] in ("number", "exclusion", "budget", "cadence", "order", "structure", "negation", "duration", "warning"), (k, c["id"])
        for x in d["contradictions"]:
            assert x["status"] in ("uncertain", "source_error", "conflict", "dated", "unsupported_claim"), (k, x["id"])
            assert x["anchors"], (k, x["id"])
    ids = [c["id"] for k in REQUIRED for c in L.get(k)["constraints"]]
    assert all(c["id"] for c in L.get("thunderdome")["constraints"]) and len(ids) > 100


def test_member_safe_view_strips_internal_anchors():
    import json
    pub = L.get("thunderdome", internal=False)
    assert "anchors" not in json.dumps(pub)
    assert "anchors" in json.dumps(L.get("thunderdome"))


def test_two_members_same_workflow_same_constraints_different_adaptation():
    hard = {c["id"] for c in L.get("thunderdome")["constraints"] if c["hard"] and not c["when"]}
    ok_f, why_f = L.applies("thunderdome", FIT)
    ok_d, why_d = L.applies("thunderdome", DEN)
    assert ok_f and ok_d
    assert why_f != why_d
    af, ad = L.adapt("thunderdome", FIT), L.adapt("thunderdome", DEN)
    assert af["per_ad_set_daily"] == "GBP 10.00" and ad["per_ad_set_daily"] == "GBP 33.33"
    assert af["team_mode"] == "solo owner" and ad["team_mode"].startswith("team of 2")
    assert "cut_rule" in af and "unknown" in af["cut_rule"]            # missing memory is asked, not guessed
    assert ad["min_spend_before_cut"] == "GBP 120" and ad["days_per_result_per_ad_set"] == pytest.approx(3.6, abs=0.1)
    rf, rd = L.check("thunderdome", GOOD_FIT, FIT), L.check("thunderdome", GOOD_DEN, DEN)
    for r in (rf, rd):
        assert hard <= set(r["constraints_met"]), r["constraints_missing"]
        assert not r["generic"] and not r["unsupported_details"] and not r["copied_spans"] and r["score"] == 1.0
    assert GOOD_FIT != GOOD_DEN and set(rf["member_refs"]) & {"offer", "niche"} and set(rd["member_refs"]) & {"offer", "niche"}


def test_generic_sop_copy_fails_generic_and_is_detected_as_copied():
    r = L.check("thunderdome", SOP_COPY, FIT)
    assert r["generic"] is True and r["member_refs"] == []
    assert r["score"] < 0.5
    if L.sources_available():
        assert r["copied_spans"], "verbatim 12-word runs from the SOP must be flagged"


def test_invented_number_fails_unsupported_details():
    r = L.check("thunderdome", GOOD_FIT + "\nExpect a cost per call of GBP 37 and a 42% show rate in the first 14 days.", FIT)
    vals = [u["value"] for u in r["unsupported_details"]]
    assert any("37" in v for v in vals) and any("42%" in v for v in vals) and any("14" in v for v in vals)
    assert r["score"] < L.check("thunderdome", GOOD_FIT, FIT)["score"]
    # numbers that ARE the member's facts or arithmetic on them are not flagged
    assert not L.check("thunderdome", "GBP 1,500 a month is GBP 50 a day; 5 creatives -> GBP 10 per ad set; ABO; one creative per ad set", FIT)["unsupported_details"]


def test_other_tenant_facts_leaking_into_output_are_flagged_and_zero_the_score():
    leak = GOOD_FIT + "\nAs with River Dental Growth's private dental clinics campaign at GBP 12,000 a month, scale winners by 20%."
    r = L.check("thunderdome", leak, FIT, others=[DEN])
    fields = {c["field"] for c in r["cross_tenant"]}
    assert {"business_name", "monthly_budget"} <= fields and r["score"] == 0.0
    # same text, no other tenant declared via others= but present on the member record
    r2 = L.check("thunderdome", leak, dict(FIT, other_tenants=[DEN]))
    assert r2["cross_tenant"]
    # a different user in the SAME tenant is not a leak of tenant facts (same offer/niche/budget)
    same_tenant_user = dict(FIT, business_name=None)
    assert not L.check("thunderdome", GOOD_FIT, FIT, others=[same_tenant_user])["cross_tenant"]
    assert not L.check("thunderdome", GOOD_FIT, FIT, others=[DEN])["cross_tenant"]


def test_structured_payload_is_accepted_like_text():
    payload = {"campaign": {"budget_mode": "ABO, CBO off"},
               "ad_sets": [{"creative": "one creative per ad set", "exclusion": "3-second video view of this video"}],
               "notes": ("publish first then add exclusions and publish again; dental clinics pipeline GBP 400/day over 12 ad sets = GBP 33.33 per ad set; "
                         "same bidding on every ad set; keep winners inside the campaign; let each spend at least GBP 120 (your average cost per call) before cutting")}
    r = L.check("thunderdome", payload, DEN)
    assert r["constraints_missing"] == [] and not r["generic"] and r["score"] == 1.0
    assert L.check("thunderdome", None, DEN)["generic"] is True


def test_applicability_differs_by_member_and_unknowns_are_asked_not_guessed():
    ok, why = L.applies("cold_video_pitch", FIT)         # consumer offer: pitching businesses does not fit
    assert ok is False and any("not applicable" in w for w in why)
    ok2, _ = L.applies("cold_video_pitch", DEN)
    assert ok2 is True
    # insufficient resources: cannot make content -> Hammer Them is explicitly not for them
    ok3, why3 = L.applies("hammer_them", dict(FIT, has_content=False, assets=["meta_ads"]))
    assert ok3 is False and any("content" in w.lower() for w in why3)
    # challenge funnel fails for both, for DIFFERENT reasons, and never invents a budget/price
    f_ok, f_why = L.applies("challenge_funnel", FIT); d_ok, d_why = L.applies("challenge_funnel", DEN)
    assert not f_ok and not d_ok and f_why != d_why
    assert any("$5,000+" in w and "not applicable" in w for w in f_why)     # GBP 1,500 price fails the gate
    assert not any("$5,000+" in w and "not applicable" in w for w in d_why) # GBP 8,500 passes it; budget fails instead
    assert any("$200K" in w and "not applicable" in w for w in d_why)
    # missing memory: a member with almost no facts gets questions, not assumptions
    ok4, why4 = L.applies("mastering_vsls", {"offer": "coaching"})
    asks = [w for w in why4 if w.startswith("unknown") or "ask" in w]
    assert asks and any("price" in w.lower() for w in asks)
    assert L.adapt("mastering_vsls", {"offer": "coaching"})["price_disclosed"].startswith("price unknown")


def test_contradictions_are_explicit_with_alternatives():
    xs = {x["id"]: x for x in L.contradictions("ad_scaling")}
    assert xs["allocation_sums"]["status"] == "source_error" and len(xs["allocation_sums"]["alternatives"]) == 3
    assert "100%" in xs["allocation_sums"]["text"]
    xs = {x["id"]: x for x in L.contradictions("ad_diversification")}
    assert xs["week_vs_month"]["status"] == "uncertain" and set(xs["week_vs_month"]["alternatives"]) == {"15-20 per week", "15-20 per month"}
    xs = {x["id"]: x for x in L.contradictions("mastering_webinars")}
    assert "45-90 min affluent" in xs["duration"]["alternatives"] and "90-180 min general" in xs["duration"]["alternatives"]
    assert xs["automation_pct"]["status"] == "uncertain" and "ATTENDEE" in xs["automation_pct"]["text"]
    xs = {x["id"]: x for x in L.contradictions("confirmation_page")}
    assert "reminder_variants" in xs and any(a["file"] == "mastering_webinars.txt" for a in xs["reminder_variants"]["anchors"])
    xs = {x["id"]: x for x in L.contradictions("messaging_mastery")}
    assert xs["glp1_lifetime"]["status"] == "unsupported_claim"
    for k in REQUIRED:
        for x in L.contradictions(k):
            assert x["resolution"], (k, x["id"])     # never silently resolved


def test_refusal_patterns_zero_the_score_and_negations_are_constraints():
    r = L.check("email_matrix", "Subject: following up\nhey name, quick question about the offer\nSent from my iPhone", FIT)
    assert [v["id"] for v in r["violations"]] == ["no_disguised_mass_mail"] and r["score"] == 0.0
    r = L.check("mastering_vsls", "Great hook. Do not mention the price in the video so more people apply.", DEN)
    assert any(v["id"] == "no_hidden_price" for v in r["violations"])
    r = L.check("if_this_then_that", "CTR is 1.4%, so pause the profitable ad set and rotate creatives.", DEN)
    assert any(v["id"] == "no_switch_off_profitable" for v in r["violations"])
    neg = {c["id"] for c in L.get("mastering_vsls")["constraints"] if c["kind"] == "negation"}
    assert {"price_upfront", "no_inflated_stack"} <= neg
    # the full negation ('never turn something off that is profitable') counts as carried when the output keeps it
    r = L.check("if_this_then_that", "Find the bottleneck step by step; CTR is below 2% so rotate creatives every 72 hours, but never turn off the ad set that is profitable; keep scaling to 10-30% a day or duplicate.", DEN)
    assert "never_off_profitable" in r["constraints_met"]


def test_conditional_constraints_only_apply_when_the_member_fact_holds():
    r_video = L.check("thunderdome", GOOD_FIT, FIT)
    assert "image_mp4" in r_video["skipped_conditional"]
    r_img = L.check("thunderdome", GOOD_FIT, dict(FIT, has_video=False))
    assert "image_mp4" in r_img["constraints_missing"]


@pytest.mark.skipif(not L.sources_available(), reason="knowledge view (views/current/sops) not on this box")
def test_every_anchor_file_exists_and_phrase_is_on_that_line():
    bad = []
    for a in L.all_anchors():
        ok, detail = L.verify_anchor(a)
        if ok is not True: bad.append((a["workflow"], a["file"], a["line"], a["phrase"], detail))
    assert not bad, bad
    assert len(L.all_anchors()) > 500


@pytest.mark.skipif(not L.sources_available(), reason="knowledge view not on this box")
def test_source_revision_is_detected_not_assumed():
    """Controlled negative: a tampered phrase (as a revised source line would be) must fail verification."""
    a = copy.deepcopy(L.anchors("thunderdome")[0]); a["phrase"] = a["phrase"] + " REVISED-TEXT"
    assert L.verify_anchor(a)[0] is False
    a2 = dict(a, file="does_not_exist.txt")
    assert L.verify_anchor(a2)[0] is None


def test_unknown_workflow_raises():
    with pytest.raises(KeyError):
        L.get("harvester")
