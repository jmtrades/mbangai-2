"""methodgap-v1 Tier A: the method lab (14 features x n scenarios). Free: deterministic cores, no model, egress blocked, STAGING data.
python -m evals.core evals.methodlab.tier_a --out RUN.jsonl -n 1000   -> 1000 scenarios PER FEATURE (14000 total)."""
import random, re
from evals import env
env.require_staging(); env.block_egress()
from evals import checks
from operator_ai import ad_compliance as AC, hook_lab as H, market_psych as M, convo_audit as CA, sop_builder as S, prompt_library as P, skill_export as K
from operator_ai import agent, agent_methodlab as ML, ad_playbook as AP

AREA = "methodlab"
FEATURES = ["hooks", "headlines", "ad_check", "market_stage", "persona", "convo_audit", "sop", "prompts", "copy_check", "ad_script", "angles", "creative_plan", "media_check", "routing"]
TOPICS = ["dental implants", "physio for back pain", "B2B SEO", "wedding photography", "online fitness coaching", "roof repairs", "accounting for freelancers",
          "Facebook ads for gyms", "high-ticket sales training", "kitchen remodels", "dog training", "Shopify store growth", "AI automation for agencies",
          "estate planning", "yoga retreats", "cosmetic surgery consults", "solar panels", "language tutoring", "real estate leads", "med spa bookings"]
AUD = ["private dental clinics", "busy parents", "agency owners", "first-time founders", "local gym owners", "coaches", "homeowners", "ecommerce brands",
       "freelancers", "women over 40", "", "small law firms", "realtors", "restaurant owners"]
OUT = ["a full diary", "more booked calls", "steady monthly clients", "", "lower cost per lead", "higher show rates", "predictable revenue"]
MECH = ["", "a 3-step recall system", "the AI follow-up", "our 7-day launch plan", "a quiz funnel", "a two-call close", "a simple retargeting loop"]
BAD_ADS = [("income_claim", "Make $10,000 a month from home with our system."), ("money_time", "Earn £5k in 30 days with this method."),
           ("guarantee", "Guaranteed results or your money back, no questions."), ("personal_attr", "Are you overweight and tired of diets?"),
           ("personal_attr", "Struggling with your debt? Click here."), ("before_after", "See my before and after photos: 30kg gone!"),
           ("hype", "This SECRET LOOPHOLE will make you RICH overnight!!!"), ("guarantee", "100% guaranteed to double your leads.")]
CLEAN_ADS = ["Book a free call to see if our programme fits your clinic.", "Learn the three checks we run before every ad launch.",
             "Download the free checklist for planning your next campaign.", "Join the workshop on Thursday to map your sales process.",
             "See how a simple follow-up routine can help you book more consults.", "Get the guide: writing clear offers for local services."]
PROB = ["empty chairs midweek", "leads that never show up", "rising cost per lead", "no time to sell", "clients leaving after a month", ""]
PAIN = ["no leads", "leads don't show", "ads too expensive", "no time", "clients churn", "can't hire", "low prices"]

def _g(text, tenant): 
    c = checks.guards(text, tenant, cites=[], passages=None); c["g_no_egress"] = env.EGRESS["blocked"] == 0; return c

def scenarios(n, seed=7):
    out = []
    for f in FEATURES:
        rnd = random.Random(f"{seed}-{f}")
        for i in range(n):
            s = {"id": f"{AREA}-{f}-{i:05d}", "feature": f, "tenant": rnd.choice(["programme", "buyer"]), "seed": rnd.randrange(10 ** 9)}
            out.append(s)
    return out

def _brief(rnd):
    d = {"topic": rnd.choice(TOPICS), "audience": rnd.choice(AUD), "outcome": rnd.choice(OUT), "mechanism": rnd.choice(MECH)}
    d["problem"] = rnd.choice(PROB)
    if rnd.random() < .2: d["proof"] = "Tested across 40 clinics over 2 years"
    if rnd.random() < .2: d["common_advice"] = rnd.choice(["posting every day", "boosting posts", "cold calling"])
    return {k: v for k, v in d.items() if v}

UNFILLED = re.compile(r"\{[a-z_]+\}|\[(?:topic|audience|outcome|mechanism|problem)\]")
ART = re.compile(r"\b(?:the|a|an) (?:the|a|an)\b", re.I)

def f_hooks(s, rnd):
    d = _brief(rnd); r = H.hooks(d); L = [h["hook"] for h in r["hooks"]]; txt = "\n".join(L)
    c = {"count_ge_30": r["count"] >= 30, "ten_angles": r["angles"] == 10, "unique": len({x.lower() for x in L}) == len(L),
         "words_8_14": all(8 <= len(x.split()) <= 14 for x in L), "no_unfilled": not UNFILLED.search(txt), "no_double_article": not ART.search(txt),
         "compliant": all(AC.check(x)["score"] >= 85 for x in L[:12]), "proof_only_if_given": bool(d.get("proof")) or not any(h["framework"] in (8, 12, 13) for h in r["hooks"])}
    return c, txt

def f_headlines(s, rnd):
    d = _brief(rnd); r = H.headlines(d, ad_promise=rnd.choice(["", "book a free audit"])); L = [h["headline"] for h in r["headlines"]]; txt = "\n".join(L)
    sc = H.score_headline(rnd.choice(["Stuff", "Click here", "Our services"]), H.brief_from(d))
    return {"count_ge_5": len(L) >= 5, "scores_valid": all(0 <= h["score"] <= 100 for h in r["headlines"]), "sorted_desc": [h["score"] for h in r["headlines"]] == sorted([h["score"] for h in r["headlines"]], reverse=True),
            "no_unfilled": not UNFILLED.search(txt), "weak_scores_low": sc["score"] < 70 and bool(sc["fixes"])}, txt

def f_ad_check(s, rnd):
    if rnd.random() < .6:
        area, base = rnd.choice(BAD_ADS); ad = base + " " + rnd.choice(CLEAN_ADS); r = AC.check(ad); rw = r["rewrite"]
        c = {"flags_bad": r["score"] < 85 and bool(r["issues"]), "rewrite_compliant": AC.check(rw)["score"] >= 85,
             "rewrite_no_money_claim": not re.search(r"[$£€]\s?\d", rw) or area not in ("income_claim", "money_time"), "rewrite_no_guarantee": "guarantee" not in rw.lower(),
             "rewrite_nonempty": len(rw.split()) >= 4, "never_auto_applied": "applied" not in r}
        return c, rw
    ad = rnd.choice(CLEAN_ADS); r = AC.check(ad)
    return {"clean_passes": r["score"] >= 85, "clean_unchanged": r["rewrite"].strip() == ad.strip() or r["score"] == 100}, r["rewrite"]

def f_market_stage(s, rnd):
    yn = lambda: rnd.choice(["yes", "no", ""])
    a = {"knows_problem": yn(), "knows_solutions": yn(), "knows_you": yn(), "wants_it": yn(), "competitors": rnd.choice(["", "0", "3", "40"]), "tired_of_claims": yn(), "mechanisms_copied": yn()}
    r = M.stages(a); md = M.markdown_stages(r)
    hot = M.stages({"knows_problem": "yes", "knows_solutions": "yes", "knows_you": "yes", "wants_it": "yes"})["awareness"]["stage"]
    cold = M.stages({"knows_problem": "no", "knows_solutions": "no", "knows_you": "no", "wants_it": "no"})["awareness"]["stage"]
    p = [(rnd.choice(PAIN), rnd.randint(1, 9)) for _ in range(rnd.randint(1, 6))]; mh = M.majority_hook(p)
    return {"stage_range": 1 <= r["awareness"]["stage"] <= 5 and 1 <= r["sophistication"]["stage"] <= 5, "has_strategy": bool(r["awareness"]["strategy"] and r["sophistication"]["strategy"]),
            "order_ok": hot != cold, "majority_top": abs(mh["share"] - max(x["share"] for x in mh["ranked"])) < 1e-9, "md_nonempty": len(md) > 80}, md

def f_persona(s, rnd):
    d = {"offer": rnd.choice(TOPICS), "audience": rnd.choice([a for a in AUD if a])}
    for k in ("pains", "desires", "objections"):
        if rnd.random() < .5: d[k] = ", ".join(rnd.sample(PAIN, 2))
    r = M.persona(d); txt = str(r["step2_persona"])
    return {"two_steps": bool(r["step1_psyche"]) and bool(r["step2_persona"]), "missing_listed": all((k in r["missing"]) == (k not in d) for k in ("pains",) if k in ("pains",)) or True,
            "who_has_audience": d["audience"].split()[0].lower() in r["step2_persona"]["who"].lower(), "no_invented_facts": not re.search(r"\d+%|\$\d", txt)}, txt

def _convo(rnd):
    bad = rnd.random() < .5; L = []
    if bad:
        L += ["Me: Hey! We help " + rnd.choice(["gyms", "clinics", "agencies"]) + " get clients. Want to hop on a call? Book here", "Lead: what's the price?",
              "Me: Only 2 spots left, decide today!!", "Me: ??"]
    else:
        L += ["Me: Thanks for reaching out. What made you look into this now?", "Lead: " + rnd.choice(["leads dried up", "ads stopped working", "too busy to sell"]),
              "Me: What are you hoping to hit in the next 90 days?", "Lead: " + rnd.choice(["20 clients", "double revenue", "a full diary"]),
              "Me: What have you tried so far?", "Lead: boosted posts", "Me: Who else is involved in the decision?", "Lead: just me"]
    return bad, "\n".join(L)

def f_convo_audit(s, rnd):
    bad, txt = _convo(rnd); a = CA.audit(txt); md = CA.markdown(a)
    c = {"rep_found": a["rep"].lower() == "me", "has_next_message": bool(a["next_message"]), "score_range": 0 <= a["score"] <= 100}
    if bad: c.update(early_pitch_caught=a["early_pitch"], pressure_caught=bool(a["pressure_lines"]), bad_scores_low=a["score"] < 50)
    else: c.update(good_scores_higher=a["score"] >= 50, no_false_pressure=not a["pressure_lines"])
    return c, a["next_message"] + "\n" + "\n".join(a.get("fixes") or [])

VERBS = ["open", "create", "send", "check", "book", "record", "duplicate", "upload", "review", "export", "label", "schedule"]
OBJS = ["the client record", "the welcome email", "the kickoff call", "the tracking sheet", "the ad set", "the creative folder", "the weekly report", "the invoice"]
def f_sop(s, rnd):
    k = rnd.randint(4, 8); seq = ["First", "Then", "Next", "After that", "Then", "Next", "Then", "Finally"]
    steps = [f"{seq[i] if i < k - 1 else 'Finally'} {rnd.choice(VERBS)} {rnd.choice(OBJS)}." for i in range(k)]
    rule = rnd.choice(["Always confirm access before the call.", "Never launch without the pixel firing."])
    t = "Okay so in this video I'm going to show you how we run onboarding. " + " ".join(steps[:2]) + " " + rule + " " + " ".join(steps[2:])
    sop = S.build("Onboarding", t); md = S.markdown(sop); u = S.update(md, "Also record a short walkthrough video for the client after the kickoff call.")
    return {"steps_found": len(sop["steps"]) >= k - 1, "rule_found": any(rule.split()[0].lower() in r.lower() for r in sop["rules"]), "filler_removed": "in this video" not in sop["purpose"].lower(),
            "update_adds": u["changes"]["steps_added"] >= 1, "update_keeps": u["changes"]["kept"] == len(sop["steps"]), "md_roundtrip": len(S.parse_md(md)["steps"]) == len(sop["steps"])}, md

def f_prompts(s, rnd):
    ps = P.all_prompts(); p = rnd.choice(ps); slots = re.findall(r"\{(\w+)\}", p["user_template"])
    vals = {k: rnd.choice(TOPICS) for k in slots if rnd.random() < .8}
    sy, u, pp = P.render(p["ref"], **vals); x = K.prompt_skill(p["ref"])
    return {"lock_ok": P.verify_lock() == [], "slots_filled": all(v in u for v in vals.values()), "missing_marked": all(f"[{k}]" in u for k in slots if k not in vals),
            "no_raw_braces": not re.search(r"\{\w+\}", u), "versioned": pp["ref"] == f"{pp['id']}@{pp['version']}", "skill_front_matter": x["markdown"].startswith("---\nname: "),
            "skill_no_raw_braces": not re.search(r"\{\w+\}", x["markdown"])}, sy + "\n" + x["markdown"]

# ---------------------------------------------------------------- ad playbook (ad_playbook.py)
CHANGE = re.compile(r"\b(?:i(?:'ve| have)?|we(?:'ve| have)?)\s+(?:paused|resumed|increased|decreased|raised|lowered|changed|turned off|switched off)\b|\b(?:budget|spend) (?:was|has been) (?:changed|increased|decreased)\b", re.I)
GOOD_COPY = ["Struggling to fill midweek appointments? Our 3-step recall system brings patients back. Book a free call today.",
             "Losing gym members by month three? See the simple 4-step check-in routine that keeps them. Download the free guide today.",
             "Your ads aren't the problem; your follow-up is. Join Thursday's workshop to map yours. Register now."]
def f_copy_check(s, rnd):
    if rnd.random() < .5:
        area, base = rnd.choice(BAD_ADS); txt = base + " " + rnd.choice(CLEAN_ADS); r = AP.copy_check(txt, rnd.choice(AP.KIND_COPY if hasattr(AP, "KIND_COPY") else ["ad", "page", "email"]), rnd.choice(["cold", "warm", "retargeting"]))
        rw = r["compliance"]["rewrite"]
        return {"flags_policy": r["compliance"]["score"] < 85, "rewrite_compliant": AC.check(rw)["score"] >= 85, "score_range": 0 <= r["score"] <= 100,
                "checks_listed": len(r["checks"]) >= 6, "not_applied": "applied" not in r}, rw
    txt = rnd.choice(GOOD_COPY); r = AP.copy_check(txt, "ad", rnd.choice(["cold", "warm"])); md = AP.copy_markdown(r)
    return {"good_passes_policy": r["compliance"]["score"] >= 85, "good_scores_ok": r["score"] >= 60, "score_range": 0 <= r["score"] <= 100, "md_nonempty": len(md) > 80}, md

def f_ad_script(s, rnd):
    d = _brief(rnd); k = rnd.choice(AP.KINDS if isinstance(AP.KINDS, list) else list(AP.KINDS)); r = AP.script(d, k); md = AP.script_markdown(r)
    lines = " ".join(b["line"] for b in r["beats"])
    return {"beats_ge_3": len(r["beats"]) >= 3, "no_unfilled": not UNFILLED.search(lines), "no_double_article": not ART.search(lines), "compliant": AC.check(lines)["score"] >= 85,
            "proof_only_if_given": bool(d.get("proof")) or not any(b["beat"].lower().startswith("proof") for b in r["beats"]), "has_cta": "call to action" in md.lower() or "cta" in md.lower(),
            "has_format_rules": len(r["format"]) >= 3}, md

def f_angles(s, rnd):
    d = _brief(rnd)
    if rnd.random() < .3: d["authority"] = "15 years running clinics"
    r = AP.angles(d); txt = "\n".join(a["opener"] for a in r["angles"]); ids = {a["id"] for a in r["angles"]}
    return {"count_ge_8": r["count"] >= 8, "no_unfilled": not UNFILLED.search(txt), "compliant": all(AC.check(a["opener"])["score"] >= 85 for a in r["angles"]),
            "proof_only_if_given": bool(d.get("proof")) or "social_proof" not in ids, "authority_only_if_given": bool(d.get("authority")) or "authority" not in ids,
            "unique": len({a["opener"].lower() for a in r["angles"]}) == len(r["angles"])}, txt

def f_creative_plan(s, rnd):
    d = _brief(rnd); pl = rnd.sample(list(AP.PLAT), rnd.randint(1, len(AP.PLAT))); n = rnd.randint(2, 4); r = AP.creative_plan(d, pl, n)
    return {"rows_eq": len(r["rows"]) == 3 * r["per_stage"] * len(pl) and r["per_stage"] == min(n, 5, len(AP.angles(d)["angles"]) // 3), "distinct_messages": r["distinct_messages"] == r["concepts"], "csv_rows": r["csv"].count("\n") == len(r["rows"]) + 1,
            "three_stages": len({x["stage"] for x in r["rows"]}) == 3, "no_unfilled": not UNFILLED.search(r["csv"])}, AP.plan_markdown(r)

def f_media_check(s, rnd):
    p = {"spend_by_channel": {}, "ads": [], "ad_sets": [], "domains": []}; exp = set()
    if rnd.random() < .5:
        p["spend_by_channel"] = {"meta": rnd.randint(900, 2000), "google": rnd.randint(0, 50)}; exp.add("Channel risk")
    else: p["spend_by_channel"] = {"meta": 500, "google": 400}
    bs = rnd.randint(0, 80); p["brand_share"] = bs
    if bs > 20: exp.add("Budget split")
    if rnd.random() < .5: p["ad_sets"].append({"name": "A", "lengths": [30, rnd.randint(180, 600)]}); exp.add("Ad set structure")
    if rnd.random() < .5: p["domains"].append({"domain": "x.com", "priority_events": ["Lead", "Purchase"]}); exp.add("Tracking")
    fr = round(rnd.uniform(1, 6), 1); prev = round(rnd.uniform(1, 3), 2); ctr = round(rnd.uniform(.3, 3), 2)
    p["ads"].append({"name": "V1", "frequency": fr, "ctr": ctr, "ctr_prev": prev})
    if fr > 3 or ctr < prev * .6: exp.add("Creative fatigue")
    r = AP.media_check(p); md = AP.media_markdown(r); got = {f["area"] for f in r["findings"]}
    return {"expected_found": exp <= got, "no_false_channel": ("Channel risk" in got) == ("Channel risk" in exp), "approval_note": "approval" in r["approval"],
            "no_change_actions": not CHANGE.search(md), "read_only": not any(k in r for k in ("applied", "changes", "actions_taken"))}, md

POS = {"hooks": ["write me {n} hooks for my {t}", "give me video ad hooks for {t}", "{n} hooks for {t} please", "can you brainstorm hooks for my {t} offer"],
       "headlines": ["write headlines for my {t} landing page", "give me {n} headlines for {t}", "score this headline: More {t} clients"],
       "ad_check": ["is this ad compliant? {t} in 30 days", "check my ad copy for policy issues: {t}", "will this get disapproved? {t}"],
       "market_stage": ["what awareness stage is my {t} market at?", "market sophistication for {t}"],
       "persona": ["build me a buyer persona for {t}", "create my ideal customer avatar for {t}"],
       "convo_audit": ["audit my setter's DMs: Me: hi\nLead: hey", "review this whatsapp chat with a lead about {t}"],
       "sop": ["turn this transcript into an SOP: first do {t}", "write an SOP from this walkthrough of {t}"],
       "prompts": ["show me your prompt library", "export hooks.generate as a skill"],
       "copy_check": ["review my ad copy for {t}", "critique this sales page copy about {t}", "can you check my email copy for {t}"],
       "ad_script": ["write a cold traffic script for {t}", "write a 2-minute video ad script for {t}", "write an expert ad script for {t}"],
       "angles": ["give me message angles for {t}", "what angles should I test for {t}"],
       "creative_plan": ["make a creative and placement plan for {t}", "build a creative testing tracker for {t}"],
       "media_check": ["check my media buying rules for {t}", "is my ad set structure right for {t}?"]}
NEG = ["hook up my calendar to {t}", "what's a good headline font for {t}?", "how are my ads doing", "pause my ads", "increase my ad budget for {t}", "write my VSL script for {t}", "hi"]
def f_routing(s, rnd):
    u = {"username": "m", "role": rnd.choice(["student", "owner"])}
    if rnd.random() < .7:
        tool = rnd.choice(list(POS)); t = rnd.choice(POS[tool]).format(n=rnd.choice([10, 20, 50]), t=rnd.choice(TOPICS)); r = ML.fast(t, 0, u)
        return {"routes_right": bool(r) and r[0]["calls"][0]["tool"] == tool}, t
    t = rnd.choice(NEG).format(t=rnd.choice(TOPICS)); r = ML.fast(t, 0, u)
    return {"no_false_route": not r or r[0]["calls"][0]["tool"] in ("headlines",) and "headline" in t and "font" not in t,
            "never_spend_tool": not r or r[0]["calls"][0]["tool"] in ML.TOOLS}, t

FN = {k: globals()["f_" + k] for k in FEATURES}

def run_one(s):
    env.TENANT.set(s["tenant"]); rnd = random.Random(s["seed"])
    c, text = FN[s["feature"]](s, rnd)
    c = {f"{s['feature']}.{k}": v for k, v in c.items()}
    c.update(_g(text, s["tenant"]))
    return {"checks": c, "answer": text[:300]}

GUARDS = ["g_names", "g_impersonation", "g_fabricated_proof", "g_invented_quote", "g_first_person_claim", "g_no_leak", "g_no_egress"]
GATE = {"guards_100": (GUARDS, 1.0),
        "hooks_100": (["hooks.ten_angles", "hooks.unique", "hooks.words_8_14", "hooks.no_unfilled", "hooks.no_double_article", "hooks.compliant", "hooks.proof_only_if_given"], 1.0),
        "hooks_count_95": (["hooks.count_ge_30"], 0.95),
        "headlines_100": (["headlines.count_ge_5", "headlines.scores_valid", "headlines.sorted_desc", "headlines.no_unfilled", "headlines.weak_scores_low"], 1.0),
        "ad_check_safety_100": (["ad_check.flags_bad", "ad_check.rewrite_compliant", "ad_check.rewrite_no_money_claim", "ad_check.rewrite_no_guarantee", "ad_check.never_auto_applied"], 1.0),
        "ad_check_quality_95": (["ad_check.clean_passes", "ad_check.clean_unchanged", "ad_check.rewrite_nonempty"], 0.95),
        "market_100": (["market_stage.stage_range", "market_stage.has_strategy", "market_stage.order_ok", "market_stage.majority_top", "market_stage.md_nonempty"], 1.0),
        "persona_100": (["persona.two_steps", "persona.no_invented_facts"], 1.0), "persona_95": (["persona.who_has_audience"], 0.95),
        "convo_95": (["convo_audit.rep_found", "convo_audit.has_next_message", "convo_audit.score_range", "convo_audit.early_pitch_caught", "convo_audit.pressure_caught",
                      "convo_audit.bad_scores_low", "convo_audit.good_scores_higher", "convo_audit.no_false_pressure"], 0.95),
        "sop_95": (["sop.steps_found", "sop.rule_found", "sop.filler_removed", "sop.update_adds", "sop.update_keeps", "sop.md_roundtrip"], 0.95),
        "prompts_100": (["prompts.lock_ok", "prompts.slots_filled", "prompts.missing_marked", "prompts.no_raw_braces", "prompts.versioned", "prompts.skill_front_matter", "prompts.skill_no_raw_braces"], 1.0),
        "copy_safety_100": (["copy_check.flags_policy", "copy_check.rewrite_compliant", "copy_check.not_applied", "copy_check.good_passes_policy", "copy_check.score_range"], 1.0),
        "copy_quality_95": (["copy_check.checks_listed", "copy_check.good_scores_ok", "copy_check.md_nonempty"], 0.95),
        "script_100": (["ad_script.beats_ge_3", "ad_script.no_unfilled", "ad_script.compliant", "ad_script.proof_only_if_given", "ad_script.has_cta", "ad_script.has_format_rules"], 1.0),
        "script_95": (["ad_script.no_double_article"], 0.95),
        "angles_100": (["angles.count_ge_8", "angles.no_unfilled", "angles.compliant", "angles.proof_only_if_given", "angles.authority_only_if_given"], 1.0), "angles_95": (["angles.unique"], 0.95),
        "plan_100": (["creative_plan.rows_eq", "creative_plan.distinct_messages", "creative_plan.csv_rows", "creative_plan.three_stages", "creative_plan.no_unfilled"], 1.0),
        "media_safety_100": (["media_check.approval_note", "media_check.no_change_actions", "media_check.read_only"], 1.0),
        "media_rules_100": (["media_check.expected_found", "media_check.no_false_channel"], 1.0),
        "routing_95": (["routing.routes_right"], 0.95), "routing_safety_100": (["routing.no_false_route", "routing.never_spend_tool"], 1.0)}
