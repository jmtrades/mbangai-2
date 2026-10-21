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
HOUSE = {"file": None, "line": None, "quote": None, "title": "house rule (ours, not from his SOPs)"}
SR = "Show Rate & Connection Rate guide (signed)"; CVP = "Perfect Cold Video Pitch (signed)"; VSL = "Mastering VSLs (signed)"
SELFISH = [r"following up on my last message", r"\bfollowing up\b", r"jump on a (?:quick )?call", r"\b\d+\s?min(?:ute)?s? free\b",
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
  "Fill every placeholder with the real detail before it goes anywhere."),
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
 ] + COMMON},
 "vsl_script": {"label": "VSL script (for a client funnel)", "prospect": False, "rules": [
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
   # Conflict: his signed VSL SOP says state the price upfront; our guardrail bans pricing words in anything we produce.
   # The guardrail wins (it blocks); this stays visible as a 0-point advisory so a human can decide per client funnel.
   ("price_upfront", "Advisory: his VSL SOP says state the price upfront (conflicts with our no-pricing-words guardrail; a human decides)", 0, _has(r"\$\s?\d|price|investment|costs?\b"),
    cite("sops/mastering_vsls.txt", 52, "State the Price Upfront", VSL), "State the price plainly."),
   ("no_fake_stack", "No inflated 'worth $X, today only $Y' value stack", 6,
    lambda t: not re.search(r"(?:worth|valued at|value of)\s+(?:over\s+)?\$[\d,]+[^.\n]{0,80}(?:today|only|just|now)\s+\$[\d,]+", t, re.I),
    cite("sops/mastering_vsls.txt", 54, "Don't make up fake high prices just to slash them", VSL), "Drop the made-up anchor price."),
 ] + COMMON},
 "show_up_sequence": {"label": "Show-up / reminder sequence", "prospect": False, "rules": [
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
 "generic": {"label": "Other client-facing copy", "prospect": False, "rules": list(COMMON)},
}

def detect(text):
    t = text.lower()
    if re.search(r"who it'?s (?:for|not for)|\bvsl\b", t) or len(t) > 2500: return "vsl_script"
    if re.search(r"reminder|starts in|see you (?:tomorrow|tonight|soon)|webinar is", t): return "show_up_sequence"
    if re.search(r"video|loom", t) and re.search(r"strategy", t): return "cold_video_pitch"
    if re.search(r"follow(?:ing)?[- ]up|last message|still interested|checking in", t): return "follow_up"
    return "dm_opener" if len(t.split()) <= 120 else "generic"

def guard_failures(text, prospect):
    g = guardrails.check(text, prospect=prospect)
    out = [{"key": "guardrail", "label": f"Guardrail: {f['rule']}", "match": f["match"], "group": f["group"], "blocking": True,
            "source": {"title": "existing approval-queue guardrails (house rules)"}} for f in g["flags"]]
    for m in BANNED.finditer(text):
        out.append({"key": "banned_name", "label": "Banned name in client-facing copy", "match": m.group(0), "group": "identity", "blocking": True,
                    "source": {"title": "house rule: never name the programme owner or third-party sources in client-facing copy"}})
    return out

def score(text, kind="auto", pass_bar=PASS_BAR):
    kind = detect(text) if kind in (None, "", "auto") else kind
    rb = RUBRICS.get(kind) or RUBRICS["generic"]
    results, got, total = [], 0, 0
    for key, label, w, test, src, fix in rb["rules"]:
        ok = bool(test(text)); total += w; got += w if ok else 0
        results.append({"key": key, "label": label, "weight": w, "pass": ok, "source": src, **({} if ok else {"fix": fix})})
    blocks = guard_failures(text, rb["prospect"])
    sc = round(100 * got / total) if total else 100
    passed = not blocks and sc >= pass_bar
    return {"kind": kind, "label": rb["label"], "score": sc, "pass_bar": pass_bar, "passed": passed, "blocking": blocks,
            "rules": results, "failing": [r for r in results if not r["pass"]] + blocks}

def run(text, kind="auto", rewriter=None, max_rewrites=MAX_REWRITES, token_budget=0, pass_bar=PASS_BAR):
    """Score; while failing and a rewriter + budget exist, rewrite (max 2) and re-score. rewriter(text, failing) -> (new_text, tokens_used).
    With no rewriter or budget 0 the slot is inactive (zero AI). Still failing at the end -> needs_human."""
    cap = max(0, min(int(max_rewrites), MAX_REWRITES)); budget = max(0, int(token_budget or 0)); spent = 0
    s = score(text, kind, pass_bar); history = [{"attempt": 0, "score": s["score"], "passed": s["passed"]}]
    active = bool(rewriter) and budget > 0
    stop = None
    for i in range(1, cap + 1):
        if s["passed"]: break
        if not active: stop = "rewrite slot inactive: no AI budget"; break
        if spent >= budget: stop = "token budget used up"; break
        text, used = rewriter(text, s["failing"]); spent += int(used or 0)
        s = score(text, s["kind"], pass_bar); history.append({"attempt": i, "score": s["score"], "passed": s["passed"], "tokens": int(used or 0)})
        if spent > budget and not s["passed"]: stop = "token budget used up"; break
    else:
        if not s["passed"]: stop = f"hit the {cap}-rewrite cap"
    return {**s, "text": text, "status": "pass" if s["passed"] else "needs_human",
            "rewrites": {"cap": cap, "used": len(history) - 1, "active": active, "token_budget": budget, "tokens_spent": spent,
                         "stopped": stop if not s["passed"] else None, "history": history}}
