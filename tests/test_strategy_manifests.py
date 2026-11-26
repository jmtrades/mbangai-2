"""Addendum section 14 / Packages 23-26, 48: named ad strategies as typed, versioned manifests with exact budgets, native-event fidelity,
evidence-gated transitions, readback verification and exec_hub-only execution. Analytics states (disconnected / empty / zero / partial /
delayed) and incomparable accounts. CONTROLLED: fixtures are DEMO, the provider is a controlled fake / practice simulator, no network,
no ad object / audience / upload / activation / budget mutation reaches any real account."""
import os
from decimal import Decimal

import pytest

from operator_ai import ad_strategies as AS, ads_analysis as AA, exec_hub as hub, tenancy, db
from operator_ai.areas import ads_fix as AF
from tests.exec_fakes import net, tenant as hub_tenant, OWNER, COACH  # noqa: F401

ACCT = "act_PRACTICE_DEMO"
ALL_OK = {c: AS.SUPPORTED for c in AS.ALL_CAPS}


@pytest.fixture
def files(tmp_path):
    out = {}
    for n in range(14):
        v = tmp_path / f"v{n}.mp4"; v.write_bytes(b"DEMO fake mp4 " + os.urandom(16)); out[f"v{n}"] = str(v)
    img = tmp_path / "ad.png"; img.write_bytes(b"\x89PNG DEMO"); out["img"] = str(img)
    return out


def account(t, caps=None, **kw):
    a = {"tenant": t, "account_id": ACCT, "page_id": "pg_PRACTICE", "ig_user_id": "ig_DEMO_1", "pixel_id": "px_PRACTICE", "currency": "GBP",
         "capabilities": dict(ALL_OK if caps is None else caps), "approved_daily_cap": 500, "approved_total_cap": 20000, "approved_days": 30,
         "supported_events": ["LEAD", "SCHEDULE", "PURCHASE"],
         "audiences": {k: {"id": f"ca_{k}", "size": 400, "consent": True} for k in ("purchased", "opted_out", "revoked", "cancelled", "refunded", "customers", "booked_recent")}}
    a["audiences"]["warm_pool"] = {"id": "ca_warm", "size": 5200, "consent": True}
    a.update(kw); return a


def vids(files, refs, stage, **kw):
    return [{"ref": r, "kind": "video", "path": files[r], "thumb": files["img"], "seconds": 45, "headline": f"DEMO {r}", "text": "A useful idea", "stage": stage, **kw} for r in refs]


def dome(t, files, n=3, daily=50, **kw):
    m = {"id": "m_dome", "tenant": t, "business_name": "DEMO Dental", "budget_daily": daily, "days": 7, "link": "https://demo.test/apply", "special_ad_categories": [],
         "creatives": [dict(c, cta="BOOK_NOW") for c in vids(files, [f"v{i}" for i in range(n)], "dome")]}
    m.update(kw); return m


def forester(t, files, **kw):
    m = {"id": "m_forest", "tenant": t, "business_name": "DEMO Coach", "budget_daily": 100, "days": 14, "link": "https://demo.test/apply", "special_ad_categories": [],
         "lookalike_sources": ["ca_purchased"], "budget_split": {"bin1": 50, "dr": 30, "bin2": 20},
         "creatives": vids(files, [f"v{i}" for i in range(6)], "bin1") + vids(files, ["v6", "v7"], "bin2") + [dict(c, cta="APPLY_NOW") for c in vids(files, ["v8", "v9"], "dr")]}
    m.update(kw); return m


def venus(t, files):
    cr = vids(files, ["v0"], "v1") + vids(files, ["v1"], "v2") + [dict(c, category=k) for c, k in zip(vids(files, ["v2", "v3", "v4"], "v3"), ["mindset", "marketing", "money"])] + \
         [dict(c, cta="APPLY_NOW") for c in vids(files, ["v5", "v6", "v7"], "dr")] + vids(files, ["v8", "v9"], "value_bin")
    return {"id": "m_venus", "tenant": t, "business_name": "DEMO Brand", "budget_daily": 100, "days": 21, "link": "https://demo.test/apply", "special_ad_categories": [], "creatives": cr}


def harvester(t, files):
    cr = vids(files, ["v0", "v1"], "v1") + vids(files, ["v2", "v3"], "bin1") + [dict(c, cta="SIGN_UP") for c in vids(files, ["v4"], "dr")] + vids(files, ["v5"], "post_purchase")
    return {"id": "m_harv", "tenant": t, "business_name": "DEMO Course", "budget_daily": 100, "days": 30, "link": "https://demo.test/webinar", "special_ad_categories": [],
            "creatives": cr, "budget_split": {"v1": 40, "bin1": 30, "dr": 25, "post_purchase": 5}}


def ops(pl, op): return [p for p in pl if p["op"] == op]


# ---------------------------------------------------------------- typed, versioned manifests
def test_every_manifest_is_versioned_and_fully_typed(files):
    t = "tA"; acc = account(t)
    for name, mem in (("thunderdome", dome(t, files)), ("forester", forester(t, files)), ("venus", venus(t, files)), ("harvester", harvester(t, files))):
        m = AS.manifest_for(name, mem, acc)
        assert m.version == AS.MANIFEST_VERSION == 2 and m.attribution["click_days"] == 7 and m.readback_required and m.currency == "GBP"
        assert m.transitions == [{"from": a, "to": z, "evidence": e} for a, z, e in AS.APPROVED_TRANSITIONS[name]]
        for s in m.stages:
            assert isinstance(s.daily_budget, Decimal) and s.event_bindings and s.learning["judge_after"] and s.prerequisites
            assert s.retention_days in (180, 365) and s.suppress
        assert AS.validate(m, mem, acc)["status"] == "OK", AS.validate(m, mem, acc)["reasons"]
        assert sum((s.daily_budget for s in m.stages), Decimal(0)) == Decimal(mem["budget_daily"])   # coherent total


def test_thunderdome_budget_is_allocated_exactly_and_differs_per_business(files):
    acc = account("tA")
    a = dome("tA", files, n=3, daily=50); b = dome("tA", files, n=2, daily="200.01", id="m_gym", business_name="DEMO Gym")
    pa, pb = AS.compile(AS.manifest_for("thunderdome", a, acc), acc, a), AS.compile(AS.manifest_for("thunderdome", b, acc), acc, b)
    assert [x["params"]["daily_budget"] for x in ops(pa, "create_adset")] == [1667, 1667, 1666]          # 50.00 split exactly, not 16.67 x 3
    assert [x["params"]["daily_budget"] for x in ops(pb, "create_adset")] == [10001, 10000]
    assert all(x["outgoing"] and x["approval_required"] for x in pa) and ops(pa, "create_campaign")[0]["manifest_version"] == 2
    assert len(ops(pa, "create_ad")) == 3 and all(x["one_creative_per_adset"] for x in ops(pa, "create_adset"))


def test_thunderdome_missing_exclusion_support_blocks_and_never_swaps_in_a_generic_audience(files):
    mem = dome("tA", files)
    for caps in ({**ALL_OK, AS.CAP_VV3: AS.UNSUPPORTED}, {**ALL_OK, AS.CAP_VV3: AS.UNVERIFIED}):
        acc = account("tA", caps=caps); m = AS.manifest_for("thunderdome", mem, acc)
        with pytest.raises(AS.Blocked) as e: AS.compile(m, acc, mem)
        assert any(AS.CAP_VV3 in r for r in e.value.reasons)
    acc = account("tA"); m = AS.manifest_for("thunderdome", mem, acc)
    m.stages[0].audience = {"kind": "saved_audience", "substitute_for_exclusion": True, "expansion": True}
    assert any("cannot be replaced by a generic" in r for r in AS.validate(m, mem, acc)["reasons"])
    m2 = AS.manifest_for("thunderdome", mem, acc); m2.stages[0].exclusions = []
    assert any("own 3-second-view exclusion" in r for r in AS.validate(m2, mem, acc)["reasons"])


def test_static_image_needs_the_five_second_mp4_exception(files):
    acc = account("tA"); mem = dome("tA", files, n=2)
    mem["creatives"][1] = {"ref": "img1", "kind": "image", "path": files["img"], "stage": "dome", "cta": "BOOK_NOW"}
    assert any("5-second MP4" in r for r in AS.validate(AS.manifest_for("thunderdome", mem, acc), mem, acc)["reasons"])
    mem["creatives"][1].update(origin="image->mp4", seconds=5.0, kind="video")
    assert AS.validate(AS.manifest_for("thunderdome", mem, acc), mem, acc)["status"] == "OK"


def test_native_events_are_not_interchangeable(files):
    acc = account("tA")
    v = AS.manifest_for("venus", venus("tA", files), acc)
    v.stage("v1").event_bindings["attention"] = "video_view_3s"
    r = AS.validate(v, venus("tA", files), acc)["reasons"]
    assert any("cannot serve as the attention event" in x for x in r) and any("not substituted" in x for x in r)
    f = AS.manifest_for("forester", forester("tA", files), acc); f.stage("bin1").event_bindings["warm_entry"] = "video_view_15s"
    assert any("not substituted" in x for x in AS.validate(f, forester("tA", files), acc)["reasons"])
    h = harvester("tA", files); acc2 = account("tA", caps={**ALL_OK, AS.CAP_THRUPLAY: AS.UNSUPPORTED})
    assert any("thruplay" in x for x in AS.validate(AS.manifest_for("harvester", h, acc2), h, acc2)["reasons"])
    assert AS.NATIVE_EVENTS["video_view_3s"]["capability"] != AS.NATIVE_EVENTS["video_view_10s"]["capability"] != AS.NATIVE_EVENTS["video_view_15s"]["capability"]


def test_currency_mismatch_and_incoherent_split_block(files):
    mem = forester("tA", files); acc = account("tA", approved_currency="USD")
    assert any("currency mismatch" in r for r in AS.validate(AS.manifest_for("forester", mem, acc), mem, acc)["reasons"])
    bad = forester("tA", files, budget_split={"bin1": 60, "dr": 30, "bin2": 20}); acc = account("tA")
    assert any("incoherent budget" in r for r in AS.validate(AS.manifest_for("forester", bad, acc), bad, acc)["reasons"])


# ---------------------------------------------------------------- transitions need observed evidence
def test_forester_any_video_to_warm_without_compulsory_order(files):
    acc = account("tA"); m = AS.manifest_for("forester", forester("tA", files), acc)
    ok = AS.transition(m, "bin1", "dr", {"event": "video_view_10s", "event_confirmed": True, "warm_pool_size": 5200, "video_ref": "v5"})
    assert ok["allowed"] and "ANY bin-1 video" in ok["why"] and ok["executed"] is False
    assert not AS.transition(m, "bin1", "dr", {"event": "video_view_3s", "event_confirmed": True, "warm_pool_size": 5200})["allowed"]
    assert not AS.transition(m, "bin1", "dr", {"event": "video_view_10s", "event_confirmed": False, "warm_pool_size": 5200})["allowed"]
    assert "unknown" in AS.transition(m, "bin1", "dr", {"event": "video_view_10s", "event_confirmed": True})["why"]
    assert not AS.transition(m, "bin2", "dr", {})["allowed"]
    early = AS.transition(m, "bin1", "bin2", {"event": "video_view_10s", "event_confirmed": True, "warm_pool_size": 300, "new_warm_volume": 300,
                                               "proposed_daily": 60, "source_daily": 50})
    assert not early["allowed"] and "outscale" in early["why"]


def test_venus_order_and_harvester_purchase_override(files):
    acc = account("tA"); v = AS.manifest_for("venus", venus("tA", files), acc)
    assert not AS.transition(v, "v1", "dr", {})["allowed"]                                       # no skipping the cold value sequence
    assert AS.transition(v, "v1", "v2", {"event": "video_view_10s", "event_confirmed": True, "warm_pool_size": 900})["allowed"]
    h = AS.manifest_for("harvester", harvester("tA", files), acc)
    assert not AS.transition(h, "dr", "post_purchase", {"thank_you_page": True})["allowed"]
    assert AS.transition(h, "dr", "post_purchase", {"purchase_confirmed": True})["allowed"]
    assert not AS.transition(h, "bin1", "dr", {"days_in_frame": 1})["allowed"]
    assert AS.harvester_window(20, offer_exists=True, resources_ok=True, refunded=True)["upsell"] is False


def test_warm_frequency_is_not_cold_fatigue_and_profitable_low_ctr_survives():
    hammer = AS.FrequencyPolicy("warm", 72, 15, 20, None)
    assert AS.fatigue_check(hammer, 19)["fatigue"] is False and AS.fatigue_check(None, 3.5)["fatigue"] is True
    assert AS.kill_check({"cpr": "40.00", "target": "50", "ctr": 0.4, "frequency": 6})["kill"] is False


def test_thunderdome_judgement_winners_and_context_qualified_decline():
    assert AS.thunderdome_judgement({"spend": 30, "results": 0}, historical_cpr=45)["verdict"] == "too_early"
    w = AS.thunderdome_judgement({"spend": 90, "results": 3}, historical_cpr=45, target_cpr=40)
    assert w["verdict"] == "winner" and w["preserve"] and w["executed"] is False
    series = [{"results": 20, "cpr": 30}, {"results": 15, "cpr": 34}, {"results": 11, "cpr": 41}, {"results": 8, "cpr": 55}]
    assert AS.campaign_decline(series)["relaunch_signal"] is True
    held = AS.campaign_decline(series, ["holiday"]); assert held["decline"] and held["relaunch_signal"] is False and "holiday" in held["why"]
    assert AS.campaign_decline(series[:2])["relaunch_signal"] is False


# ---------------------------------------------------------------- readback: unknown until confirmed
def _readback_for(pl):
    rb = {"campaigns": {}, "adsets": {}, "ads_per_adset": {}}
    for p in pl:
        if p["op"] == "create_campaign": rb["campaigns"][p["stage"]] = {"special_ad_categories": [], "status": "PAUSED"}
        if p["op"] == "create_adset": rb["adsets"][p["creative_ref"]] = {"daily_budget": p["params"]["daily_budget"], "status": "PAUSED", "targeting": p["params"]["targeting"]}
        if p["op"] == "create_ad": rb["ads_per_adset"][p["creative_ref"]] = 1
    return rb


def test_readback_unknown_verified_and_mismatch(files):
    acc = account("tA"); mem = dome("tA", files); m = AS.manifest_for("thunderdome", mem, acc); pl = AS.compile(m, acc, mem)
    assert AS.verify_readback(m, pl, None)["status"] == "UNKNOWN"
    assert AS.verify_readback(m, pl, _readback_for(pl))["status"] == "VERIFIED"
    bad = _readback_for(pl); bad["campaigns"]["dome"]["daily_budget"] = 5000; bad["adsets"]["v0"]["daily_budget"] = 9999; bad["ads_per_adset"]["v1"] = 2
    bad["adsets"]["v2"]["status"] = "ACTIVE"
    mm = AS.verify_readback(m, pl, bad)
    assert mm["status"] == "MISMATCH" and len(mm["mismatches"]) == 4 and any("CBO substituted" in x for x in mm["mismatches"])


# ---------------------------------------------------------------- execution = exec_hub proposal only
def test_stage_is_proposed_through_exec_hub_and_runs_only_on_owner_tap_in_practice(net, files):
    ta, tb = hub_tenant(), hub_tenant()
    with tenancy.use(ta):
        acc = account(ta); mem = dome(ta, files); m = AS.manifest_for("thunderdome", mem, acc)
        AF.PRACTICE_STRATEGY.clear()
        x = AS.propose_stage(m, acc, mem, "dome", OWNER)
        assert x["status"] == "awaiting" and x["op"] == "launch_strategy" and x["area"] == "adsfix_meta", x.get("error")
        assert x["payload"]["allocation_minor"] == [1667, 1667, 1666] and x["payload"]["daily_budget"] == "50.00" and x["payload"]["max_total"] == "350.00"
        assert x["summary"]["money"] == 350 and x["summary"]["gate"] == "spend" and AF.PRACTICE_STRATEGY == {}       # proposing executed nothing
        dup = AS.propose_stage(m, acc, mem, "dome", OWNER); assert dup.get("duplicate") and dup["id"] == x["id"]   # no second card for the same payload
        assert not hub.can_approve(COACH)
        d = hub.decide(x["id"], "approved", OWNER); assert d["status"] == "done", d.get("error")
        res = d["result"]
        assert res["practice"] is True and res["activated"] is False and res["readback"]["status"] == "VERIFIED"
        assert any(s["op"] == "activate" and s["status"].startswith("held") for s in res["steps"])
    with tenancy.use(tb):
        assert hub.public(x["id"]) is None                                                                   # tenant B cannot see A's card
    assert net.calls == []


def test_blocked_manifest_is_never_queued(net, files):
    t = hub_tenant()
    with tenancy.use(t):
        acc = account(t, caps={**ALL_OK, AS.CAP_VV3: AS.UNSUPPORTED}); mem = dome(t, files); m = AS.manifest_for("thunderdome", mem, acc)
        hub.load_areas(); hub._init()
        before = db.q("SELECT COUNT(*) AS n FROM ex_actions", one=True)["n"]
        with pytest.raises(AS.Blocked): AS.propose_stage(m, acc, mem, "dome", OWNER)
        assert db.q("SELECT COUNT(*) AS n FROM ex_actions", one=True)["n"] == before


def test_live_strategy_launch_is_an_honest_hold_and_google_tiktok_stay_unsupported():
    with pytest.raises(hub.ExError) as e:
        AF.strategy_launch(None, {"platform": "meta", "account": ACCT, "manifest_fp": "x", "strategy": "thunderdome", "stage": "dome", "currency": "GBP",
                                  "daily_budget": "50", "steps": [{"op": "create_campaign"}]}, {"mode": "live"})
    assert e.value.kind == "unsupported" and "Nothing was sent" in str(e.value)
    hub.load_areas()
    for p in ("google", "tiktok"):
        ops_ = hub.AREAS[AA.AREA[p]]["ops"]
        for op in ("duplicate", "launch_strategy"):
            with pytest.raises(hub.ExError) as e2:
                (ops_[op].get("validate") or (lambda q, ops_=ops_, op=op: ops_[op]["run"](None, q, {"mode": "practice"})))({"platform": p})
            assert e2.value.kind == "unsupported"
    assert all(o.get("gate") for o in hub.AREAS["adsfix_meta"]["ops"].values())


# ---------------------------------------------------------------- analytics states and incomparable accounts
def test_analytics_separates_disconnected_empty_zero_partial_delayed():
    assert AA.data_state({"status": "disconnected"}) == ("disconnected", False)
    assert AA.data_state({"status": "empty"}) == ("empty", True)
    assert AA.data_state({"status": "zero"}) == ("zero", True)
    assert AA.data_state({"status": "rate_limited"}) == ("partial", False)
    assert AA.data_state({"status": "ok", "mode": "live", "delayed": True}) == ("delayed", False)
    assert AA.data_state({"status": "ok", "mode": "live"}) == ("real", True)
    assert {"zero", "delayed"} <= set(AA.DATA_STATES)


def test_cross_platform_never_collapses_currencies_or_windows():
    def row(p, cur, win, cpa):
        return {"platform": p, "label": p.title(), "mode": "live", "status": "ok", "account": {"currency": cur}, "attribution": {"window": win},
                "totals": {"cpa": cpa, "spend": 1000.0}}
    f = AA._cross([row("meta", "GBP", "7d_click_1d_view", 20.0), row("tiktok", "USD", "7d_click_1d_view", 60.0)])
    assert len(f) == 1 and f[0]["comparable"] is False and "currencies differ" in f[0]["title"] and f[0]["actions"] == [] and "×" not in f[0]["title"]
    g = AA._cross([row("meta", "GBP", "7d_click_1d_view", 20.0), row("google", "GBP", "30d_click", 60.0)])
    assert g[0]["comparable"] is False and "attribution windows differ" in g[0]["title"]
    h = AA._cross([row("meta", "GBP", "7d_click_1d_view", 20.0), row("tiktok", "GBP", "7d_click_1d_view", 60.0)])
    assert h[0]["comparable"] is True and "3.0×" in h[0]["title"]
