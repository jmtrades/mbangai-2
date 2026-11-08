"""29 Oct: outcome claims, before/after visuals, client-plan maths and the owner byline."""
from operator_ai import mbang, deep_review

def test_outcome_claims_are_dropped_but_pain_is_kept():
    t = ("**Headline:** Real results that last.\nBody: Most dads try quick fixes. You'll be dropping the weight in 12 weeks. Book a call.\n"
         "They've had zero real results from crash diets.\n- Kill the dad bod for good.\n- Train 3 times a week.")
    o = mbang._deoutcome(t)
    assert "Real results that last" not in o and "dropping the weight" not in o and "Kill the dad bod" not in o
    assert "**Headline:** [rewrite without an outcome claim]" in o
    assert "Most dads try quick fixes. Book a call." in o
    assert "zero real results from crash diets" in o and "- Train 3 times a week." in o

def test_before_after_visuals_removed_from_ads_only():
    brief = "- Visual: dad at the school gate, before/after split screen transformation, morning light\n- Format: 9:16 talking head"
    o = mbang._de_before_after(brief)
    assert "before/after" not in o.lower() and "transformation" not in o.lower()
    assert "dad at the school gate" in o and "morning light" in o and "9:16 talking head" in o
    sk = {"key": "ads", "stage": "Ads", "title": "Ads"}
    md, _ = mbang.render(sk, {"sections": [{"heading": "Creative brief", "body": brief}], "summary": ""}, [], True)
    assert "before/after" not in md.lower()
    sk2 = {"key": "webinar", "stage": "Webinar", "title": "Webinar"}
    md2, _ = mbang.render(sk2, {"sections": [{"heading": "Run of show", "body": "Recap before and after the break."}], "summary": ""}, [], True)
    assert "before and after the break" in md2

REQ = ("Build the client delivery plan for Demo Dental. Model inputs (demo, from the panel): monthly goal 20000; offer value 3000; "
       "close rate 0.2; show rate 0.6; booking rate 0.1; cost per lead 15.")

def test_plan_numbers_compute_and_agree():
    n = mbang.plan_numbers(REQ); r = dict(n["rows"])
    assert r == {"New clients": 7, "Calls held": 35, "Booked calls": 59, "Leads": 590}
    assert n["spend"] == 590 * 15
    md = mbang.plan_numbers_md(n)
    assert "| Leads | 590 | ~136 |" in md and "Per week = per month ÷ 4.33" in md
    assert "demo inputs" in md
    assert "computed" in mbang.plan_numbers_md(mbang.plan_numbers("Build a plan for Acme."))

def test_fix_plan_replaces_numbers_ltv_and_bad_chains():
    d = {"sections": [
        {"heading": "The goal and the numbers that get there", "body": "180 leads/week → 25% conversion → 45 patients a month."},
        {"heading": "Milestones: weeks 1-12", "body": "Week 4: hit 136 leads per week. At £450 LTV that pays. 200 leads → 10% → 90 booked. 590 leads → 10% → 59 booked."},
        {"heading": "Where this client is now", "body": "Average patient value of £450 is assumed."}], "summary": ""}
    o = mbang._fix_plan(d, REQ); b = {s["heading"]: s["body"] for s in o["sections"]}
    assert "180 leads/week" not in b["The goal and the numbers that get there"] and "| Leads | 590 |" in b["The goal and the numbers that get there"]
    m = b["Milestones: weeks 1-12"]
    assert "£450" not in m and "[average client value]" in m and "200 leads" not in m and "590 leads → 10% → 59 booked" in m
    assert "£450" not in b["Where this client is now"]

def test_reviewer_drops_weight_loss_promises():
    t, _ = deep_review._clean("Totally get it. We'll have you dropping the weight in 12 weeks. What would make Tuesday easy to keep?", [])
    assert "dropping the weight" not in t and "What would make Tuesday easy to keep?" in t
    assert deep_review._bad("You'll lose 10kg in 8 weeks with us.")
    assert "weight-loss" in deep_review.RULES

def test_owner_disclosure_is_honest_product_line():
    # addendum s.1 replaces t217u's "Written by MBang AI, on MBang's method." (no caveat): the honest product line, same in every workspace
    assert deep_review.OWNER_DISCLOSURE == "Written by MBang AI, an AI assistant. Not a person." == deep_review.CLIENT_DISCLOSURE
    assert "MBang's method" not in deep_review.OWNER_DISCLOSURE and "Operator" not in deep_review.CLIENT_DISCLOSURE

def test_frontend_byline_owner_vs_buyer(tmp_path):
    """web/src/lib/scrub.ts neutralFor: owner instance keeps 'MBang AI ... MBang's method'; buyer tenants scrub every mention of the
    person. Addendum section 1 (8 Nov 2026): the product name "MBang AI" is platform branding and now stays for buyers too."""
    import shutil, subprocess, pathlib, pytest, json, re
    import sys as _sys
    web = pathlib.Path(__file__).resolve().parents[1] / "web"
    esb = web / ("node_modules/.bin/esbuild.cmd" if _sys.platform == "win32" else "node_modules/.bin/esbuild")   # Windows: npm writes a .cmd shim
    if not esb.exists() or not shutil.which("node"): pytest.skip("no esbuild/node")
    out = tmp_path / "scrub.mjs"
    subprocess.run([str(esb), str(web / "src/lib/scrub.ts"), "--format=esm", f"--outfile={out}", "--log-level=error"], check=True)
    b = "_Delivery · built by MBang AI, an AI assistant built on MBang's method_ Ask MBang."
    js = f"import * as s from {json.dumps(out.as_uri())}; const b={json.dumps(b)}; console.log(JSON.stringify([s.neutralFor(b,true), s.neutralFor(b,false)]));"
    own, buy = json.loads(subprocess.run(["node", "--input-type=module", "-e", js], capture_output=True, text=True, check=True).stdout)
    assert "built by MBang AI, an AI assistant built on MBang's method" in own and "Ask the programme." in own
    assert "built by MBang AI" in buy and not re.search(r"MBang(?! AI)", buy) and "MBang's method" not in buy, buy

def test_image_brief_rows_and_proof_tags_lose_before_after():
    row = ('- **Ad 2** · Static · Visual: Split image: tired overweight dad on couch vs same dad 12 weeks later looking strong doing pull-ups on home bar. '
           'Realistic before/after style but no body closeups. · Overlay: "12 weeks. At home. No excuses."')
    o = mbang._de_before_after(row + "\n[Proof: see real dad transformations in the programme]")
    assert "before/after" not in o and "12 weeks later" not in o and "overweight" not in o and "transformations" not in o
    assert "**Ad 2** · Static" in o and 'Overlay: "12 weeks. At home. No excuses."' in o and "written consent" in o
    assert "actually last" not in mbang._deoutcome("Fast results that actually last. Book a call.")

def test_proof_tags_with_results_and_then_versions():
    o = mbang._deoutcome("No gym. [Proof: dads dropping 15-25lbs and rebuilding confidence] Book a call.")
    assert "15-25lbs" not in o and "written consent" in o and "Book a call." in o
    v = mbang._de_before_after("visual: exhausted dad on sofa after work, soft dad bod in mirror, then strong athletic version doing home workout, warm light")
    assert "dad bod" not in v and "athletic version" not in v and "exhausted dad on sofa after work" in v and "warm light" in v

def test_ad_titles_lose_transformation_and_outcomes():
    assert mbang._ad_title("Northside 12-Week Dad Transformation", "Ads") == "Northside 12-Week Coaching"
    assert mbang._ad_title("Lose 10kg in 12 Weeks", "Ads") == "Ads"

def test_milestones_follow_the_computed_numbers():
    n = mbang.plan_numbers(REQ)
    b = mbang._fix_milestones("Week 4 (26 Nov 2026): 25% of monthly target (£5,000 revenue, ~17 leads).\nWeek 12: Full monthly target (67 leads, 7 new clients).\nWeek 6: 300 leads a month.", n)
    assert "~148 leads" in b and "~590 leads" in b and "~7 new clients" in b and "~17 leads" not in b and "67 leads" not in b
    assert "[leads from the table] leads" in b

def test_run_output_keeps_owner_persona_but_scrubs_names(monkeypatch):
    import re
    from operator_ai import runtime, tenancy
    s = "Written by MBang AI, an AI assistant built on MBang's method. Not MBang. MBang says hi."
    monkeypatch.setattr(tenancy, "is_client", lambda: False)
    o = runtime.scrub_persona(s)
    assert o.startswith("Written by MBang AI, an AI assistant built on MBang's method. Not MBang.") and "MBang says" not in o
    monkeypatch.setattr(tenancy, "is_client", lambda: True)
    b = runtime.scrub_persona(s)   # addendum s.1: buyers keep the product name "MBang AI"; every other mention of the person goes
    assert "MBang AI" in b and not re.search(r"MBang(?! AI\b)", b) and "MBang says" not in b, b

def test_rubric_rewrites_lose_body_promises():
    t = ("Busy dad stuck with stubborn dad bod fat? This at-home programme gets you lean and confident again in 12 weeks. "
         "Real dads are seeing visible changes every week with zero gym needed. Click to book your call.")
    o = mbang._deoutcome(t)
    assert "lean and confident" not in o and "visible changes" not in o and "Click to book your call." in o

def test_kill_it_in_n_weeks_and_seeing_the_change():
    o = mbang._deoutcome("Busy dad with a dad bod? Here's how you kill it in 12 weeks. Real dads are already seeing the change. Click below.")
    assert "kill it" not in o and "seeing the change" not in o and "Busy dad with a dad bod?" in o and "Click below." in o

def test_invented_crowd_results_are_dropped():
    o = mbang._deoutcome("Simple workouts. No gym. Hundreds of dads have already transformed. Hundreds of dads have already dropped the weight. Click to book.")
    assert "Hundreds" not in o and "Simple workouts. No gym." in o and "Click to book." in o
    assert "lost the plot" in mbang._deoutcome("He lost the plot at work.")   # 'lost' alone is not a weight claim

def test_body_shaming_overlay_and_results_proof_tag():
    row = '- **Ad 1** · Video · Visual: Mid 40s dad doing pushups while kids run past · Overlay: "Busy dads: stop being fat"'
    o = mbang._de_before_after(row)
    assert "stop being fat" not in o and "Mid 40s dad doing pushups" in o
    assert "written consent" in mbang._deoutcome("[Proof: see the results real dads are getting inside]")
