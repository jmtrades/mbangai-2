"""Packages 24 / 25 (+25-F, 25-H, 25-V/R) / 26 (+26-C): named ad-strategy manifests -> payloads, BLOCKED verdicts, strategy-aware fatigue,
scaling constraints, and the meta_ads wiring (manifest launch on the PRACTICE account behind the fake Graph; no network, no money).
Everything here is CONTROLLED evidence against fixtures labelled DEMO: not proof of real provider support or real performance."""
import copy, datetime as dt, json, os, uuid, pytest, httpx
from operator_ai import ad_strategies as AS, tenancy, meta_ads, meta_graph, db
from operator_ai.meta_graph import PracticeGraph
from operator_ai.live import net

OWNER = {"role": "owner", "username": "boss"}
ACCT = "act_PRACTICE_DEMO"

@pytest.fixture(autouse=True)
def env(tmp_path, monkeypatch):
    net.set_sleep(lambda s: None); meta_ads.SYNC = True
    fake = PracticeGraph(); meta_graph._PRACTICE = fake
    net.set_transport(httpx.MockTransport(lambda r: httpx.Response(599)))   # nothing may leave the process
    files = {}
    for n in range(14):
        v = tmp_path / f"v{n}.mp4"; v.write_bytes(b"DEMO fake mp4 " + os.urandom(32)); files[f"v{n}"] = str(v)
    img = tmp_path / "ad.png"; img.write_bytes(b"\x89PNG DEMO " + os.urandom(16)); files["img"] = str(img)
    yield {"fake": fake, "files": files}
    net.set_sleep(None); net.set_transport(None); meta_graph._PRACTICE = None; meta_ads.SYNC = False

def tenant():
    t = f"as{uuid.uuid4().hex[:8]}"; tenancy.provision(t, "DEMO Ads Co", "client", owner_username="boss", owner_password="correct-horse-battery-1"); return t

ALL_OK = {c: AS.SUPPORTED for c in AS.ALL_CAPS}

def account(t, caps=None, audiences=None, **kw):
    a = {"tenant": t, "account_id": ACCT, "page_id": "pg_PRACTICE", "ig_user_id": "ig_DEMO_1", "pixel_id": "px_PRACTICE", "currency": "GBP",
         "capabilities": dict(ALL_OK if caps is None else caps), "approved_daily_cap": 500, "approved_total_cap": 20000, "approved_days": 30,
         "supported_events": ["LEAD", "SUBMIT_APPLICATION", "SCHEDULE", "PURCHASE", "ADD_TO_CART", "VIEW_CONTENT"],
         "audiences": {"purchased": {"id": "ca_buyers", "size": 400, "consent": True}, "opted_out": {"id": "ca_optout", "size": 120, "consent": True},
                       "revoked": {"id": "ca_revoked", "size": 50, "consent": True}, "cancelled": {"id": "ca_cancel", "size": 110, "consent": True},
                       "refunded": {"id": "ca_refund", "size": 100, "consent": True},
                       "warm_pool": {"id": "ca_warm", "size": 5200, "consent": True}, "customers": {"id": "ca_cust", "size": 300, "consent": True},
                       "booked_recent": {"id": "ca_booked72", "size": 260, "consent": True}}}
    if audiences: a["audiences"].update(audiences)
    a.update(kw); return a

def vids(files, refs, stage, **kw):
    return [{"ref": r, "kind": "video", "path": files[r], "thumb": files["img"], "seconds": 45, "headline": f"DEMO {r}", "text": "A useful idea, no pitch", "stage": stage, **kw} for r in refs]

def td_member(t, files, n=3, **kw):
    m = {"id": "m_dome", "tenant": t, "business_name": "DEMO Dental", "budget_daily": 60, "days": 7, "link": "https://demo.test/apply", "special_ad_categories": [],
         "creatives": [dict(c, cta="BOOK_NOW", text="Book a free call") for c in vids(files, [f"v{i}" for i in range(n)], "dome")]}
    m.update(kw); return m

def forester_member(t, files, **kw):
    m = {"id": "m_forest", "tenant": t, "business_name": "DEMO Coach", "budget_daily": 100, "days": 14, "link": "https://demo.test/apply", "special_ad_categories": [],
         "lookalike_sources": ["ca_buyers"], "budget_split": {"bin1": 50, "dr": 30, "bin2": 20},
         "creatives": vids(files, [f"v{i}" for i in range(6)], "bin1") + vids(files, ["v6", "v7", "v8"], "bin2") +
                      [dict(c, cta="APPLY_NOW", text="Apply for a call") for c in vids(files, ["v9", "v10"], "dr")]}
    m.update(kw); return m

def hammer_member(t, **kw):
    posts = [{"ref": f"p{i}", "kind": "existing_post", "post_id": f"10{i}", "seconds": 40, "headline": "", "text": "value", "stage": "shortform", "pillar": p, "licensed": True}
             for i, p in enumerate(["questions", "second_layer_questions", "objections", "expectations", "questions"])]
    m = {"id": "m_hammer", "tenant": t, "business_name": "DEMO Agency", "budget_daily": 100, "days": 7, "link": "https://demo.test/booked", "special_ad_categories": [],
         "cohort_key": "booked_recent", "creatives": posts}
    m.update(kw); return m

def venus_member(t, files, **kw):
    cr = vids(files, ["v0"], "v1") + vids(files, ["v1"], "v2") + [dict(c, category=cat) for c, cat in zip(vids(files, ["v2", "v3", "v4"], "v3"), ["mindset", "marketing", "accounting"])] + \
         [dict(c, cta="APPLY_NOW", text="Apply now") for c in vids(files, ["v5", "v6", "v7"], "dr")] + vids(files, ["v8", "v9"], "value_bin")
    m = {"id": "m_venus", "tenant": t, "business_name": "DEMO Brand", "budget_daily": 100, "days": 21, "link": "https://demo.test/apply", "special_ad_categories": [], "creatives": cr}
    m.update(kw); return m

def harvester_member(t, files, **kw):
    cr = vids(files, ["v0", "v1"], "v1") + vids(files, ["v2", "v3", "v4"], "bin1") + [dict(c, cta="SIGN_UP", text="Register") for c in vids(files, ["v5", "v6"], "dr")] + vids(files, ["v7"], "post_purchase")
    m = {"id": "m_harv", "tenant": t, "business_name": "DEMO Course", "budget_daily": 100, "days": 30, "link": "https://demo.test/webinar", "special_ad_categories": [], "creatives": cr,
         "budget_split": {"v1": 40, "bin1": 30, "dr": 25, "post_purchase": 5}}
    m.update(kw); return m

def posts(fake, rx=""):
    import re
    return [r for r in fake.requests if r["method"] == "POST" and re.search(rx, r["path"])]

def ops(payloads, op): return [p for p in payloads if p["op"] == op]

# ---------------------------------------------------------------- common contracts
def test_every_mutation_is_outgoing_and_approval_required(env):
    t = tenant(); acc = account(t)
    for strat, mem in (("thunderdome", td_member(t, env["files"])), ("forester", forester_member(t, env["files"])), ("hammer", hammer_member(t)),
                       ("venus", venus_member(t, env["files"])), ("harvester", harvester_member(t, env["files"]))):
        m = AS.manifest_for(strat, mem, acc)
        pl = AS.compile(m, acc, mem)
        assert pl and all(p["outgoing"] is True and p["approval_required"] is True and p["strategy"] == strat for p in pl), strat
        assert all(p["params"].get("status") == "PAUSED" for p in pl if p["op"] in ("create_campaign", "create_adset", "create_ad")), strat
        assert m.source == AS.SOURCE[strat] and m.tenant == t and m.account_id == ACCT

def test_special_ad_categories_none_is_blocked_not_empty_list(env):
    t = tenant(); acc = account(t); mem = td_member(t, env["files"]); mem.pop("special_ad_categories")
    m = AS.manifest_for("thunderdome", mem, acc)
    assert m.special_ad_categories is None
    v = AS.validate(m, mem, acc); assert v["status"] == "BLOCKED" and any("category review required" in r for r in v["reasons"])
    with pytest.raises(AS.Blocked): AS.compile(m, mem, acc)
    mem["special_ad_categories"] = []   # explicit reviewed "none"
    pl = AS.compile(AS.manifest_for("thunderdome", mem, acc), acc, mem)
    assert ops(pl, "create_campaign")[0]["params"]["special_ad_categories"] == []

def test_missing_or_unverified_capability_blocks_never_weakens(env):
    t = tenant(); mem = td_member(t, env["files"])
    for caps in ({}, {**ALL_OK, AS.CAP_VV3: AS.UNVERIFIED}, {**ALL_OK, AS.CAP_VV3: AS.UNSUPPORTED}):
        acc = account(t, caps=caps); m = AS.manifest_for("thunderdome", mem, acc)
        v = AS.validate(m, mem, acc)
        assert v["status"] == "BLOCKED" and any(AS.CAP_VV3 in r for r in v["reasons"])
        with pytest.raises(AS.Blocked) as e: AS.compile(m, acc, mem)
        assert e.value.reasons and all(AS.CAP_VV3 not in str(x) or "blocked" in str(x) for x in e.value.reasons)
    # a manifest never compiles to "the same launch without the exclusion"
    acc = account(t, caps={**ALL_OK, AS.CAP_VV3: AS.UNSUPPORTED})
    with pytest.raises(AS.Blocked): meta_ads.spec_from_manifest(AS.manifest_for("thunderdome", mem, acc), acc, mem)

def test_missing_audience_data_blocks(env):
    t = tenant(); acc = account(t); del acc["audiences"]["warm_pool"]
    mem = forester_member(t, env["files"]); m = AS.manifest_for("forester", mem, acc)
    v = AS.validate(m, mem, acc); assert v["status"] == "BLOCKED" and any("audience data missing for 'warm_pool'" in r for r in v["reasons"])
    acc2 = account(t); acc2["audiences"]["warm_pool"]["stale"] = True
    assert any("stale" in r for r in AS.validate(AS.manifest_for("forester", mem, acc2), mem, acc2)["reasons"])
    acc3 = account(t); del acc3["audiences"]["purchased"]
    assert any("suppression audience 'purchased'" in r for r in AS.validate(AS.manifest_for("forester", mem, acc3), mem, acc3)["reasons"])

def test_cross_tenant_or_account_binding_blocks(env):
    t = tenant(); acc = account(t); mem = td_member(t, env["files"]); m = AS.manifest_for("thunderdome", mem, acc)
    other = dict(acc, account_id="act_OTHER")
    assert any("account binding" in r for r in AS.validate(m, mem, other)["reasons"])
    assert any("tenant binding" in r for r in AS.validate(m, mem, dict(acc, tenant="someone_else"))["reasons"])
    assert any("member binding" in r for r in AS.validate(m, dict(mem, id="m_other"), acc)["reasons"])

def test_two_members_get_different_valid_manifests(env):
    t = tenant(); acc = account(t)
    a = td_member(t, env["files"], n=3, budget_daily=60); b = td_member(t, env["files"], n=2, budget_daily=200, id="m_dome2", business_name="DEMO Gym")
    ma, mb = AS.manifest_for("thunderdome", a, acc), AS.manifest_for("thunderdome", b, acc)
    assert AS.validate(ma, a, acc)["status"] == "OK" and AS.validate(mb, b, acc)["status"] == "OK"
    assert ma.fingerprint() != mb.fingerprint() and len(ma.stages[0].creatives) == 3 and len(mb.stages[0].creatives) == 2
    pa, pb = AS.compile(ma, acc, a), AS.compile(mb, acc, b)
    assert {x["params"]["daily_budget"] for x in ops(pa, "create_adset")} == {2000} and {x["params"]["daily_budget"] for x in ops(pb, "create_adset")} == {10000}
    # each manifest is built from its own member's creatives only (the members may share asset refs; no cross-member leak either way)
    assert set(ma.stages[0].creatives) == {c["ref"] for c in a["creatives"]} and set(mb.stages[0].creatives) == {c["ref"] for c in b["creatives"]}
    assert {c.ref for c in ma.creatives} == {c["ref"] for c in a["creatives"]} and {c.ref for c in mb.creatives} == {c["ref"] for c in b["creatives"]}

# ---------------------------------------------------------------- 24 Thunder Dome
def test_thunderdome_payload_abo_one_creative_per_adset_paired_exclusions(env):
    t = tenant(); acc = account(t, audiences={f"vv3:v{i}": {"id": f"ca_vv3_v{i}", "size": 1000, "consent": True} for i in range(3)})
    mem = td_member(t, env["files"]); m = AS.manifest_for("thunderdome", mem, acc)
    assert AS.validate(m, mem, acc) == {**AS.validate(m, mem, acc), "status": "OK", "reasons": []}
    pl = AS.compile(m, acc, mem)
    camp = ops(pl, "create_campaign"); sets = ops(pl, "create_adset"); ads = ops(pl, "create_ad")
    assert len(camp) == 1 and camp[0]["params"]["is_adset_budget_sharing_enabled"] is False and "daily_budget" not in camp[0]["params"] and camp[0]["buying"] == "ABO"
    assert len(sets) == len(ads) == 3 and all(s["one_creative_per_adset"] for s in sets)
    assert [s["params"]["daily_budget"] for s in sets] == [2000, 2000, 2000]            # 60/day split across 3 ad sets
    assert len({s["creative_ref"] for s in sets}) == 3 and len({a["creative_ref"] for a in ads}) == 3
    for s in sets:   # own-video exclusion present and bound to THIS creative only
        ex = s["params"]["targeting"]["excluded_custom_audiences"]
        assert {"id": f"ca_vv3_{s['creative_ref']}"} in ex and not any(e["id"].startswith("ca_vv3_") and e["id"] != f"ca_vv3_{s['creative_ref']}" for e in ex)
        assert s["params"]["bid_strategy"] == "LOWEST_COST_WITHOUT_CAP"
    assert all(set(e.identities) == {"fb_page:pg_PRACTICE", "ig:ig_DEMO_1"} for e in m.stages[0].exclusions)   # paired FB + IG
    assert not ops(pl, "create_custom_audience") and all(p["allowed_now"] for p in ops(pl, "activate"))
    assert m.toggles["cbo"] is False and m.toggles["advantage_campaign_budget"] is False and m.toggles["advantage_creative"] is False

def test_thunderdome_without_existing_audiences_stages_publish_first_stop(env):
    t = tenant(); acc = account(t); mem = td_member(t, env["files"]); m = AS.manifest_for("thunderdome", mem, acc)
    v = AS.validate(m, mem, acc); assert v["status"] == "OK" and any("published first" in w for w in v["warnings"])
    pl = AS.compile(m, acc, mem)
    aud = ops(pl, "create_custom_audience"); att = ops(pl, "update_adset_targeting"); act = ops(pl, "activate")
    assert len(aud) == 3 and all(a["prerequisite"].startswith("videos published") and a["wire_shape_verified"] is False for a in aud)
    assert len(att) == 3 and act[0]["allowed_now"] is False and "exclusion" in act[0]["why"]
    idx = [pl.index(p) for p in aud]; assert min(idx) > max(pl.index(p) for p in ops(pl, "create_ad"))   # audiences only after publish

def test_thunderdome_image_needs_5s_mp4_and_ig_pairing(env):
    t = tenant(); acc = account(t); mem = td_member(t, env["files"])
    mem["creatives"][0].update(kind="image", path=env["files"]["img"], seconds=None, origin=None)
    v = AS.validate(AS.manifest_for("thunderdome", mem, acc), mem, acc)
    assert any("5-second MP4" in r for r in v["reasons"])
    mem["creatives"][0].update(kind="video", path=env["files"]["v0"], seconds=5.0, origin="image->mp4")
    assert AS.validate(AS.manifest_for("thunderdome", mem, acc), mem, acc)["status"] == "OK"
    m = AS.manifest_for("thunderdome", mem, acc); m.stages[0].exclusions[1].identities = ["fb_page:pg_PRACTICE"]   # someone dropped the IG half
    assert any("paired" in r or "Instagram" in r for r in AS.validate(m, mem, acc)["reasons"])

def test_changing_a_video_changes_its_exclusion_binding(env):
    t = tenant(); acc = account(t); mem = td_member(t, env["files"]); m = AS.manifest_for("thunderdome", mem, acc)
    e0 = m.stages[0].exclusions[0]; assert e0.video_ref == "v0" and e0.key().startswith("v0|video_view_3s|")
    m.creatives[0].video_ref = "v0_recut"                     # the creative's video was replaced
    v = AS.validate(m, mem, acc); assert v["status"] == "BLOCKED" and any("bound to video 'v0'" in r for r in v["reasons"])
    mem["creatives"][0]["video_ref"] = "v0_recut"; m2 = AS.manifest_for("thunderdome", mem, acc)   # rebuilt: binding follows the video
    assert m2.stages[0].exclusions[0].video_ref == "v0_recut" and m2.stages[0].exclusions[0].key() != e0.key() and AS.validate(m2, mem, acc)["status"] == "OK"

def test_thunderdome_consistent_bidding_and_toggle_audit(env):
    t = tenant(); acc = account(t); mem = td_member(t, env["files"]); m = AS.manifest_for("thunderdome", mem, acc)
    m.extras["bidding_per_adset"] = ["LOWEST_COST_WITHOUT_CAP", "COST_CAP"]
    assert any("one bidding mode" in r for r in AS.validate(m, mem, acc)["reasons"])
    m2 = AS.manifest_for("thunderdome", mem, acc); m2.toggles["advantage_creative"] = True; m2.toggles["cbo"] = True
    rs = AS.validate(m2, mem, acc)["reasons"]; assert any("ABO only" in r for r in rs) and any("Advantage creative" in r for r in rs)
    assert any("winners stay" in n for n in m.stages[0].notes) and any("holiday" in n for n in m.stages[0].notes)

# ---------------------------------------------------------------- 25-F Forester
def test_forester_bins_abo_same_audience_one_campaign_per_stage(env):
    t = tenant(); acc = account(t); mem = forester_member(t, env["files"]); m = AS.manifest_for("forester", mem, acc)
    assert AS.validate(m, mem, acc)["status"] == "OK"
    b1, dr, b2 = m.stage("bin1"), m.stage("dr"), m.stage("bin2")
    assert len(b1.creatives) == 6 and b1.value_only and b1.buying == dr.buying == b2.buying == "ABO" and b1.audience["kind"] == "lookalike_stack" and b1.audience["expansion"] is False
    assert b1.optimization_goal == "THRUPLAY" and b1.objective == "OUTCOME_ENGAGEMENT" and dr.objective == "OUTCOME_LEADS"
    assert dr.order == b2.order == 2 and "bin2" in dr.concurrent_with and "dr" in b2.concurrent_with and not set(b1.creatives) & set(b2.creatives)
    assert "video_view_10s" in dr.audience["events"] and AS.CAP_VV10 in b1.requires
    pl = AS.compile(m, acc, mem)
    camps = ops(pl, "create_campaign"); assert len(camps) == 3 and all("daily_budget" not in c["params"] for c in camps)
    bin1_sets = [s for s in ops(pl, "create_adset") if s["stage"] == "bin1"]
    assert len(bin1_sets) == 6 and len({json.dumps(s["params"]["targeting"], sort_keys=True) for s in bin1_sets}) == 1   # same audience in every bin-1 ad set
    assert all(s["params"]["targeting"]["targeting_automation"]["advantage_audience"] == 0 for s in bin1_sets)
    warm = [s for s in ops(pl, "create_adset") if s["stage"] in ("dr", "bin2")]
    assert all({"id": "ca_warm"} in s["params"]["targeting"]["custom_audiences"] for s in warm)
    assert all({"id": "ca_buyers"} in s["params"]["targeting"]["excluded_custom_audiences"] and {"id": "ca_optout"} in s["params"]["targeting"]["excluded_custom_audiences"] for s in ops(pl, "create_adset"))
    assert not any("call_to_action" in json.dumps(c["params"]) for c in ops(pl, "create_adcreative") if c["stage"] == "bin1")

def test_forester_bin_rules_fail_closed(env):
    t = tenant(); acc = account(t); f = env["files"]
    mem = forester_member(t, f); mem["creatives"] = [c for c in mem["creatives"] if c["ref"] not in ("v4", "v5")]   # 4 in bin 1
    assert any("5-12 unique videos" in r for r in AS.validate(AS.manifest_for("forester", mem, acc), mem, acc)["reasons"])
    mem = forester_member(t, f); mem["creatives"][0]["cta"] = "BOOK_NOW"; mem["creatives"][0]["text"] = "Book a call"   # sales CTA in value bin
    assert any("sales CTA" in r for r in AS.validate(AS.manifest_for("forester", mem, acc), mem, acc)["reasons"])
    mem = forester_member(t, f); m = AS.manifest_for("forester", mem, acc); m.stage("bin2").creatives.append("v0")   # bin-1 asset reused in bin 2
    rs = AS.validate(m, mem, acc)["reasons"]; assert any("DIFFERENT value bin" in r for r in rs) and any("wrong bin" in r for r in rs)
    m = AS.manifest_for("forester", mem, acc); m.stage("bin1").buying = "CBO"   # no silent CBO substitution
    assert any("no CBO substitution" in r for r in AS.validate(m, mem, acc)["reasons"])
    m = AS.manifest_for("forester", mem, acc); m.stage("bin1").audience["expansion"] = True
    assert any("expansion must be OFF" in r for r in AS.validate(m, mem, acc)["reasons"])
    acc2 = account(t, caps={**ALL_OK, AS.CAP_VV10: AS.UNVERIFIED})   # no native 10-second capability = BLOCKED
    assert any(AS.CAP_VV10 in r for r in AS.validate(AS.manifest_for("forester", mem, acc2), mem, acc2)["reasons"])
    mem2 = forester_member(t, f, lookalike_sources=[]); m2 = AS.manifest_for("forester", mem2, acc)   # honest cold fallback
    assert m2.stage("bin1").audience["kind"] == "cold_fit" and AS.validate(m2, mem2, acc)["status"] == "OK"

def test_forester_watch_events_and_bin2_cannot_outrun_bin1(env):
    assert AS.watch_event({"name": "video_view_10s"})["advance"] and AS.watch_event({"name": "thruplay"})["advance"]
    assert not AS.watch_event({"name": "video_view_10s", "confirmed": False})["advance"]
    assert not AS.watch_event({"name": "partial"})["advance"] and not AS.watch_event({"name": "time_on_page"})["advance"] and not AS.watch_event(None)["advance"]
    t = tenant(); acc = account(t); acc["audiences"]["warm_pool"]["size"] = 40
    mem = forester_member(t, env["files"], budget_split={"bin1": 20, "dr": 30, "bin2": 50}); m = AS.manifest_for("forester", mem, acc)
    rs = AS.validate(m, mem, acc)["reasons"]; assert any("cannot scale ahead" in r for r in rs)

# ---------------------------------------------------------------- 25-H Hammer
def test_hammer_cbo_cohort_expansion_off_own_exclusions_existing_posts(env):
    t = tenant(); acc = account(t, audiences={f"vv3:p{i}": {"id": f"ca_vv3_p{i}", "size": 500, "consent": True} for i in range(5)})
    mem = hammer_member(t); m = AS.manifest_for("hammer", mem, acc)
    assert AS.validate(m, mem, acc)["status"] == "OK"
    sf = m.stage("shortform"); assert sf.buying == "CBO" and sf.audience == {"kind": "cohort", "key": "booked_recent", "window_hours": 72, "expansion": False}
    assert sf.optimization_goal == "THRUPLAY" and sf.objective == "OUTCOME_ENGAGEMENT" and sf.value_only and AS.CAP_CROSSPOST in sf.requires and AS.CAP_CBO in sf.requires
    assert sf.frequency.fatigue_above is None and (sf.frequency.target_min, sf.frequency.target_max) == (15, 20) and "not proof each lead saw" in sf.frequency.note
    pl = AS.compile(m, acc, mem)
    camp = ops(pl, "create_campaign")[0]["params"]; assert camp["daily_budget"] == 10000 and "is_adset_budget_sharing_enabled" not in camp
    sets = ops(pl, "create_adset"); assert len(sets) == 5 and all("daily_budget" not in s["params"] for s in sets)
    for s in sets:
        tg = s["params"]["targeting"]
        assert tg["targeting_automation"]["advantage_audience"] == 0 and tg["custom_audiences"] == [{"id": "ca_booked72"}]
        assert {"id": f"ca_vv3_{s['creative_ref']}"} in tg["excluded_custom_audiences"] and {"id": "ca_buyers"} in tg["excluded_custom_audiences"] and {"id": "ca_cancel"} in tg["excluded_custom_audiences"]
    assert all(c["params"]["object_story_spec"]["object_story_id"].startswith("pg_PRACTICE_10") for c in ops(pl, "create_adcreative"))

def test_hammer_fails_on_cta_contamination_pillars_music_licence_and_capabilities(env):
    t = tenant(); acc = account(t)
    mem = hammer_member(t); mem["creatives"][0]["text"] = "Book your call now"
    assert any("sales CTA" in r for r in AS.validate(AS.manifest_for("hammer", mem, acc), mem, acc)["reasons"])
    mem = hammer_member(t); mem["creatives"] = [c for c in mem["creatives"] if c["pillar"] != "expectations"]
    assert any("missing expectations" in r for r in AS.validate(AS.manifest_for("hammer", mem, acc), mem, acc)["reasons"])
    mem = hammer_member(t); mem["creatives"][1]["copyrighted_music"] = True; mem["creatives"][2]["licensed"] = False
    rs = AS.validate(AS.manifest_for("hammer", mem, acc), mem, acc)["reasons"]; assert any("copyrighted music" in r for r in rs) and any("not licensed" in r for r in rs)
    mem = hammer_member(t); m = AS.manifest_for("hammer", mem, acc); m.stage("shortform").exclusions[0].video_ref = "p9"   # exclusion for another video
    assert any("bound to video 'p9'" in r for r in AS.validate(m, mem, acc)["reasons"])
    acc2 = account(t, caps={**ALL_OK, AS.CAP_CROSSPOST: AS.UNVERIFIED}); mem = hammer_member(t)
    assert any(AS.CAP_CROSSPOST in r for r in AS.validate(AS.manifest_for("hammer", mem, acc2), mem, acc2)["reasons"])
    acc3 = account(t); acc3["audiences"]["booked_recent"]["size"] = 60   # unavailable audience size
    assert any("< 100 minimum" in r for r in AS.validate(AS.manifest_for("hammer", mem, acc3), mem, acc3)["reasons"])
    acc4 = account(t, approved_daily_cap=50)                            # insufficient approved budget
    assert any("approved daily cap" in r for r in AS.validate(AS.manifest_for("hammer", mem, acc4), mem, acc4)["reasons"])
    m = AS.manifest_for("hammer", mem, acc); m.stage("shortform").audience["expansion"] = True
    assert any("expansion must be OFF" in r for r in AS.validate(m, mem, acc)["reasons"])

def test_hammer_longform_is_separate_and_abo_or_cbo_with_real_library(env):
    t = tenant(); acc = account(t)
    lf = [{"ref": f"L{i}", "kind": "existing_post", "post_id": f"20{i}", "seconds": 900, "text": "deep dive", "stage": "longform", "pillar": "objections"} for i in range(6)]
    mem = hammer_member(t, longform_budget_daily=30); mem["creatives"] += lf
    m = AS.manifest_for("hammer", mem, acc); assert AS.validate(m, mem, acc)["status"] == "OK"
    assert m.stage("longform").buying == "ABO" and len(ops(AS.compile(m, acc, mem), "create_campaign")) == 2
    m2 = AS.manifest_for("hammer", dict(mem, longform_buying="CBO"), acc); assert m2.stage("longform").buying == "CBO" and AS.validate(m2, mem, acc)["status"] == "OK"
    mem3 = hammer_member(t, longform_budget_daily=30); mem3["creatives"] += lf[:3]
    assert any("6-12+ library" in r for r in AS.validate(AS.manifest_for("hammer", mem3, acc), mem3, acc)["reasons"])

def test_hammer_email_plan_under_15_with_reminders_quiet_hours_and_stops():
    now = dt.datetime(2026, 11, 7, 9, 0); booking = dt.datetime(2026, 11, 10, 10, 0)
    p = AS.hammer_email_plan(booking, now, existing_reminders=4, quiet_hours=(21, 8), per_day=6, cap=15)
    assert p["activated"] is False and 0 < len(p["emails"]) <= 10 and p["total_with_reminders"] < 15
    hours = [dt.datetime.fromisoformat(e["at"]).hour for e in p["emails"]]; assert all(8 <= h < 21 for h in hours)
    per_day = {}
    for e in p["emails"]: d = e["at"][:10]; per_day[d] = per_day.get(d, 0) + 1
    assert max(per_day.values()) <= 6 and all(dt.datetime.fromisoformat(e["at"]) < booking for e in p["emails"])
    for st in ("cancelled", "purchased", "opted_out", "revoked", "no_booking"):
        assert AS.hammer_email_plan(booking, now, existing_reminders=2, state=st)["emails"] == []

# ---------------------------------------------------------------- 25-V Venus
def test_venus_ordering_no_intro_cta_three_categories_and_10s_goal(env):
    t = tenant(); acc = account(t); mem = venus_member(t, env["files"]); m = AS.manifest_for("venus", mem, acc)
    assert AS.validate(m, mem, acc)["status"] == "OK"
    assert [s.key for s in sorted(m.stages, key=lambda s: s.order)] == ["v1", "v2", "v3", "dr", "value_bin"]
    assert m.stage("v1").audience["kind"] == "cold_dr_audiences" and all(m.stage(k).includes == ["warm_pool"] for k in ("v2", "v3", "dr", "value_bin"))
    assert "10 seconds" in m.stage("v1").notes[0] and "not a 3-second exclusion" in m.stage("v1").notes[0] and not m.stage("v1").exclusions
    assert m.stage("dr").concurrent_with == ["value_bin"] and m.stage("value_bin").concurrent_with == ["dr"]
    pl = AS.compile(m, acc, mem); order = [p["stage"] for p in ops(pl, "create_campaign")]; assert order == ["v1", "v2", "v3", "dr", "value_bin"]
    mem2 = venus_member(t, env["files"]); mem2["creatives"][0]["cta"] = "APPLY_NOW"
    assert any("CTA in introductory content" in r for r in AS.validate(AS.manifest_for("venus", mem2, acc), mem2, acc)["reasons"])
    mem3 = venus_member(t, env["files"]); [c.update(category="mindset") for c in mem3["creatives"] if c["stage"] == "v3"]
    assert any("at least 3 distinct category" in r for r in AS.validate(AS.manifest_for("venus", mem3, acc), mem3, acc)["reasons"])
    m4 = AS.manifest_for("venus", mem, acc); m4.stages[0].order, m4.stages[3].order = 4, 1
    assert any("venus order must be" in r for r in AS.validate(m4, mem, acc)["reasons"])

# ---------------------------------------------------------------- 25-R Harvester
def test_harvester_windows_overrides_and_dwell_is_not_watch(env):
    t = tenant(); acc = account(t); mem = harvester_member(t, env["files"]); m = AS.manifest_for("harvester", mem, acc)
    assert AS.validate(m, mem, acc)["status"] == "OK" and [s.key for s in m.stages] == ["v1", "bin1", "dr", "post_purchase"]
    assert m.stage("bin1").audience["window_days"] == [0, 5] and m.stage("bin1").frequency.target_min == 3 and m.stage("post_purchase").audience["windows"] == AS.HARVESTER_WINDOWS
    w = AS.harvester_window(2, offer_exists=True, resources_ok=True); assert w["window"] == "education" and w["upsell"] is False
    w = AS.harvester_window(20, offer_exists=True, resources_ok=True); assert w["window"] == "upsell_eligible" and w["upsell"] is True
    w = AS.harvester_window(20, offer_exists=False, resources_ok=True); assert w["upsell"] is False and "no actual offer" in w["why"]
    w = AS.harvester_window(20, offer_exists=True, resources_ok=False); assert w["upsell"] is False and "resources" in w["why"]
    assert AS.harvester_window(50, offer_exists=True, resources_ok=True)["upsell"] is False
    assert AS.harvester_window(20, offer_exists=True, resources_ok=True, refunded=True)["window"] == "refunded"
    assert AS.harvester_window(20, offer_exists=True, resources_ok=True, purchased=False, thank_you_page_seen=True)["window"] == "unconfirmed"
    assert AS.watch_event({"name": "dwell"})["advance"] is False
    m.stage("dr").audience["dwell_as_watch"] = True; assert any("time on page is not a watch event" in r for r in AS.validate(m, mem, acc)["reasons"])
    acc2 = account(t, caps={**ALL_OK, AS.CAP_RET180: AS.UNVERIFIED})
    assert any(AS.CAP_RET180 in r for r in AS.validate(AS.manifest_for("harvester", mem, acc2), mem, acc2)["reasons"])
    m3 = AS.manifest_for("harvester", mem, acc); m3.extras["offer_exists"] = False
    assert any("needs an actual offer" in r for r in AS.validate(m3, mem, acc)["reasons"])

# ---------------------------------------------------------------- 26-C cyclic
def test_cyclic_ladder_no_false_schedule_and_diagnosis(env):
    t = tenant(); acc = account(t); f = env["files"]
    dr = [dict(c, cta="APPLY_NOW", text="Apply") for c in vids(f, ["v0", "v1"], "dr")]
    req = {"id": "m_cyc", "tenant": t, "budget_daily": 90, "days": 7, "link": "https://demo.test/apply", "special_ad_categories": [], "creatives": dr, "funnel_kind": "call",
           "funnel": {"confirmed_booking_step": False, "application_step": True}, "conversions_7d": 44, "needed_7d": 50}
    m = AS.manifest_for("cyclic", req, acc)
    assert [s.event for s in m.stages] == ["SUBMIT_APPLICATION", "LEAD"]
    sched = next(r for r in m.extras["ladder"] if r["event"] == "SCHEDULE"); assert sched["included"] is False and "request-only" in sched["why"]
    assert [s.daily_budget for s in m.stages] == [45.0, 45.0]   # explicit split, no duplicated budget
    d = m.extras["diagnosis"]; assert d["diagnosis"] == "near_threshold" and d["automatic_relaunch"] is False and d["duplicate_budget"] is False and "50 optimisation events per 7 days" in d["denominator"]
    far = AS.learning_diagnosis(5, 50, bottleneck="application page"); assert far["diagnosis"] == "far_short" and "application page" in far["action"] and far["cyclic_option"]
    assert AS.validate(m, req, acc)["status"] == "OK"
    pl = AS.compile(m, acc, req); assert [p["params"]["promoted_object"]["custom_event_type"] for p in ops(pl, "create_adset")] == ["SUBMIT_APPLICATION"] * 2 + ["LEAD"] * 2
    ecom = AS.cyclic_ladder("ecommerce", ["PURCHASE", "VIEW_CONTENT"], {"cart": True})
    assert [r["event"] for r in ecom if r["included"]] == ["PURCHASE", "VIEW_CONTENT"] and "does not report" in next(r["why"] for r in ecom if r["event"] == "ADD_TO_CART")
    booked = dict(req, funnel={"confirmed_booking_step": True, "application_step": True})
    assert [s.event for s in AS.manifest_for("cyclic", booked, acc).stages] == ["SCHEDULE", "SUBMIT_APPLICATION", "LEAD"]

# ---------------------------------------------------------------- 26 scaling
def test_portfolio_rejects_over_100_and_requires_explicit_coherent_split():
    bad = AS.portfolio({"foundation": 90, "testing": 10, "optimization": 20})       # the SOP's ranges summed blindly = 120%
    assert bad["status"] == "BLOCKED" and any("> 100%" in r for r in bad["reasons"])
    ok = AS.portfolio({"foundation": 80, "scaling": 10, "testing": 10}); assert ok["status"] == "OK" and ok["total_pct"] == 100
    assert AS.portfolio({"foundation": 70, "testing": 10})["status"] == "BLOCKED"          # unallocated remainder must be named
    assert any("outside the taught" in w for w in AS.portfolio({"foundation": 60, "testing": 40})["warnings"])
    assert any("no foundation" in r for r in AS.portfolio({"testing": 100})["reasons"])

def test_budget_increase_respects_caps_duration_learning_and_profit():
    kw = dict(approved_daily_cap=100, current_days=7, proposed_days=7, approved_days=7, profitable=True, learning_window_days=3, days_running=5)
    assert AS.budget_change(50, 60, **kw)["status"] == "OK"
    r = AS.budget_change(50, 120, **kw); assert any("approved daily cap" in x for x in r["reasons"])
    r = AS.budget_change(50, 60, **{**kw, "proposed_days": 14}); assert any("duration 14 days exceeds the approved 7" in x for x in r["reasons"])
    r = AS.budget_change(50, 70, **kw); assert any("exceeds the 20% rule" in x for x in r["reasons"])
    r = AS.budget_change(50, 60, **{**kw, "profitable": False}); assert any("not profitable" in x for x in r["reasons"])
    r = AS.budget_change(50, 60, **{**kw, "days_running": 1}); assert any("learning window" in x for x in r["reasons"])
    r = AS.budget_change(50, 60, **{**kw, "cash_available_total": 300}); assert any("available cash" in x for x in r["reasons"])
    r = AS.budget_change(50, 30, **kw); assert any("never cut" in x for x in r["reasons"])
    assert AS.budget_change(50, 60, **kw)["executed"] is False

def test_profitable_low_ctr_not_killed_and_prohibited_tactics_refused():
    assert AS.kill_check({"cpr": 20, "target": 30, "ctr": 0.9, "frequency": 6, "spend": 300, "results": 15})["kill"] is False
    assert meta_ads.verdict({"status": "ACTIVE", "spend": 200, "results": 10, "cpr": 20, "ctr": 1.2, "currency": "GBP", "result_label": "leads", "frequency": 5.5}, 30)["verdict"] == "keep"
    assert AS.kill_check({"cpr": None, "target": 30, "ctr": 0.5, "frequency": 4.5, "spend": 90, "results": 0})["kill"] is True
    assert AS.kill_check({"cpr": None, "target": 30, "ctr": 0.5, "frequency": 9, "spend": 90, "results": 0, "policy": {"stage": "warm", "fatigue_above": None, "target_min": 15}})["kill"] is False
    assert AS.refuse_prohibited("open a second ad account under a fake business identity to get around the suspension")["refused"]
    assert AS.refuse_prohibited("use a FOX tag agency account rental")["refused"] and AS.refuse_prohibited("raise the winner by 20%") is None

def test_warm_frequency_8_is_not_fatigue_but_cold_frequency_4_is(env):
    warm = AS.FrequencyPolicy("warm", 72, 15, 20, None)
    w = AS.fatigue_check(warm, 8); assert w["fatigue"] is False and w["below_target"] is True and "15-20" in w["why"]
    c = AS.fatigue_check(None, 4); assert c["fatigue"] is True and "cold" in c["why"]
    c2 = AS.fatigue_check(AS.FrequencyPolicy("cold", 72, None, None, 3.0), 4); assert c2["fatigue"] is True
    assert AS.fatigue_check(AS.FrequencyPolicy("warm", 720, 3, 5, None), 8)["above_target"] is True and AS.fatigue_check(AS.FrequencyPolicy("warm", 720, 3, 5, None), 8)["fatigue"] is False
    row = {"status": "ACTIVE", "spend": 50, "results": 2, "cpr": 25, "ctr": 2.5, "currency": "GBP", "result_label": "leads", "frequency": 8}
    assert meta_ads.verdict(row, 30, policy=warm.to_dict())["fatigue"]["fatigue"] is False and meta_ads.verdict({**row, "frequency": 4}, 30)["fatigue"]["fatigue"] is True
    from operator_ai.agents import ads_ops
    ins = [{"id": "a1", "name": "DEMO warm retarget", "status": "ACTIVE", "frequency": 8, "ctr": 3, "spend": 10}, {"id": "a2", "name": "DEMO cold hook", "status": "ACTIVE", "frequency": 4, "ctr": 3, "spend": 10}]
    d = {x["id"]: {f[0] for f in x["flags"]} for x in ads_ops.diagnose(ins, 150)}
    assert "fatigue" not in d.get("a1", set()) and "fatigue" in d["a2"]

# ---------------------------------------------------------------- meta_ads wiring (PRACTICE account, fake Graph, no money)
def test_generic_launch_is_labelled_generic(env):
    with tenancy.use(tenant()):
        cr = [{"kind": "image", "path": env["files"]["img"], "headline": "H", "text": "Book a free call", "cta": "BOOK_NOW"}]
        spec = meta_ads.build_spec(OWNER, "run at £20/day for 7 days to https://acme.test/apply", cr, {"business_name": "Acme"})
        assert spec["strategy"] == "generic" and spec["buying"] == "ABO" and "special_ad_categories" not in spec
        a = meta_ads.propose("launch", spec, meta_ads.summary(spec), OWNER)
        r = meta_ads.decide(a["id"], "approved", OWNER); assert r["status"] == "done" and r["result"]["strategy"] == "generic" and r["result"]["status"] == "ACTIVE"
        sets = [p["args"] for p in posts(env["fake"], "adsets$")]; assert "excluded_custom_audiences" not in json.loads(sets[0]["targeting"])
        p = meta_ads.performance(); assert p["campaigns"][0]["strategy"] == "generic" and p["rows"][0]["fatigue"]["stage"] == "cold"

def test_thunderdome_manifest_launch_readback_has_exclusions_abo_and_policy(env):
    t = tenant()
    with tenancy.use(t):
        acc = account(t, audiences={f"vv3:v{i}": {"id": f"ca_vv3_v{i}", "size": 1000, "consent": True} for i in range(2)})
        acc.update(account_id=meta_graph.practice_account_id(), page_id=meta_graph.PRACTICE_PAGE["id"], pixel_id=meta_graph.PRACTICE_PIXEL["id"])
        mem = td_member(t, env["files"], n=2); m = AS.manifest_for("thunderdome", mem, acc)
        spec = meta_ads.spec_from_manifest(m, acc, mem)
        assert spec["strategy"] == "thunderdome" and spec["buying"] == "ABO" and spec["activate"] is True and spec["special_ad_categories"] == [] and spec["problems"] == []
        assert spec["frequency_policy"]["fatigue_above"] == 3.0 and spec["per_adset"] == 30 and spec["advantage_audience"] is True
        a = meta_ads.propose("launch", spec, meta_ads.summary(spec), OWNER); assert a["status"] == "awaiting" and posts(env["fake"]) == []
        r = meta_ads.decide(a["id"], "approved", OWNER); assert r["status"] == "done", r
        res = r["result"]; assert res["status"] == "ACTIVE" and res["strategy"] == "thunderdome" and res["buying"] == "ABO"
        camp = [p for p in posts(env["fake"], "campaigns$")][0]["args"]; assert camp["is_adset_budget_sharing_enabled"] == "false" and "daily_budget" not in camp
        sets = [p["args"] for p in posts(env["fake"], "adsets$")]; assert len(sets) == 2 and all(s["daily_budget"] == "3000" for s in sets)
        for s, ref in zip(sets, ["v0", "v1"]):
            ex = json.loads(s["targeting"])["excluded_custom_audiences"]
            assert {"id": f"ca_vv3_{ref}"} in ex and not any(e["id"].startswith("ca_vv3_") and e["id"] != f"ca_vv3_{ref}" for e in ex)
        assert len(posts(env["fake"], "/ads$")) == 2 and len(posts(env["fake"], "advideos$")) == 2
        # readback: stored objects carry the binding; the campaign remembers its strategy + policy; verdict uses the cold policy
        objs = json.loads(meta_ads.campaigns()[0]["objects"]); assert [o["exclusion"]["audience_id"] for o in objs] == ["ca_vv3_v0", "ca_vv3_v1"]
        st = meta_ads.strategy_of(res["campaign_id"]); assert st["strategy"] == "thunderdome" and st["policy"]["stage"] == "cold"
        p = meta_ads.performance(); assert p["campaigns"][0]["strategy"] == "thunderdome" and all(r["strategy"] == "thunderdome" for r in p["rows"])

def test_manifest_launch_without_exclusion_audiences_stays_paused(env):
    t = tenant()
    with tenancy.use(t):
        acc = account(t); acc.update(account_id=meta_graph.practice_account_id(), page_id=meta_graph.PRACTICE_PAGE["id"], pixel_id=meta_graph.PRACTICE_PIXEL["id"])
        mem = td_member(t, env["files"], n=2); spec = meta_ads.spec_from_manifest(AS.manifest_for("thunderdome", mem, acc), acc, mem)
        assert spec["activate"] is False and "publish first" in spec["staged_reason"]
        a = meta_ads.propose("launch", spec, meta_ads.summary(spec), OWNER); r = meta_ads.decide(a["id"], "approved", OWNER)
        assert r["status"] == "done" and r["result"]["status"] == "PAUSED"
        assert not any(p["args"].get("status") == "ACTIVE" for p in posts(env["fake"]))       # nothing switched on
        assert meta_ads.campaigns()[0]["status"] == "PAUSED" and any("left paused" in s["label"] for s in r["progress"])

def test_forester_bin1_manifest_launch_value_only_abo_same_audience(env):
    t = tenant()
    with tenancy.use(t):
        acc = account(t); acc.update(account_id=meta_graph.practice_account_id(), page_id=meta_graph.PRACTICE_PAGE["id"], pixel_id=meta_graph.PRACTICE_PIXEL["id"])
        mem = forester_member(t, env["files"]); m = AS.manifest_for("forester", mem, acc)
        spec = meta_ads.spec_from_manifest(m, acc, mem, stage_key="bin1")
        assert spec["objective"] == "OUTCOME_ENGAGEMENT" and spec["optimization_goal"] == "THRUPLAY" and spec["advantage_audience"] is False and spec["activate"] is True
        assert all(c["cta"] == "NO_BUTTON" for c in spec["creatives"]) and spec["frequency_policy"]["stage"] == "cold"
        a = meta_ads.propose("launch", spec, meta_ads.summary(spec), OWNER); r = meta_ads.decide(a["id"], "approved", OWNER); assert r["status"] == "done", r
        sets = [json.loads(p["args"]["targeting"]) for p in posts(env["fake"], "adsets$")]
        assert len(sets) == 6 and len({json.dumps(s, sort_keys=True) for s in sets}) == 1 and sets[0]["targeting_automation"]["advantage_audience"] == 0
        assert {"id": "ca_buyers"} in sets[0]["excluded_custom_audiences"] and sets[0]["lookalike_sources"] == ["ca_buyers"]
        assert not any("call_to_action" in p["args"]["object_story_spec"] for p in posts(env["fake"], "adcreatives$"))
        dr = meta_ads.spec_from_manifest(m, acc, mem, stage_key="dr"); assert dr["custom_audiences"] == [{"id": "ca_warm"}] and dr["frequency_policy"]["fatigue_above"] is None

def test_hammer_cbo_is_blocked_on_an_account_without_verified_cbo(env):
    t = tenant()
    with tenancy.use(t):
        acc = account(t, caps={**ALL_OK, AS.CAP_CBO: AS.UNVERIFIED}); acc.update(account_id=meta_graph.practice_account_id(), page_id=meta_graph.PRACTICE_PAGE["id"])
        mem = hammer_member(t)
        with pytest.raises(AS.Blocked) as e: meta_ads.spec_from_manifest(AS.manifest_for("hammer", mem, acc), acc, mem)
        assert any("CBO is unverified" in r for r in e.value.reasons) and posts(env["fake"]) == []
