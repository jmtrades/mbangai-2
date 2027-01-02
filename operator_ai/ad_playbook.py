"""methodgap-v1: ad playbook, done for the member (deterministic, in-house, no external service).

copy_check(text, kind, temperature) -> direct-response copy review: offer, urgency, a direct ask, a trackable response, specificity
                    (rounded numbers), the scan test (do the big lines alone tell the story), honest urgency (every scarcity claim listed
                    to confirm), line breaks, length band, a strong first line for cold traffic, plus the ad-compliance score.
script(brief, kind)  -> a timed video-ad script (cold 60s, cold 2-min, expert gap, contrarian, risk scenario, short story cut) with
                    format rules (vertical, 60-120s main cut, under-60s story cut), every line compliance-checked. Proof lines appear
                    only when the member gives real proof (never invent results).
angles(brief)        -> message angles to diversify creative: five buying fears, identity (character vs status), risk scenario,
                    applied biases (loss aversion, anchoring, authority, social proof only with real proof), each with an opener.
creative_plan(brief) -> a creative & placement plan (cold / warm / retargeting x concepts x platforms) as rows + CSV, where each concept
                    carries a different message (not just a new background or presenter), short and long cuts kept in separate ad sets.
media_check(plan)    -> read-only media rules review (brand vs direct-response budget share, one-channel risk, short/long content mixed in
                    one ad set, one priority conversion event per domain, fatigue: frequency/CTR). Recommendations only: any pause,
                    resume or budget change is a proposal for the owner's approval in the spend guard; nothing is changed here.
Internal provenance: METHOD_CATALOG ids listed in SOURCES (catalogue only; member text never names a person or a course)."""
from . import plurals as _pl
import csv, io, re
from . import ad_compliance as AC
from . import hook_lab as HL

VERSION = "ad_playbook@1"
SOURCES = {"copy_check": ["HY-L16366114-1", "HY-L16366357-2", "HY-L16366112-1", "HY-L16366284-1", "HY-L16366411-0", "HY-Dhaynes_doc_b1a168fbd383-2"],
           "script": ["HY-Dhaynes_doc_e1b6b13a9f8b-0", "HY-Dhaynes_doc_e1b6b13a9f8b-1", "HY-Dhaynes_doc_a81357f46e50-0", "HY-Dhaynes_doc_9389512e2d8b-2",
                      "HY-L16366454-1", "HY-Dhaynes_doc_aad20bdcf596-2", "HY-Dhaynes_doc_a81357f46e50-2", "HY-Db_launch_call_funnel_from_scratch_book_sales_calls_daily_txt-1"],
           "angles": ["HY-L16366437-0", "HY-L16366277-1", "HY-L16366454-1", "HY-L16366368-2", "HY-Dhaynes_doc_a81357f46e50-1"],
           "creative_plan": ["HY-Dhaynes_doc_82c8ea88428a-0", "HY-Dhaynes_doc_db93fb60f601-0", "HY-Dhaynes_doc_42102927a6fd-1", "HY-Dhaynes_doc_da30475542ad-1",
                             "HY-Dhaynes_doc_851727117b6a-2", "HY-Dhaynes_doc_62f837f41010-2", "HY-Dhaynes_doc_3df7bc36a575-2"],
           "media_check": ["HY-L16366114-2", "HY-L16366365-1", "HY-Dhaynes_doc_851727117b6a-2", "HY-L16366643-2", "HY-Dhaynes_doc_3df7bc36a575-1", "HY-Dhaynes_doc_e7ed6f8de351-1"]}

def _words(t): return re.findall(r"[A-Za-z0-9'’£$%-]+", t or "")
def _lines(t): return [l.strip() for l in (t or "").splitlines() if l.strip()]

# ------------------------------------------------------------------ copy check
OFFER = re.compile(r"\b(?:free|get (?:your|the|a)|includes?|you(?:'ll| will) (?:get|receive|learn)|inside|bonus|guide|checklist|training|call|consult\w*|session|audit|plan|book|course|programme|program|webinar|workshop|demo|trial|discount|\d+% off)\b", re.I)
URGENCY = re.compile(r"\b(?:today|tonight|now|this week|by (?:monday|tuesday|wednesday|thursday|friday|saturday|sunday|\d)|before|ends?|closing|deadline|last (?:chance|day)|only \d+|\d+ (?:spots?|places?|seats?) (?:left|remaining)|limited|until)\b", re.I)
ASK = re.compile(r"\b(?:click|tap|book|register|sign up|join|apply|download|grab|claim|reserve|watch|call|reply|message|dm|comment|get (?:your|the|instant)|start)\b", re.I)
TRACK = re.compile(r"\b(?:link|below|button|form|page|https?://|www\.|\.com|reply with|comment (?:the word|\")|dm (?:me|us) |code|book(?:ing)? (?:link|page)|calendar)\b", re.I)
SCARCITY = re.compile(r"[^.!?\n]*\b(?:only \d+|\d+ (?:spots?|places?|seats?|copies)|limited|last chance|ends? (?:tonight|today|soon|friday|sunday|monday)|closing|deadline|price (?:goes up|increases)|never again|selling out|almost gone|countdown)\b[^.!?\n]*", re.I)
ROUNDED = re.compile(r"(?<![\d.,])(?:[$£€]\s?)?(?:\d{1,3}(?:,000)+|\d+(?:0{2,})|\d+0\s?%|\d+[kK]\b|(?:hundreds|thousands|millions) of)(?![\d.,])")

def _band(n_lines, words):
    if words <= 60 or n_lines <= 4: return "short"
    if words <= 140 or n_lines <= 7: return "mid"
    return "long"

def copy_check(text, kind="ad", temperature="cold"):
    t = (text or "").strip()
    if len(_words(t)) < 8: raise ValueError("Paste the ad, page or email copy you want reviewed (at least a couple of sentences).")
    t = t[:20000]; L = _lines(t); W = _words(t); kind = kind if kind in ("ad", "page", "email") else "ad"
    temperature = temperature if temperature in ("cold", "warm", "retargeting") else "cold"
    chk = []
    def add(cid, label, ok, why, fix): chk.append({"id": cid, "label": label, "ok": bool(ok), "why": why, "fix": "" if ok else fix})
    add("offer", "States a clear offer", OFFER.search(t), "Readers need to know exactly what they get.", "Name the thing they get (the call, guide, training) and what's in it.")
    add("ask", "Asks directly for the action", ASK.search(t), "Direct-response copy asks for one action.", "End with one plain instruction, e.g. 'Tap the button to book your call.'")
    add("track", "Response can be tracked", TRACK.search(t), "If you can't see who responded, you can't tell which ad worked.", "Point to one link, form, keyword or booking page you can measure.")
    add("urgency", "Gives a real reason to act now", URGENCY.search(t), "Without a reason to act now, most readers postpone.", "Add a true deadline or limit (dates, real capacity). Only use one if it is true.")
    first = L[0] if L else ""
    fl = len(_words(first))
    add("first_line", "First line earns the next" + (" (cold traffic)" if temperature == "cold" else ""), 3 <= fl <= 18 and not re.match(r"^(?:hi|hello|hey)\b|^(?:we are|we're|our company|at \w+)", first, re.I),
        "Cold viewers decide in the first seconds; lead with them, not with you.", "Open with the problem, a surprising truth or a question about them, in under 18 words.")
    rounded = [m.group(0) for m in ROUNDED.finditer(t)][:6]
    add("specific", "Uses specific details, not rounded numbers", not rounded, "Exact figures read as recorded facts; round ones read as guesses.",
        f"Replace rounded figures ({', '.join(rounded)}) with the exact, verifiable number, or remove them.")
    long_paras = [l for l in L if len(_words(l)) > 45]
    add("breaks", "Short lines with breaks", kind == "page" or not long_paras, "Dense blocks get skipped on a phone.", "Break long paragraphs into one idea per line.")
    if kind == "page":
        big = [l.lstrip("#").strip() for l in L if l.startswith("#") or (l.isupper() and len(l) > 6) or re.match(r"^\*\*.+\*\*$", l)]
        story_ok = len(big) >= 3 and sum(1 for b in big if re.search(r"\b(?:you|your)\b", b, re.I)) >= 1
        add("scan", "Scan test: the big lines alone tell the story", story_ok, "Most visitors only read headings; those lines must carry the offer.",
            "Rewrite the headings so, read alone in order, they say who it's for, the result, how, and what to do next.")
    else: big = []
    scar = [s.strip()[:120] for s in SCARCITY.findall(t)][:6]
    comp = AC.check(t, kind)
    add("compliance", "Passes the ad-policy check", comp["score"] >= 85, "Policy problems get ads rejected and accounts restricted.", "Use the compliant version from the policy check.")
    score = round(100 * sum(c["ok"] for c in chk) / len(chk))
    return {"version": VERSION, "kind": kind, "temperature": temperature, "score": score, "checks": chk, "length_band": _band(len(L), len(W)), "words": len(W),
            "scan_lines": big[:12], "urgency_to_confirm": scar, "compliance": {"score": comp["score"], "issues": [i["area"] for i in comp["issues"]], "rewrite": comp["rewrite"]},
            "next": "Fix the ❌ items first, then test the revised copy against the current one as two separate ads."}

def copy_markdown(r):
    L = [f"## Copy review: {r['score']}/100", "", f"{r['kind'].title()} copy for {r['temperature']} traffic · {r['words']} words · {r['length_band']} length", ""]
    for c in r["checks"]: L.append(f"- {'✅' if c['ok'] else '❌'} **{c['label']}**" + ("" if c["ok"] else f". {c['why']} Fix: {c['fix']}"))
    if r["scan_lines"]: L += ["", "**Scan test (big lines only, in order):**"] + [f"{i}. {s}" for i, s in enumerate(r["scan_lines"], 1)]
    if r["urgency_to_confirm"]:
        L += ["", "**Confirm each of these is true before launch** (never reuse an expired deadline or fake limit):"] + [f"- \"{s}\"" for s in r["urgency_to_confirm"]]
    if r["compliance"]["issues"]: L += ["", f"**Ad-policy score {r['compliance']['score']}/100**, issues: {', '.join(r['compliance']['issues'])}.", "", "Compliant version:", "", r["compliance"]["rewrite"]]
    L += ["", r["next"]]
    return "\n".join(L) + "\n"

# ------------------------------------------------------------------ scripts
FORMAT = {"main": "Vertical 9:16 (also export 4:5 for feeds), 60-120 seconds; anything over 2 minutes gets cut down.",
          "story": "Under-60-second vertical cut for stories and reels, same message, fewer beats.",
          "film": "First 3-5 seconds decide the view: start mid-sentence on the hook, face and captions on screen, no logo intro.",
          "set": "Match the setting to the price: a clean, professional set and direct tone for high-ticket calls; brighter and more casual for low-ticket offers."}
KINDS = {"cold_30": "Cold traffic, 30 seconds", "cold_60": "Cold traffic, 60 seconds", "cold_120": "Cold traffic, 2 minutes", "expert": "Expert gap (high-ticket call)", "contrarian": "Contrarian",
         "scenario": "Risk scenario", "story": "Short story cut (under 60s)"}

def script(d, kind="cold_60"):
    b = HL.brief_from(d); kind = kind if kind in KINDS else "cold_60"
    from .sentence_copy import phrase
    top, aud, out, prob, mech, adv = b["topic"], phrase(b["audience"]), phrase(b["outcome"]), b["problem"], b["mechanism"], b["common_advice"]
    aud = re.sub(r"(?i)^(?:an?|the)\s+", "", aud)
    cta = HL._clean(d.get("cta")) or "Tap the button below to book a call"
    proof = b["proof"]
    from . import creative_brief as CB
    # Package 21: the hook must carry the one reason the body argues: the problem + mechanism (expert: the topic gap + mechanism; contrarian: the advice it flips + mechanism)
    r_anchors = CB._anchors({"expert": f"{top} {mech}", "contrarian": f"{adv} {mech}"}.get(kind, f"{prob} {mech}"))
    hook = next((h["hook"] for h in HL.hooks(d, per_angle=2)["hooks"] if h["angle"] in ("problem", "contrarian", "curiosity") and any(a in h["hook"].lower() for a in r_anchors)),
                f"Still dealing with {prob}? Here's what changes for {aud}.")
    beats = {
     "cold_30": [(0, 3, "Hook", hook), (3, 10, "Problem", f"If you're one of the {aud} dealing with {prob}, it's the setup, not the effort."),
                 (10, 22, "What changes", f"The fix is {HL._art(mech)}, so your effort moves {out}."),
                 (22, 30, "Call to action", f"{cta}.")],   # v4 B5: a 30-second ask gets a 30-second script
     "cold_60": [(0, 5, "Hook", hook), (5, 15, "Problem", f"If you're one of the {aud} dealing with {prob}, it's usually not effort. It's the setup behind your {top}."),
                 (15, 35, "What changes", f"The fix is {HL._art(mech)}: you stop {adv} and put the effort where it moves {out}."),
                 (35, 50, "What they get", f"On a short call we'll look at your {top} and map the first three changes for you."),
                 (50, 60, "Call to action", f"{cta}. It's for {aud} who are ready to act on it this month.")],
     "cold_120": [(0, 5, "Hook", hook), (5, 25, "Problem and cost", f"Here's what {prob} really costs {aud}: time, money spent on {top} that doesn't move {out}, and the stress of guessing."),
                  (25, 45, "Why the usual advice fails", f"Most people are told to keep {adv}. That treats the symptom, not the cause."),
                  (45, 80, "The mechanism", f"What works instead is {HL._art(mech)}. Step one, find the gap. Step two, fix it in order. Step three, measure it weekly."),
                  (80, 100, "Who it's for", f"This is for {aud} who already have something working and want {out} without starting over."),
                  (100, 120, "Call to action", f"{cta}. Bring your numbers and we'll map the plan together.")],
     "expert": [(0, 6, "The gap", f"You're good at what you do, but the market can't see it in your {top} yet."),
                (6, 30, "Stuck state", f"Many {aud} rely on referrals and word of mouth, while less experienced people with louder marketing get the clients."),
                (30, 60, "The missing system", f"What's missing isn't skill. It's a clear offer plus {HL._art(mech)} that brings the right clients to you predictably."),
                (60, 80, "What we build", "We build three things with you: the offer, the positioning, and the client-getting system."),
                (80, 90, "Qualified CTA", f"If you're an established professional ready to invest in growth, {cta[:1].lower() + cta[1:]}.")],
     "contrarian": [(0, 6, "What everyone does", f"Everyone tells {aud} to keep {adv}."), (6, 25, "The flip", f"The people getting {out} do something far less exciting: {HL._art(mech)}."),
                    (25, 50, "Why it works", f"It works because it fixes {prob} at the source instead of adding more work on top."),
                    (50, 60, "Call to action", f"{cta} and we'll show you how it applies to your {top}.")],
     "scenario": [(0, 6, "The scenario", f"Here's a situation most {aud} don't plan for: {prob}, at the worst possible time."),
                  (6, 25, "What happens", f"Without a plan, you're left reacting, and the hit lands on your {top}."),
                  (25, 45, "The simple safeguard", f"With {HL._art(mech)} in place, you already know what to do, and {out} stays on track."),
                  (45, 60, "Call to action", f"{cta} and set yours up before you need it.")],
     "story": [(0, 4, "Hook", hook), (4, 25, "Turn", f"Most {aud} try {adv}. The better route is {HL._art(mech)}."), (25, 45, "Call to action", f"{cta}.")]}[kind]
    if proof and kind in ("cold_30", "cold_60", "cold_120", "expert"):
        beats.insert(-1, (beats[-1][0] - 1, beats[-1][0], "Proof (yours)", proof))
    lines = []
    for s, e, name, line in beats:
        c = AC.check(line)
        if c["score"] < 85: line = c["rewrite"]
        lines.append({"from": s, "to": e, "beat": name, "line": line, "compliance": AC.check(line)["score"]})
    full = " ".join(x["line"] for x in lines)
    secs = beats[-1][1]
    # Package 21: one intended action in the CTA beat, and hook/body/CTA held to the brief's one reason (its problem + mechanism anchors)
    cta_lines = [x["line"] for x in lines if "call to action" in x["beat"].lower() or x["beat"] == "Qualified CTA"]
    reason = {"id": "brief", "anchors": r_anchors}
    body_txt = " ".join(x["line"] for x in lines[1:-1])
    return {"version": VERSION, "kind": kind, "title": KINDS[kind], "seconds": secs, "beats": lines, "words": len(_words(full)),
            "one_action": CB.one_action_check(*cta_lines), "reason_continuity": CB.continuity(lines[0]["line"], body_txt, " ".join(cta_lines), reason),
            "format": [FORMAT["main"] if secs >= 60 else FORMAT["story"], FORMAT["film"], FORMAT["set"]] + ([FORMAT["story"]] if secs >= 60 else []),
            "proof_used": bool(proof), "note": "" if proof else "No results or case studies are claimed."}

def script_markdown(r, *, spoken=False):
    if spoken:
        return " ".join(x["line"] for x in r["beats"] if x["line"])
    L = [f"## Video ad script: {r['title']} (~{r['seconds']}s, {r['words']} words)", ""]
    for x in r["beats"]: L.append(f"**{x['from']}-{x['to']}s · {x['beat']}:** {x['line']}")
    L += ["", "**Filming and format:**"] + [f"- {f}" for f in r["format"]]
    if r["note"]: L += ["", f"_{r['note']}_"]
    return "\n".join(L) + "\n"

# ------------------------------------------------------------------ angles
FEARS = [("loss", "Fear of losing what they have", "Every month you live with {problem}, you lose ground on {topic}."),
         ("threat", "Fear of a threat or risk", "One gap in your {topic} can quietly undo the progress you've made."),
         ("left_out", "Fear of being left behind", "Other {audience} have already changed how they handle {topic}. Here's what they do."),
         ("judged", "Fear of being judged", "Nobody wants their {topic} to look amateur next to everyone else's."),
         ("bad_decision", "Fear of making the wrong call", "Not sure which {topic} option is right? Here's how to decide without guessing.")]
STATUS_W = re.compile(r"\b(?:ceo|founder|executive|director|owner|homeowner|investor|partner|doctor|surgeon|lawyer|consultant|coach|agency|clinic|dentist|physician|landlord|professional|manager)s?\b", re.I)
BIASES = [("loss_aversion", "Loss aversion", "What {problem} is costing you each month, and how to stop it."),
          ("anchoring", "Anchoring", "Compare the cost of fixing {topic} with what {problem} already costs you."),
          ("authority", "Authority", "{authority_line}"),
          ("social_proof", "Social proof", "{proof}"),
          ("specificity", "Specificity", "The three exact changes that move {topic} for {audience}.")]

TRIGGERS = [("aspiration", "Aspiration (the life after)", "Picture your {topic} running smoothly, without {problem} hanging over the week."),
            ("affinity", "Affinity (people like them)", "For {audience} who are tired of advice that wasn't built for them."),
            ("underdog", "Underdog (beat the big players)", "You don't need a big budget to win at {topic}. You need the right setup."),
            ("responsibility", "Responsibility (who's counting on them)", "The people who rely on your {topic} feel it when {problem} drags on."),
            ("unease", "Quiet unease (not panic)", "If {problem} has been nagging at you, it's worth a closer look at your {topic}.")]

def angles(d):
    b = HL.brief_from(d); s = HL.short_brief(b)
    def f(tpl): return HL._fill(tpl, s)
    out = []
    for k, label, tpl in FEARS: out.append({"group": "Buying fears", "id": k, "angle": label, "opener": f(tpl)})
    status = bool(STATUS_W.search(b["audience"]))
    out.append({"group": "Identity", "id": "identity_status" if status else "identity_character", "angle": "Status role (titles, visible proof)" if status else "Character role (who they want to be)",
                "opener": f("Serious {audience} treat {topic} like this, and it shows.") if status else f("If you care about doing {topic} properly, this is for you.")})
    out.append({"group": "Risk scenario", "id": "scenario", "angle": "Something that can go wrong", "opener": f("Here's what {problem} does to your {topic}, and the simple safeguard.")})
    for k, label, tpl in TRIGGERS: out.append({"group": "Emotional triggers", "id": k, "angle": label, "opener": f(tpl)})
    for k, label, tpl in BIASES:
        if k == "social_proof" and not b["proof"]: continue
        if k == "authority":
            if not b["authority"]: continue
            line = f"As {b['authority']}, here's what I'd change first in your {s['topic']}."
        else: line = f(tpl)
        out.append({"group": "Applied psychology", "id": k, "angle": label, "opener": line})
    for o in out:
        c = AC.check(o["opener"]); o["compliance"] = c["score"]
        if c["score"] < 85: o["opener"] = c["rewrite"]; o["compliance"] = AC.check(o["opener"])["score"]
    skipped = [x for x, ok in (("social proof (add proof: ...)", b["proof"]), ("authority (add authority: ...)", b["authority"])) if not ok]
    return {"version": VERSION, "angles": out, "count": len(out), "skipped": skipped,
            "rule": "Use angles to change the message, not just the background or presenter. Test 3-5 different messages before scaling one."}

def angles_markdown(r):
    L = ["## Message angles to test", "", r["rule"], ""]
    g = None
    for a in r["angles"]:
        if a["group"] != g: g = a["group"]; L += ["", f"### {g}"]
        L.append(f"- **{a['angle']}:** {a['opener']}")
    if r["skipped"]: L += ["", f"_Not included until you give real material: {', '.join(r['skipped'])}._"]
    return "\n".join(L) + "\n"

# ------------------------------------------------------------------ creative & placement plan
PLAT = {"facebook": "Facebook feed", "instagram": "Instagram feed + reels", "stories": "Stories", "youtube": "YouTube", "tiktok": "TikTok", "linkedin": "LinkedIn"}
STAGE = [("cold", "Cold", "New people who don't know you"), ("warm", "Warm", "Engaged viewers and page visitors"), ("retargeting", "Retargeting", "Opt-ins and booked calls who haven't bought")]

def creative_plan(d, platforms=None, concepts=3):
    HL.brief_from(d)
    plats = [p for p in (platforms or ["facebook", "instagram", "stories", "youtube"]) if p in PLAT] or ["facebook", "instagram"]
    ang = angles(d)["angles"]
    concepts = max(2, min(int(concepts or 3), 5, len(ang) // len(STAGE)))   # never reuse a message across stages
    pick = {"cold": ["loss", "left_out", "scenario", "bad_decision", "threat"], "warm": ["bad_decision", "identity_status", "identity_character", "specificity", "anchoring"],
            "retargeting": ["social_proof", "authority", "bad_decision", "loss_aversion", "judged"]}
    by = {a["id"]: a for a in ang}
    rows, used = [], set()
    for sk, sname, who in STAGE:
        chosen = [by[i] for i in pick[sk] if i in by and i not in used][:concepts]
        if len(chosen) < concepts: chosen += [a for a in ang if a["id"] not in used and a not in chosen][:concepts - len(chosen)]
        used.update(a["id"] for a in chosen)
        for n, a in enumerate(chosen, 1):
            for p in plats:
                short = p in ("stories", "tiktok") or sk == "retargeting"
                rows.append({"stage": sname, "audience": who, "concept": f"{sname[0]}{n}: {a['angle']}", "message": a["opener"], "platform": PLAT[p],
                             "format": "Vertical 9:16" if p in ("stories", "tiktok", "instagram") else "4:5 feed + 16:9 for YouTube" if p == "youtube" else "4:5 feed",
                             "length": "under 60s" if short else ("60-120s" if sk == "cold" else "30-90s"),
                             "ad_set": f"{sname} · {'short' if short else 'long'} cuts",
                             "cta": "Tap the button to book" if sk != "cold" else "Learn more / watch the training",
                             "notes": "Retarget only people who opted in or booked; exclude anyone who has watched this video." if sk == "retargeting" else
                                      ("YouTube: show the button and say the action in the first 5 seconds." if p == "youtube" else ""),
                             "raw_link": "", "edited_link": "", "setting": "", "wardrobe": ""})
    buf = io.StringIO(); w = csv.DictWriter(buf, fieldnames=list(rows[0].keys())); w.writeheader(); w.writerows(rows)
    msgs = {r["message"] for r in rows}
    return {"version": VERSION, "rows": rows, "csv": buf.getvalue(), "concepts": len({r["concept"] for r in rows}), "per_stage": concepts, "distinct_messages": len(msgs),
            "rules": ["Each concept carries a different message. New backgrounds or presenters saying the same thing don't count as new creative.",
                      "Keep short cuts and long videos in separate ad sets so the short ones don't take all the delivery.",
                      "Make the main cut 60-120 seconds and an under-60-second vertical cut of every winner.",
                      "Retargeting videos go only to people who opted in or booked, with exclusions after each view so they always see something new."]}

def plan_markdown(r):
    L = [f"## Creative & placement plan ({r['concepts']} concepts, {len(r['rows'])} placements)", "", "| Stage | Concept | Message | Platform | Format | Length | Ad set |", "|---|---|---|---|---|---|---|"]
    for x in r["rows"]: L.append(f"| {x['stage']} | {x['concept']} | {x['message']} | {x['platform']} | {x['format']} | {x['length']} | {x['ad_set']} |")
    L += ["", "**Rules this plan follows:**"] + [f"- {x}" for x in r["rules"]] + ["", "The CSV version (with columns for raw/edited links, setting and wardrobe) is saved with this deliverable."]
    return "\n".join(L) + "\n"

# ------------------------------------------------------------------ media rules check (read-only)
def _num(v):
    try: return float(str(v).replace("%", "").replace(",", "").replace("£", "").replace("$", "").strip())
    except (TypeError, ValueError): return None

def media_check(p):
    """p: {channels:[..], spend_by_channel:{ch: amount}, brand_share: % of budget on awareness/brand, ad_sets:[{name, lengths:[seconds..]}],
           domains:[{domain, priority_events:[..]}], ads:[{name, frequency, ctr, ctr_prev}]} -> findings (recommendations only)."""
    p = p or {}; F = []
    def add(sev, area, what, do): F.append({"severity": sev, "area": area, "finding": what, "do": do})
    sp = {k: _num(v) for k, v in (p.get("spend_by_channel") or {}).items() if _num(v) is not None}
    chans = set(p.get("channels") or []) | set(sp)
    if len(chans) == 1 or (sp and max(sp.values()) / max(1e-9, sum(sp.values())) >= 0.9):
        add("medium", "Channel risk", "Almost all spend is on one channel.", "Keep it as the main channel, and once it's stable, test a second stable channel with a small budget.")
    bs = _num(p.get("brand_share"))
    if bs is not None and bs > 20:
        add("high" if bs >= 50 else "medium", "Budget split", f"{bs:.0f}% of budget goes to brand or awareness ads, which are hard to track.",
            "Fund direct-response campaigns first and keep brand spend a small share until those are profitable.")
    for s in p.get("ad_sets") or []:
        ls = [x for x in (_num(v) for v in s.get("lengths") or []) if x is not None]
        if ls and min(ls) <= 90 and max(ls) >= 180:
            add("medium", "Ad set structure", f"'{s.get('name', 'ad set')}' mixes short clips with long videos.", "Split short cuts and long videos into separate ad sets so delivery isn't swallowed by the short ones.")
        if ls and max(ls) > 300: add("low", "Video length", f"'{s.get('name', 'ad set')}' has a video over 5 minutes.", "Cut ads to 60-120 seconds; keep long content for retargeting or the page.")
    for dmn in p.get("domains") or []:
        ev = dmn.get("priority_events") or []
        if len(ev) > 1:
            add("medium", "Tracking", f"{dmn.get('domain', 'A domain')} has {len(ev)} top-priority events ({', '.join(map(str, ev[:4]))}).",
                "Pick one main conversion event per domain (the one the funnel is judged on) and give it top priority.")
    for a in p.get("ads") or []:
        fr, ctr, prev = _num(a.get("frequency")), _num(a.get("ctr")), _num(a.get("ctr_prev"))
        nm = a.get("name", "an ad")
        if fr is not None and fr > 3: add("medium", "Creative fatigue", f"'{nm}' has frequency {fr:.1f} (above 3).", "Refresh it: change the first line or the call to action, or bring in a new angle. Propose a pause for approval only if results keep falling.")
        if ctr is not None and prev and ctr < prev * 0.6: add("medium", "Creative fatigue", f"'{nm}' click-through fell from {prev:.2f}% to {ctr:.2f}%.", "Test a new hook or angle on the same audience before touching budget.")
        if ctr is not None and ctr < 1.0: add("low", "Hook strength", f"'{nm}' click-through is {ctr:.2f}%.", "The first seconds aren't stopping the scroll; test three new hooks.")
    if not F: add("info", "All clear", "No rule problems found in what you shared.", "Share frequency, click-through and ad-set video lengths for a fuller check.")
    return {"version": VERSION, "findings": F, "count": len([f for f in F if f["severity"] != "info"]),
            "approval": "These are recommendations only. Nothing on your ad account is changed here; any pause, resume or budget change is sent to you for approval first."}

def media_markdown(r):
    L = [f"## Media rules check: {_pl.n(r['count'], 'thing')} to look at", ""]
    for f in r["findings"]: L.append(f"- **{f['area']}** ({f['severity']}): {f['finding']} → {f['do']}")
    L += ["", f"_{r['approval']}_"]
    return "\n".join(L) + "\n"
