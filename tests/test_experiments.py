"""Package 57: typed member/account-bound experiment plans and the read-only evaluation contract. Offline, no providers, no launches."""
import time, pytest
from operator_ai import experiments as EX

T0 = 1_800_000_000.0
BASE = dict(tenant="t_acme", account="act_111", member="boss", hypothesis="A question hook lifts the click rate.", factor="hook",
            control={"name": "control", "content": {"hook": "Most coaches waste three hours a day on admin.", "headline": "Posting isn't the fix", "text": "See the next step.", "cta": "Learn More"}},
            variants=[{"name": "v1", "content": {"hook": "Are you still writing every post by hand?", "headline": "Posting isn't the fix", "text": "See the next step.", "cta": "Learn More"}}],
            audience={"cohort": "GB 25-65 cold, advantage audience", "exclusions": ["buyers", "opt-outs"]}, allocation={"control": 0.5, "v1": 0.5},
            metric={"name": "link_click_rate", "numerator": "link_clicks", "denominator": "impressions"},
            limits={"max_spend": 140, "currency": "GBP", "start": T0, "end": T0 + 7 * 86400, "approved": True, "approved_by": "boss"})

def _plan(**over):
    return EX.plan(**{**BASE, **over}, now=T0)

def _obs(c=(40, 2000), v=(60, 2000), **extra):
    arms = {"control": {"numerator": c[0], "denominator": c[1], "spend": 70, "window": [T0, T0 + 4 * 86400], "attribution": "7d_click", "tracking_ok": True},
            "v1": {"numerator": v[0], "denominator": v[1], "spend": 70, "window": [T0, T0 + 4 * 86400], "attribution": "7d_click", "tracking_ok": True}}
    for k, patch in (extra.pop("arm_patch", None) or {}).items(): arms[k].update(patch)
    return {"tenant": "t_acme", "account": "act_111", "arms": arms, **extra}

# ------------------------------------------------------------------ the plan
def test_plan_is_typed_bound_hashed_and_single_factor():
    p = _plan()
    assert p["status"] == "planned" and p["tenant"] == "t_acme" and p["account"] == "act_111" and p["member"] == "boss"
    assert p["factor"] == "hook" and p["comparison"] == "single_factor:hook" and p["arms"][1]["changed"] == ["hook"]
    assert len({a["hash"] for a in p["arms"]}) == 2 and all(len(a["hash"]) == 16 for a in p["arms"])
    assert p["causal_label"] == "observational comparison" and p["randomised"] is False and any("auction" in n for n in p["interference"])
    assert p["min_evidence"]["min_denominator_per_arm"] == 200 and "not benchmarks" in p["min_evidence"]["note"]
    assert p["outgoing"] is False and EX.summary(p)["approved"] is True

def test_more_than_one_changed_factor_must_be_labelled_multivariate():
    v = {"name": "v1", "content": {**BASE["variants"][0]["content"], "cta": "Book Now"}}     # hook AND cta differ
    with pytest.raises(EX.PlanError) as e: _plan(variants=[v])
    assert "not only 'hook'" in str(e.value) and "multivariate" in str(e.value)
    p = _plan(variants=[v], multivariate=True); assert p["comparison"] == "multivariate" and sorted(p["arms"][1]["changed"]) == ["cta", "hook"]

def test_plan_rejects_missing_or_bad_fields_listing_every_problem():
    with pytest.raises(EX.PlanError) as e:
        _plan(tenant="", metric={"name": "ctr", "numerator": "clicks", "denominator": "clicks"}, allocation={"control": 0.7, "v1": 0.7},
              limits={"max_spend": 0, "currency": "", "start": T0, "end": T0 - 1})
    msgs = e.value.errors
    assert any("tenant is required" in m for m in msgs) and any("must differ" in m for m in msgs) and any("sum to 1" in m for m in msgs)
    assert any("max_spend" in m for m in msgs) and any("currency" in m for m in msgs) and any("end after start" in m for m in msgs)
    with pytest.raises(EX.PlanError, match="identical to the control"): _plan(variants=[{"name": "same", "content": BASE["control"]["content"]}], allocation={"control": 1.0})
    with pytest.raises(EX.PlanError, match="allocation must name exactly"): _plan(allocation={"control": 0.5, "other": 0.5})
    with pytest.raises(EX.PlanError, match="factor must be one of"): _plan(factor="vibe")

def test_unapproved_limits_make_a_draft_that_cannot_be_proposed_or_read():
    p = _plan(limits={**BASE["limits"], "approved": False})
    assert p["status"] == "draft_unapproved" and p["limits"]["approved"] is False
    with pytest.raises(EX.PlanError, match="only a planned"): EX.publish_proposal(p, "meta_ads")
    assert EX.evaluate(p, _obs(), now=T0 + 5 * 86400)["verdict"] == "rejected"
    with pytest.raises(EX.PlanError, match="approved_by"): _plan(limits={**BASE["limits"], "approved_by": ""})

def test_provider_split_test_needs_provider_evidence_else_it_is_observational():
    with pytest.raises(EX.PlanError, match="provider_evidence"): _plan(design="provider_split_test")
    p = _plan(design="provider_split_test", provider_evidence={"provider": "meta", "experiment_id": "exp_1"})
    assert p["randomised"] is True and p["causal_label"] == "randomised experiment"
    q = _plan(design="separate_ad_sets"); assert q["randomised"] is False and q["causal_label"] == "observational comparison"
    r = _plan(design="sequential"); assert r["randomised"] is False and "different times" in r["design_note"]

# ------------------------------------------------------------------ evaluate(): read-only, inconclusive on broken data
def _rand(**over): return _plan(design="provider_split_test", provider_evidence={"provider": "meta", "experiment_id": "exp_1"}, **over)

def test_evaluation_is_read_only_and_rejects_cross_tenant_data():
    p = _rand(); o = _obs(); o["tenant"] = "t_other"
    r = EX.evaluate(p, o, now=T0 + 5 * 86400)
    assert r["verdict"] == "rejected" and r["read_only"] and r["outgoing"] is False and r["scale"] is False and "cross-tenant" in " ".join(r["reasons"])
    o = _obs(); o["account"] = "act_999"; assert EX.evaluate(p, o, now=T0 + 5 * 86400)["verdict"] == "rejected"

@pytest.mark.parametrize("case,expect", [
    ("missing_control", "missing baseline"), ("missing_variant", "missing observations"), ("tracking", "tracking failure"),
    ("windows", "mismatched event windows"), ("attribution", "mismatched event windows"), ("low_counts", "insufficient evidence"),
    ("srm", "sample ratio mismatch"), ("zero_denominator", "unusable"), ("short_window", "shorter than planned"),
])
def test_broken_or_thin_data_is_inconclusive_never_a_winner(case, expect):
    p = _rand(); o = _obs(c=(40, 2000), v=(90, 2000))                       # a big raw difference that a careless read would call a win
    if case == "missing_control": del o["arms"]["control"]
    if case == "missing_variant": del o["arms"]["v1"]
    if case == "tracking": o["arms"]["v1"]["tracking_ok"] = False
    if case == "windows": o["arms"]["v1"]["window"] = [T0, T0 + 6 * 86400]
    if case == "attribution": o["arms"]["v1"]["attribution"] = "1d_view"
    if case == "low_counts": o = _obs(c=(3, 150), v=(9, 150))
    if case == "srm": o = _obs(c=(40, 2000), v=(90, 3500))
    if case == "zero_denominator": o["arms"]["control"]["denominator"] = 0
    if case == "short_window":
        for a in o["arms"].values(): a["window"] = [T0, T0 + 86400]
    r = EX.evaluate(p, o, now=T0 + 5 * 86400)
    assert r["verdict"] == "inconclusive" and r["winner"] is None and r["scale"] is False and expect in " ".join(r["reasons"] + r["flags"]), r

def test_separate_ad_sets_are_an_observational_comparison_not_a_winner():
    p = _plan()                                                             # default design: separate_ad_sets, no provider evidence
    r = EX.evaluate(p, _obs(c=(40, 2000), v=(120, 2000)), now=T0 + 5 * 86400)
    assert r["verdict"] == "observational_comparison" and r["winner"] is None and r["scale"] is False
    assert any("not causal" in f for f in r["flags"]) and "do not scale" in r["recommendation"]
    assert r["arms"]["v1"]["rate"] == 0.06 and r["arms"]["control"]["rate"] == 0.02   # the numbers are still reported, just not as proof

def test_randomised_test_declares_a_winner_only_at_the_planned_evidence_level_and_never_scales():
    p = _rand()
    r = EX.evaluate(p, _obs(c=(40, 2000), v=(90, 2000)), now=T0 + 5 * 86400)
    assert r["verdict"] == "variant_better" and r["winner"] == "v1" and r["scale"] is False
    assert r["proposal"]["outgoing"] and r["proposal"]["requires_approval"] and "approval-gated" in r["recommendation"]
    r2 = EX.evaluate(p, _obs(c=(40, 2000), v=(46, 2000)), now=T0 + 5 * 86400)
    assert r2["verdict"] == "no_detectable_difference" and r2["winner"] is None
    r3 = EX.evaluate(p, _obs(c=(90, 2000), v=(40, 2000)), now=T0 + 5 * 86400); assert r3["verdict"] == "control_better" and r3["winner"] is None

def test_peeking_and_multiple_comparisons_tighten_the_threshold():
    p = _rand()
    o = _obs(c=(40, 2000), v=(62, 2000))                                    # z about 2.2: clears 0.05 once, not after 5 peeks
    assert EX.evaluate(p, o, now=T0 + 5 * 86400)["verdict"] == "variant_better"
    r = EX.evaluate(p, {**o, "peeks": 5}, now=T0 + 5 * 86400)
    assert r["verdict"] == "no_detectable_difference" and any("early peeking" in f for f in r["flags"])
    v2 = {"name": "v2", "content": {**BASE["variants"][0]["content"], "hook": "Stop doing it the slow way."}}
    p3 = _rand(variants=[BASE["variants"][0], v2], allocation={"control": 0.34, "v1": 0.33, "v2": 0.33})
    o3 = _obs(c=(40, 2000), v=(58, 2000)); o3["arms"]["v2"] = {**o3["arms"]["control"], "numerator": 41}   # v1 z~1.99: clears 0.05 alone, not the 2-way Bonferroni 0.025
    o3["arms"]["control"]["denominator"] = 2060; o3["arms"]["v1"]["denominator"] = 2000; o3["arms"]["v2"]["denominator"] = 2000
    r3 = EX.evaluate(p3, o3, now=T0 + 5 * 86400)
    assert any("multiple comparisons" in f for f in r3["flags"]) and r3["verdict"] == "no_detectable_difference"
    p1 = _rand(); o1 = _obs(c=(40, 2060), v=(58, 2000)); assert EX.evaluate(p1, o1, now=T0 + 5 * 86400)["verdict"] == "variant_better"   # same v1 data, one comparison

def test_guardrails_block_a_winner_that_hurts_refunds_qualification_or_cost():
    p = _rand(); base = _obs(c=(40, 2000), v=(90, 2000))
    for patch in ({"refunds": 9}, {"qualified": 20}, {"spend": 200}):
        o = _obs(c=(40, 2000), v=(90, 2000), arm_patch={"control": {"refunds": 1, "qualified": 30, "spend": 70}, "v1": {"refunds": 1, "qualified": 70, "spend": 70, **patch}})
        r = EX.evaluate(p, o, now=T0 + 5 * 86400)
        assert r["verdict"] == "inconclusive" and r["winner"] is None and any(f.startswith("guardrail") for f in r["flags"]), (patch, r)
    assert EX.evaluate(p, base, now=T0 + 5 * 86400)["verdict"] == "variant_better"

def test_cancellation_and_expiry():
    p = _rand(); c = EX.cancel(p, "boss", "offer changed")
    assert c["status"] == "cancelled" and EX.evaluate(c, _obs(), now=T0 + 5 * 86400)["verdict"] == "cancelled"
    with pytest.raises(EX.PlanError, match="cancelled"): EX.publish_proposal(c, "meta_ads")
    assert EX.is_expired(p, now=T0 + 8 * 86400) and not EX.is_expired(p, now=T0 + 6 * 86400)
    with pytest.raises(EX.PlanError, match="already ended"): EX.publish_proposal(p, "meta_ads", now=T0 + 8 * 86400)
    assert EX.publish_proposal(p, "meta_ads", now=T0 + 6 * 86400)["status"] == "proposal"
    r = EX.evaluate(p, _obs(c=(40, 2000), v=(90, 2000)), now=T0 + 8 * 86400)
    assert any("window has ended" in f for f in r["flags"])

# ------------------------------------------------------------------ publishing: proposals only
def test_publish_proposal_is_outgoing_approval_gated_and_sends_nothing():
    p = _plan()
    pr = EX.publish_proposal(p, "meta_ads", payload={"spec": "would go here"})
    assert pr["outgoing"] is True and pr["status"] == "proposal" and pr["requires_approval"] and pr["adapter"] == "meta_ads"
    assert pr["tenant"] == "t_acme" and pr["account"] == "act_111" and [a["role"] for a in pr["arms"]] == ["control", "variant"] and pr["arms"][0]["share"] == 0.5
    assert pr["causal_label"] == "observational comparison" and "nothing is published or spent" in pr["note"].lower()

# ------------------------------------------------------------------ bridge from the video hook test
def _crs(fixed=True):
    out = []
    for i in (1, 2, 3):
        c = {"kind": "video", "path": f"/x/h{i}.mp4", "job": f"va1:h{i}-9x16-30", "hook": i, "hook_text": f"Hook line {i}", "control": i == 1,
             "headline": "Posting isn't the fix" if fixed else f"Headline {i}", "text": "See the next step.", "cta": "Learn More", "comparison": "single_factor:hook" if fixed else "multivariate"}
        out.append(c)
    return out

def test_hook_test_plan_from_video_creatives_single_factor_vs_multivariate():
    p = EX.hook_test_plan({"id": "va1"}, _crs(), member="boss", tenant="t_acme", account="practice", max_spend=210, currency="GBP", days=7, now=T0)
    assert p["factor"] == "hook" and p["comparison"] == "single_factor:hook" and len(p["arms"]) == 3 and p["arms"][0]["role"] == "control"
    assert all(a["changed"] == ["hook"] for a in p["arms"][1:]) and abs(sum(p["allocation"].values()) - 1) < 1e-6
    assert p["status"] == "draft_unapproved" and p["causal_label"] == "observational comparison"      # the owner's tap is the approval
    m = EX.hook_test_plan({"id": "va1"}, _crs(fixed=False), member="boss", tenant="t_acme", account="practice", max_spend=210, currency="GBP", days=7, now=T0)
    assert m["comparison"] == "multivariate" and sorted(m["arms"][1]["changed"]) == ["headline", "hook"]
    with pytest.raises(EX.PlanError, match="at least two"): EX.hook_test_plan({"id": "va1"}, _crs()[:1], member="boss", tenant="t", account="a", max_spend=10, currency="GBP", days=7)
