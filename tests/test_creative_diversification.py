"""Package 21: ad / VSL scripting and creative diversification (creative_brief.py + the hook_lab / ad_playbook additions).
Controlled, offline fixtures labelled DEMO. Nothing here touches a provider or an ad account."""
import re, pytest
from operator_ai import creative_brief as CB, hook_lab as HL, ad_playbook as AP, ad_compliance as AC

# Two members: different niche, stage and resources (DEMO fixtures).
SOLO = {"demo": True, "profile": {"business_name": "DEMO Trades Books", "niche": "bookkeeping coaching for tradespeople", "offer": "Van to Ledger 12-week programme",
        "mechanism": "the Sunday Hour routine", "avatar": "self-employed plumbers and electricians", "result": "a VAT return done in one evening",
        "pain": "sorting a year of receipts the week before the deadline", "timeframe_days": 84, "deliverables": "weekly check-in, receipt system, VAT template",
        "ad_spend": 900, "team": "me"},
        "testimonials": ["I did my VAT return in one evening instead of a lost weekend. Van to Ledger paid for itself in time alone."],
        "buying_reasons": [{"reason": "an accountant who answers the phone", "evidence": ""},
                           {"reason": "no software to learn", "evidence": "profile: we use a paper receipt system and a spreadsheet template"}],
        "competitor_text": ["Are you a tradesman drowning in receipts? Book a call now and we will sort your books fast."]}
TEAM = {"demo": True, "profile": {"business_name": "DEMO Sober Homes Academy", "niche": "sober living home operator training", "offer": "Sober Homes Operator Course",
        "mechanism": "the agency placement model", "avatar": "small landlords with one spare property", "result": "a house full of placed, supported residents",
        "pain": "empty rooms between tenants", "ad_spend": 40000, "team": "2 setters, 1 closer"},
        "resources": {"creative_team": 4, "creatives_per_week": 60},
        "testimonials": ["We filled our first house through agency referrals and never ran another listing."]}

def _all_text(b): return " ".join(f"{v['hook']} {v['body']} {v['cta']}" for v in b["variants"])

# ---------------------------------------------------------------- reasons grounded in the member's language
def test_reasons_come_from_profile_fields_and_marked_testimonials():
    r = CB.buying_reasons(SOLO)
    srcs = {e["source"] for x in r["reasons"] for e in x["evidence"]}
    assert {"profile:pain", "profile:result", "profile:mechanism", "profile:avatar", "profile:timeframe_days", "profile:deliverables", "testimonial (member-provided)", "member-stated evidence"} <= srcs
    cw = next(x for x in r["reasons"] if x["id"].startswith("client_words"))
    assert cw["evidence"][0]["source"] == "testimonial (member-provided)" and "VAT return" in cw["evidence"][0]["text"]
    # a member reason with no evidence never becomes an ad
    assert [x["reason"] for x in r["needs_evidence"]] == ["an accountant who answers the phone"]
    assert not any("answers the phone" in x["reason"] for x in r["reasons"])
    b = CB.brief(SOLO)
    assert "answers the phone" not in _all_text(b)
    body = next(v for v in b["variants"] if v["reason_id"].startswith("client_words"))["body"]
    assert body.startswith("Member-provided testimonial:")

def test_brief_needs_offer_and_some_evidence():
    with pytest.raises(ValueError): CB.brief({"profile": {}})
    with pytest.raises(ValueError): CB.brief({"profile": {"offer": "X"}})

# ---------------------------------------------------------------- hook / body / CTA, one reason, one action, awareness
@pytest.mark.parametrize("member", [SOLO, TEAM])
@pytest.mark.parametrize("aw", list(CB.AWARENESS))
def test_every_variant_passes_every_check_at_every_awareness_level(member, aw):
    b = CB.brief(member, awareness=aw)
    assert b["variants"] and b["all_checks_pass"], [(v["id"], [k for k, c in v["checks"].items() if not c["ok"]], v["checks"]) for v in b["variants"] if not v["ok"]]
    for v in b["variants"]:
        c = v["checks"]
        assert c["reason_continuity"]["hook_hits"] and c["reason_continuity"]["body_hits"] and not c["reason_continuity"]["drift"]
        assert c["one_action"]["actions"] == ["book"] and v["intended_action"] == "book_call"
        assert v["awareness"] == aw and c["awareness_fit"]["ok"] and v["editable"] == ["hook", "body", "cta"]
        assert "{" not in v["hook"] + v["body"] + v["cta"]

def test_reason_continuity_detects_a_hook_bolted_onto_another_reasons_body():
    rs = CB.buying_reasons(SOLO)["reasons"]; by = {r["id"]: r for r in rs}
    va, vb = CB.variant(SOLO, by["avoid_pain"], others=rs), CB.variant(SOLO, by["mechanism"], others=rs)
    swapped = dict(va, body=vb["body"], cta=vb["cta"])       # hook about the pain, body arguing the mechanism
    c = CB.recheck(swapped, SOLO, rs)["checks"]["reason_continuity"]
    assert not c["ok"] and "mechanism" in c["drift"]
    assert CB.recheck(va, SOLO, rs)["ok"]

def test_one_intended_action():
    assert CB.one_action_check("Book a call to see if it fits.")["ok"]
    two = CB.one_action_check("Book a call or download the guide below.")
    assert not two["ok"] and set(two["actions"]) == {"book", "download"}
    none = CB.one_action_check("We help plumbers with their books.")
    assert not none["ok"] and none["why"] == "no action asked for"
    rs = CB.buying_reasons(SOLO)["reasons"]
    v = CB.variant(SOLO, rs[0], action="download")
    assert v["checks"]["one_action"]["actions"] == ["download"] and "download" in v["cta"].lower()

def test_awareness_levels_change_the_lead():
    rs = CB.buying_reasons(SOLO)["reasons"]; r = next(x for x in rs if x["id"] == "outcome")
    hooks = {aw: CB.variant(SOLO, r, awareness=aw)["hook"] for aw in CB.AWARENESS}
    assert len(set(hooks.values())) == len(hooks)
    assert "plumbers" in hooks["unaware"].lower() and "receipts" in hooks["problem_aware"].lower()
    assert "sunday hour" in hooks["solution_aware"].lower() and "van to ledger" in hooks["product_aware"].lower()
    assert hooks["most_aware"].lower().startswith("van to ledger") and CB.one_action_check(hooks["most_aware"])["actions"] == ["book"]
    bad = CB.awareness_fit("Here's a thought about nothing in particular.", "solution_aware", SOLO, r)
    assert not bad["ok"] and "sunday" in bad["looked_for"]

# ---------------------------------------------------------------- diversification vs presentation refresh
def test_diversified_means_distinct_reasons_not_hook_presenter_or_background_swaps():
    b = CB.brief(SOLO)
    assert b["diversity"]["diversified"] and b["diversity"]["distinct_reasons"] == len(b["variants"]) >= 6 and b["diversity"]["presentation_refreshes"] == 0
    v = b["variants"][0]
    swaps = [dict(v, id="hook_swap", hook="A brand new opening line for the very same ad body."),
             dict(v, id="presenter_swap", presenter="Sam", background="warehouse"),
             dict(v, id="same_reason", body="Different words, same reason."),
             b["variants"][1]]
    d = CB.label_set([v] + swaps)
    labels = {x["id"]: x["label"] for x in d["variants"]}
    assert labels[v["id"]] == "new_reason" and labels[b["variants"][1]["id"]] == "new_reason"
    assert labels["hook_swap"] == labels["presenter_swap"] == labels["same_reason"] == "presentation_refresh"
    assert d["distinct_reasons"] == 2 and d["presentation_refreshes"] == 3 and d["diversified"]
    assert not CB.label_set([v, swaps[0]])["diversified"]      # one reason, refreshed: not diversified

def test_two_members_get_different_reason_sets_and_cadences():
    a, b = CB.brief(SOLO), CB.brief(TEAM)
    ra, rb = [r["reason"] for r in a["reasons"]], [r["reason"] for r in b["reasons"]]
    assert not set(ra) & set(rb) and {r["id"] for r in a["reasons"]} != {r["id"] for r in b["reasons"]}
    assert "receipts" in " ".join(ra) and "placement" in " ".join(rb)
    assert a["cadence"]["route"] == "diverse_whole_ads" and b["cadence"]["route"] == "volume"
    assert _all_text(a) != _all_text(b) and "plumbers" not in _all_text(b) and "landlords" not in _all_text(a)

# ---------------------------------------------------------------- cadence from actual resources, uncertainty labelled
def test_cadence_never_defaults_to_high_volume_and_carries_source_inconsistency():
    c = CB.cadence({"profile": {"offer": "X"}})
    assert c["route"] == "diverse_whole_ads" and c["status"] == "uncertain" and not c["volume_route_eligible"]
    assert c["source_applicability"] == "uncertain" and "50X a week" in c["source_caveats"][0] and "15-20" in c["source_caveats"][0]
    solo = CB.cadence(SOLO)
    assert solo["route"] == "diverse_whole_ads" and solo["status"] == "uncertain"          # spend known, creative team not stated
    solo2 = CB.cadence(dict(SOLO, resources={"creative_team": 1, "creatives_per_week": 3}))
    assert solo2["route"] == "diverse_whole_ads" and solo2["status"] == "resourced" and "15-20" in solo2["target"]
    team = CB.cadence(TEAM)
    assert team["route"] == "volume" and team["status"] == "resourced" and team["volume_route_eligible"]
    assert any("60" in x for x in team["resource_basis"]) and "50+" in team["target"]
    # a big team with small spend, or high spend with a tiny team, is not routed to volume
    assert CB.cadence({"profile": {"ad_spend": 500}, "resources": {"creative_team": 5}})["route"] == "diverse_whole_ads"
    assert CB.cadence({"profile": {"ad_spend": 90000}, "resources": {"creative_team": 1}})["route"] == "diverse_whole_ads"
    assert CB.cadence({"profile": {"ad_spend": "abc"}, "resources": {"creative_team": "lots"}})["status"] == "uncertain"

# ---------------------------------------------------------------- no fabricated proof, claims or numbers; hook claim rejection
def test_no_fabricated_proof_claims_or_unsupported_numbers():
    for m in (SOLO, TEAM):
        b = CB.brief(m); pool = CB.evidence_pool(m); ev = CB._nums(pool)
        for v in b["variants"]:
            full = f"{v['hook']} {v['body']} {v['cta']}"
            assert CB._nums(full) <= ev, (v["id"], CB._nums(full) - ev)
            assert v["checks"]["fabrication"]["ok"] and v["checks"]["compliance"]["score"] >= 85
            assert not re.search(r"\bguarantee|\bproven\b|results? (?:are )?guaranteed|\d+\s?%|[$£€]\s?\d", full, re.I)
            if "testimonial" in full.lower(): assert "member-provided" in full.lower()
    f = CB.fabrication_scan("We generated 47 booked calls for a client last month and 2,000 clinics trust us.", SOLO)
    assert not f["ok"] and {h["type"] for h in f["hits"]} >= {"unsupported_number"} and any(h["match"] in ("47", "2,000") for h in f["hits"])
    assert CB.fabrication_scan("A VAT return done in one evening, with an 84-day plan.", SOLO)["ok"]   # 84 is in the profile

def test_hook_claim_scan_rejects_unverified_numbers_authority_and_scarcity():
    pool = CB.evidence_pool(SOLO)
    # the source's own example hooks carry numbers no member has evidenced
    r = HL.claim_scan("You ever heard of 9 people paying rent on one single family home legally?", pool)
    assert not r["ok"] and r["rejections"][0]["type"] == "unverified_number" and r["rejections"][0]["match"] == "9"
    r = HL.claim_scan("Only 3 spots left for plumbers this month.", pool)
    assert {x["type"] for x in r["rejections"]} == {"unverified_number", "scarcity"}
    r = HL.claim_scan("Doors close tonight, before it's too late.", pool)
    assert any(x["type"] == "scarcity" for x in r["rejections"])
    r = HL.claim_scan("As a leading, award-winning accountant, here's the fix.", pool)
    assert {x["type"] for x in r["rejections"]} == {"unverified_authority"}
    # evidence unlocks: a number in the profile, a credential in the member's authority line
    assert HL.claim_scan("An 84-day plan for plumbers who hate receipts.", pool)["ok"]
    assert HL.claim_scan("As a chartered accountant, here's what I'd change first.", pool, authority="chartered accountant, 12 years in practice")["ok"]
    assert not HL.claim_scan("As a chartered accountant, here's what I'd change first.", pool, authority="")["ok"]
    # a deadline with no stated basis is a non-blocking review note, not a rejection; with a basis it passes clean
    r = HL.claim_scan("Enrolment closes on Friday for plumbers who want their books sorted.", pool)
    assert r["ok"] and r["review"] and r["review"][0]["type"] == "deadline_needs_basis"
    assert not HL.claim_scan("Enrolment closes on Friday because the cohort starts Monday.", pool)["review"]
    # inside a variant the check is wired to the hook
    rs = CB.buying_reasons(SOLO)["reasons"]
    v = CB.recheck(dict(CB.variant(SOLO, rs[0]), hook="Only 3 spots left to stop sorting receipts the week before the deadline."), SOLO, rs)
    assert not v["ok"] and not v["checks"]["hook_claims"]["ok"]
    # every generated hook passes the hook-lab quality controls too
    for v in CB.brief(SOLO)["variants"]: assert v["checks"]["hook_claims"]["ok"]

def test_honest_urgency_only_with_a_stated_basis():
    rs = CB.buying_reasons(SOLO)["reasons"]
    v = CB.variant(dict(SOLO, urgency={"text": "the next group starts on the 3rd"}), rs[0])
    assert "3rd" not in v["cta"]                                                       # no basis -> not used
    v = CB.variant(dict(SOLO, urgency={"text": "the next group starts on the 3rd", "basis": "we run one group at a time"}), rs[0])
    assert "3rd" in v["cta"] and "because we run one group" in v["cta"]

# ---------------------------------------------------------------- competitor structure, never their words
def test_competitor_overlap_fails_runs_longer_than_eight_words_but_allows_structure():
    comp = SOLO["competitor_text"][0]
    assert CB.competitor_overlap("Totally original line about receipts and evenings.", [comp])["ok"]
    copied = "Are you a tradesman drowning in receipts? Book a call now and we will sort it."   # 12 shared words in a row
    r = CB.competitor_overlap(copied, [comp])
    assert not r["ok"] and r["longest_shared_run"] >= 9 and r["shared"].startswith("are you a tradesman")
    eight = "a tradesman drowning in receipts book a call then relax"                       # exactly 8 shared in a row
    assert CB.competitor_overlap(eight, [comp])["ok"] and CB.competitor_overlap(eight, [comp])["longest_shared_run"] == 8
    b = CB.brief(SOLO)
    assert all(v["checks"]["competitor_overlap"]["ok"] for v in b["variants"])
    s = b["member_language"]["competitor_texts_structure_only"][0]
    assert s["hook_type"] == "question" and s["cta_type"] == "book" and "Structure only" in s["note"]
    rs = b["reasons"]
    v = CB.recheck(dict(b["variants"][0], body=comp + " " + b["variants"][0]["body"]), SOLO, rs, competitors=SOLO["competitor_text"])
    assert not v["ok"] and not v["checks"]["competitor_overlap"]["ok"]

# ---------------------------------------------------------------- approval before any native write; editable; uncertainty
def test_brief_requires_approval_before_any_native_write_and_is_editable():
    b = CB.brief(SOLO)
    assert b["approval_required"] is True and b["native_write"] is False and b["editable"] is True
    assert b["approval_step"]["approval_required"] is True and b["approval_step"]["native_write"] is False
    assert b["approval_step"]["order"].startswith("before any write") and any("spend guard" in s for s in b["approval_step"]["what"])
    assert b["uncertainty"] and any("not a current platform rule" in u for u in b["uncertainty"]) and b["demo"] is True
    md = CB.brief_markdown(b)
    assert "(edit)" in md and "Before anything is published" in md and "Uncertainty" in md and "member-provided" in md.lower()
    assert "Left out until you add evidence" in md and "answers the phone" in md
    assert not re.search(r"\bhaynes\b|\bjeremy\b", md, re.I)

def test_script_for_variant_keeps_one_reason_and_one_action():
    b = CB.brief(TEAM, awareness="solution_aware")
    v = b["variants"][0]; s = CB.script_for(v, seconds=60)
    assert [x["beat"] for x in s["beats"]] == ["Hook", "Why this reason", "What it means for you", "One action"]
    assert s["beats"][0]["line"] == v["hook"] and s["beats"][-1]["line"] == v["cta"] and s["one_action"]["ok"] and s["editable"]
    assert s["beats"][-1]["to"] == 60 and all(x["compliance"] >= 85 for x in s["beats"])
    assert "one unit" in s["format"] and "do not splice" in s["format"]

# ---------------------------------------------------------------- ad_playbook.script: reason continuity and one action per kind
@pytest.mark.parametrize("kind", list(AP.KINDS))
def test_ad_playbook_script_hook_body_cta_hold_one_reason_and_one_action(kind):
    d = {"topic": "dental implant patients", "audience": "private dental clinics", "problem": "empty chairs midweek", "mechanism": "a recall system",
         "common_advice": "posting more on social media"}
    s = AP.script(d, kind)
    assert s["one_action"]["ok"] and s["one_action"]["actions"] == ["book"], s["one_action"]
    assert s["reason_continuity"]["ok"], (kind, s["reason_continuity"], s["beats"][0]["line"])
    assert not any(b["beat"].lower().startswith("proof") for b in s["beats"]) and all(b["compliance"] >= 85 for b in s["beats"])
    assert AC.check(" ".join(b["line"] for b in s["beats"]))["score"] >= 85
