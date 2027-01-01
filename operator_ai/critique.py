"""Self-critique pass (SPEC_MBANG_v2.md milestone M3). Rules-based, zero AI.

score(text, kind) checks a draft against an MBang standards rubric built from his SOPs (signed ones first: Show Rate guide, Cold
Video Pitch, Mastering VSLs) plus the hard guardrails that already gate the approval queue ($ rule, no claims/pricing words,
banned names). Every rule carries a source: a file + line + verbatim quote (tests check the quotes), or "house rule" when the
rule is ours rather than his.
run(...) is the loop: score -> (rewrite -> score) at most 2 times, within a token budget. The rewriter is a slot; with no AI
budget (the default, budget 0) it stays inactive, and anything that fails is flagged needs_human with the failing rules."""
import re
from . import guardrails
from .rubrics import AI_WORDS
from .runtime import SOURCE_SCRUB, NAME_SCRUB

MAX_REWRITES = 2      # hard cap (SPEC §6 row 9); settings can lower it, never raise it
PASS_BAR = 80

def cite(file, line, quote, title):
    return {"file": file, "line": line, "quote": quote, "title": title}
HOUSE = {"file": None, "line": None, "quote": None, "title": "Built-in quality check"}
SR = "Show Rate & Connection Rate guide (signed)"; CVP = "Perfect Cold Video Pitch (signed)"; VSL = "Mastering VSLs (signed)"
SELFISH = [r"following up on my last message", r"\bfollowing up\b", r"\b(?:jump|hop|get)\s+on\s+a\s+(?:quick\s+)?(?:call|chat|zoom)\b", r"\bquick\s+(?:call|chat|zoom)\b", r"\b\d+\s?min(?:ute)?s? free\b",
           r"haven'?t heard (?:back )?from you", r"are you still interested", r"just checking in", r"\bbumping (?:this|my)\b"]
SELFISH_CITE = cite("sops/show_rate_sales_guide.txt", 351, "Following up", SR)
VALUE = re.compile(r"\b(idea|ideas|video|breakdown|example|case study|noticed|made (?:this|you)|resource|pdf|checklist|insight|teardown|tip|found|spotted|audit)\b", re.I)
PLACEHOLDER = re.compile(r"\[[A-Z][A-Za-z _/-]{1,30}\]|\{\{?\s*\w+\s*\}?\}|\((?:business|owner|first|prospect)\s*name\)|<(?:name|brand)>", re.I)
LINK = re.compile(r"https?://|www\.|\b[a-z0-9-]+\.(?:com|io|co|me|ly)\b/?", re.I)
BANNED = re.compile(SOURCE_SCRUB.pattern + "|" + NAME_SCRUB.pattern, re.I)
AIW = re.compile(r"\b(?:" + "|".join(re.escape(w) for w in AI_WORDS) + r")\b", re.I)

def _has(*pats):
    rx = re.compile("|".join(pats), re.I)
    return lambda t: bool(rx.search(t))

# rule: (key, label, weight, test(text)->bool pass, source, fix)
COMMON = [
 ("no_ai_words", "Sounds human: no AI-sounding words", 10, lambda t: not AIW.search(t), HOUSE, "Swap the flagged words for plain ones."),
 ("no_placeholders", "No unfilled placeholders ([Name], {first_name}, (Business name))", 10, lambda t: not PLACEHOLDER.search(t), HOUSE,
  "Replace each marked gap with the real detail before it goes anywhere."),
]
RUBRICS = {
 "dm_opener": {"label": "Outbound DM / first message", "prospect": True, "rules": [
   ("no_link_first", "No link in the first message", 20, lambda t: not LINK.search(t), HOUSE, "Remove the link; send it only after a yes."),
   ("not_selfish", "No selfish asks ('quick call?', '15 min free?')", 25, lambda t: not any(re.search(p, t, re.I) for p in SELFISH),
    cite("sops/show_rate_sales_guide.txt", 352, "Want to jump on a quick call together?", SR), "Lead with value for them, not a call request."),
   ("one_ask", "At most one question / ask", 15, lambda t: t.count("?") <= 1,
    cite("sops/show_rate_sales_guide.txt", 436, "I’ll send the link to my calendar then, ok?", SR), "Keep one low-friction ask; micro-yes before any link."),
   ("short", "Short: 80 words or fewer", 10, lambda t: len(t.split()) <= 80, HOUSE, "Cut to the one point that matters to them."),
 ] + COMMON},
 "follow_up": {"label": "Follow-up message", "prospect": True, "rules": [
   ("not_selfish", "Not a selfish follow-up ('following up', 'still interested?', 'just checking in')", 35,
    lambda t: not any(re.search(p, t, re.I) for p in SELFISH), SELFISH_CITE, "Replace the nudge with something useful to them."),
   ("adds_value", "Adds value: an idea, asset, example or insight", 30, lambda t: bool(VALUE.search(t)),
    cite("course/rulebook.md", 28, "Make every follow-up add value (an asset, an idea, a relevant insight), never a bare 'just checking in'.", "Programme rulebook (course)"),
    "Attach one specific idea, short video or resource for their business."),
   ("no_link_cta", "No booking link pushed in the follow-up", 15, lambda t: not re.search(r"calendly|cal\.com|book (?:a|your) (?:call|time)", t, re.I),
    cite("sops/show_rate_sales_guide.txt", 357, "Always go by the golden rule of earning the call with value first", SR), "Earn the call first; ask permission before a link."),
 ] + COMMON},
 "cold_video_pitch": {"label": "Cold video pitch script", "prospect": True, "rules": [
   ("opens_on_them", "Opens on their business (their page, site or ads)", 20, _has(r"\byour (?:website|site|page|ads?|business|brand|funnel|offer|account)\b"),
    cite("sops/cold_video_pitch.txt", 125, "I'm reaching out to you with this video to bring value you can use", CVP), "Open on their own page/ads and the value you're bringing."),
   ("one_strategy", "Pitches one named strategy", 20, _has(r"\bstrategy\b"), cite("sops/cold_video_pitch.txt", 134, "I like to pitch people on a strategy", CVP),
    "Pick one strategy and explain it simply."),
   ("cpr", "Clear Process to Revenue: how this makes them money", 20, _has(r"revenue|make (?:more )?money|sales|leads|booked calls"),
    cite("sops/cold_video_pitch.txt", 150, "CPR - Clear Process to Revenue", CVP), "Spell out step by step how the strategy turns into revenue."),
   ("objections", "Handles likely objections", 10, _has(r"objection|you might be thinking|you may be wondering|worried|concern|what if"),
    cite("sops/cold_video_pitch.txt", 173, "objections that they might have", CVP), "Answer the 2-3 questions they'd ask before a call."),
   ("cta_call", "Ends with a clear call to a short call", 10, _has(r"\bcall\b|\bzoom\b|\bchat\b"),
    cite("sops/cold_video_pitch.txt", 205, "hop on a zoom call together this week", CVP), "Close with one clear ask for a short call."),
   # Package 10 (S09): cold_pitch.py builds the artifact against these plus the line rules cvp_many / cvp_cpr / cvp_cta.
   ("single_strategy", "Exactly one strategy (no 'another/second strategy')", 10, lambda t: not re.search(r"\b(?:another|second|also a|a few|two|several) strateg(?:y|ies)\b", t, re.I),
    cite("sops/cold_video_pitch.txt", 134, "I like to pitch people on a strategy", CVP), "Keep one strategy; save the rest for the call."),
   ("permissioned_cta", "Next step is asked for, not pushed: no booking link, questions welcome first", 10,
    lambda t: not LINK.search(t) and bool(re.search(r"\?|\blet (?:me|us) know\b|\bwould you\b|\bopen to\b|\bok(?:ay)? if\b|\bhappy to\b", t, re.I)),
    cite("sops/cold_video_pitch.txt", 0, "Let us know a good time we can connect tomorrow or the following day for a short follow up conversation, or shoot any questions over via email or DM.", CVP),
    "Ask for the call (let them pick a time, offer email/DM questions first); no link in the video."),
 ] + COMMON},
 "vsl_script": {"label": "VSL script (for a client funnel)", "prospect": False, "client_asset": True, "rules": [
   ("hook", "1 Hook: what you can help them with, up front", 10, lambda t: bool(re.search(r"\b(help|you)\b", t[:400], re.I)),
    cite("sops/mastering_vsls.txt", 22, "Hook Them Immediately: What You Can Help Them With", VSL), "Open with the outcome you help them get."),
   ("credibility", "2 Credibility", 8, _has(r"\b(i|we)(?:'ve| have)? (?:helped|worked|built|run|spent|been)\b|years|credib"),
    cite("sops/mastering_vsls.txt", 31, "Establish Credibility: Why You Can Help Them", VSL), "Say why you can help (true and specific)."),
   ("opportunity", "3 The bigger opportunity", 8, _has(r"opportunit|imagine|bigger picture|the reason|shift|most people"),
    cite("sops/mastering_vsls.txt", 40, "Sell Them on the Opportunity: The Bigger Picture", VSL), "Show the bigger opportunity before the offer."),
   ("offer", "4 The offer: what they get and how it works", 10, _has(r"\boffer\b|you(?:'ll| will) get|inside|program|programme|here's how"),
    cite("sops/mastering_vsls.txt", 49, "Present Your Offer: How You Can Help Them", VSL), "Lay out exactly what they get."),
   ("objections", "5 Objections handled", 8, _has(r"objection|you might be thinking|you may be wondering|what if|worried"),
    cite("sops/mastering_vsls.txt", 58, "Handle Objections: Answer Their Questions Before They Ask", VSL), "Answer the main objections in the script."),
   ("qualify", "6 Who it's for and who it's not for", 10, _has(r"(?:is|isn't|is not) for\b|not for you|not a fit"),
    cite("sops/mastering_vsls.txt", 69, "Qualify Your Audience: Who It's For and Who It's Not For", VSL), "Add who it's for and who it's not for."),
   ("cta", "7 One clear call to action", 10, _has(r"click|book|apply|schedule|call"),
    cite("sops/mastering_vsls.txt", 77, "Make a Clear Call to Action: Guide Them on Next Steps", VSL), "End on one clear next step."),
   ("testimonials", "8 Authentic testimonials (real ones, or a slot marked for real ones)", 8, _has(r"testimonial|student|client|said|results"),
    cite("sops/mastering_vsls.txt", 82, "Provide Authentic Testimonials: Show Proof", VSL), "Add real, permission-based testimonials; never invent them."),
   ("recap", "9 Restate the value / last doubts", 6, lambda t: bool(re.search(r"recap|remember|so if|to sum up|again|last thing", t[-800:], re.I)),
    cite("sops/mastering_vsls.txt", 92, "Reiterate the Value: Address Any Remaining Skepticism", VSL), "Close by restating the value."),
   # Junior 21 Oct 10:59: client assets follow his SOP, so price upfront is a real scored rule (the pricing guardrail only
   # applies to prospect outreach). Fake value stacks are still a fail below; claims/guarantees still block.
   ("price_upfront", "States the offer price upfront", 8, _has(r"\$\s?\d|price|investment|costs?\b"),
    cite("sops/mastering_vsls.txt", 52, "State the Price Upfront", VSL), "State the price plainly."),
   ("no_fake_stack", "No inflated 'worth $X, today only $Y' value stack", 6,
    lambda t: not re.search(r"(?:worth|valued at|value of)\s+(?:over\s+)?\$[\d,]+[^.\n]{0,80}(?:today|only|just|now)\s+\$[\d,]+", t, re.I),
    cite("sops/mastering_vsls.txt", 54, "Don't make up fake high prices just to slash them", VSL), "Drop the made-up anchor price."),
 ] + COMMON},
 "show_up_sequence": {"label": "Show-up / reminder sequence", "prospect": False, "client_asset": True, "rules": [
   ("sms", "Text (SMS) reminders, not email only", 20, _has(r"\bsms\b|\btext\b|whatsapp"),
    cite("sops/if_this_then_that.txt", 106, "Be sure to leverage text based reminders as well", "If This Then That SOP"), "Add text reminders (collect the phone number)."),
   ("video", "A personal video from the closer/host right after booking", 20, _has(r"\bvideo\b|loom|selfie"),
    cite("sops/if_this_then_that.txt", 108, "Send a video text IMMEDIATELY after an application OR scheduled call comes in from the closer", "If This Then That SOP"),
    "Add a short personal video message straight after booking."),
   ("resell", "Each reminder resells why to show up (proof / what they'll get)", 20, _has(r"testimonial|result|you'll (?:learn|see|get|walk away)|why|proof"),
    cite("sops/if_this_then_that.txt", 103, "The best actions for decreasing no show rates start by auditing the marketing automation", "If This Then That SOP"),
    "Make each reminder a reason to show up, with real proof."),
   ("confirm", "Asks for a reply/confirmation (e.g. reply READY)", 15, _has(r"\breply\b|confirm|\bready\b|\byes\b"),
    cite("course/rulebook.md", 414, "Ask registrants to reply with a keyword (e.g. 'READY') to confirm they'll attend.", "Programme rulebook (course)"),
    "Ask them to reply with a keyword to confirm."),
 ] + COMMON},
 "ad_angle": {"label": "Ad copy", "prospect": True, "rules": [
   ("hook", "Specific opening line", 20, lambda t: 4 <= len(t.strip().split("\n")[0].split()) <= 28, HOUSE, "Open with a short buyer problem."),
   ("action", "A clear next step", 20, lambda t: bool(re.search(r"\b(?:book|learn|request|start|join|apply|see|get|watch|register|try|discover|schedule|download|sign up)\b", t.splitlines()[-1] if t.strip() else "", re.I)), HOUSE, "Give the reader one clear action."),
   ("specific", "Concrete details about the offer", 20, lambda t: len(set(t.lower().split())) > 18 and not re.search(r"\b(?:your audience|the event|your offer|your business)\b", t, re.I), HOUSE, "Explain what the buyer gets."),
   ("clean", "Ready for readers", 20, lambda t: not re.search(r"\b(?:offer|audience):|\ba 8\b", t, re.I), HOUSE, "Remove brief labels and check the wording."),
 ] + COMMON},
 "generic": {"label": "Other client-facing copy", "prospect": False, "rules": list(COMMON)},
}

# Everyday names members type map to a real rubric (an 'ad' scored on the 2-rule generic rubric always passed).
ALIASES = {"ad": "offer_hook", "ads": "offer_hook", "ad_copy": "offer_hook", "hook": "offer_hook", "funnel": "registration_page", "landing_page": "registration_page",
           "opt_in": "registration_page", "vsl": "vsl_script", "dm": "dm_opener", "opener": "dm_opener", "followup": "follow_up", "loom": "cold_video_pitch",
           "webinar": "webinar_script", "bio": "profile_bio", "post": "content_post"}

def detect(text):
    t = text.lower()
    if re.search(r"who it'?s (?:for|not for)|\bvsl\b", t) or len(t) > 2500: return "vsl_script"
    if re.search(r"reminder|starts in|see you (?:tomorrow|tonight|soon)|webinar is", t): return "show_up_sequence"
    if re.search(r"video|loom", t) and re.search(r"strategy", t): return "cold_video_pitch"
    if re.search(r"follow(?:ing)?[- ]up|last message|still interested|checking in", t): return "follow_up"
    return "dm_opener" if len(t.split()) <= 120 else "generic"

def guard_failures(text, prospect, client_asset=False):
    g = guardrails.check(text, prospect=prospect, client_asset=client_asset)
    out = [{"key": "guardrail" if f["group"] != "review" else "needs_person", "label": f"Guardrail: {f['rule']}" if f["group"] != "review" else f"Check before approving: {f['rule']}",
            "match": f["match"], "group": f["group"], "blocking": f["group"] != "review",
            "source": {"title": "existing approval-queue guardrails (house rules)"}} for f in g["flags"]]
    for m in BANNED.finditer(text):
        out.append({"key": "banned_name", "label": "Banned name in client-facing copy", "match": m.group(0), "group": "identity", "blocking": True,
                    "source": {"title": "house rule: never name the programme owner or third-party sources in client-facing copy"}})
    return out

# P6 item 5: minimum words before a page/script rubric can score above SHORT_CAP (the score scales up to the cap with length)
MIN_WORDS = {"registration_page": 60, "thank_you_page": 30, "vsl_script": 80, "webinar_script": 120, "offer_hook": 25, "replay_followup": 50,
             "show_up_sequence": 25, "cold_video_pitch": 40}
SHORT_CAP = 40

BLOCK_CAP = 40   # A16: any copy-guardrail block (guarantee, scarcity, income claim, invented proof) caps the score at a failing value
FORMULA = ("score = 100 x (weight of passing checklist rules / total weight); a draft under the minimum length is capped in proportion; "
           f"any blocked claim caps it at {BLOCK_CAP}")

def blocked_rule(reasons):
    """The checklist row that makes a blocked draft read as failed ("5 of 6 pass", never "6 of 6 pass")."""
    return {"key": "guardrails", "label": "No blocked claims (guarantee, scarcity, income claim, invented proof)", "weight": 0, "pass": False,
            "source": {"title": "house rule: a blocked claim fails the draft"}, "fix": "Remove: " + "; ".join(reasons)}

def blocked_reasons(blocks):
    def why(b):
        t = str(b.get("issue") or b.get("label") or b.get("rule") or "blocked claim")
        for p in ("Blocked by the copy guardrail: ", "Guardrail: "): t = t.replace(p, "")
        return t.split(" (")[0].strip()
    return list(dict.fromkeys(why(b) for b in blocks))

def score(text, kind="auto", pass_bar=PASS_BAR):
    kind = detect(text) if kind in (None, "", "auto") else ALIASES.get(str(kind).lower(), kind)
    rb = RUBRICS.get(kind) or RUBRICS["generic"]
    results, got, total = [], 0, 0
    for key, label, w, test, src, fix in rb["rules"]:
        ok = bool(test(text)); total += w; got += w if ok else 0
        results.append({"key": key, "label": label, "weight": w, "pass": ok, "source": (resolve(src) or src) if src.get("file") else src, **({} if ok else {"fix": fix})})
    gf = guard_failures(text, rb["prospect"], rb.get("client_asset", False))
    blocks = [b for b in gf if b["blocking"]]; review = [b for b in gf if not b["blocking"]]   # review = a person must confirm a deadline/capacity is real
    sc = round(100 * got / total) if total else 100
    words = len(re.findall(r"\w+", text or "")); need = MIN_WORDS.get(kind)
    if need and words < need:   # P6 item 5: a 3-line "funnel page" scored 100/100; a page or script that short is a stub, not a pass
        sc = min(sc, round(SHORT_CAP * words / need))
        results.append({"key": "length", "label": f"Long enough to do the job ({need}+ words for a {rb['label'].lower()})", "weight": 0, "pass": False,
                        "source": {"title": "house rule: a stub can't be scored as a finished asset"}, "fix": f"Write the full {rb['label'].lower()}: it has {words} words."})
    blocked = None
    if blocks:
        rs = blocked_reasons(blocks); sc = min(sc, BLOCK_CAP); results.append(blocked_rule(rs)); blocked = "Blocked: " + "; ".join(rs)
    passed = not gf and sc >= pass_bar
    from . import coaching  # M5: the line-level layer on top of the whole-asset score
    ck = {v: k for k, v in coaching.CRITIQUE_KIND.items()}.get(kind)
    return {"kind": kind, "label": rb["label"], "score": sc, "pass_bar": pass_bar, "passed": passed, "blocking": blocks, "blocked": blocked,
            "formula": FORMULA,
            "rules": results, "failing": [r for r in results if not r["pass"]] + blocks + review, "review": review,
            "line_fixes": coaching.line_fixes(text, ck) if ck else None}

def counts(s):
    """G32: every count on the page comes from the one rules list: "N of M pass" and "K to fix" can't disagree. Line notes are
    counted separately and called notes, never issues."""
    rules = s.get("rules") or []
    ok = sum(1 for r in rules if r.get("pass"))
    return {"pass": ok, "fail": len(rules) - ok, "total": len(rules), "line_notes": len(s.get("line_fixes") or [])}

def run(text, kind="auto", rewriter=None, max_rewrites=MAX_REWRITES, token_budget=0, pass_bar=PASS_BAR):
    """Score; while failing and a rewriter + budget exist, rewrite (max 2) and re-score. rewriter(text, failing) -> (new_text, tokens_used).
    With no rewriter or budget 0 the slot is inactive (zero AI). Still failing at the end -> needs_human."""
    cap = max(0, min(int(max_rewrites), MAX_REWRITES)); budget = max(0, int(token_budget or 0)); spent = 0
    s = score(text, kind, pass_bar); history = [{"attempt": 0, "score": s["score"], "passed": s["passed"]}]
    active = bool(rewriter) and budget > 0
    stop = None
    for i in range(1, cap + 1):
        if s["passed"]: break
        if not active: stop = ("not part of this check: it is rules only" if not rewriter else "rewrite slot inactive: no AI budget"); break   # G32
        if spent >= budget: stop = "token budget used up"; break
        text, used = rewriter(text, s["failing"]); spent += int(used or 0)
        s = score(text, s["kind"], pass_bar); history.append({"attempt": i, "score": s["score"], "passed": s["passed"], "tokens": int(used or 0)})
        if spent > budget and not s["passed"]: stop = "token budget used up"; break
    else:
        if not s["passed"]: stop = f"hit the {cap}-rewrite cap"
    return {**s, "text": text, "status": "pass" if s["passed"] else "needs_human", "counts": counts(s), "cost_credits": 0,
            "rewrites": {"cap": cap, "used": len(history) - 1, "active": active, "token_budget": budget, "tokens_spent": spent,
                         "stopped": stop if not s["passed"] else None, "history": history}}

# ---------- M4 webinar-chain asset rubrics (client assets: the student's own funnel; pricing allowed, claims still block) ----------
MW = "Mastering Webinars SOP (library)"; RB = "Programme rulebook (course)"; LRN = "Kajabi learnings (programme notes)"; CP = "Confirmation Page SOP (library)"
RUBRICS.update({
 "offer_hook": {"label": "Offer + hook", "prospect": False, "client_asset": True, "rules": [
   ("usp", "One-sentence promise: who, result, without what pain, using which mechanism, by when", 25,
    _has(r"\bhelp\b[^.\n]{3,80}\bwithout\b[^.\n]{3,80}\b(?:using|with)\b[^.\n]{3,80}\b(?:in|within)\s+\d+\s+(?:days|weeks|months)"),
    cite("refs/mbang_kajabi/learnings.md", 193, "We help [Avatar] get [Result] without [Pain] using [Mechanism] in [Timeframe]", LRN), "Rewrite the promise in the one-sentence formula."),
   ("mechanism", "Named mechanism with its delivery steps", 20, _has(r"\b(?:method|system|blueprint|framework)\b"),
    cite("course/rulebook.md", 14, "Build a unique mechanism: name the core result, break down the delivery process, then give it a name (system, method, blueprint).", RB),
    "Name the mechanism and list its steps."),
   ("not_for", "Says who it is not for", 15, _has(r"not for\b"), cite("refs/mbang_kajabi/learnings.md", 193, "Not for beginners", LRN), "Add who it's not for."),
   ("workshop", "Event framed as a workshop/masterclass/training, not 'webinar'", 15, lambda t: bool(re.search(r"workshop|masterclass|training", t, re.I)),
    cite("course/rulebook.md", 0, "call it a workshop or masterclass rather than a webinar", RB), "Call it a workshop or masterclass in the title."),
   ("booked_call", "High-ticket offer sold on a booked call, not on-webinar checkout", 15, _has(r"book(?:ed)? (?:a )?call|strategy call|application"),
    cite("course/rulebook.md", 0, "Send high-ticket webinar buyers to a booked call, not an on-webinar checkout.", RB), "Route buyers to a booked call."),
   ("price", "Offer price stated plainly", 10, _has(r"\$\s?\d"), cite("sops/mastering_vsls.txt", 52, "State the Price Upfront", VSL), "State the price."),
 ] + COMMON},
 "webinar_script": {"label": "Webinar slide script", "prospect": False, "client_asset": True, "rules": [
   ("segments", "All 7 segments: authority, big opportunity, personal authority/proof, core teaching, offer, objections/Q&A, close", 25,
    lambda t: all(re.search(p, t, re.I) for p in (r"authority", r"opportunit", r"proof|story", r"teach|framework|pillar", r"offer", r"objection|q&a", r"close|call to action|next step")),
    cite("sops/mastering_webinars.txt", 94, "This framework is divided into seven main segments", MW), "Add the missing segment."),
   ("length", "Runs 60-90 minutes in total", 10, lambda t: 60 <= sum(int(m) for m in re.findall(r"\((\d+) min\)", t)) <= 90,
    cite("sops/mastering_webinars.txt", 91, "Duration: 60–90 minutes total", MW), "Re-time the segments to 60-90 minutes."),
   ("open_outcome", "Opens by framing the outcome and why to stay", 15, lambda t: bool(re.search(r"by the end|stay (?:until|to) the end|you'll (?:leave|walk away)", t[:2500], re.I)),
    cite("course/rulebook.md", 0, "Open the webinar by framing the specific outcome attendees will get and why they should stay.", RB), "Say up front what they'll leave with."),
   ("story", "Vulnerable personal story early", 10, lambda t: bool(re.search(r"\bstory\b", t[:5000], re.I)),
    cite("course/rulebook.md", 0, "Use a vulnerable personal story early in the webinar to build rapport.", RB), "Add the host's honest story in the first 15 minutes."),
   ("booked_call", "CTA is a booked call", 15, _has(r"book (?:a|your) (?:call|strategy call)"),
    cite("course/rulebook.md", 0, "Send high-ticket webinar buyers to a booked call, not an on-webinar checkout.", RB), "Make the CTA a booked call."),
   ("price", "Offer price stated", 10, _has(r"\$\s?\d"), cite("sops/mastering_vsls.txt", 52, "State the Price Upfront", VSL), "State the price in the offer segment."),
   ("proof_real", "Proof slots are real (no invented results)", 15, lambda t: not re.search(r"\b\d+\s?% (?:increase|more)\b", t, re.I),
    cite("sops/mastering_vsls.txt", 83, "Include real testimonials that are believable and relatable", VSL), "Use only real, permission-based results."),
 ] + COMMON},
 "registration_page": {"label": "Registration page", "prospect": False, "client_asset": True, "rules": [
   ("headline", "Headline says who it's for and the outcome", 20, _has(r"\bfor\b[^.\n]{3,80}\b(?:how|lose|get|build|grow|book)\b|\bhow\b[^.\n]{3,80}\bwithout\b"),
    cite("sops/mastering_webinars.txt", 74, "they should immediately know what transformation", MW), "Lead with who it's for and the outcome."),
   ("when", "Says when (date/time)", 10, _has(r"\b(?:mon|tues|wednes|thurs|fri|satur|sun)day\b|\d{1,2}(?:am|pm)\b"), cite("sops/mastering_webinars.txt", 77, "Highlight a timeline or countdown", MW), "Add the date and time."),
   ("authority", "Host authority and social proof on the page", 20, _has(r"\babout (?:your host|the host)|\bhost\b"), cite("sops/mastering_webinars.txt", 78, "authority on display, social proof, and a simple form", MW), "Add a short host bio and real proof."),
   ("simple_form", "Simple form: 3 fields or fewer", 20, lambda t: len(re.findall(r"^\s*(?:field|-\s*field):", t, re.I | re.M)) <= 3, cite("sops/mastering_webinars.txt", 78, "a simple form", MW), "Cut the form to name, email, phone."),
   ("show_up_video", "Short registration video that sells showing up", 15, _has(r"registration video|video:"), cite("course/rulebook.md", 0, "A registration-page VSL should sell showing up, with credibility in the opening seconds", RB), "Add a 60-90 s video that sells turning up."),
   ("one_cta", "One call to action", 15, lambda t: len(set(re.findall(r"button:\s*(.+)", t, re.I))) <= 1, cite("sops/mastering_webinars.txt", 78, "a simple form", MW), "Keep one button."),
 ] + COMMON},
 "thank_you_page": {"label": "Thank-you / confirmation page", "prospect": False, "client_asset": True, "rules": [
   ("confirm", "Confirms they're registered", 10, _has(r"you're registered|you are registered|you're in"), cite("sops/confirmation_page.txt", 0, "Acknowledge the Action", CP), "Confirm the registration first."),
   ("video", "Host video: what to expect", 20, _has(r"video"), cite("sops/mastering_webinars.txt", 0, "Add a Personalized Video for Instant Authority", MW), "Add a 1-2 minute host video."),
   ("calendar", "Add-to-calendar / save the link", 15, _has(r"calendar"), cite("sops/mastering_webinars.txt", 0, "always include a direct prompt to mark their calendar", MW), "Add the calendar prompt."),
   ("survey", "Short survey (biggest challenge)", 15, _has(r"challenge"), cite("sops/mastering_webinars.txt", 0, "Including a quick survey on your confirmation page is a game-changer", MW), "Add a one-question survey."),
   ("community", "Join the community group", 15, _has(r"whatsapp|telegram|group"), cite("course/rulebook.md", 0, "After registration, move people into a community group (Telegram/WhatsApp).", RB), "Invite them into the group."),
   ("confirm_reply", "Ask them to reply to confirm", 10, _has(r"\breply\b"), cite("course/rulebook.md", 0, "Ask registrants to reply with a keyword (e.g. 'READY') to confirm they'll attend.", RB), "Ask for a READY reply."),
   ("bonus", "Bonus for attending live / pre-watch content", 15, _has(r"bonus|watch (?:this|these)|playlist"), cite("course/rulebook.md", 0, "Offer a lead magnet or bonus (e.g. a case-study breakdown) for attending the webinar.", RB), "Offer a bonus for attending live."),
 ] + COMMON},
 "replay_followup": {"label": "Replay + follow-up sequence", "prospect": False, "client_asset": True, "rules": [
   ("fast_replay", "Replay email within 1-2 hours with summary + CTA", 25, _has(r"within (?:an|1|one|2) hours?|1-2 hours|right after"), cite("sops/mastering_webinars.txt", 0, "Send within an hour or two of webinar.", MW), "Send the replay within 1-2 hours."),
   ("story_faq", "24h email: success story or FAQ", 15, _has(r"24 hours|next day"), cite("sops/mastering_webinars.txt", 0, "Email #2 (24 hours later): Overcome inertia; highlight success story or FAQ.", MW), "Add the 24-hour story/FAQ email."),
   ("honest_deadline", "48-72h email: real deadline only", 15, _has(r"48|72"), cite("sops/mastering_webinars.txt", 0, "Email #3 (48–72 hours later)", MW), "Add an honest deadline email."),
   ("not_selfish", "No selfish follow-ups", 20, lambda t: not any(re.search(p, t, re.I) for p in SELFISH), SELFISH_CITE, "Make each follow-up useful."),
   ("non_buyers", "Non-buyers move to a nurture sequence", 15, _has(r"non-buyers|didn't book|did not book|nurture"), cite("course/rulebook.md", 0, "Put non-buyers and non-bookers into an email sequence instead of letting them go cold.", RB), "Add the non-buyer nurture hand-off."),
   ("booked_call", "CTA is a booked call", 10, _has(r"book (?:a|your) (?:call|strategy call)"), cite("course/rulebook.md", 0, "Send high-ticket webinar buyers to a booked call, not an on-webinar checkout.", RB), "Point the CTA at a booked call."),
 ] + COMMON},
})

# ---------- M5 part 1 student coaching rubrics (the student's own profile/content: client-asset rules; claims still block) ----------
KJ = "refs/mbang_kajabi/"; GA = "Kajabi weekly group call: B2B acquisition, sales follow-up, content systems"
RUBRICS.update({
 "profile_bio": {"label": "Profile bio", "prospect": False, "client_asset": True, "rules": [
   ("who_result", "Says who you help and the result", 30, _has(r"\b(?:i|we) help\b|\bhelping\b"), cite("sops/usp_creation.txt", 0, "Instagram Bio", "USP Creation SOP"),
    "Line 1: who you help and the result they get."),
   ("proof", "One real proof point", 20, _has(r"\b(?:clients?|students?|featured|years|coached|helped|built|case stud)"),
    cite("sops/cuban_link.txt", 0, "Social profile optimized (header, bio, proof, clear CTA).", "Cuban Link Method SOP"), "Add one real, checkable proof point."),
   ("cta", "One clear call to action", 25, _has(r"\b(?:dm me|comment|link (?:below|in bio)|tap (?:below|the link)|free (?:guide|training|workshop|checklist)|apply|book)\b|👇|⬇"),
    cite("sops/cuban_link.txt", 0, "Social profile optimized (header, bio, proof, clear CTA).", "Cuban Link Method SOP"), "End with one action."),
   ("specific", "Speaks to one audience (no generic motivational lines)", 15, lambda t: not re.search(r"\b(?:living my best life|dream big|grind|hustle|blessed|good vibes|no excuses|stay humble)\b", t, re.I),
    cite(KJ + "transcript_B.md", 0, "With personal brands, you attract who you are.", "Kajabi live training: personal brand"), "Swap generic lines for ones your buyer recognises."),
 ] + COMMON},
 "content_post": {"label": "Content caption / short-form script", "prospect": False, "client_asset": True, "rules": [
   ("hook", "Line 1 is a short on-screen title (14 words or fewer)", 20, lambda t: len((t.strip().splitlines() or [""])[0].split()) <= 14,
    cite(KJ + "transcript_A.md", 0, "So you have negative anchor and the unique mechanism", GA), "Cut line 1 to a short negative anchor + mechanism."),
   ("keyword", "Comment keyword / giveaway at the end", 30, _has(r"\bcomment\s+['\"“]?[A-Z0-9]{2,}|\bcomment (?:the word|below)\b"),
    cite(KJ + "transcript_A.md", 0, "You want to have it on screen at the end", GA), "End with 'Comment WORD' for a free resource."),
   ("talk_with", "Talks with them, not at them (no 'like and subscribe')", 15, lambda t: not re.search(r"\b(?:subscribe|sign up now|smash (?:the|that) like)\b", t, re.I),
    cite(KJ + "transcript_B.md", 0, "Want to join my webinar, subscribe now and sign up", "Kajabi live training: personal brand"), "Ask like a person."),
   ("has_job", "Has a job: belief, objection or decision info (no hashtag padding)", 15, lambda t: not re.search(r"(?:#\w+\s*){6,}", t),
    cite("sops/social_media_content.txt", 0, "should never be created just to have something to post", "Social Media Content SOP"), "Cut the hashtags; give the post one job."),
 ] + COMMON},
})

def resolve(c):
    """Fill in the line number (line 0 = find it) for a citation; returns None if the quote is not in the file."""
    from .diagnostic import _src
    p = _src(c["file"])
    try: lines = p.read_text(errors="ignore").splitlines()
    except OSError: return None
    if c.get("line") and 0 < c["line"] <= len(lines) and c["quote"] in lines[c["line"] - 1]: return c
    for i, l in enumerate(lines, 1):
        if c["quote"] in l: return {**c, "line": i}
    return None
