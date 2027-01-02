"""Ask MBang AI: one command bar for the whole growth-operator cycle.

A natural-language request ("make me an ad for this", "do the media buying", "build the funnel") is routed to one or more cycle SKILLS.
Each skill pulls the programme's own SOPs and lessons for that stage, writes a real deliverable in the coaching voice with [S#] citations,
labels anything the material doesn't cover as "Not from the lessons — best practice", checks citations + guardrails, and saves it to the
Deliverables library (copy / markdown / print-to-PDF). Outward items (outreach messages, client emails) only ever go to the approval
queue. Media buying builds a PRACTICE campaign on the mock ad account (PAUSED, fictional money); live Meta is never touched here.
The SKILLS registry below is the single source of truth for docs/GROWTH_CYCLE_MAP.md (scripts/cycle_map.py renders it)."""
from .profile_fields import clip_words
from . import plurals as _pl
from . import mbang_method as _mm
import json
from .config import brand as _brand
import os
import re
import time
from . import db, llm, tools, index, guardrails, tenancy, voice_style, showwork, full_build, guard_events
from .runtime import Run, member_step, scrub
import contextvars, functools

# Package 03 x 20: the member's own standing rules (opt-outs / limits from THEIR memory) for the run in progress. Set per call by
# @_member_rules (ask / revise) and reset afterwards, so a worker thread never carries one member's rules into another's run.
_RULES = contextvars.ContextVar("mbang_member_rules", default=())
def member_rules(username):
    try:
        from . import member_memory
        return tuple(member_memory.constraints(username))
    except Exception:
        return ()
def _member_rules(fn):
    @functools.wraps(fn)
    def run_with_rules(*a, **k):
        user = k.get("user") if "user" in k else next((x for x in a if isinstance(x, dict) and "username" in x), None)
        tok = _RULES.set(member_rules((user or {}).get("username")))
        try: return fn(*a, **k)
        finally: _RULES.reset(tok)
    return run_with_rules
def rules():
    """The current member's rule texts (empty outside a member run)."""
    return [r["text"] for r in _RULES.get()]
def honour(t):
    """Member opt-outs / limits are protected clauses: a sentence that recommends what the member ruled out is replaced by their rule."""
    rs = rules()
    if not rs or not t: return t
    from . import meaning_guard
    tok = meaning_guard.QUIET.set(False)   # a built document keeps the note where a step was left out (the chat answer does not: live 300)
    try: return meaning_guard.honour(t, rs)[0]
    finally: meaning_guard.QUIET.reset(tok)

BP = "Extra plays"   # provenance (not cited from the lessons) is metadata, never a disclaimer in the text (03:11 order)

# stage, nav group, title, what it makes, SOP slugs, lesson-title fragments, retrieval queries, output sections, existing screen, gap closed,
# router keywords, starter prompts, outward (queue) items, static best-practice lines for the no-AI fallback (labelled, never attributed)
S = lambda **k: k
SKILLS = [
 S(key="icp", stage="Niche & ICP", group="Strategy", title="Niche & ideal client", makes="ICP profile, niche scorecard, where they hang out",
   sops=["messaging_mastery", "usp_creation"], lessons=["Revenue share mastery", "How to Land BIG Clients", "Client Fit", "Client acquisition", "High-Intent Client"],
   queries=["ideal client profile niche who to work with", "good client fit revenue share spot a good client", "avatar pain desire messaging"],
   sections=["Who the ideal client is", "Pains and desires in their words", "Disqualifiers", "Where to find them"],
   screen="profile", gap="No ICP deliverable: the profile only stores fields", kw=["icp", "ideal client", "niche", "avatar", "target market", "who should i target", "customer profile", "persona"],
   starters=["Define my ideal client for a fitness coaching offer", "Is dental clinics a good niche for me?"], bp=["Pick one niche you can reach with volume this week.", "Write the ICP as one sentence a stranger could find on Instagram."]),
 S(key="offer", stage="Offer & mechanism", group="Strategy", title="Offer & unique mechanism", makes="Offer stack, unique mechanism, guarantee wording, price logic",
   sops=["usp_creation", "messaging_mastery", "emergency_revenue"], lessons=["Outcome Based Offer", "Unique Mechanism", "10x Your Offer", "Financial Modeling & Outcome", "Wealth Math", "Raise The Value"],
   queries=["outcome based offer creation", "unique mechanism name the method", "raise the value of the offer price"],
   sections=["The offer in one line", "Unique mechanism", "What they get", "Price and value logic", "Risk reversal (no promises)"],
   screen="diagnostic", gap="Offer only covered in chat answers; no offer document", kw=["offer", "mechanism", "name my method", "usp", "pricing", "price my", "guarantee", "value stack", "positioning"],
   starters=["Build my offer and unique mechanism for a £3k coaching offer", "Name my method"], bp=["Sell the outcome and the vehicle, not the hours.", "Never promise an income or result; describe the process and the work."]),
 S(key="outreach", stage="Client acquisition & outreach", group="Get clients", title="Client acquisition & outreach", makes="Lead list criteria, DM/email/video scripts, follow-up sequence (drafts to the approval queue)",
   sops=["cold_video_pitch", "cuban_link", "show_rate_sales_guide"], lessons=["Client acquisition", "strategic partnerships & warm outreach", "High-Intent Client Acquisition", "Client Acquisition Dashboard", "B2B acquisition"],
   queries=["cold outreach video pitch script", "warm outreach strategic partnerships", "follow up sequence booking calls volume"],
   sections=["Who to contact and how many a day", "Opener scripts", "Follow-up sequence", "Booking the call"],
   screen="sales", gap="Sales agent drafts one lead at a time; no 'find me clients' plan", outbound=True,
   kw=["find me clients", "get clients", "more clients", "new clients", "land clients", "sign clients", "outreach", "dm", "cold email", "prospect", "lead gen", "leads", "acquisition", "loom", "video pitch", "cold call", "connection note", "connection request", "linkedin message", "linkedin note"],
   starters=["Find me clients: build my outreach plan for fitness coaches", "Write me a cold DM and 3 follow-ups"], bp=["Track sends, replies and calls booked every day.", "Personalise the first line from something real on their page."]),
 S(key="sales_call", stage="Sales calls", group="Get clients", title="Sales call script", makes="Call structure, discovery questions, objection handling, close",
   sops=["show_rate_sales_guide", "advanced_language_patterns"], lessons=["closing call", "Fat cat closer", "Objection", "Raise The Value Of The Price", "Sales Operations", "Deal Making", "sales execution"],
   queries=["how to conduct a closing call structure", "objection handling price too expensive think about it", "discovery questions pain gap"],
   sections=["Call structure", "Discovery questions", "Objection handling", "The close"],
   screen="calls", gap="Calls screen reviews calls; no script generator", kw=["sales call", "closing", "close", "objection", "think about it", "too expensive", "can't afford", "talk to my wife", "talk to my partner", "script for the call", "discovery", "closer", "setter"],
   starters=["Write my sales call script for a £3k offer", "How do I handle 'I need to think about it'?"], bp=["Let them say the gap out loud before you pitch.", "Confirm the decision-maker is on the call."]),
 S(key="onboarding", stage="Onboarding", group="Deliver", title="Client onboarding plan", makes="Day 0-30 launch roadmap, kickoff agenda, welcome message (draft)",
   sops=["confirmation_page"], lessons=["Client Launch Roadmap", "Fulfillment Structure", "Launch Preparation", "Launch Model"],
   queries=["client launch roadmap onboarding", "fulfilment structure first 30 days", "kickoff call onboarding checklist"],
   sections=["Kickoff call", "Days 1-7", "Days 8-30", "What the client must hand over"],
   screen="onboarding", gap="Onboarding agent runs per client; no plan template on request", outbound=True,
   kw=["onboard", "onboarding", "kickoff", "kick-off", "launch roadmap", "new client starts", "welcome"],
   starters=["Build my onboarding plan for a new coaching client"], bp=["Send the welcome message within an hour of payment.", "Book the kickoff before you hang up the sales call."]),
 S(key="ads", stage="Ad strategy & creative", group="Marketing", title="Ads & creative", makes="Angles, ad copy (3+ variations), hooks, creative briefs, video scripts",
   sops=["direct_response_ad_creation", "ad_diversification", "ai_prompting_ad_scripts", "venus_fly_trap", "tested_advertising_methods"], lessons=["Direct Response Advertising", "Short-Form Content and Ad Strategy", "Messaging Relatability", "ads method"],
   queries=["direct response ad creation hook body call to action", "ad diversification angles formats", "video ad script hook"],
   sections=["Angles to test", "Ad copy", "Hooks", "Creative briefs"],
   screen="studio", gap="Studio needs a structured brief; no plain-English 'make me an ad'", kw=["ad", "ads", "creative", "hook", "angle", "ad copy", "facebook ad", "instagram ad", "ugc", "video ad"],
   starters=["Make me 3 ads for my fitness coaching offer", "Give me 10 hooks for a webinar ad"], bp=["Test angles, not tiny wording changes.", "One idea per ad; make the first line stop the scroll."]),
 S(key="copy", stage="Copywriting", group="Marketing", title="Sales copy", makes="Sales page / landing page / email copy with headline, lead, proof slots, CTA",
   sops=["copywriting_secrets", "cashvertising", "boron_letters", "breakthrough_advertising", "messaging_mastery", "email_matrix"], lessons=["Messaging", "Funnel review & messaging", "Framing window"],
   queries=["headline lead copywriting", "sales page structure call to action", "email sequence copy"],
   sections=["Headline options", "Lead", "Body", "Call to action"],
   screen="reviewer", gap="Reviewer critiques copy; it doesn't write it", kw=["copy", "sales page", "landing page copy", "headline", "email", "emails", "newsletter", "write the copy", "copywriting"],
   starters=["Write the sales page copy for my offer", "Write a 5-email sequence for webinar no-shows"], bp=["Write to one person.", "Every section earns the next line; cut anything that doesn't."]),
 S(key="vsl", stage="VSL", group="Marketing", title="VSL script", makes="Full VSL script: hook, story, mechanism, offer, CTA, with timings",
   sops=["mastering_vsls"], lessons=["Sales Videos", "Content pieces that aid the sales process"],
   queries=["vsl structure hook story offer", "video sales letter script"],
   sections=["Hook (0:00-0:30)", "Problem and story", "Mechanism", "Offer and next step"],
   screen="reviewer", gap="VSL only reviewed, never written", kw=["vsl", "video sales letter", "sales video"],
   starters=["Write my VSL script"], bp=["Say who it's for in the first ten seconds.", "Keep one call to action."]),
 S(key="webinar", stage="Webinar", group="Marketing", title="Webinar plan & script", makes="Webinar outline, slide-by-slide script, pitch, registration + show-up plan",
   sops=["mastering_webinars", "show_rate_sales_guide", "confirmation_page"], lessons=["Webinar", "webinar", "Launch Preparation"],
   queries=["webinar structure pitch slides", "cold and warm webinar best practices", "webinar show up rate reminders"],
   sections=["Title and promise", "Slide outline", "The pitch", "Show-up plan"],
   screen="webinar", gap="Webinar chain exists; not reachable from plain English", kw=["webinar", "masterclass", "live event", "workshop", "training session", "slides"],
   starters=["Plan my webinar for a fitness coaching offer", "Write the pitch section of my webinar"], bp=["Rehearse the pitch out loud twice.", "Send reminders the day before, the hour before and at start."]),
 S(key="funnel", stage="Funnel & landing pages", group="Marketing", title="Funnel map", makes="Funnel map step by step, page-by-page copy outline, automations, numbers to watch",
   sops=["book_funnel", "challenge_funnel", "confirmation_page", "venus_fly_trap"], lessons=["Funnel", "funnel", "Framing window", "Launch Model Funnel Flow", "Base44"],
   queries=["funnel flow landing page confirmation page", "book a call funnel steps", "challenge funnel structure"],
   sections=["Funnel map", "Page by page", "Automations", "Numbers to watch"],
   screen="builder", gap="Builder makes one page; no funnel map", kw=["funnel", "landing page", "opt-in", "optin", "confirmation page", "thank you page", "lead magnet", "build the funnel"],
   starters=["Build my funnel for a £3k coaching offer", "Map a book-a-call funnel"], bp=["One page, one job.", "Track the drop-off between every step."]),
 S(key="media_buying", stage="Media buying & scaling", group="Marketing", title="Media buying plan", makes="Campaign structure, budgets, KPIs, kill/scale rules + a PRACTICE campaign build (paused, practice account)",
   sops=["thunderdome", "if_this_then_that", "ad_scaling", "hammer_them", "forester", "venus_fly_trap"], lessons=["Pixel conditioning", "Hammer Them", "Ads/Funnels Aren't Working", "Cold traffic", "Vertical Scaling"],
   queries=["thunder dome testing ABO one ad per ad set", "if this then that kill scale rules CTR cost per call", "ad scaling budget increase 20% duplicate", "retargeting frequency hammer them"],
   sections=["Campaign structure", "Budgets", "KPIs and benchmarks", "Kill and scale rules", "Retargeting"],
   screen="ads", gap="Ads Ops diagnoses an account; no plan from a request", kw=["media buying", "media buy", "campaign", "budget", "scale", "scaling", "ad spend", "meta ads", "facebook ads", "retarget", "testing structure", "cbo", "abo", "kill", "ad account", "cpl", "cpa", "roas"],
   starters=["Do the media buying for my offer with a £50/day budget", "When do I kill or scale an ad?"], bp=["Change one variable at a time.", "Let a test spend enough to judge before you touch it."]),
 S(key="kpis", stage="Tracking & KPIs", group="Run the numbers", title="KPI dashboard & tracking", makes="KPI tree, daily/weekly scorecard, targets, financial model",
   sops=["if_this_then_that"], lessons=["Dashboard", "Financial Model", "Sales Operations & Forcasting", "Revenue Operations", "Wealth Math"],
   queries=["client acquisition dashboard tracking metrics", "financial model numbers cost per call close rate", "sales forecasting"],
   sections=["The numbers that matter", "Daily scorecard", "Weekly review", "Financial model"],
   screen="home", gap="Dashboard shows numbers; no tracking plan", kw=["kpi", "kpis", "track", "tracking", "metrics", "dashboard", "numbers", "financial model", "forecast", "scorecard"],
   starters=["Set up my KPI tracking", "Build my financial model for a £3k offer"], bp=["Track leading numbers daily, money weekly.", "One sheet, same time every day."]),
 S(key="optimise", stage="Optimisation & bottlenecks", group="Run the numbers", title="Bottleneck & optimisation plan", makes="The one bottleneck, the fix, the test, what to ignore",
   sops=["if_this_then_that", "emergency_revenue"], lessons=["Bottleneck", "Decision Making Framework", "Aren't Working", "Becoming EXTREMELY productive"],
   queries=["bottleneck analysis find the constraint", "what to do when ads funnels aren't working", "decision making framework scale"],
   sections=["The bottleneck", "Why", "The fix this week", "What to ignore"],
   screen="diagnostic", gap="Diagnostic is a form; no free-text 'why isn't this working'", kw=["bottleneck", "optimi", "not working", "isn't working", "aren't working", "stuck", "improve", "fix my", "low show", "no sales", "conversion"],
   starters=["My ads get clicks but no calls. What's the bottleneck?", "Optimise my funnel"], bp=["Fix the step with the biggest drop first.", "Run one fix for a full week before judging it."]),
 S(key="fulfilment", stage="Fulfilment", group="Deliver", title="Fulfilment system", makes="Delivery workflow, roles, weekly cadence, checklist",
   sops=["hiring_a_players"], lessons=["Fulfillment Structure", "Client Launch Roadmap", "Revenue Operations and Execution"],
   queries=["fulfilment structure delivery", "client delivery weekly cadence", "operations execution"],
   sections=["Delivery workflow", "Who does what", "Weekly cadence", "Quality checks"],
   screen="fulfilment", gap="Fulfilment agent tracks clients; no system design", kw=["fulfil", "fulfill", "delivery", "deliver the service", "operations", "sop for my team", "workflow"],
   starters=["Design my fulfilment system for 10 clients"], bp=["Write the SOP the second time you do a task.", "One owner per client."]),
 S(key="client_plan", stage="Fulfilment", group="Deliver", title="Client delivery plan", makes="One client's delivery plan: 90-day milestones, this week's next actions with owners, the bottleneck to watch, check-in cadence",
   sops=["hiring_a_players", "confirmation_page"], lessons=["Client Launch Roadmap", "Fulfillment Structure", "Revenue Operations and Execution", "Launch Model"],
   queries=["client launch roadmap milestones", "fulfilment structure delivery weekly cadence", "client reporting communication retention", "find the bottleneck funnel metrics"],
   sections=["Where this client is now", "The goal and the numbers that get there", "Milestones: weeks 1-12", "Next 7 days: actions and owners", "The bottleneck to watch", "Check-ins and reporting"],
   screen="fulfilment", gap="Fulfilment pack had no milestone plan per client", kw=["delivery plan", "client delivery plan", "client plan", "milestones for my client"],
   starters=["Build the delivery plan for my client"], bp=["One owner per client, one bottleneck at a time.", "Every milestone has a date and a number."]),
 S(key="report", stage="Reporting", group="Deliver", title="Client report", makes="Weekly client report: results, what we did, next week, asks (draft to the approval queue)",
   sops=["if_this_then_that"], lessons=["Client retention", "Dashboard", "Revenue Operations"],
   queries=["client reporting weekly results", "client retention communication", "dashboard tracking"],
   sections=["This week in numbers", "What we did", "What's next", "What we need from you"],
   screen="fulfilment", gap="Reports only from the fulfilment agent", outbound=True, kw=["report", "client update", "weekly update", "recap", "results email"],
   starters=["Write this week's client report"], bp=["Lead with the number they care about.", "Same day every week."]),
 S(key="retention", stage="Retention & upsell", group="Deliver", title="Retention & upsell plan", makes="Retention touchpoints, upsell/ascension offer, renewal script, win-back emails",
   sops=["email_matrix", "emergency_revenue"], lessons=["Client retention", "Retention", "Upsell", "Vertical Scaling", "Premium Deals"],
   queries=["client retention strategies", "upsell ascension offer", "renewal win back"],
   sections=["Retention touchpoints", "Upsell offer", "Renewal conversation", "Win-back"],
   screen="accountability", gap="No retention or upsell planner", outbound=True, kw=["retention", "retain", "upsell", "churn", "renewal", "renew", "ascension", "lifetime value", "ltv", "win back"],
   starters=["Build my retention and upsell plan"], bp=["Ask for the renewal before the last month.", "Upsell the next problem they'll hit, not more of the same."]),
 S(key="hiring", stage="Team & hiring", group="Run the numbers", title="Hiring & team plan", makes="Org chart, role scorecards, hiring process, training plan",
   sops=["hiring_a_players"], lessons=["Recruit Sales People", "Sales Team Structures", "Train Your Team", "Fire Sales People", "Full Time Closers", "Fat cat closer"],
   queries=["hiring a players process", "sales team structure setters closers", "train your team"],
   sections=["Who to hire first", "Role scorecard", "Hiring process", "Training and management"],
   screen="team", gap="No hiring planner", kw=["hire", "hiring", "recruit", "team", "closer", "setter", "va", "assistant", "staff", "employee"],
   starters=["Who should I hire first and how?", "Build my sales team structure"], bp=["Hire for the bottleneck, not the org chart.", "Paid trial task before any offer."]),
 S(key="content", stage="Content & personal brand", group="Marketing", title="Content plan", makes="Content pillars, 2-week posting plan, short-form scripts",
   sops=["social_media_content", "forester"], lessons=["Short-Form Content", "personal brand", "Content pieces", "content systems"],
   queries=["social media content strategy", "short form content scripts", "personal brand"],
   sections=["Content pillars", "Two-week plan", "Scripts"],
   screen="studio", gap="No content planner", kw=["content", "post", "posts", "instagram", "tiktok", "youtube", "reels", "personal brand", "organic"],
   starters=["Plan 2 weeks of content for my brand"], bp=["Post what your buyer is searching for.", "Every post ends with one next step."]),
]
BY = {s["key"]: s for s in SKILLS}
CYCLE = ["icp", "offer", "outreach", "sales_call", "onboarding", "ads", "copy", "vsl", "webinar", "funnel", "media_buying", "kpis", "optimise", "fulfilment", "client_plan", "report", "retention", "hiring", "content"]
# t972u (scenario hunt): "everything" orders the whole cycle only after a build verb ("build everything", "do everything for my launch",
# "Build everything for my client Acme"), never after approve / delete / explain / show / list / cancel and other non-build verbs.
_BUILD_EVERY = re.compile(r"\b(?:build|make|create|do|set ?up|launch|run|write|plan|handle|sort out|put together|give me|need)\b[^.?!\n]{0,30}\beverything\b|\beverything\s+(?:for|i need|to (?:launch|start|grow|sell|get))\b", re.I)
_NOT_BUILD_EVERY = re.compile(r"\b(?:approve[sd]?|delete|remove|erase|wipe|cancel|clear|undo|explain|show|list|tell|what|how|why|summari[sz]e|review|check|stop|pause|resume|read|forget|see|reset|refund)\b[^.?!\n]{0,20}\beverything\b", re.I)
EVERYTHING = re.compile(r"\b(everything|whole (?:thing|cycle|business|system)|full (?:plan|cycle|growth plan)|launch (?:my|the) (?:offer|business)|from scratch|end to end|do it all)\b", re.I)

SCHEMA = """CREATE TABLE IF NOT EXISTS deliverables(id INTEGER PRIMARY KEY AUTOINCREMENT, owner TEXT, skill TEXT, title TEXT, request TEXT,
 markdown TEXT, sources TEXT, meta TEXT, run_id INTEGER, created REAL, demo INTEGER DEFAULT 0)"""
def init(): db.x(SCHEMA)

def capabilities():
    return [{k: s.get(k) for k in ("key", "stage", "group", "title", "makes", "starters", "screen")} | {"outbound": bool(s.get("outbound"))} for s in (BY[k] for k in CYCLE)]

# ---------------- router ----------------
_REPORT_TERM = re.compile(r"\b(?:reports?|recaps?|client updates?|results? e-?mails?)\b", re.I)
_REPORT_SCOPE = re.compile(r"\b(?:weeks?|months?|weekly|monthly|daily|clients?['’]? results?|numbers?|kpis?|metrics?|performance)\b", re.I)
_COPY_BRIEF = re.compile(
    r"\b(?:pitch(?:es)?|paragraphs?|bullets?|benefits?|vsls?|hooks?|e-?mails?|scripts?|templates?|examples?)\b", re.I)


def report_copy(text):
    """A recap inside a writing brief does not request an account report."""
    text = text or ""
    return bool(_REPORT_TERM.search(text) and _COPY_BRIEF.search(text) and not _REPORT_SCOPE.search(text))


def route_rules(text):
    if report_copy(text): return ["copy"], "rules"
    t = " " + re.sub(r"\s+", " ", (text or "").lower()) + " "
    em = EVERYTHING.search(t)
    if em and em.group(1).lower() == "from scratch":   # fix3: "write a sales script from scratch" (or the scratch-mode suffix) asks for THAT asset, not the whole cycle
        ks, how = route_rules(t.replace(em.group(0), " "))
        if ks: return ks, how
    if em and em.group(1).lower() == "everything" and (not _BUILD_EVERY.search(t) or _NOT_BUILD_EVERY.search(t)):
        em = None   # t972u: a bare "everything" is not a whole-cycle build order ("approve everything", "explain everything you can do", "delete everything")
        t = t.replace(" everything ", " ")
    if em: return ["icp", "offer", "outreach", "ads", "funnel", "media_buying"], "everything"
    t = re.sub(r"\b(?:for|on|about|with|from) (?:my|this|the|our|a|an|his|her|their) (?:[\w£$'-]+ ){0,3}(?:offer|business|brand|agency|clients?|programme|program|product|service|niche|coaching)\b", " ", t)
    sc = {}
    for s in SKILLS:
        for k in s["kw"]:
            if re.search(r"(?<![a-z])" + re.escape(k) + (r"" if k.endswith(("optimi", "fulfil", "fulfill", "onboard", "retain")) else r"(?![a-z])"), t):
                sc[s["key"]] = sc.get(s["key"], 0) + (2 if " " in k else 1)
    if re.search(r"bottleneck|not working|isn'?t working|aren'?t working|no (?:calls|sales|leads|bookings)|optimi[sz]e|why (?:is|are|isn)|stuck", t): sc["optimise"] = sc.get("optimise", 0) + 3
    if re.search(r"[£$€]\s?\d+\s*(?:/|a|per)\s*day|\b(?:meta|facebook|ad|ads) test\b|\bdaily budget\b|\btest budget\b", t): sc["media_buying"] = sc.get("media_buying", 0) + 3
    # "build my webinar funnel for objection handling": the thing being BUILT wins over the topic words after it
    bm = re.search(r"\b(?:build|make|create|set up|put together)\b (?:me |us |my |our |a |an |the |new |full |whole )*(webinar|masterclass|workshop|vsl|video sales letter|funnel|landing page|opt-?in page)\b", t)
    if bm and not re.search(r"\band\b|,|\bplus\b|\bthen (?:write|make|build|create|do)\b", t):
        w = bm.group(1)
        k = "webinar" if w in ("webinar", "masterclass", "workshop") else "vsl" if w in ("vsl", "video sales letter") else "funnel"
        sc[k] = sc.get(k, 0) + 4
    if not sc: return [], "none"
    # disambiguate the loosest keywords
    if "media_buying" in sc and "ads" in sc and not re.search(r"media|campaign|budget|scal|spend|structure|kill", t): sc.pop("media_buying")
    if re.match(r"(?:my|our|we|i)\b",t) and not re.search(r"\b(?:build|plan|design|create|make|draft|test|launch|set up)\b",t):
        sc.pop("media_buying",None)
    if "ads" in sc and "media_buying" in sc and sc["media_buying"] >= 2 and not re.search(r"\b(ad copy|creative|hook|angle|write|make me (?:an|some|\d+) ads?)\b", t): sc.pop("ads")
    if "hiring" in sc and "sales_call" in sc and not re.search(r"hire|hiring|recruit|team", t): sc.pop("hiring")
    if "copy" in sc and len(sc) > 1 and not re.search(r"copy|headline|sales page|email", t): sc.pop("copy")
    if "outreach" in sc and sc["outreach"] == 1 and len(sc) > 1 and re.search(r"\bleads?\b", t) and not re.search(r"find|outreach|prospect|dm|cold", t): sc.pop("outreach")
    if "onboarding" in sc and "outreach" in sc and not re.search(r"find|prospect|cold|outreach|\bdms?\b|pitch", t): sc.pop("outreach")
    best = sorted(sc, key=lambda k: (-sc[k], CYCLE.index(k)))
    top = sc[best[0]]
    keep = [k for k in best if sc[k] >= max(1, top - 1)][:3]
    # " and " joins explicit multi-asks ("write the ads and build the funnel"); otherwise one skill
    if not re.search(r"\band\b|,|\bplus\b|\bthen\b", t): keep = keep[:1]
    return sorted(keep, key=CYCLE.index), "rules"

def route_ai(text):
    menu = "\n".join(f"{s['key']}: {s['title']} ({s['makes']})" for s in SKILLS)
    out, _ = llm.chat("Route a growth-operator request to the skills that fulfil it. JSON {\"skills\":[keys in order, max 3]}. Use only these keys:\n" + menu,
                      text[:800], json_mode=True, max_tokens=80, temperature=0)
    ks = [k for k in (out.get("skills") or []) if k in BY][:3]
    return ks

def route(text):
    ks, how = route_rules(text)
    if ks: return ks, how
    if llm.available() or llm._proxied():
        try:
            ks = route_ai(text)
            if ks: return ks, "ai"
        except llm.LLMError: pass
    return ["optimise"] if re.search(r"\?|how|why|what", text or "", re.I) else ["offer"], "default"

# ---------------- grounding ----------------
_LESSON_IDS = {}
def _lesson_ids(frags):
    if tenancy.is_client(): return set()
    key = tuple(frags)
    if key in _LESSON_IDS: return _LESSON_IDS[key]
    from . import layers
    ix = index.get_index(); ids = set()
    lf = [f.lower() for f in frags]
    from types import SimpleNamespace as _NS
    cols = zip(index.column(ix, "kind"), index.column(ix, "doc_id"), index.column(ix, "corpus"), index.column(ix, "licence_status"), index.column(ix, "title"))
    for kd, did, corp, lic, title in cols:   # scale1: column scan, no Chunk objects
        if kd == "transcript" and did not in ids and any(f in (title or "").lower() for f in lf) and layers.layer_of(_NS(corpus=corp, licence_status=lic)) != "enrichment": ids.add(did)
    _LESSON_IDS[key] = ids; return ids

def ground(skill, request, ctx_line, k=8):
    from . import layers, kb_sources
    qs = [request[:300]] + skill["queries"] + ([ctx_line[:200]] if ctx_line else [])
    pref = set() if tenancy.is_client() else {f"sop:{x}" for x in skill["sops"]} | _lesson_ids(skill["lessons"])
    res = tools.search(qs, k=k, doc_ids=pref, per_doc=2) if pref else []
    if len(res) < k:
        # builders may draw on the paid ads library (t230u item 2) but never on the public top-names layers; programme passages rank first
        extra = [r for r in tools.search(qs[:2], k=k * 2, per_doc=2) if (layers.layer_of(r["chunk"]) != "enrichment" or getattr(r["chunk"], "corpus", "") in kb_sources.LIBRARY_CORPORA)
                 and r["chunk"].id not in {x["chunk"].id for x in res}]
        extra.sort(key=lambda r: 1 if getattr(r["chunk"], "corpus", "") in kb_sources.LIBRARY_CORPORA else 0)
        res += extra[: k - len(res)]
    res, _excl = guardrails.screen_results(res) if hasattr(guardrails, "screen_results") else (res, [])
    return tools.evidence_from(res, query=qs)

def _profile_guarantee(subject):
    """True only when the business itself states a guarantee/refund in its profile; then ads may repeat it (same rule as the rendered ads)."""
    try:
        from . import workers
        return bool(AD_GUAR.search(json.dumps(workers.get_profile(subject)["data"], default=str)))
    except Exception: return False

def _profile_text(subject):
    """The business profile as one string (what the member has told us), for 'did they say this themselves' checks."""
    try:
        from . import workers
        return json.dumps(workers.get_profile(subject)["data"], default=str)
    except Exception: return ""

def _context(subject, *, profile=None):
    from . import member_context as _mc   # P9 #13: the one member-context contract (profile + standing rules)
    if _mc.offer_scope.CURRENT.get() or _mc.build_brief():
        return _mc.get(subject, "chat")["block"]
    if _mc.FOR_CLIENT.get():   # P9 #15: building for one of the member's clients: the CLIENT's facts, the member only as the provider
        try:
            from .roles.core import explicit_brief
            if explicit_brief(_mc.current_message()):
                return "Use this request only, including its offer, audience, duration and pricing: " + _mc.current_message()[:3000]
            cx = _mc.get(subject, "chat")
            return (f"BUILDING FOR THE MEMBER'S CLIENT {cx['client']['name']} (the member runs this for them as a service; write as and for the client, "
                    f"never mention the member's own offer, audience or results): " + cx["block"].replace("\n", "; "))[:3000]
        except LookupError: raise LookupError("The selected client is no longer available.") from None
    d = profile if profile is not None else _mc.profile(subject, settings_fallback=False)
    prompt = _mc.current_message()
    if _mc.offer_scope.unrelated(prompt):
        return ""
    if _mc.offer_scope.specific(prompt):
        from . import agent_assistants
        assistant = agent_assistants.brief(agent_assistants.ACTIVE.get())
        limits = " | ".join(_mc.limits(subject, 6))
        return "\n".join(filter(None, [assistant, limits, "Use the audience and offer in this request only: " + prompt[:3000]]))
    keys = ("business_name", "niche", "offer", "price", "tone", "mechanism", "avatar", "result", "pain", "timeframe_days", "channels", "funnel", "ad_spend", "close_rate", "show_rate", "goal_90d", "bottleneck", "proof", "brand_style", "links", "assets", "website")
    bits = [f"{k.replace('_', ' ')}: {(_mc.price_text(d, '') or str(d[k])) if k == 'price' else str(d[k])[:400]}" for k in keys if d.get(k) not in (None, "")]
    try:   # C-11: a price typed in this message wins over the profile's
        from . import turn_facts as _tf
        _tl = _tf.prompt_line(_mc.current_message())
        if _tl: bits.insert(0, _tl)
    except Exception: pass
    _cur = _mc.offer_currency(d)   # P1-3: one currency per offer (this message's symbol, else the profile's); never converted
    if _cur: bits.append(_mc.currency_rule(_cur).replace("CURRENCY: ", "currency rule: "))
    if str(d.get("voice_samples") or "").strip():   # ux1: their own words, so copy sounds like them (style only)
        bits.append(f"how they write (match this style, don't copy it): {str(d['voice_samples'])[:600]}")
    try:   # fix4: members fill 'Get started > Your business' (settings), not the Profile page; builds used to get NO business at all
        from . import settings as _st
        b = _st.get("business", {}) or {}
        have = {k.split(":")[0] for k in bits}
        for k, lab in (("name", "business name"), ("offer", "offer"), ("icp", "ideal client"), ("price", "price"), ("audience", "channels"), ("goal", "goal")):
            v = str(b.get(k) or "").strip()
            if v and lab not in have and not (lab == "business name" and "business name" in have): bits.append(f"{lab}: {v[:300]}")
    except Exception: pass
    try:
        from . import agent_memory, memory_facts   # item 15: the member's own facts, only where they fit this job, and a client's only when this message names them
        _ask = _mc.current_message() or ""; mem = agent_memory.context(subject, 500)
        if mem and not agent_memory.scoped(mem, _ask): mem = ""
        _cl = memory_facts.block(subject, _ask)
        if _cl: mem = (mem + "; " if mem else "") + _cl
    except Exception: mem = ""
    try:   # Package 20: the member's own standing opt-outs / limits, always (not relevance-gated), bounded
        _rs = [t[:160] for t in _mc.limits(subject, 6)]
        if _rs: mem = (mem + "; " if mem else "") + "their standing rules (never break these; never suggest anything they rule out): " + " | ".join(_rs)
    except Exception: pass
    try:   # upgrade round D: how this member wants things written ("no emojis", "keep it short"), always in, never cut off by the memory budget
        from . import member_style as _ms
        _sl = _ms.line(subject)
        if _sl: mem = (mem + "; " if mem else "") + _sl
    except Exception: pass
    try:   # fix5i: the cost-per-client worked out in chat is the one number every later piece uses (no re-derived £332 vs £300)
        from . import advice_math as _am
        _fm = _am._recall(subject, "funnel_math")
        if _fm and _fm.get("text"): mem = (mem + "; " if mem else "") + f"their worked funnel maths (use these exact figures, don't recompute): {str(_fm['text'])[:300]}"
    except Exception: pass
    try:
        from . import agent_assistants
        role = agent_assistants.brief(agent_assistants.ACTIVE.get())
    except Exception: role = ""
    rule = ("write for exactly this business: use its real offer, client and place names, no invented statistics, counts ('thousands of adults in your town') or patient/customer stories (omit unverified proof); never placeholders in square brackets (such as Your Offer, ICP or specific outcome) (omit missing names and links)"
            # F-146: the message outranks the saved profile ('hooks for a fitness coaching ad' got hooks for the profile's NHS nurses)
            "; BUT if the request itself names a different niche, offer, audience or business, write for the one in the request (this saved profile is "
            "background only) and at most add one closing line offering the same for their own business") if bits else ""
    return ("; ".join(bits)[:2400] + (f"; {rule}" if rule else "") + (f"; also remember (told to the assistant):\n{mem}" if mem else "") + (f"; right now you are {role}" if role else "")).strip("; ")

# ---------------- writing ----------------
VOICE = ("VOICE: coach a growth operator the way the programme does: direct, plain-spoken, numbers first, short punchy lines, tell them exactly "
         "what to do and in what order, call out the mistake before they make it. Use the programme's own words and frameworks where the sources give them "
         "(name SOPs/frameworks like Thunder Dome or If-This-Then-That only when they appear in the sources). You are MBang AI, an AI assistant "
         "working from the programme's method, not MBang or any named person (addendum s.1): first person as the assistant, confident where the "
         "method supports it, plain about what is uncertain, never speaking for him; never invent his personal stories, clients or results. "
         "PERSONALISE: when THEIR BUSINESS gives a business name, niche, offer, price or tone, write for exactly that business and match that tone "
         "(keep the structure: claim, reason, example, then the move). "
         "SCOPE: write only about THEIR offer and THEIR buyer. Their profile history, other industries, past jobs or past clients are background only: "
         "never turn them into analogies, comparisons or proof (no 'like a dentist does with check-ups') and never mention them at all (other industries, other customer types, past clients); no forced metaphors; plain, literal language."
         " Never write that the member works with, has helped or has audited other businesses, or that they started where the reader is (no 'gym owners we work with went from X to Y', no 'an audit I did on similar gyms', no 'that's where we started'): leave a [real client result] slot only where proof is truly needed.")


# Per-deliverable quality bar (agent6 output audit): what a demanding growth operator would reject.
MUST = {
    "sales_call": "SALES CALL: Write 6-8 REAL discovery questions as plain numbered questions, specific to this offer and this buyer; never put a [bracket], placeholder or proof marker in place of a question, and keep the numbering unbroken. Use at most TWO [PROOF: ...] markers in the whole script (only where a real client result truly belongs); otherwise write plain spoken lines. Objection replies are plain lines with no marker.",
    "vsl": "VSL: the FIRST section is the hook (heading like 'Hook (0:00-0:30)') and its body opens on the exact spoken words, no lead-in. Keep the summary to one line of notes for the operator (it is shown after the script). No coaching preamble or note to the operator inside the script. "
           "Write for the ear: short spoken lines, stage directions in [brackets], a timing on every section, ONE call to action.",
    "webinar": "WEBINAR: give the slide-by-slide script with the exact words, what the offer includes and the close. Every slide has a purpose line. "
               "Describe ONLY the offer parts THEIR BUSINESS / the request gives. Never invent a programme length (weeks, months), what is included "
               "(calls, coaching cadence, templates, scripts, checklists, community, bonuses) or how many places there are; if they gave none, name the offer and invite the next step. "
               "B3: use ONLY facts in THEIR BUSINESS / the request. Never write a first-person backstory or origin story (no 'how I got here', 'it left me', "
               "'my low point'): write [your real origin story]. Never write client results, testimonials, anecdotes or crowd claims ('one dad hit…', "
               "'most dads say…', 'pays for itself'): write [a real client result]. No £/$ value for any bonus or total value stack, no guarantee or refund, "
               "no deadline, cart close or 'only N spots' unless THEIR BUSINESS gives it: write [real bonus value or remove], [your actual guarantee terms], "
               "[your real deadline]. Stage directions go in (parentheses), never in [brackets].",
    "ads": "ADS: at least 3 distinct angles, each NAMED, each with 3 hook variations, primary text, headline and CTA. The first line of each hook works with the sound off.",
    "optimise": "BOTTLENECK: only use numbers the operator actually gave (saved info, uploads, connected data). If a stage's number is missing, say exactly "
                "which number you need and label any other figure as an estimate. Name stages precisely: page to booked call = booking rate; booked to "
                "attended = show rate; attended to won = close rate. Pick ONE bottleneck, give the fix, the test (what you change, for how long, what number "
                "proves it worked) and what to ignore. Choose it the method's way: the metric easiest to double with the biggest downstream effect "
                "(earlier stages compound; CPM alone is never the bottleneck), leave strong stages alone, and put a weekly cost on not fixing it.",
    "funnel": "FUNNEL: walk each stage in order with its conversion number (or [number needed]) and the single biggest leak, then the ONE fix for that leak first (fastest known fix, fixed fully before the next).",
    "outreach": "OUTREACH: every DM under 60 words, one question per message, a first line based only on the supplied details, and 3 follow-ups spaced by day, each adding value (a relevant asset, idea or proof), never 'just checking in'. "
                "Never promise a result, an income figure or a timeframe the request does not give (no '$X in N days'): say who it is for and ask one question. The member's own revenue goal is private, never a promise to a prospect.",
    "report": "REPORT: lead with the 3 numbers that moved and why, then the one bottleneck, then this week's move. Missing numbers are shown as [number needed], never guessed.",
}


from . import display_request as _dreq, clean_text as _ct


def clean_request(text: str) -> str:
    """The user's own words, without the internal guidance blocks the agent adds (locked names, guard rules, earlier-chat facts)."""
    t = re.sub(r"LOCKED NAMES FROM THE OFFER.*?(?:\n\n|$)", "", text or "", flags=re.S)
    t = re.split(r"\s*(?:Strict rules:|Earlier in this chat|Apply this ONLY to the|Apply this to the ad the member|\\?\(Write this for my high-ticket business|SAVED BUSINESS INFO|\[Attached )", t)[0]
    t = re.sub(r"\s+", " ", t).strip()
    return t or "Build"


def _prompt(skill, extra):
    secs = "; ".join(skill["sections"])
    return (tools.persona("coach") + "\n\n" + VOICE + "\n\n"
            f"TASK: produce a finished, usable deliverable: {skill['title']} ({skill['makes']}). Sections, in order: {secs}. "
            "Make it concrete and ready to use (real lines of copy, real scripts, real structure), not advice about advice. "
            "GROUNDING: anything taken from the SOURCES gets its [S#] at the end of the line. Anything the sources do not cover goes ONLY in "
            "\"best_practice\", which is general best practice: never attribute it to the lessons, the programme, 'he' or MBang, and no [S#] there. "
            "Never invent results, testimonials, income claims, guarantees of outcome, client names or statistics; figures in the sources are the "
            "speaker's illustrations, so label them that way if used. Omit missing details in finished copy "
            "instead of made-up proof. A personal story the member has NOT told you is never invented: write [your story here: …] with a one-line prompt for what to put there. No fake scarcity or false urgency (no 'spots are limited', 'only N left', countdowns, 'last chance', 'doors close') unless the user stated a real "
            "cap or deadline; omit any missing details. "
            "Never say software already does something (automatic tracking, a live dashboard, an integration, automated payouts) unless the user said they have it: "
            "name the setup step instead, e.g. 'track it with [your affiliate or referral tool]'. British spelling. "
            f"TODAY is {_today()}: any date you give is on or after today, counted from today. " + (MUST.get(skill["key"], "") + " ") + extra +
            "\nReturn JSON: {\"title\": short title, \"summary\": \"2-3 sentence plain-English summary in the coaching voice\", "
            "\"sections\": [{\"heading\": .., \"body\": \"markdown\"}], \"best_practice\": \"markdown bullets or empty\", \"next_steps\": [3 short imperative steps]"
            + (", \"outbound\": [{\"channel\": \"email|instagram_dm|linkedin|sms\", \"to\": \"placeholder recipient e.g. [prospect first name]\", \"subject\": .., \"body\": ..}] (max 3, these become DRAFTS for approval)" if skill.get("outbound") else "")
            + (", \"campaign\": {\"name\": .., \"objective\": \"LEADS|SALES|TRAFFIC\", \"adsets\": [{\"name\": .., \"daily_budget\": number, \"audience\": ..}], \"ads\": [{\"name\": .., \"headline\": .., \"primary_text\": ..}]}" if skill["key"] == "media_buying" else "")
            + "}")

def _extra(skill, request):
    if skill["key"] == "offer":
        from .export_clean import bonus_count
        n = bonus_count(request)
        if n:
            return (f"Include a ## Bonuses section with exactly {n} numbered practical resources tailored to this audience. "
                    "Propose checklists or exercises they can use immediately. Never promise access to unconfirmed services. "
                    + _extra_base(skill, request))
    if skill["key"] == "client_plan":
        n = plan_numbers(request)
        nums = ("COMPUTED NUMBERS (use only these; per month unless marked): " + "; ".join(f"{k.lower()} {x} per month (~{x / WEEKS_PER_MONTH:.0f} per week)" for k, x in n["rows"])
                + ". Milestones are a share of these, e.g. 'Week 4: 25% of the monthly numbers (~148 leads, ~2 new clients)'. Rates are written as %, e.g. 60%. ") if n else ""
        return nums + _extra_base(skill, request)
    return _extra_base(skill, request)
def _extra_base(skill, request):
    if skill["key"] == "media_buying":
        return ("Media buying: give the testing campaign structure, daily budgets (use the budget in the request if given, otherwise say 'set your test budget' and "
                "show the split), the KPI targets, explicit kill and scale rules as IF/THEN lines, and the retargeting layer. The campaign object is for a PRACTICE "
                "build on a mock account. ")
    if skill["key"] == "ads": return ("Ads: at least 3 angles and 3 complete ads (hook, body, CTA), plus a creative brief per ad (format, visual; first 3 seconds for video only). "
                                      "The CTA button is a standard Meta button that matches the text's ask (book a call -> Book Now, DM -> Send Message). "
                                      "No promised outcomes ('real results', 'results that last', 'drop the weight', 'get fit in 12 weeks') and no before/after or "
                                      "body-transformation visuals (ad platforms reject them): show the routine and the person's day, not a result. ")
    if skill["key"] in ("vsl", "webinar"): return "Scripts: write the actual spoken lines, with timings. "
    if skill["key"] == "client_plan":
        return ("Client plan: use ONLY the client facts in the request. Where the current state is unknown (team size, channels, leads, conversion), "
                "write a placeholder like [current leads per week]; never invent the client's background. Every target figure is labelled an assumption. "
                "The numbers section is computed by the app: in milestones use those per-month figures or a share of them (e.g. 'half the monthly leads'), "
                "always say per month or per week, never mix the two in one line, and never state an LTV or average client value (write [average client value]). ")
    if skill["key"] in ("onboarding", "fulfilment", "fulfillment"):
        return ("Onboarding: use ONLY the client facts in the request. If no client name is given write [client name]; never invent a name, age, family, "
                "job, weight, goal number or any personal detail. Never state a booked meeting, day, date or time, and never name who runs a call: write "
                "'Book the kickoff for [day and time you agree]'. No promised results or speed ('results fast', 'drop 2 stone'). ")
    if skill["key"] == "outreach": return "Outreach: openers must be short, personal, no pitch-slap, no fake familiarity, no income claims; follow-ups 2-3 lines. "
    if skill["key"] in ("icp", "offer"):   # Packages 04/05: CPO structure, unknown-not-invented, approved vs proposed price, VSL/USP constraints
        from . import positioning
        return positioning.guidance(skill["key"])
    return ""

INCOME = re.compile(r"\b(?:make|making|made|earn|earning)\s+(?:you\s+)?[$£€]\s?\d|\b(?:\d+|six|seven)[\s-]?figures?\b|\bfrom\s+[$£€]\s?\d[\d,.]*k?\s+to\s+[$£€]\s?\d|\b(?:went|grew|scaled|took|got)\b[^.\n]{0,40}\bto\s+[$£€]\s?\d[\d,.]*k?\s*(?:/|per|a|an)\s*(?:month|mo|year|week)\b", re.I)   # guardrails "income claim" (incl. before/after revenue jumps)
LASTCH = re.compile(r"\blast\s+chance\b", re.I)
URGE = re.compile(r"[ \t]*[–—-]?[ \t]*(?:\b(?:with|just|only)\s+)?(?:\b\d+\s+)?(?:(?:spots?|seats?|places?|space)\s+(?:are|is)\s+(?:limited|filling(?:\s+up)?(?:\s+fast)?|running out)|only\s+\d+\s+(?:spots?|seats?|places?)(?:\s+left)?|limited\s+(?:spots?|seats?|places?|time|availability|spaces?)|(?:spots?|seats?|places?)\s+(?:are\s+)?(?:limited|fill(?:ing|s)?|run(?:ning)?\s+out|go(?:ing)?\s+fast)|before\s+(?:the\s+)?(?:spots?|seats?|places?)\s+(?:fill|run|go|sell)|(?:spots?|seats?|places?)\s+left|while\s+(?:spots?|seats?|stocks?|places?)\s+last|filling\s+(?:up\s+)?fast|limited\s+(?:intake|numbers|cohort|enrol?ments?|availability)|(?:spots?|seats?|places?)\s+(?:are\s+|now\s+)?open\s+for\s+(?:the\s+)?(?:next|this|our)\s+(?:group|cohort|intake|round|batch)|(?:doors?|offer|cart)\s+closes?\s+(?:tonight|soon|forever)|ends\s+tonight)(?:[^.!\n'’\"”]|['’](?=\w))*(?:[.!](?=\s|$))?", re.I)   # fix6 t214: stops at a closing quote, so "…starts [date] – only 8 places left.' Then post it" keeps its quote and the rest
GONE = re.compile(r"\s+before\s+(?:they(?:'|’)re|they\s+are|it(?:'|’)s|it\s+is|they)\s+(?:all\s+)?(?:gone|sold\s+out|taken)\b", re.I)   # fix6: 'grab your spot before they're gone'
_EMPTYBR = re.compile(r"\[\s*(?:\]|$)", re.M)
# Audit 596 item 35 (grammar: "and the feels risky"). A sentence that TALKS ABOUT a quoted scarcity line, e.g. "the headline is vague
# and the 'only 3 spots left' feels risky", lost the quoted words to URGE and kept the empty quotes: "and the '' feels risky". A quoted
# phrase that is nothing but scarcity wording, in a sentence that carries on after it, is now named ("the scarcity line") before the
# scrub runs. The pressure wording itself still never ships, and the sentence stays whole.
_URGE_QUOTED = re.compile(r"(?:\b((?i:the|that|this|your|their|its|a|an))\s+)?"
                          r"(?:\"([^\"\n]{3,80})\"|“([^”\n]{3,80})”|‘([^’\n]{3,80})’|(?<!\w)'((?:[^'\n]|'(?=\w)){3,80})'(?!\w))(?=\s+[a-z])")
_URGE_NOUN = re.compile(r"\s+(?:line|claim|wording|phrase|bit|part|banner|message|tactic|angle|copy|language|urgency)\b", re.I)
def _name_quoted_urge(t, keep=None):
    """'... and the "only 3 spots left" feels risky' -> '... and the scarcity line feels risky'. Only a quote that is ALL scarcity wording.
    keep(text before the quote) -> truthy leaves that quote exactly as written (chat: 'drop the "Limited spots!" line' keeps its quote)."""
    if not t or not URGE.search(t): return t
    def _name(m):
        q = next(g for g in m.groups()[1:] if g is not None)
        if URGE.sub("", q).strip(" \t.,;:!?-–—"): return m.group(0)   # the quote says more than the scarcity line: left to the normal scrub
        if keep and keep(m.string[:m.start()] + (m.group(1) or "") + " "): return m.group(0)
        return f"{m.group(1) or 'the'} scarcity" + ("" if _URGE_NOUN.match(m.string, m.end()) else " line")
    return _URGE_QUOTED.sub(_name, t)
CAPACITY = re.compile(
    r"\b(?:calls?|slots?|sessions?|consult(?:ation)?s?|appointments?|bookings?|openings?|clients?|spaces?|spots?|places?|seats?|availability|capacity)\b[^.!?\n]{0,40}?\b(?:are|is|stays?|remains?)\s+(?:strictly\s+|very\s+|extremely\s+|always\s+)?limited\b"
    r"|\blimited\s+(?:number|amount|supply)\s+of\s+(?:these\s+|free\s+|strategy\s+|new\s+)*(?:calls?|slots?|clients?|spots?|sessions?|places?|seats?|people|businesses|coaches|openings?)\b"
    r"|\b(?:we|i)\s+(?:can\s+)?only\s+(?:take|take\s+on|accept|open|offer|run|do|work\s+with|onboard|have\s+(?:room|space|time)\s+for)\b[^.!?\n]{0,60}?\b(?:each|every|per|a|this)\s+(?:week|month|quarter)\b"
    r"|\bonly\s+(?:a\s+)?(?:few|handful\s+of|small\s+number\s+of|\d+)\s+(?:of\s+these\s+)?(?:calls?|slots?|clients?|sessions?|openings?|appointments?)\b"
    r"|\b(?:calendar|diary|schedule)\s+(?:fills|is\s+filling|books|gets\s+booked)\s+(?:up\s+)?(?:fast|quickly)\b", re.I)
_CAP_TAIL = re.compile(r"^(?P<a>.*?)(?:,\s*|\s+[–—-]\s+|\s+)(?:so|which\s+means)\s+(?P<b>[^.!?]+[.!?]?)\s*$", re.I | re.S)
def no_capacity_claims(text, supplied=""):
    """Live b03ed11a: a generated VSL said "These calls are limited each week". A sentence that claims limited capacity (calls, slots,
    clients per week or month) is taken out of built copy unless the member said so themselves (their request or profile). What follows
    "so ..." in the same sentence is kept ("..., so book yours now" -> "Book yours now"). Quoted (>) and placeholder lines are left alone."""
    if not text or not CAPACITY.search(text) or CAPACITY.search(supplied or "") or URGE.search(supplied or ""): return text
    out = []
    for line in text.split("\n"):
        if not CAPACITY.search(line) or line.lstrip().startswith(">"): out.append(line); continue
        lead = re.match(r"\s*(?:[-*]\s+|\d{1,2}[.)]\s+|#{1,6}\s+)?", line).group(0)
        keep = []
        for s in _sentences(line[len(lead):]):
            if not CAPACITY.search(s) or re.search(r"\[[^\]\n]*(?:limited|only)[^\]\n]*\]", s, re.I): keep.append(s); continue
            m = _CAP_TAIL.match(s)
            if m and CAPACITY.search(m.group("a")) and not CAPACITY.search(m.group("b")) and len(m.group("b").split()) >= 2:
                b = m.group("b").strip(); keep.append(b[:1].upper() + b[1:])
        if keep: out.append(lead + " ".join(keep))
        elif out and not out[-1].strip(): continue   # the whole line went: no doubled blank line
    return "\n".join(out)
def _deurge(t):
    """guardrails "scarcity pressure": reworded, never shipped. Drops only the '[ ]' a removed phrase leaves behind;
    brackets that were already empty in the text (code output 'hits []', a list opening 'x = [') stay."""
    keep = []
    def _hold(m): keep.append(m.group(0)); return f"\x00apcbr{len(keep) - 1}\x00"
    t = _name_quoted_urge(t or "")
    t = _EMPTYBR.sub(_hold, GONE.sub("", t or ""))
    t = _EMPTYBR.sub("", LASTCH.sub(lambda m: "Final reminder" if m.group(0)[0].isupper() else "final reminder", URGE.sub("", t)))
    return re.sub(r"\x00apcbr(\d+)\x00", lambda m: keep[int(m.group(1))], t) if keep else t
DECLAIM = [(re.compile(r"\b(?:that|which)(?:'s|’s|\s+has|\s+have)\s+(?:worked|helped|delivered|got results)\s+(?:for|with)\b", re.I), "built for"),
           (re.compile(r"\bproven\s+(process|system|method|framework|playbook)\b", re.I), r"simple \1"),
           (re.compile(r"\b(?:battle-|field-|time-)?(?:tested and )?proven\s+", re.I), ""), (re.compile(r"\bproven\b", re.I), "tested")]
_SIMPLE_PROVEN = re.compile(r"\b(simple|straightforward|easy|tested),?\s+(?:(?:and|but)\s+)?proven\b(?=\s+\w)", re.I)   # "a simple, proven system" is a simple system, not a simple, simple one
def _declaim(t):
    """Unverifiable track-record lines ('a process that's worked for gyms') become neutral ones. Real proof is the member's to add."""
    t = _SIMPLE_PROVEN.sub(r"\1", t or "")
    for rx, rep in DECLAIM: t = rx.sub(rep, t)
    from . import copy_repair
    return copy_repair.once(t)
_SENT = re.compile(r"(?<=[.!?])\s+(?=[A-Z\[\"'])")

def _sentences(text):
    from .quoted_text import sentences
    return sentences(text, _SENT)

PROOFLINE = re.compile(r"\b(?:has|have|'ve|’ve)\s+(?:already\s+)?(?:helped|coached|transformed|worked\s+with|changed)\s+(?:hundreds\s+of\s+|thousands\s+of\s+|many\s+|countless\s+)?(?:\w+\s+){0,3}?(?:dads|mums|men|women|clients|people|students|members|businesses|owners|coaches|like\s+you)\b"
                       r"|\b(?:dads|mums|men|women|clients|people|students|members|owners|coaches)\b[\w ,-]{0,30}?\b(?:are|is)\s+(?:already\s+)?(?:getting|seeing|hitting)\s+(?:\w+\s+){0,2}results\b", re.I)
def _deproof(t):
    """Invented social proof ('X has helped dads like you', 'dads 35-50 are getting results') is dropped sentence by sentence; real proof is the member's to add."""
    out = []
    for line in (t or "").split("\n"):
        if not PROOFLINE.search(line): out.append(line); continue
        if line.lstrip().startswith("|"):   # table row: clean each cell, keep the columns
            out.append("|".join((f" {' '.join(x for x in _sentences(c.strip()) if not PROOFLINE.search(x))} " if c.strip() else c) for c in line.split("|"))); continue
        lead = re.match(r"\s*(?:[-*>|]|\d+[.)])?\s*", line).group(0); body = line[len(lead):]
        keep = [x for x in _sentences(body) if not PROOFLINE.search(x)]
        if keep: out.append(lead + " ".join(keep))
    return "\n".join(out)
# Outcome claims (29 Oct): results the member can't promise. A sentence that makes one is dropped; a labelled field that empties gets a fill-in.
OUTCOME = re.compile(r"\b(?:real|lasting|guaranteed|proven|actual)\s+results\b|\bresults\s+that\s+(?:\w+\s+)?(?:last|stick)\b|\b(?:deliver|delivers|get|gets|see|sees)\s+(?:lasting|real|fast)\s+(?:results|change)\b"
    r"|\b(?:fast|quick|rapid|instant|overnight)\s+results\b|\bresults\s+(?:fast|quickly|quicker|faster|in\s+no\s+time|overnight)\b"
    r"|\blasting\s+change\b|\btransform(?:s|ed)?\s+your\s+(?:body|life|physique)\b"
    r"|\b(?:hundreds|thousands|dozens|loads|lots|plenty)\s+of\s+[\w' -]{0,20}?(?:have|'ve|are)\s+(?:already\s+)?(?:transformed|changed|lost|dropped|shed|seen|done\s+it|got\s+results)\b|\bhave\s+already\s+transformed\b"
    r"|\b(?:drop|dropping|drops|dropped|lose|losing|loses|lost|shed|shedding|sheds|burn|burning|burned|burnt|melt|melting|melted)\s+(?:(?:the|that|your|those|his|her|their)\s+)?(?:\d+(?:\.\d+)?(?:\s*[-–]\s*\d+)?\s*)?(?:weight|fat|pounds|lbs|kilos?|kg|stone|belly|dad\s?bod|inches)\b"
    r"|\b(?:kill|end|ditch|lose|beat)\s+(?:the\s+|your\s+|that\s+)?dad\s?bod\b|\bdad\s?bod\s+(?:death|gone|killer)\b"
    r"|\b(?:get|gets|getting|be|look)\s+(?:you\s+)?(?:fit|lean|ripped|shredded|toned|in\s+shape)\b[^.!?\n]{0,40}\b(?:in|within)\s+\d+\s+(?:days|weeks|months)\b"
    r"|\b(?:gets?|getting|makes?)\s+you\s+(?:\w+\s+)?(?:lean|leaner|fit|fitter|ripped|shredded|toned|slim|slimmer)\b|\bvisible\s+(?:changes|results)\b"
    r"|\b(?:kill|beat|end|fix|shift|melt|burn|lose|drop|crush|smash)\w*\s+(?:it|that|this|them|the\s+lot)\b[^.!?\n]{0,25}\b(?:in|within)\s+\d+\s+(?:days|weeks|months)\b"
    r"|\b(?:are|is|been)\s+(?:already\s+)?seeing\s+(?:the\s+|real\s+|big\s+|huge\s+)?(?:change|changes|results)\b"
    r"|\b(?:in|within)\s+\d+\s+(?:days|weeks)\b[^.!?\n]{0,25}\b(?:lose|drop|shed|leaner|slimmer|ripped|abs|six[- ]pack)\b", re.I)
NEG = re.compile(r"\b(?:no|zero|not|never|without|nothing|none)\b[^.!?\n]{0,18}$", re.I)
def _own_offer(x, a, b):
    from . import copy_proof
    return copy_proof.own_offer(x, a, b)
def _outcome(x):
    for m in OUTCOME.finditer(x):
        if not NEG.search(x[:m.start()]) and not _own_offer(x, m.start(), m.end()): return True   # "zero real results from quick fixes" is the prospect's pain, not a promise
    return False
_ITEM_LEAD = re.compile(r"\s*(?:[-*>]|\d+[.)])?\s*(?:\*\*[^*\n]{1,60}\*\*(?:\s*\([^)\n]{0,30}\))?:?\s*)?")   # '1. **Angle name** (static): ' survives a dropped sentence
_LABEL = re.compile(r"\s*(?:[-*>]\s*)?(?:\*\*[^*\n]{1,40}:\*\*|[A-Z][\w /]{1,30}:)\s*")
_TIMEBOX = re.compile(r",?\s*\b(?:in|within)\s+(?:just\s+|only\s+|as\s+little\s+as\s+)?\d+(?:\s*[-–]\s*\d+)?\s*(?:days|weeks|months)\b", re.I)
_SOFT_NO = re.compile(r"\b(?:kill|beat|end|fix|shift|melt|burn|lose|losing|lost|drop|crush|smash|shed|transform)\w*\b|\bdad\s?bod\b", re.I)   # still implies a body result once the time goes
def _soften(x):
    """Cheap clean rewrite of a claim sentence: drop the 'in N weeks' time promise / 'guaranteed'. Kept only if what's left is no longer a claim."""
    y = re.sub(r"\bguaranteed\s+", "", _TIMEBOX.sub("", x), flags=re.I)
    y = re.sub(r"\s+([.!?,])(?!\w)", r"\1", y).strip()
    return y if y != x.strip() and len(y.split()) >= 3 and not _outcome(y) and not _SOFT_NO.search(y) else None
REPAIR_SYS = ("Rewrite one line of marketing copy so it makes NO outcome claim: no promised result, weight, money, time-to-result or 'fast/real results'. "
              "Describe the process, the offer or who it is for instead. Same language, same length or shorter, plain words, no hype, no brackets. "
              "Return only the rewritten text.")
def _repair_line(lead, body):
    """fix5q: a labelled copy field (e.g. **Headline:**) emptied by the claim filter gets ONE short AI rewrite before any fill-in is shown."""
    try:
        if not (llm.available() or llm._proxied()): return None
        got, _ = llm.chat(REPAIR_SYS, f"FIELD: {lead.strip()[:60]}\nORIGINAL: {body.strip()[:300]}", max_tokens=120, temperature=0.3)
        y = re.sub(r"\s+", " ", str(got or "").strip().strip('"“”').splitlines()[0] if str(got or "").strip() else "").strip()
        if (3 <= len(y.split()) <= max(30, 2 * len(body.split()))) and "[" not in y and not _outcome(y) and not _SOFT_NO.search(y) \
                and not PROMISE.search(y) and not INCOME.search(y):
            return y
    except Exception: pass
    return None
def _deoutcome(t, fill=True, repair=False):
    """fill=True (copy deliverables): a labelled field that empties gets a '[rewrite ...]' fill-in for the member to write.
    fill=False (chat/coaching replies): never a bracketed placeholder; the claim sentence is softened or dropped cleanly."""
    out = []; todo = []
    t = PROOF_TAG.sub(lambda m: "[Proof: a real member story, used with written consent]" if _outcome(m.group(0)) or re.search(r"\d|result|transform|\blost\b|\blose\b|\bdrop", m.group(0), re.I) else m.group(0), t or "") if fill \
        else re.sub(r"[ \t]*" + PROOF_TAG.pattern, "", t or "", flags=re.I)
    fix = lambda xs: [y for y in ((x if not _outcome(x) else _soften(x)) for x in xs) if y]
    for line in t.split("\n"):
        if line.lstrip().startswith("#") or not _outcome(line): out.append(line); continue
        if line.lstrip().startswith("|"):
            out.append("|".join((f" {' '.join(fix(_sentences(c.strip()))) or ('[rewrite: no outcome claim]' if fill else '-')} " if c.strip() else c) for c in line.split("|"))); continue
        m = _LABEL.match(line) or _ITEM_LEAD.match(line); lead = m.group(0); body = line[len(lead):]
        keep = fix(_sentences(body))
        if keep: out.append(lead + " ".join(keep))
        elif fill and (_LABEL.match(line) or "**" in lead):
            out.append(None); todo.append((len(out) - 1, lead, body))
    if todo:   # fix5q: repair emptied fields in parallel (up to 10); a list/slide line that can't be repaired is dropped, never shown as a fill-in
        fixed = {}
        if repair:
            from concurrent.futures import ThreadPoolExecutor
            with ThreadPoolExecutor(max_workers=5) as ex:
                for (i, _l, _b), y in zip(todo[:10], ex.map(lambda a: _repair_line(a[1], a[2]), todo[:10])): fixed[i] = y
        for i, lead, body in todo:
            if fixed.get(i): out[i] = lead.rstrip() + " " + fixed[i]
            elif repair and _LIST_LEAD.match(lead): out[i] = ""
            else: out[i] = lead.rstrip() + " [rewrite without an outcome claim]"
        out = [x for i, x in enumerate(out) if not (x == "" and any(i == j for j, _a, _b in todo))]
    return "\n".join(out)
_LIST_LEAD = re.compile(r"\s*(?:[-*](?!\*)|\d+[.)]|(?:\*\*)?(?:Slide|Step|Day|Post|Idea|Hook|Tip|Point|Scene|Shot)\s*\d+\b)", re.I)
# Filter fill-ins that belong in copy deliverables only; a chat/coaching reply never shows one.
CHAT_PLACEHOLDER = re.compile(r"\[(?:rewrite(?: without an outcome claim|: no outcome claim)|cut: a claim you can't back up[^\]]*|insert a real, verifiable result|Proof:[^\]\n]*|average client value)\]", re.I)
FILLIN_TALK = re.compile(r"[^.!?\n]*\b(?:rewrite|re-write)\b[^.!?\n]{0,20}\b(?:without an?|no)\s+outcome claims?\b[^.!?\n]*[.!?]?[ \t]*", re.I)
def chat_clean(t):
    """Drop any sentence carrying a filter placeholder; a line left with only its label/bullet goes; table cells get '-'."""
    if FILLIN_TALK.search(t or ""): t = re.sub(r"\n[ \t]*\n(?:[ \t]*\n)+", "\n\n", FILLIN_TALK.sub("", t))   # fix5q: 'it still needs the rewrite without an outcome claim' (the fill-in, retold unbracketed by the AI)
    if not CHAT_PLACEHOLDER.search(t or ""): return t
    out = []
    for line in t.split("\n"):
        if not CHAT_PLACEHOLDER.search(line): out.append(line); continue
        if line.lstrip().startswith("|"): out.append("|".join((" - " if CHAT_PLACEHOLDER.search(c) and not CHAT_PLACEHOLDER.sub("", c).strip(" -:*") else CHAT_PLACEHOLDER.sub("", c)) for c in line.split("|"))); continue
        m = _LABEL.match(line) or _ITEM_LEAD.match(line); lead = m.group(0); body = line[len(lead):]
        keep = [x for x in _sentences(body) if not CHAT_PLACEHOLDER.search(x)] or [y for y in [re.sub(r"\s{2,}", " ", CHAT_PLACEHOLDER.sub("", body)).strip(" :-")] if len(y.split()) >= 3]
        if keep: out.append(lead + " ".join(keep))
    return "\n".join(out)
# Ads only: no before/after or body-transformation imagery (Meta personal-health policy). Removed clause by clause in briefs and image prompts.
BEFORE_AFTER = re.compile(r"before[\s/-]*(?:and|&|/|-|vs\.?)?[\s/-]*after|\btransformations?\b|\boverweight\b|\bvs\.?\s+(?:the\s+)?same\b|\b\d+\s+(?:days|weeks|months)\s+later\b|\bthen\s+(?:the\s+|a\s+)?[\w -]{0,25}\bversion\b|\bin\s+(?:the\s+)?mirror\b|\bdad\s?bod\b|\b(?:being|so|too|getting)\s+(?:fat|flabby|chubby)\b|\b(?:body\s+)?silhouette\s+(?:tightening|shrinking|slimming)|\bresults?\s+(?:appear|reveal)|\bweight[- ]loss\b|\bslimmer\b|\btighter\s+(?:body|waist|stomach)", re.I)
PROOF_TAG = re.compile(r"\[Proof:[^\]]*\]", re.I)
def _de_before_after(t):
    out = []
    t = PROOF_TAG.sub(lambda m: "[Proof: a real member story, used with written consent]" if BEFORE_AFTER.search(m.group(0)) else m.group(0), t or "")
    for line in t.split("\n"):
        if line.lstrip().startswith("#"): out.append(line); continue   # fix5l: a heading names the angle the list above uses; scrubbing it dropped '## Angle 1: …'
        if " · " in line and BEFORE_AFTER.search(line):   # image-brief rows: scrub each field, keep the row
            line = " · ".join(x for x in (_de_before_after(f) for f in line.split(" · ")) if x.strip() and not re.fullmatch(r"\s*(?:-\s*)?\w[\w ]{0,20}:\s*", x))
            out.append(line); continue
        if not BEFORE_AFTER.search(line): out.append(line); continue
        lm = _ITEM_LEAD.match(line); lead = lm.group(0) if lm and "**" in lm.group(0) else ""   # fix5j: '1. **Angle name** (video): ' stays (it names the section below)
        parts = re.split(r"(?<=[,;.!?])\s+|\s+(?=intercut\s+with\b)", line[len(lead):])
        keep = [x for x in parts if not BEFORE_AFTER.search(x)]
        if lead and keep: keep[0] = keep[0][:1].upper() + keep[0][1:]
        line2 = lead + re.sub(r"[,;]\s*$", "", " ".join(keep)).rstrip()
        if lead and not keep: line2 = lead.rstrip().rstrip(":")
        if line2 and not re.fullmatch(r"\s*(?:[-*>|]\s*)?(?:\*\*[^*]+:\*\*)?\s*", line2): out.append(line2)
    return "\n".join(out)
ADS_KEYS = {"ads", "copy", "media_buying", "content", "vsl"}
def _ad_title(t, fallback):
    """Ad titles become headlines: no 'Transformation' and no promised result in them."""
    t = re.sub(r"\b(?:(?:dad|body|fat[- ]?loss|weight[- ]?loss)\s+)?transformation\b", "Coaching", t, flags=re.I)
    return fallback if _outcome(t) else re.sub(r"\bCoaching(\s+Coaching)+\b", "Coaching", t)

# Client plan maths (29 Oct): the numbers section is computed, never written by the model, so per-month and per-week figures always agree.
WEEKS_PER_MONTH = 4.33
def _num(rx, text):
    m = re.search(rx, text or "", re.I)
    if not m: return None
    try: return float(m.group(1).replace(",", ""))
    except ValueError: return None
def plan_numbers(request):
    g = _num(r"monthly goal[^\d\n]{0,14}([\d,]+(?:\.\d+)?)", request); v = _num(r"offer value[^\d\n]{0,14}([\d,]+(?:\.\d+)?)", request)
    rate = lambda k: (lambda x: None if x is None else (x / 100 if x > 1 else x))(_num(k + r"[^\d\n]{0,8}(\d+(?:\.\d+)?)\s*%?", request))
    c, sh, b = rate(r"close rate"), rate(r"show rate"), rate(r"booking rate"); cpl = _num(r"cost per lead[^\d\n]{0,14}([\d,]+(?:\.\d+)?)", request)
    if not (g and v and c and sh and b): return None
    import math
    sales = math.ceil(g / v); shows = math.ceil(sales / c); booked = math.ceil(shows / sh); leads = math.ceil(booked / b)
    rows = [("Leads", leads), ("Booked calls", booked), ("Calls held", shows), ("New clients", sales)]
    return {"goal": g, "value": v, "close": c, "show": sh, "book": b, "cpl": cpl, "rows": rows, "spend": round(leads * cpl) if cpl else None}
def _pct(x): return f"{x * 100:g}%"
def plan_numbers_md(n):
    if not n:
        return ("Fill in the model on the left (monthly goal, offer value, close, show and booking rates) and rebuild: the numbers here are computed "
                "from those inputs, so none are guessed. Until then: [monthly goal] ÷ [offer value] = [new clients per month].")
    wk = lambda x: f"~{x / WEEKS_PER_MONTH:.0f}" if x >= WEEKS_PER_MONTH else f"~{x / WEEKS_PER_MONTH:.1f}"
    lines = [f"Planning assumptions (demo inputs, not results): monthly goal {n['goal']:,.0f}, offer value {n['value']:,.0f}, "
             f"booking rate {_pct(n['book'])}, show rate {_pct(n['show'])}, close rate {_pct(n['close'])}.", "",
             "| Step | Per month | Per week |", "|---|---|---|"]
    lines += [f"| {k} | {x:,} | {wk(x)} |" for k, x in n["rows"]]
    if n.get("spend") is not None: lines += [f"| Ad spend at {n['cpl']:,.0f} per lead | {n['spend']:,} | {wk(n['spend'])} |"]
    r = dict(n["rows"])
    lines += ["", f"Check: {r['Leads']:,} leads × {_pct(n['book'])} = {r['Leads'] * n['book']:,.0f} booked; × {_pct(n['show'])} = {r['Booked calls'] * n['show']:,.0f} held; "
              f"× {_pct(n['close'])} = {r['Calls held'] * n['close']:,.0f} clients (rounded up at each step). Per week = per month ÷ {WEEKS_PER_MONTH:g}."]
    return "\n".join(lines)
LTV = re.compile(r"(?:[£$€]\s?\d[\d,.]*k?\s*(?:average\s+)?(?:LTV|lifetime\s+value|(?:average|avg\.?)\s+(?:patient|client|customer|order|job)\s+value))"
                 r"|(?:(?:LTV|lifetime\s+value|(?:average|avg\.?)\s+(?:patient|client|customer|order|job)\s+value)\s*(?:of|is|at|=|:|~)?\s*[£$€]\s?\d[\d,.]*k?)", re.I)
CHAIN = re.compile(r"(\d[\d,]*)\s*[\w/ -]{0,30}?(?:→|->|×|\bx\b|\bat\b)\s*(\d+(?:\.\d+)?)\s*%[\w/ -]{0,30}?(?:→|->|=)\s*(\d[\d,]*)", re.I)
def _chain_bad(x):
    for m in CHAIN.finditer(x):
        a, p, c = (float(m.group(i).replace(",", "")) for i in (1, 2, 3))
        if a and abs(a * p / 100 - c) > max(1.0, 0.15 * c): return True
        seg = m.group(0).lower()
        if re.search(r"week|/wk", seg) and re.search(r"month|/mo", seg): return True
    return False
UNIT = re.compile(r"(~?)(\d[\d,]*)\s+(leads?|booked(?:\s+calls)?|calls?(?:\s+held)?|shows?|new\s+clients?|clients?|patients?|sales)\b", re.I)
def _fix_milestones(body, n):
    """Each milestone figure must be a share of the computed monthly numbers: 'N% of the monthly target' sets the share; anything else is replaced."""
    import math
    r = dict(n["rows"]); key = lambda u: ("Leads" if u.lower().startswith("lead") else "Booked calls" if u.lower().startswith("booked") else
                                         "Calls held" if u.lower().startswith(("call", "show")) else "New clients")
    out = []
    for line in body.split("\n"):
        m = re.search(r"(\d+(?:\.\d+)?)\s*%\s+of\s+(?:the\s+)?(?:full\s+)?monthly", line, re.I)
        share = float(m.group(1)) / 100 if m else (1.0 if re.search(r"\bfull\s+monthly\b", line, re.I) else None)
        def fix(u, share=share):
            want = r[key(u.group(3))]
            if share is not None:
                v = math.ceil(want * share); return f"~{v:,} {u.group(3)}"
            got = float(u.group(2).replace(",", ""))
            ok = [want, want / WEEKS_PER_MONTH]
            return u.group(0) if any(abs(got - x) <= max(1, 0.1 * x) for x in ok) else f"[{key(u.group(3)).lower()} from the table] {u.group(3)}"
        out.append(UNIT.sub(fix, line))
    return "\n".join(out)
def _fix_plan(d, request):
    """client_plan: computed numbers section, invented values to a placeholder, any arithmetic chain that doesn't compute is dropped."""
    n = plan_numbers(request); secs = []
    for s in d.get("sections") or []:
        if not isinstance(s, dict): continue
        body = LTV.sub("[average client value]", str(s.get("body") or ""))
        body = "\n".join(" ".join(x for x in re.split(r"(?<=[.!?])\s+", l) if not _chain_bad(x)) for l in body.split("\n"))
        if str(s.get("heading") or "").lower().startswith("the goal and the numbers"): body = plan_numbers_md(n)
        elif n and str(s.get("heading") or "").lower().startswith("milestones"): body = _fix_milestones(body, n)
        secs.append({**s, "body": body})
    for k in ("summary", "best_practice"):
        if d.get(k): d[k] = LTV.sub("[average client value]", str(d[k]))
    d["sections"] = secs
    return d

def _scrub_claims(t):
    """Last line of defence (29 Oct): invented results become a fill-in placeholder, then any sentence that still trips a claims
    guardrail (income, guarantee, 'proven', testimonial) is dropped. Headings, placeholders and citations stay as they are."""
    from . import story_guard as _sg
    from . import claim_check
    evidence = (_sg.MEMBER_TEXT.get() or "") + "\n" + claim_check.WORKED.get()
    t = guardrails.strip_invented_results(_declaim(_sg.scrub_value_stack(_sg.scrub_stories(t or ""))), grounded=_sg.MEMBER_TEXT.get())   # gp7: invented first-person stories -> placeholder; B3: no invented value stacks
    out = []
    for line in t.split("\n"):
        if line.lstrip().startswith("#") or not line.strip(): out.append(line); continue
        lead = _ITEM_LEAD.match(line).group(0); body = line[len(lead):]
        keep = []
        for sentence in _sentences(body):
            # The first pass replaces ungrounded deadlines. A factual goal can
            # still match the generic deadline rule on this second pass.
            check = sentence
            if re.search(r"(?i)\b(?:goal|target|aim|objective)s?\b", sentence) and not re.search(
                    r"(?i)\b(?:promis\w*|guarantee\w*|will|achieved|delivered)\b", sentence):
                check = guardrails.RESULT_DEADLINE.sub("the target", sentence)
            if not any(f["group"] == "claims" and not guardrails.grounded_claim(f, check, evidence)
                       for f in guardrails.scan(check)):
                keep.append(sentence)
        if keep: out.append(lead + " ".join(keep))
    return "\n".join(out)
PROMISE = re.compile(r"(?:guarantee[sd]?|you will (?:make|earn)|(?:make|earn|hit|reach|generate|add)\s+[£$€]\s?\d[\d,.]*k?(?:\s*(?:/|per|a)\s*(?:month|mo|year|week)\b)?)", re.I)

AD_GUAR = re.compile(r"money[- ]back|guarantee|or your money|risk[- ]free|refund", re.I)
# fix5q: the Meta button matches what the ad text asks for ("Book a free call." -> Book Now, not Learn More).
CTA_INTENTS = [("Book Now", r"\bbook\b(?:\s+(?:a|an|your|my|in|now))?(?:\s+free)?(?:\s+(?:call|consult\w*|session|chat|appointment|slot|visit|demo|table))?"),
               ("Apply Now", r"\bapply\b"),
               ("Sign Up", r"\b(?:sign\s?up|register|reserve|save\s+(?:your|a|my)\s+(?:free\s+)?(?:seat|spot|place)|grab\s+(?:your|a)\s+(?:free\s+)?(?:seat|spot)|join\s+(?:the|our|my|us)\b)"),
               ("Send Message", r"\b(?:dm|message|send\s+(?:us|me)\s+a\s+(?:message|dm)|drop\s+(?:us|me)\s+a\s+(?:message|line|dm|note)|whatsapp|text\s+(?:us|me))\b"),
               ("Get Quote", r"\bget\s+(?:a|your)\s+(?:free\s+)?quote\b"),
               ("Contact Us", r"\b(?:contact\s+us|get\s+in\s+touch|call\s+us|ring\s+us)\b"),
               ("Download", r"\bdownload\b"),
               ("Shop Now", r"\b(?:shop\s+now|buy\s+now|order\s+(?:now|online|today))\b"),
               ("Watch More", r"\bwatch\b"),
               ("Learn More", r"\b(?:learn|find\s+out|read)\s+more\b|\bsee\s+how\b")]
def meta_cta(text, current=""):
    """The standard Meta button for the ad's last call-to-action sentence; the current button is kept when the text asks for nothing specific."""
    sents = [x for x in re.split(r"(?<=[.!?])\s+|\n+", text or "") if x.strip()]
    for sent in reversed(sents[-4:]):
        hits = [(m.start(), b) for b, rx in CTA_INTENTS for m in [re.search(rx, sent, re.I)] if m]
        if hits: return min(hits)[1]
    cur = (current or "").strip()
    for b, rx in CTA_INTENTS:
        if cur.lower() == b.lower(): return b
    return ([b for _, b in sorted((m.start(), b) for b, rx in CTA_INTENTS for m in [re.search(rx, cur, re.I)] if m)] or ["Learn More"])[0] if cur else cur
_STATIC = re.compile(r"\bformat:\s*(?:static|image|still|photo|carousel|graphic)", re.I)
def _align_ads(t):
    """Per ad block: the **CTA button:** matches the primary text's ask; a static/carousel brief has no 'first 3 seconds' line, and no field reads N/A."""
    lines = (t or "").split("\n"); body = []
    for i, line in enumerate(lines):
        if re.match(r"\s*(?:#{2,4}\s|\**Hook(?:\s*\d+)?:)", line): body = []
        m = re.match(r"(\s*\**CTA(?:\s+button)?:\**\s*)(.*)$", line, re.I)
        if m and body:
            txt = "\n".join(x for x in body if not re.match(r"\s*\**(?:Headline|Description|Hook(?:\s*\d+)?)\s*:", x, re.I))
            lines[i] = m.group(1) + meta_cta(txt, m.group(2)); continue
        if re.match(r"\s*\**Creative brief:", line, re.I):
            static = bool(_STATIC.search(line))
            line = re.sub(r";?\s*first\s*3\s*(?:seconds|s):\s*(?:n/?a|none|not applicable|-|—)\b[^;\n]*", "", line, flags=re.I)
            if static: line = re.sub(r";?\s*first\s*3\s*(?:seconds|s):[^;\n]*", "", line, flags=re.I)
            line = re.sub(r";?\s*[\w ]{2,25}:\s*(?:n/?a|none|not applicable)\s*(?=;|$)", "", line, flags=re.I)
            lines[i] = re.sub(r"(Creative brief:\**)\s*;\s*", r"\1 ", line); continue
        body.append(line)
    return "\n".join(lines)
def _ad_safe(t, allow_guarantee=False):
    """Ad TEXT passes the same claims filter as the rendered ad images (inhouse_ad._CLAIMS + the guarantee words): money amounts, income per
    month, testimonials, 'results in N days', seat scarcity, and money-back / risk-free / refund promises the business never made. Offending
    sentences and their empty labels are dropped, while table columns are preserved."""
    from .inhouse_ad import _CLAIMS, offer_price
    from . import story_guard as _sg, guardrails, output_guard, told_numbers
    price = (output_guard.PROFILE.get() or {}).get("price")
    # Drop unverified prices and earnings before rewriting the remaining claims.
    t = t.replace("\\n", "\n")
    t = told_numbers.spoken_prices(_sg.scrub_stories(t), str(price or ""))
    def bad(x):
        income = re.search(r"(?i)\b(?:earn|make|revenue|income|profit|return|save|roi)\b", x)
        return (any(income or not offer_price(m, price) for m in _CLAIMS.finditer(x))
                or guardrails.LIFT.search(x) or guardrails.ROI_PROMISE.search(x)
                or (not allow_guarantee and AD_GUAR.search(x)))
    out = []
    for line in (t or "").split("\n"):
        if not line.strip() or line.lstrip().startswith("#") or not bad(line): out.append(line); continue
        if line.lstrip().startswith("|"):
            out.append("|".join(" " if bad(c) else c for c in line.split("|"))); continue
        lead = re.match(r"\s*(?:[-*]|\d+[.)])?\s*(?:\*\*[^*]{1,40}:\*\*\s*)?", line).group(0); body = line[len(lead):]
        keep = [x for x in _sentences(body) if not bad(x)]
        if keep: out.append(lead + " ".join(keep))
    return guardrails.outcome_copy("\n".join(out))

_HR = re.compile(r"^\s*(?:-{3,}|\*{3,}|_{3,})\s*$")
_EMPTY_ITEM = re.compile(r"^\s*(?:[-*]|\d+[.)])(?:\s*[\"'“”‘’*_.,;:–-])*\s*$")
_NUM = re.compile(r"^(\d+)([.)])(\s+)")
_ITAL = re.compile(r"(?<!\w)_(?=\S)|(?<=\S)_(?!\w)")
def _tidy(t):
    """After the claim filters drop sentences (launch QA, 1 Nov): no empty list items ('1.' alone), no stray **/_/quote marks left
    from a half-removed line, and ordered lists renumbered 1..n so a dropped hook doesn't leave '1, 2, 4, 5'. Tables/code untouched."""
    out, n, fence = [], 0, False
    for line in (t or "").split("\n"):
        st = line.strip()
        if st.startswith("```"): fence = not fence; out.append(line); continue
        if fence or st.startswith("|"): out.append(line); n = 0 if st.startswith("|") else n; continue
        if not st: out.append(""); continue
        if _HR.match(line): out.append(line); n = 0; continue
        if _EMPTY_ITEM.match(line): continue
        if line.count("**") % 2: line = line.replace("**", "")
        if len(_ITAL.findall(line)) % 2: line = _ITAL.sub("", line)
        if line.count("“") != line.count("”"): line = line.replace("“", "").replace("”", "")
        if line.count('"') % 2: line = line.replace('"', "")
        line = re.sub(r"[ \t]+$", "", line)
        if not line.strip() or _EMPTY_ITEM.match(line): continue
        m = _NUM.match(line)
        if m: n += 1; line = f"{n}{m.group(2)}{m.group(3)}" + line[m.end():]
        elif not line.startswith((" ", "\t")): n = 0
        out.append(line)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out))

def _md_text(v):
    """best_practice / summary sometimes come back as a JSON list: render bullets, never a Python list repr."""
    if isinstance(v, (list, tuple)): return "\n".join(f"- {str(x).strip().lstrip('-* ').strip()}" for x in v if str(x).strip())
    return str(v or "")

def _clean(text, ev, allow_refs=True, ads=False, allow_guarantee=False):
    """Deliverable text clean-up (_clean_core), then the Package 03 meaning guard: _scrub_claims / _deproof / _deoutcome drop sentences,
    so any negation, opt-out, condition, number, budget, duration or retention clause they removed is put back with only its source
    pointers gone (a banned fragment inside it becomes a [rewrite: ...] placeholder instead of vanishing)."""
    from .member_face import public_prose
    text = public_prose(text)
    from .export_clean import without_evidence
    text = without_evidence(text, ev)
    t = public_prose(_clean_core(text, ev, allow_refs, ads, allow_guarantee))
    if ads: return ad_guard(text, t, allow_guarantee)
    try:
        from . import meaning_guard
        return honour(meaning_guard.preserve_final(text or "", t, rescrub=lambda x: _clean_core(x, ev, allow_refs, ads, allow_guarantee)))
    except Exception:
        guard_events.crashed("build_meaning_guard")
        return honour(t)

AD_KEEP = {"opt_out", "strict_condition", "warning", "retention"}
_AD_PROHIBIT = re.compile(r"\b(?:not\s+(?:for|suitable|recommended|available)|never|do\s+not|don'?t|cannot|can'?t|must\s+not|mustn'?t|without\s+(?:consent|permission))\b", re.I)
def ad_guard(original, cleaned, allow_guarantee=False):
    """Package 03 for ad copy (the MBang ad path and full_build's ads.json): _ad_safe's compliance deletions stand (money amounts, income,
    testimonials, results-in-N-days, scarcity, guarantees the business never made; Package 27 owns that policy), but a sentence it dropped
    never takes a safety restriction with it: opt-outs, strict conditions ('unless', 'only if'), warnings / consent, retention / cancellation
    terms and explicit prohibitions ('not for children', 'do not use if...') come back, with any money claim in them held as a fill-in.
    Then the member's own rules (honour)."""
    try:
        from . import meaning_guard as _mg
        from .inhouse_ad import _CLAIMS
        def only(u):   # the restriction itself (comma part) must not be the guarantee / refund promise the policy cuts
            keep = [p for p in re.split(r",(?!\d{3}(?!\d))\s*|\s+-\s+", u["clause"]) if p.strip() and ((set(_mg._triggers(p)[0]) & AD_KEEP) or _AD_PROHIBIT.search(p))]
            promise = lambda p: AD_GUAR.search(p) and not re.search(r"\b(?:no|non|not|never)[- ]\w*\s*refund|non-refundable", p, re.I)   # 'no refunds after 14 days' is a restriction
            return bool(keep) and (allow_guarantee or not all(promise(p) for p in keep))
        _GW = re.compile(r"money[- ]back|guarantee|risk[- ]free", re.I)
        def hold_claims(x):
            # Keep safety clauses, never promote an editing direction to copy.
            prefix = re.match(r"\s*(?:(?:[-*]|\d+[.)])\s+)?(?:\*\*[^*\n]{1,40}:\*\*\s*)?", x)[0]
            kept = []
            for part in re.split(r",\s+", x[len(prefix):]):
                bare = re.sub(r"\[rewrite[^\]\n]*\]", "", part, flags=re.I).strip()
                if _CLAIMS.search(bare) or (not allow_guarantee and _GW.search(bare)): continue
                if "[rewrite:" in part and not ((set(_mg._triggers(bare)[0]) & AD_KEEP) or _AD_PROHIBIT.search(bare)): continue
                if bare.strip(): kept.append(bare.strip())
            out = ", ".join(kept)
            if not out: return ""
            if out.startswith("not suitable "): out = "This is " + out
            return prefix + out[:1].upper() + out[1:]
        out = _mg.preserve_final(original or "", cleaned or "", hold=True, rescrub=hold_claims, only=only)
        return honour(out)
    except Exception:
        guard_events.crashed("build_ad_guard")
        return honour(cleaned)

def _clean_core(text, ev, allow_refs=True, ads=False, allow_guarantee=False):
    from . import voice_style
    t = text or ""
    t, _used, _bad = tools.verify_citations(t, ev) if allow_refs else (tools.REF.sub("", t), [], [])
    if allow_refs: t = tools.support_citations(t, ev)
    t, _ = guardrails.redact_deceptive(t)
    t = voice_style.depersonalise(t)
    t = "\n".join(l for l in t.split("\n") if not (PROMISE.search(l) or INCOME.search(l)) or l.lstrip().startswith(">"))
    # A mixed promise and safety restriction must reach ad_guard as a cut.
    # Otherwise an in-place benefit rewrite can turn the restriction into a hook.
    if ads and _AD_PROHIBIT.search(t):
        t = "\n".join(_deoutcome(line, fill=False) if _AD_PROHIBIT.search(line) else line for line in t.split("\n"))
    t = voice_style.human(_deoutcome(_deproof(_scrub_claims(_deurge(t))), repair=True))
    if ads: t = _align_ads(_ad_safe(_de_before_after(t), allow_guarantee))
    if hasattr(voice_style, "brand_safe"): t = voice_style.brand_safe(t)
    from . import brand_copy as _bcd; t = _bcd.chat_pre(t)   # audit 596 item 12: platform / outside-author phrases rewritten whole before the name scrub swaps a noun
    return _tidy(scrub(t)).strip()

def _today():
    import datetime as _dt
    d = _dt.date.today(); return f"{d:%A} {d.day} {d:%B %Y}"

ECHO = re.compile(r"\b(?:real dates|today['’]?s (?:start )?date|placeholders?|the sources|\[S#\]|named person or role)\b", re.I)   # bullets that restate the prompt

def _bp_clean(text):
    text = "\n".join(l for l in (text or "").splitlines() if not ECHO.search(l))
    t = re.sub(r"\b(?:the lessons?|the programme|the course|MBang|he)\s+(?:says?|teach(?:es)?|recommends?|covers?)\b", "best practice is", text or "", flags=re.I)
    return t

def write(skill, request, ev, ctx_line, r=None, pbx=""):
    """One LLM call -> structured deliverable. Rules-only fallback when AI is off."""
    ai = llm.available() or llm._proxied()
    _fit = ""
    try:   # R7 / R8 (real-model review of b789e869): the sections and the brief fit the member's business type, offer and audience
        from . import business_fit as _bf
        _ft = _bf.identity(ctx_line, clean_request(request))
        skill = _bf.fit_skill(skill, _ft); _fit = _bf.fit_line(skill["key"], _ft)
        from . import member_facts as _mf596; _fit += _mf596.people_line(clean_request(request))   # audit 596beae5 item 11: a lead named in the request is not the business
    except Exception: pass
    if skill["key"] == "offer":
        _fit += (" Keep the stated price unless pricing advice is requested. Do not invent inclusions, groups, "
                 "access, clinical outcomes or refund terms. For risk reversal propose a scope and milestone review.")
    if ai:
        try:
            _facts = ""
            if skill.get("key") in ("webinar", "vsl", "funnel", "ads", "outreach", "offer", "landing", "email"):   # A3.1: say what is NOT on file
                from . import output_guard as _og
                _facts = _og.proof_facts(_og.PROFILE.get() or {})
            from . import completeness as _cm   # fix-all P0-4: an explicit count fixes the number and the kind of parts (Story 1..7, not Day 1..7)
            _lock = _cm.lock_line(_cm.requested(clean_request(request)), first=PART_CHUNK)   # P0-4: the first call writes parts 1..4 only
            from . import member_method
            guidance = member_method.writer_notes(skill["key"], request)
            out, secs = member_method.writer_chat(guidance, _prompt(skill, _extra(skill, request) + _fit + (pbx or "") + _facts + _lock), f"REQUEST: {request}\nTHEIR BUSINESS: {ctx_line or 'not given: omit missing information'}\n\nSOURCES (background only, never quote or append extracts):\n{tools.fmt_evidence(ev, 700)}",
                                 json_mode=True, max_tokens=2600, temperature=0.4)
            if r is not None: r.llm_used.append(f"mbang:{skill['key']}")
            return out, True
        except llm.LLMError as e:
            if r is not None: r.note(llm.member_visible_fallback(e))
            from . import copy_gate
            # launch v2 CP-02: a failed model call degrades to the cited programme draft below, never a refusal
    from . import copy_gate
    copy_gate.require_ai(skill.get("title") or "this")   # launch v2 CP-02: returns False -> labelled programme draft (no refusal)
    return fallback(skill, request, ev), False

PARTS_SYS = ("You are continuing a deliverable that is missing some of its numbered parts. Write ONLY the parts listed under WRITE, in the same "
             "voice, format and depth as the parts already written, for the same business and request. Each part is its own section whose heading "
             "starts with the exact label given (e.g. 'Story 5: ...'). Never invent results, testimonials, income claims or statistics. British spelling. "
             "Return JSON: {\"sections\": [{\"heading\": .., \"body\": \"markdown\"}]}")
PART_CHUNK, PART_CALLS = 4, 2   # addendum c87a9f85 P0-4: the first call writes 1..PART_CHUNK; enough continuation calls follow for N

def fill_parts(skill, md, request, ev, ctx_line, r=None):
    """fix-all P0-4: an ask with an explicit count ('7-part story sequence', '5 emails') ends with exactly N parts of that kind. The model's
    label drift is fixed first; then up to PART_CALLS continuation calls write the missing parts, PART_CHUNK at a time. -> md."""
    from . import completeness as _cm
    want = _cm.requested(clean_request(request))
    if not want or not md: return md
    md = _cm.lock_kind(md, want)
    if not (llm.available() or llm._proxied()): return md
    n, kind = want
    for _ in range(max(PART_CALLS, -(-max(0, n - PART_CHUNK) // PART_CHUNK) + 1)):
        miss = _cm.missing(md, want)
        if not miss: break
        chunk = miss[:PART_CHUNK]
        try:
            out, _c = llm.chat(PARTS_SYS, f"REQUEST: {clean_request(request)[:800]}\nTHEIR BUSINESS: {ctx_line or 'not given: omit missing information'}\n"
                                          f"WRITE: {', '.join(chunk)} (of {n} {kind}s in total)\n\nALREADY WRITTEN:\n{md[:6000]}",
                               json_mode=True, max_tokens=2600, temperature=0.4)
            if r is not None: r.llm_used.append(f"mbang:{skill['key']}:continue")
        except llm.LLMError:
            break
        if isinstance(out, str):
            try: out = json.loads(out)
            except Exception: out = {}
        secs = [s for s in ((out or {}).get("sections") or []) if isinstance(s, dict) and str(s.get("body") or "").strip()]
        add = "\n\n".join(f"## {scrub(str(s.get('heading') or '').strip())}\n\n{_clean(str(s.get('body') or ''), ev, ads=skill['key'] in ADS_KEYS)}" for s in secs)
        add = _cm.lock_kind(add, want) if add else ""
        if not add or not _cm._seen(add).get(kind): break   # nothing usable came back: the notice says what is missing
        md = _cm.insert_parts(md, add, kind)
    return md

JUNK = re.compile(r"_{3,}|\bpart \d|coming up next|stay tuned|end of part|this sop|your sop so far|\?\s*$|\b(\w+) \1\b|\b(?:you know|like,|um|uh|right\?|gonna|kinda)\b|^(?:and|but|so|because|or)\b|\b(?:I|my|me|we|our)\b|\$\d|£\d|€\d", re.I)
def fallback(skill, request, ev):
    """No AI: assemble the deliverable from the programme's own lines (each cited) under the skill's headings, plus labelled best practice."""
    secs = []
    used = set()
    for h in skill["sections"]:
        q = h + " " + request + " " + " ".join(skill["queries"][:1])
        qt = set(index.tokens(q, expand=True)); picks = []
        for e in ev:
            if e["quality"] == "garbled": continue
            for s in tools.sentences(e["quote"]):
                s = re.sub(r"^[\W_]+", "", s.strip()).strip()
                if len(s) < 40 or s in used or JUNK.search(s): continue
                ov = len(qt & set(index.tokens(s)))
                if ov: picks.append((ov + (1.5 if e["kind"] == "sop" else 0), s, e["ref"]))
        picks.sort(key=lambda p: -p[0]); lines = []
        for ov, s, ref in picks:
            if s in used: continue
            used.add(s); lines.append(f"- {s[0].upper() + s[1:]} [{ref}]")
            if len(lines) >= 3: break
        secs.append({"heading": h, "body": "\n".join(lines) or ("- General guidance (nothing on file matched this part): " + (skill["bp"][0] if skill.get("bp") else "start from your offer, who it's for and the result, then make one clear next step.") + " Assumption: your saved business profile.")})
    return {"title": skill["title"], "summary": f"A starting outline for {skill['stage'].lower()}, organised by section. Where nothing on file matched, it is marked as general guidance and the assumption is stated.",
            "sections": secs, "best_practice": "\n".join(f"- {b}" for b in skill["bp"]), "next_steps": [f"Check the {h.lower()} against your business and tell me what to change" for h in skill["sections"][:3]]}

# addendum s.1: the deliverable byline names the product and the method it works from, never a named teacher's ownership or voice
BYLINE = "built by MBang AI on the programme's method"
def _unbranded(md):
    """The fixed stage line and footer name the product; the guardrail scans only what the model wrote."""
    return "\n".join(l for l in md.splitlines() if "an AI assistant built on" not in l and BYLINE not in l and not re.search(r"^_[^\n]* · built by MBang AI_$", l.strip()) and "built by MBang AI, on MBang's method" not in l and not l.startswith("_AI-generated draft by"))

# fix5q: onboarding / plans never invent a client, a booked meeting, or who runs it. Names, days and times not given by the member become fill-ins.
_WD = r"(?:Mon|Tues|Wednes|Thurs|Fri|Satur|Sun)day"
MEETING_RX = re.compile(r"\b(?:(?:on|this|next)\s+)?" + _WD + r"(?:\s+\d{1,2}(?:st|nd|rd|th)?(?:\s+[A-Z][a-z]+)?)?(?:,?\s+(?:at\s+)?\d{1,2}(?:[:.]\d{2})?\s*(?:am|pm)\b|(?=\s+with\s+[A-Z]))"
                        r"(?:\s+with\s+([A-Z][a-z]{2,15}(?:\s+[A-Z][a-z]{2,15})?))?")
CLIENT_RX = re.compile(r"\b([A-Z][a-z]{2,15})(?:'s|’s)?\s+(?:has\s+|have\s+|just\s+)*(?:signed|joined|started|starting|booked|paid|enrolled|come\s+on\s+board)\b")
_NOT_NAME = {"You", "Your", "They", "Their", "The", "This", "That", "Client", "Clients", "Everyone", "Someone", "Each", "Every", "New", "When", "Once", "After",
             "Before", "Today", "Who", "He", "She", "We", "It", "Once", "Payment", "Member", "Customer", "Student", "Monday", "Tuesday", "Wednesday", "Thursday",
             "Friday", "Saturday", "Sunday", "If", "Then", "Day", "Week", "Kickoff", "Call", "Book"}
def _uninvent(md, given):
    g = (given or "").lower()
    def meet(m):
        when = re.sub(r"\s+with\s*$", "", m.group(0)[: m.start(1) - m.start(0)]) if m.group(1) else m.group(0)
        who = m.group(1)
        keep_when = re.sub(r"^(?:on|this|next)\s+", "", when.lower()).split(",")[0].split(" at ")[0].strip() in g and bool(re.search(r"\d", g))
        out = when if keep_when else "[day and time you agree]"
        if who: out += " with " + (who if who.split()[0].lower() in g else "[client name]")
        return out
    md = MEETING_RX.sub(meet, md)
    for n in {m.group(1) for m in CLIENT_RX.finditer(md)}:
        if n in _NOT_NAME or n.lower() in g: continue
        md = re.sub(rf"\b{n}(?=(?:'s|’s)?\b)", "[client name]", md)
    return md
# fix6 t214: an upsell / renewal price the member never gave is asked for once, never printed as '£[to set] per month' in the plan or the script.
UNSET_PRICE = re.compile(r"(?:,\s*)?\s*(?:at|for|of|costing|priced at)\s+(?:about\s+)?[£$€]?\s?\[\s*(?:to set|price|amount|£?x)\s*\](?:\s*(?:/|per|a|each)\s*(?:month|mo|week|year|quarter|session))?", re.I)
BARE_UNSET = re.compile(r"[£$€]?\s?\[\s*to set\s*\](?:\s*(?:/|per|a|each)\s*(?:month|mo|week|year|quarter|session))?", re.I)
PRICE_ASK = "_Price for this upsell: not set yet. Tell me what you'd charge and I'll add it to the plan and the script._"
def _unset_prices(md):
    if not re.search(r"\[\s*(?:to set|price|amount)\s*\]", md or "", re.I): return md
    out = UNSET_PRICE.sub("", md)
    out = BARE_UNSET.sub("the price you set", out)
    out = re.sub(r"[ \t]+([.,?!])(?!\w)", r"\1", out)
    if out != md and PRICE_ASK not in out:
        m = re.search(r"(?im)^##\s*(?:upsell|ascension)[^\n]*\n[\s\S]*?(?=^##\s|\Z)", out)
        out = (out[:m.end()].rstrip() + "\n\n" + PRICE_ASK + "\n\n" + out[m.end():]) if m else out.replace("\n---\n_AI-generated", "\n" + PRICE_ASK + "\n\n---\n_AI-generated", 1)
    return out
# R4: a saved document either cites at least one passage or says, in these words, that it cites none
UNCITED = "No sources cited. This draft does not rest on a cited passage; it is built from your own details and general practice."

def member_build(user=None):
    """True when the finished piece is read by a member: every buyer workspace, and everyone on the platform workspace except its own
    staff. Their builds get real values or a plain note in place of brackets, and never the staff demo tables."""
    try:
        from . import member_face
        return bool(tenancy.is_client() or member_face.for_member(user))
    except Exception:
        return True

def member_plain(md):
    """A document as a member sees it: without the staff note that it has no sources (wherever an older save put it)."""
    out = str(md or "").replace("_" + UNCITED + "_", "").replace(UNCITED, "")
    out = re.sub(r"(?m)^##\s*Sources\s*\n+(?=\s*(?:---|##\s|\Z))", "", out)   # the heading that note sat under, when nothing else is under it
    return re.sub(r"\n{3,}", "\n\n", out)

def template_footer(md):
    return md.replace("AI-generated draft by MBang AI.", "Initial draft.")


def render(skill, d, ev, ai, allow_guarantee=False):
    md = [f"# {scrub(_deurge(d.get('title') or skill['title']))}", "", f"_{skill['stage']} · {BYLINE}_", ""]
    script_first = skill["key"] == "vsl"   # a VSL opens on the spoken hook; the summary is a note after the script
    if d.get("summary") and not script_first: md += [_clean(_md_text(d["summary"]), ev), ""]
    secs = [s for s in (d.get("sections") or []) if isinstance(s, dict)]
    if script_first:   # any operator note / overview section the model put first goes after the script
        _note = re.compile(r"\b(overview|summary|notes?|about this|before you|how to use|context|strategy)\b", re.I)
        secs = [s for s in secs if not _note.search(str(s.get("heading") or ""))] + [s for s in secs if _note.search(str(s.get("heading") or ""))]
    for s in secs:
        md += [f"## {scrub(_declaim(_deurge(str(s.get('heading') or ''))))}", "", _clean(str(s.get("body") or ""), ev, ads=skill["key"] in ADS_KEYS, allow_guarantee=allow_guarantee), ""]
    if d.get("summary") and script_first: md += ["## Notes", "", _clean(d["summary"], ev), ""]
    bp = _clean(_bp_clean(_md_text(d.get("best_practice"))), ev, allow_refs=False)
    if bp and skill["key"] != "offer": md += [f"## {BP}", "", bp, ""]
    ns = [scrub(str(x)) for x in (d.get("next_steps") or []) if str(x).strip()][:5]
    if ns and skill["key"] != "offer": md += ["## Next steps", ""] + [f"{i}. {_clean(x, ev)}" for i, x in enumerate(ns, 1)] + [""]
    body = "\n".join(md)
    used = [e for e in ev if f"{e['ref']}]" in body or f"{e['ref']}," in body]
    if not used and ev and not tenancy.is_client():   # live-fixes-4: members get no citations at all
        # R4 (real-model review of b789e869): fulfilment and webinar documents were saved with 0 sources because the draft carried no [S#].
        # A line gets a ref only where a retrieved passage really states its words (tools.support_citations, deterministic, no AI);
        # a line no passage supports stays uncited. Buyer workspaces keep their source-free text.
        try:
            marked = tools.support_citations(body, ev)
            got = [e for e in ev if f"{e['ref']}]" in marked or f"{e['ref']}," in marked]
            if got: body, used = marked, got
        except Exception: guard_events.crashed("build_citations")
    if tenancy.is_client():   # live-fixes-4: a member's document never says which lessons it rests on: no [S#], no Sources section, no "No sources cited" note
        from . import attribution as _atn
        body = _atn.no_lessons_text(body)
    elif used:
        body += "\n## Sources\n\n" + "\n".join(f"- [{e['ref']}] {e['title']} ({'SOP' if e.get('kind') == 'sop' else 'lesson' if e.get('kind') == 'transcript' else 'your programme library'})" for e in used) + "\n"
    else:
        body += "\n## Sources\n\n" + UNCITED + "\n"
    body += "\n---\n_AI-generated draft by MBang AI. Check it before you use it; nothing has been sent._\n"
    return body, used   # addendum s.1: the same "MBang AI" byline in every workspace (buyers no longer get a stale "Operator" swap)

def _outbound_clean(t):
    """Publisher path (approval queue drafts). Package 03: the claim scrubs drop sentences; every opt-out / negation / condition / price /
    retention clause they took comes back (banned fragment held as a fill-in), then the member's own rules (honour)."""
    o = t
    t = _outbound_core(t)
    try:
        from . import meaning_guard
        t = meaning_guard.preserve_final(o or "", t, rescrub=_outbound_core)
    except Exception: guard_events.crashed("outbound_meaning_guard")
    return honour(t)
def _outbound_core(t):
    from . import voice_style
    t, _ = guardrails.redact_deceptive(_declaim(_deurge(t)))
    return voice_style.human(_scrub_claims(t))

OWN_REPORT = re.compile(r"^\s*Weekly performance report\. Use ONLY these real numbers")
# fix6: a draft whose main content is itself a placeholder ('[onboarding details and first-week plan]') is not a message; small fields
# such as [First Name], [your course link] or amounts [to set] are fine.
CONTENT_HOLE = re.compile(r"\[(?![^\]]*\b(?:name|link|url|date|time|day|recipient|to set|amount|number|email|phone|address|calendar)\b)[^\]\n]{14,}\]", re.I)
def _queue_outbound(skill, d, run_id, demo):
    ids = []
    for o in (d.get("outbound") or [])[:3]:
        if not isinstance(o, dict) or not str(o.get("body") or "").strip(): continue
        if CONTENT_HOLE.search(str(o.get("body"))): continue
        ch = str(o.get("channel") or "email")[:20]
        if ch not in ("email", "instagram_dm", "linkedin", "sms"): ch = "email"
        kind = {"outreach": "Outreach", "onboarding": "Onboarding message", "report": "Client report", "retention": "Retention message"}.get(skill["key"], "Message")
        from . import recipients as _rcp   # audit 596beae5 item 3: only a message addressed to a real person is queued; the rest stays a draft
        _row = {"kind": kind, "channel": ch, "meta": {"source": "ask_mbang_ai", "skill": skill["key"]}}
        if _rcp.is_send(_row) and not _rcp.real(str(o.get("to") or ""), _row["meta"]):
            d["unaddressed"] = int(d.get("unaddressed") or 0) + 1
            db.audit("mbang_ai", "not_queued_no_recipient", f"{kind} -> {str(o.get('to') or '')[:60]!r}", "the draft is in the deliverable; it is queued once it names who it is for")
            continue
        ids.append(db.enqueue(run_id, "mbang_ai", kind, ch, str(o.get("to") or "[recipient]")[:120], clip_words(str(o.get("subject") or skill["title"]), 160),
                              _outbound_clean(BARE_UNSET.sub("the price you set", UNSET_PRICE.sub("", str(o.get("body")))))[:4000], {"source": "ask_mbang_ai", "skill": skill["key"]}, demo=demo))
    return [q for q in ids if q]   # c87 E-15

def practice_build(d, request):
    """Media buying: build the plan as a PRACTICE campaign on the mock ad account. Every object is created PAUSED; no money, no Meta.
    hardening2: runs under a spend_guard no-spend ticket (audited, stopped by the kill switch, can never activate or raise spend)."""
    import secrets
    from . import spend_guard as SG
    with SG.no_spend("practice", "mbang:" + secrets.token_hex(6), "build_practice_campaign", {"request": str(request or "")[:200]},
                     account="act_PRACTICE_MBANGAI", mode="practice", by="mbang_ai"):
        return _practice_build(d, request)

def _practice_build(d, request):
    if re.search(r"\bgoogle ads?\b", request or "", re.I):
        return {"note":"Google Ads draft only. Review search terms, negative keywords, conversion tracking and the budget before approval."}
    from .adapters.ads import MockAdsAdapter
    ad = MockAdsAdapter(account_id="act_PRACTICE_MBANGAI", seed=False)
    c = d.get("campaign") if isinstance(d.get("campaign"), dict) else {}
    m = re.search(r"[£$€]\s?(\d{2,5})\s*(?:/|a|per)\s*day", request or "", re.I)
    day = float(m.group(1)) if m else 50.0
    adsets = [a for a in (c.get("adsets") or []) if isinstance(a, dict)][:5] or [{"name": f"Test {i} · one ad per ad set", "audience": "broad"} for i in (1, 2, 3)]
    ads = [a for a in (c.get("ads") or []) if isinstance(a, dict)][:5]
    camp = ad.create_campaign(scrub(str(c.get("name") or "Thunder Dome test (practice)"))[:80], str(c.get("objective") or "LEADS")[:20], "ABO")
    built = {"account": ad.account(), "campaign": {"id": camp["id"], "name": camp["name"], "status": camp["status"], "buying": "ABO"}, "adsets": []}
    for i, a in enumerate(adsets):
        try: b = float(a.get("daily_budget") or 0)
        except (TypeError, ValueError): b = 0
        b = round(min(b or day / len(adsets), day), 2)
        s = ad.create_adset(camp["id"], scrub(str(a.get("name") or f"Ad set {i + 1}"))[:80], b, {"audience": scrub(str(a.get("audience") or "broad"))[:160]}, exclusions=["purchasers", "booked calls"])
        cr = ads[i % len(ads)] if ads else {"name": f"Creative {i + 1}", "headline": "[headline]", "primary_text": "[primary text]"}
        crx = ad.upload_creative(scrub(str(cr.get("name") or f"Creative {i + 1}"))[:80], scrub(str(cr.get("primary_text") or ""))[:1200], scrub(str(cr.get("headline") or ""))[:120], None)
        a2 = ad.create_ad(s["id"], crx["name"], crx["id"], creative=crx)
        built["adsets"].append({"id": s["id"], "name": s["name"], "daily_budget": b, "status": s["status"], "ad": {"id": a2["id"], "name": a2["name"], "status": a2["status"]}})
    built["practice"] = True; built["practice_label"] = "Practice account (no real spend, sample numbers)"   # G26
    built["note"] = "PRACTICE build on a mock account: every object is PAUSED, no real money, no Meta account touched. Going live needs the owner's live-Meta switch and approval."
    return built

def _fb_prof(user):
    from . import fallback as _fb
    return _fb.member_profile((user or {}).get("username", "") if isinstance(user, dict) else str(user or ""))

def save(owner, skill, title, request, md, used, meta, run_id, demo):
    init()
    from . import member_context
    from . import offer_scope
    brief = offer_scope.CURRENT.get()
    if brief:
        from . import outbound_filter
        if offer_scope.conflicts(f"{title} {md}", brief):
            raise outbound_filter.NoDraft("The draft didn't match the product brief. Nothing was saved.")
        meta = {**(meta or {}), "product_brief": brief}
    if member_context.FOR_CLIENT.get():
        meta = {**(meta or {}), "built_for_client": member_context.FOR_CLIENT.get()}
    from . import outbound_filter as _of
    if tenancy.is_client() and _of.is_fallback(md):   # L-02: a member never gets a template standing in for an AI draft
        db.audit(owner or "", "deliverable_not_saved", skill, "template fallback text")
        raise _of.NoDraft(_of.NO_DRAFT)
    title, md = voice_style.tone_down(title or ""), voice_style.tone_down(md or "")   # the assistant never swears, even in a hook it borrowed from a lesson
    from . import member_face
    # Generated versions are cleaned before persistence. Imports without a run
    # retain original webinar text for exact-match edits; their display and
    # download paths still pass through the same presentation rules.
    if skill in ("ads", "copywriter", "offer") or (skill == "webinar" and run_id is not None):
        # Keep curated citations in the internal owner audit. The member
        # presentation and export paths separately strip this source line.
        audit = []
        if (meta or {}).get("playbook") and not tenancy.is_client():
            audit = re.findall(r"(?m)^_From: [^\n]+_$", md)
        title, md = member_face.scrub(title), member_face.clean_draft(md,request)
        for line in audit:
            if line not in md:
                md += "\n\n" + line
    if tenancy.is_client() and "%" in md:   # t980u: no invented result percentage in a member's copy
        from . import stat_guard as _sg; md = _sg.fix(md, request)
    if "**Subject:**" in md:   # t980u: every saved email has its subject on its own line
        from . import emailfmt as _ef; md = _ef.fix_subject_lines(md)
    try:   # fix-all P0-4: completeness is computed ONCE, here, on the canonical markdown (old notices stripped, at most one added); later
        from . import completeness as _cm   # layers (chat preview, wrap-up, charge) read meta.missing and never recompute from a preview
        md, _miss = _cm.finalize(md, clean_request(request or ""))
        if isinstance(meta, dict): meta["missing"] = _miss
        else: meta = {**(meta or {}), "missing": _miss}
    except Exception: guard_events.crashed("build_completeness")
    from . import copy_desk as _cds
    md = _cds.honest_slots(md, owner, finished=True)   # v6 P1-15: edits and rewrites too, not only first builds
    if tenancy.is_client():   # P9 addendum L1/L3: a member's saved deliverable never carries a bracketed placeholder (AI or template)
        from . import fallback as _fb
        from . import claim_check as _ccs   # P0-2: a saved deliverable is a build (slot lines); a title never carries a slot
        _p = _fb.member_profile(owner)
        title = re.sub(r"\s{2,}", " ", _ccs.ANY_SLOT.sub("", _fb.fill_placeholders(title, _p, place=False))).strip()
        with _ccs.mode("build"): md = _fb.fill_placeholders(md, _p)
        try:   # P1-3: one currency per offer: the member's symbol in this request, else the profile's (a relabel, never a conversion)
            from . import member_context as _mcc
            md = _mcc.one_offer_currency(md, _mcc.offer_currency(_p, request or None), request or None, _mcc.own_words(_p))
        except Exception: guard_events.crashed("build_currency")
        try:   # P9 #13: every member asset says, in plain words, which of their facts it was built from (names, never values)
            from . import member_context as _mc
            _cx = _mc.get(owner, _mc.purpose_for(skill), client_id=(meta or {}).get("client_id"))
            md = _mc.stamp(md, _cx); meta = {**(meta or {}), "built_from": _cx["built_from"], "context_used": _cx["used"],
                                             **({"built_for_client": _cx["client"]["id"]} if _cx.get("client") else {})}
        except LookupError: raise
        except Exception: guard_events.crashed("build_stamp")
    else:   # R10: the owner workspace too. Ad work is written in the account's currency (the profile's, else the ad account's), never the lessons' dollars
        try:
            from . import member_context as _mcu
            _ads = skill in _mcu.ADS_SKILLS
            _cur = _mcu.account_currency(owner, request or None, ads=_ads)
            if _cur:
                md = _mcu.ad_budget_currency(md, _cur)   # v5 P1-2: ad budgets and costs only; revenue, prices and goals keep their symbol
                meta = {**(meta or {}), "currency": _cur}
        except Exception: guard_events.crashed("build_currency")
    if skill == "offer":
        from . import export_clean
        md = export_clean.offer_copy(md, request or "")
    if "_" in md:   # t980u: no lone italic mark dangling at the end of a plain line
        from . import stat_guard as _sg3; md = _sg3.stray_marks(md)
    if skill in ("sales_call", "growth_setter") and "_(add " in md:   # t980u: a call script has at most two fill-in slots and no numbered question is a slot
        from . import stat_guard as _sg5; md = _sg5.limit_slots(md, 2)
    if skill in ("sales_call", "growth_setter"):   # t980u: no two near-identical discovery questions (after the slot pass, so the numbering is whole)
        from . import stat_guard as _sg6; md = _sg6.dedupe_questions(md)
    try:   # t980u: "Here are 8 ... openers" above a list of 3 says 3
        from . import count_fix as _cf; md = _cf.fix(md)
    except Exception: guard_events.crashed("build_count")
    if "_(add " in md:   # t980u: a fill-in slot alone on its line never renders glued to the next sentence
        from . import stat_guard as _sg2; md = _sg2.slot_spacing(md)
    src = [{**{k: e.get(k) for k in ("ref", "title", "method", "kind", "file", "lines", "quote")},
            **{k: e[k] for k in ("source_type", "source_label") if e.get(k)}} for e in used]   # item 5: course | library | third_party travels with the saved source
    # R4: the record says how many sources the document carries; with none it is marked uncited, and the document says so itself
    # A member's document never carries that note (14 Dec: the member webinar page showed "No sources cited..."): members see no source wording at all.
    member_doc = tenancy.is_client()
    meta = {**(meta or {}), "sources_count": len(src), **({} if src else {"uncited": True} if member_doc else {"uncited": True, "sources_note": UNCITED})}
    if member_doc: md = member_plain(md)
    elif not src and UNCITED not in md:
        md = md.rstrip("\n") + "\n\n_" + UNCITED + "_\n"
    try:   # audit 596beae5 items 10/11: every saved piece (builders and roles alike): stored facts only, a lead is never the business or the sender
        from . import member_facts as _mf596; title, md = _mf596.guard_deliverable(title, md, owner, request, skill)
    except Exception: guard_events.crashed("build_member_facts")
    title, md = (_ct.finish(clean_request(title)) or _skill_title(skill)), _ct.finish(md)
    request = _dreq.display_request(_dreq.ASKED.get() or request, title)   # v5 P0-6: the member's words, never the evidence or rules the builder was given
    if isinstance(meta, dict):
        for field in ("instruction", "edit"):
            if isinstance(meta.get(field),str):
                meta[field] = clean_request(meta[field])[:120]
    from . import task_events
    thread = task_events.CHAT_THREAD.get()
    if thread:
        meta = {**(meta or {}), "origin_thread": thread}
    from . import chat_capture
    drafts = member_context.TURN_DRAFTS.get()
    if member_context.PRIVATE_TURN.get() or chat_capture.ephemeral(request):
        # Negative handles are only valid during this turn, never persisted or linked.
        if drafts is None: return None
        did = -1 - len(drafts)
        drafts[did] = dict(id=did, owner=owner, skill=skill, title=title, request=request,
                           markdown=md, sources=[], meta=meta or {}, created=time.time())
        return did
    if not (meta or {}).get("edited_from") and not (meta or {}).get("root"):
        # Only reuse exact same-owner retries in the same client and demo context.
        import sqlite3
        try:
            previous = db.q("SELECT id,meta FROM deliverables WHERE owner=? AND skill=? AND demo=? AND title=? AND request=? AND markdown=? AND created>? ORDER BY id DESC LIMIT 1",
                        (owner,skill,int(demo),title[:160],request[:2000],md,time.time()-15),one=True)
        except sqlite3.OperationalError as exc:
            if "no such table: deliverables" not in str(exc):
                raise
            previous = None
        if previous and _meta_of(previous["meta"]) == (meta or {}):
            from . import sample_scope
            if sample_scope.visible("deliv", previous["id"]):
                return previous["id"]
    # Limit sentence deduplication to draft prose, never quotes or chat replies.
    md = re.sub(r"(?<!\S)([A-Z][a-z]+(?: [a-z]+){0,8}\.)(?:[ \t]+\1)+(?=\s|$)", r"\1", md)
    if meta.get("ai") is False:
        md = template_footer(md)
    did = db.x("INSERT INTO deliverables(owner,skill,title,request,markdown,sources,meta,run_id,created,demo) VALUES(?,?,?,?,?,?,?,?,?,?)",
               (owner, skill, title[:160], request[:2000], md, json.dumps(src)[:60000], _meta_json(meta), run_id, time.time(), int(demo)))
    from . import sample_scope; sample_scope.own("deliv", did)
    return did

# ---------------- orchestrator ----------------
@_mm.applies(kind='coaching', text=0, kind_arg='skills')
@_member_rules
def ask(text, user, skills=None, _started=None, playbook=None, pb_score=None, build_real=True):
    """P0-2 (fix-all 81b79317): everything built here is a BUILD for the claim check: a gap becomes one slot on its own line, never
    words inside a sentence (claim_check.mode)."""
    from . import claim_check as _ccm
    from . import ctx_scope, deck_design as _dds, grounding as _grs
    with _ccm.mode("build"), ctx_scope.scoped(_dds.MEMBER, _dds.COUNT, _grs.MEMBER_BUILD):   # PR 61 B1: whose build this is ends with it
        return _ask(text, user, skills, _started, playbook, pb_score, build_real)


def _member_words(text):
    """P0-2: the member's own words for the claim check: this request plus what they told us in the chat / memory."""
    try:
        from . import story_guard as _sg
        return ((text or "") + "\n" + (_sg.MEMBER_TEXT.get() or "")).strip()
    except Exception:
        return text or ""


def _ask(text, user, skills=None, _started=None, playbook=None, pb_score=None, build_real=True):
    text = scrub((text or "").strip())[:2000]
    if not text: raise ValueError(f"Type what you want {_brand()} to do")
    init()
    try:   # decks built in this run are drawn in this member's own look (deck_design)
        from . import deck_design as _ddm; _ddm.MEMBER.set(user.get("username") or None)
        from . import carousel_copy as _ccp; _ddm.COUNT.set(_ccp.count(text, 60))   # v5 P1-4
    except Exception: pass
    demo = bool(db.is_demo_db()) if hasattr(db, "is_demo_db") else False
    _shown_ask = _dreq.display_request(_dreq.ASKED.get() or text)
    r = Run("mbang_ai", (lambda c: c if len(c) <= 72 else c[:71].rsplit(" ", 1)[0] + "…")(_shown_ask), {"request": _shown_ask}, subject=user.get("username", ""))
    if _started: _started(r.id)
    r.plan(["Understand the request and pick the right skills"])
    if skills: ks, how = [k for k in skills if k in BY or k in EXTRA_SKILLS][:4] or ["offer"], "chosen"
    else: ks, how = r.tool("route_request", {"request": text[:200]}, lambda: route(text), plan_idx=0, summarize=lambda o: {"skills": o[0], "how": o[1]})
    if skills: r.mark(0, "done")
    plan = ["Understand the request and pick the right skills"]
    for k in ks:
        sk = skill_info(k); plan += [f"{sk['title']}: pull the playbook (SOPs + lessons)", f"{sk['title']}: write the deliverable"]
        if k in showwork.SKILLS: plan += [f"{sk['title']}: research the client and market", f"{sk['title']}: pick the angle"]
        if k == "media_buying" and not re.search(r"\bgoogle ads?\b", text, re.I): plan.append("Media buying: build a PRACTICE campaign (paused, practice account)")
        if sk.get("outbound"): plan.append(f"{sk['title']}: queue outward messages for your approval")
    plan += ["Check citations, claims and voice", "Save to Deliverables"]
    r.trace["plan"] = [{"step": member_step(p), "status": "done" if i == 0 else "todo"} for i, p in enumerate(plan)]; r._save()
    ctx_line = _context(user.get("username", ""))
    if ctx_line: r.note("Using your business profile for context.")
    if _RULES.get(): r.note(f"Member rules: {_pl.n(len(_RULES.get()), 'standing rule')} from your memory are kept in everything this writes.")
    pb = None
    if playbook:   # capmap-v1: the course playbook this request names (agent.t_build / capmap.route)
        from . import capmap
        pb = capmap.get(playbook) if isinstance(playbook, str) else playbook
        if pb: r.note(f"Following the playbook: {capmap.name_for(pb)[:90]}.")
    pbx = capmap.guidance(pb) if pb else ""
    results, i = [], 1
    for k in ks:
        sk = skill_info(k)
        _hide_titles = tenancy.is_client() or str(user.get("role") or "") == "student"
        ev = r.tool("search_playbook", {"skill": k, "sops": sk["sops"][:4]}, lambda sk=sk: ground(sk, text, ctx_line), plan_idx=i,
                    summarize=lambda e, hide=_hide_titles: ({"passages": len(e)} if hide else [f"{x['ref']} {x.get('method') or x['title']}" for x in e])); i += 1
        work = None
        if k in showwork.SKILLS:
            work, _wai = r.tool("research_client_market", {"skill": k, "public_page": bool(showwork.URL.search(text))}, lambda k=k: showwork.research(k, text, ctx_line, _fb_prof(user)), plan_idx=i,
                                summarize=lambda o: {"client": (o[0].get("client") or "")[:80], "page": (o[0].get("page") or {}).get("url"), "pains": len(o[0].get("pains") or []), "ai": o[1]}); i += 1
            r.mark(i, "doing"); r.note(f"Angle picked: {showwork.angle(work)}. {work.get('why_chosen') or ''}".strip()); r.mark(i, "done"); i += 1
        wctx = (ctx_line + " " if ctx_line else "") + (showwork.context_line(work) if work else "")
        fb = None
        if k in full_build.FULL and (llm.available() or llm._proxied()) and os.environ.get("OPERATOR_FULL_BUILD", "1") != "0":
            try:
                from . import grounding as _grb
                _grb.MEMBER_BUILD.set(bool(member_build(user)))   # read inside full_build (the tool runs in this context)
                (d, fb) = r.tool("build_full_deliverable", {"skill": k, "parallel": True}, lambda sk=sk, ev=ev, wctx=wctx: full_build.build(sk, text, ev, (wctx.strip() + pbx).strip(), r), plan_idx=i,
                                 summarize=lambda o: {"sections": len(o[0].get("sections") or []), "seconds": o[1].get("seconds"), "failed": o[1].get("failed_parts")})
                ai = True
                if len(d.get("sections") or []) < 3: fb = None   # nothing useful came back: fall through to the single-call writer
            except Exception as e:
                r.note(f"Full build hit a snag ({type(e).__name__}); writing the single-pass version instead."); fb = None
        if fb is None:
            d, ai = r.tool("write_deliverable", {"skill": k, "ai": bool(llm.available() or llm._proxied())}, lambda sk=sk, ev=ev, wctx=wctx: write(sk, text, ev, wctx.strip(), r, pbx), plan_idx=i,
                           summarize=lambda o: {"sections": len(o[0].get("sections") or []), "ai": o[1]})
        i += 1
        meta = {"ai": ai, "stage": sk["stage"], "route": how}
        if fb: meta.update({x: fb[x] for x in ("full_build", "seconds", "failed_parts", "key", "deck", "ad_package", "method_passages", "static_only") if x in fb})
        if fb and ai and not tenancy.is_client():   # long build: score the voice only (a rewrite pass would cut long scripts)
            from . import voice_gate
            v = voice_gate.score("\n\n".join(str(s.get("body") or "") for s in d["sections"][:3]), seed=len(text))
            meta["voice"] = {"score": v, "final": v, "rewritten": False, "passed": (v or 0) >= voice_gate.BAR if v is not None else None}
        elif ai and not tenancy.is_client() and os.environ.get("OPERATOR_VOICE_GATE", "1") != "0":
            from . import voice_gate
            d, meta["voice"] = voice_gate.gate_doc(d, seed=len(text) + i)
            v = meta["voice"]
            if v.get("score") is not None: r.note(f"Voice check: {v['score']:g}/10" + (f", rewritten to {v['final']:g}/10" if v.get("rewritten") else "") + f" (bar {voice_gate.BAR:g}).")
        if k == "media_buying" and re.search(r"\bgoogle ads?\b", text, re.I):
            d = {"title":"Google Ads search plan", "sections":[
                {"heading":"Search intent", "body":"Group closely related queries by intent. Separate brand searches from discovery and review negative keywords."},
                {"heading":"Budget", "body":"Confirm the daily cap before launch. Run a small search test and check conversion tracking before increasing spend."},
                {"heading":"Review", "body":"Compare cost per qualified enquiry by search term. No campaign was created."}]}
            meta["ai"] = False
        elif k == "media_buying":
            meta["practice_build"] = r.tool("mock_ads.build_practice_campaign", {"account": "act_PRACTICE_MBANGAI"}, lambda d=d: practice_build(d, text), plan_idx=i,
                                            summarize=lambda b: {"adsets": len(b["adsets"]), "status": "PAUSED"}); i += 1
        if k == "client_plan": d = _fix_plan(d, text)
        if k in ADS_KEYS and d.get("title"): d["title"] = _ad_title(str(d["title"]), sk["title"])
        if k == "webinar" and isinstance(d, dict) and not (isinstance(meta.get("deck"), dict) and meta["deck"].get("pptx")):
            _wslides = []
            try:
                _wp = {}
                try:   # the member's saved answers (offer, audience, result, pain), not words fished out of the context line
                    from . import member_context as _mcw
                    if tenancy.is_client(): _wp = _mcw.profile({"username": user.get("username", "")}) or {}
                except Exception: _wp = {}
                _wtitle, _wslides = full_build.rules_webinar_slides(request=text, ctx=wctx, who=str(_wp.get("avatar") or ""), offer=str(_wp.get("offer") or ""),
                                                                    result=str(_wp.get("result") or ""), pain=str(_wp.get("pain") or ""))
                _wkey = meta.get("key") or full_build._key(r, time.time())
                _wdeck = full_build.deck_files(_wslides, _wtitle, _wkey, footer="Edit in your own words")
                _wdeck["slides"] = len(_wslides)
                _wdeck["rules_only"] = True
                meta["deck"] = _wdeck
                meta["key"] = _wdeck.get("dir") or _wkey
            except Exception as _we:
                from . import swallowed as _sw
                _sw.note("mbang.webinar_deck", _we)
                r.note(f"Slide deck could not be saved ({type(_we).__name__}).")
            if _wslides and not any(isinstance(s, dict) and re.search(r"slide deck", str(s.get("heading") or ""), re.I) for s in (d.get("sections") or [])):
                from .slide_copy import outline
                d.setdefault("sections", []).append({"heading": f"Slide deck ({len(_wslides)} slides)", "body": outline(_wslides)})
        md, used = render(sk, d, ev, ai, allow_guarantee=_profile_guarantee(user.get("username", "")))
        try: md = no_capacity_claims(md, f"{text} {ctx_line or ''} {_profile_text(user.get('username', ''))}")
        except Exception:
            from . import swallowed as _sw
            _sw.note("mbang.no_capacity_claims"); guard_events.crashed("build_capacity_claims")
        if ai:   # fix-all P0-4: exactly N parts for an explicit count (continuation calls fill the gaps)
            md = r.tool("complete_parts", {"skill": k}, lambda sk=sk, md=md, ev=ev, wctx=wctx: fill_parts(sk, md, text, ev, wctx.strip(), r), plan_idx=None,
                        summarize=lambda o: {"chars": len(o or "")}) or md
        if k in ("onboarding", "fulfilment", "client_plan", "sales_call"): md = _uninvent(md, f"{text} {ctx_line or ''} {user.get('name') or ''}")
        try:   # R7 / R8: deterministic nets behind the brief (business_fit.py)
            from . import business_fit as _bf
            if k in ("onboarding", "fulfilment"):
                md, _ho = _bf.agency_handover(md, _bf.identity(ctx_line, clean_request(text)))
                if _ho: meta["business_fit"] = {"agency_handover_removed": _ho}; r.note(f"Business fit: {_pl.n(_ho, 'agency hand-over line')} (logins, list size, contract) removed; this business serves the public.")
            if k in ("vsl", "webinar", "ads", "copy", "funnel"):
                md, _fp = _bf.first_person(md, f"{_member_words(text)}\n{ctx_line or ''}")
                if _fp: meta["first_person_fixed"] = _fp; r.note(f"First person: {_pl.n(_fp, 'experience claim')} you never gave me were reworded or left as a slot for your own line.")
                md, _aw = _bf.audience_words(md, _bf.identity(ctx_line, clean_request(text)), f"{_member_words(text)}\n{ctx_line or ''}")   # item 8
                if _aw: meta["audience_fixed"] = _aw; r.note(f"Audience: {_pl.n(_aw, 'mention')} of 'business owners' reworded; this offer is for the public, not for businesses.")
        except Exception:
            from . import swallowed as _sw
            _sw.note("mbang.business_fit"); guard_events.crashed("build_business_fit")
        if k in ("retention", "offer", "client_plan", "onboarding", "fulfilment"): md = _unset_prices(md)
        if k in ("icp", "offer"):   # Packages 04/05: structured CPO / offer check with provenance; hypothetical figures and the retention leap never read as facts
            try:
                from . import positioning
                md, meta["positioning"] = r.tool("positioning.finish", {"skill": k}, lambda k=k, md=md: positioning.finish(k, md, user.get("username", ""), text), plan_idx=None,
                                                 summarize=lambda o: {"archetype": o[1].get("archetype"), "unknowns": len(o[1].get("unknowns") or []), "refused": len(o[1].get("refused") or [])})
            except Exception as e:
                r.note(f"Positioning check skipped ({type(e).__name__})."); guard_events.crashed("build_positioning")
        if k == "media_buying" and meta.get("practice_build"):
            b = meta["practice_build"]
            md = md.replace("\n## Sources", "\n## Practice build (mock account)\n\n" + f"Campaign **{b['campaign']['name']}** · ABO · PAUSED\n\n" + "\n".join(
                f"- Ad set **{a['name']}** · {a['daily_budget']:g}/day · PAUSED · 1 ad" for a in b["adsets"]) + f"\n\n_{b['note']}_\n\n## Sources", 1) if "\n## Sources" in md else md
        if work:
            ws0 = showwork.section(k, work)
            ws = _deoutcome(_deproof(_scrub_claims(ws0)))
            try:   # Package 03: the three scrubs drop sentences; meaning (conditions, numbers, opt-outs) comes back, pointers don't
                from . import meaning_guard as _mg
                ws = _mg.preserve_final(ws0, ws, rescrub=lambda x: _deoutcome(_deproof(_scrub_claims(x))))
            except Exception:
                from . import swallowed as _sw
                _sw.note("mbang.meaning_guard"); guard_events.crashed("build_meaning_guard")
            if k in ADS_KEYS: ws = _de_before_after(ws)
            ws = _tidy(ws)
            md = md.replace("\n## Sources", "\n" + ws + "\n## Sources", 1) if "\n## Sources" in md else md.replace("\n---\n_AI-generated", "\n" + ws + "\n---\n_AI-generated", 1)
            meta["work"] = {"angle": showwork.angle(work), "page": (work.get("page") or {}).get("url"), "image_briefs": len(work.get("image_briefs") or [])}
        from . import prospect_scan
        if k == "outreach" and not member_build(user) and prospect_scan.asked(text) and not prospect_scan.stale():   # v5 P0-7: a labelled practice list, for staff who asked for a list, never an old one
            ps = r.tool("prospect_scan.match", {"request": text[:120]}, lambda: prospect_scan.section(text), plan_idx=None, summarize=lambda s: {"rows": s.count("\n| ") - 1 if s else 0})
            if ps:
                md = md.replace("\n## Sources", "\n" + ps + "\n## Sources", 1) if "\n## Sources" in md else md.replace("\n---\n_AI-generated", "\n" + ps + "\n---\n_AI-generated", 1)
                meta["prospects"] = {"label": prospect_scan.LABEL, "rows": ps.count("\n| ") - 1}
        if k in ("ads", "media_buying"):
            from . import creatives
            briefs = [str(x.get("body") if isinstance(x, dict) else x) for s in (d.get("sections") or []) if isinstance(s, dict) and re.search(r"brief", str(s.get("heading") or ""), re.I) for x in [s]]
            if briefs and not fb: meta["creative_jobs"] = creatives.queue(briefs, "image", r.id)
            cs = None if fb else creatives.section(workspace=True)   # full builds carry their own creatives (ad package cards)
            if cs: md = md.replace("\n## Sources", "\n" + cs + "\n## Sources", 1) if "\n## Sources" in md else md.replace("\n---\n_AI-generated", "\n" + cs + "\n---\n_AI-generated", 1)
        if pb:
            from . import capmap
            md = md.replace("\n## Sources", "\n" + capmap.section(pb) + "\n## Sources", 1) if "\n## Sources" in md else md.replace("\n---\n_AI-generated", "\n" + capmap.section(pb) + "\n---\n_AI-generated", 1)
            meta["playbook"] = capmap.meta_for(pb, pb_score)
            if ai and tenancy.is_client():
                from . import member_method
                if member_method.copied(md, capmap.notes_for(pb)): meta["playbook"]["copied"] = True
            if not d.get("title") or str(d.get("title")).strip() == sk["title"]: d["title"] = f"{sk['title']}: {capmap.name_for(pb)}"[:150]
            if pb.get("needs_keys") and k != "media_buying": meta["queued"] = list(meta.get("queued") or []) + capmap.practice_actions(pb, r.id, demo)
        if _RULES.get():   # Package 03 x 20: the finished piece never contradicts the member's own opt-outs / limits
            md = honour(md); meta["memory"] = {"rules": [x["id"] for x in _RULES.get()]}
        supplied = _member_words(text)
        if k == "webinar":
            from . import webinar_copy
            price, supplied = webinar_copy.supplied(supplied, _fb_prof(user), user)
        if k in ("webinar", "vsl"):   # B3 (c0c8e26a): structural claim check on the finished script (paraphrases too), slots listed as inputs
            from . import claim_check as _cc
            md, _slots = _cc.check(md, _fb_prof(user), supplied, mode="build")
            if _slots:
                meta["claims_flagged"] = _slots
                r.note(f"Claim check: {_pl.n(len(_slots), 'kind')} of claim I can't stand behind became marked slots for you to fill.")
                if not tenancy.is_client(): meta["needs_input"] = list(dict.fromkeys(list(meta.get("needs_input") or []) + _slots)); meta["status"] = "needs_input"
        if k in ("webinar", "outreach"):   # v5 P0-7: the owner workspace too, its builds are read the same way. A4: copy that sells the member's offer says only what they told us about it
            try:
                from . import grounding as _gr, fallback as _fbg, signoff as _so
                _gp = _fb_prof(user)
                if k == "outreach":
                    md = _gr.WHO_FOR.sub(lambda _m, _gp=_gp: _fbg.placeholder_value("who it's for", _gp) or "people like you", md)
                    md = _gr.outreach_fill(md, _so.first_name(user), _fbg.placeholder_value("business name", _gp), _fbg.placeholder_value("booking link", _gp))
                md, _gone = _gr.ground(md, f"{_member_words(text)} {_profile_text(user.get('username', ''))}", clean_request(text))
                if _gone: meta["ungrounded_removed"] = len(_gone); r.note(f"Took out {_pl.n(len(_gone), 'offer detail')} nobody supplied (length, inclusions, scarcity or a result on a clock).")
            except Exception:
                guard_events.crashed("build_grounding")
        # v5 P0-7: every build, the owner workspace included. P9 addendum L1: pages and funnels built from md get the member's values too, not brackets.
        from . import fallback as _fb   # Outbound queue drafts are NOT filled: CONTENT_HOLE must still hold a draft with a hole back.
        from . import copy_repair as _crp   # v5 P1-7: a hook that stops mid-sentence is written again, before the claim checks read it
        md = _crp.mend(md, clean_request(text), write=bool(ai and not fb))
        md = _fb.fill_placeholders(_ct.finish(md), _fb_prof(user))   # v5 P0-7: guard markers go first (a safety clause beside one is kept); they are not gaps to fill
        from . import output_guard as _og   # A2/A3: every build kind, AFTER the placeholders are filled (doubled slots, dangling "[")
        md, _s2, _rm = _og.guard(md, _fb_prof(user), supplied)
        from . import claim_check as _cc2
        md = _cc2.place_slots(md, "build")[0]   # P0-2: a slot the hygiene pass left inside a sentence goes on its own line
        if _rm:
            meta["claims_flagged"] = list(dict.fromkeys(list(meta.get("claims_flagged") or []) + _s2))
            meta["claims_removed"] = int(meta.get("claims_removed") or 0) + _rm
        md = _ct.finish(md)   # v5 P0-7/P0-8: no marker, dangling bracket or sentence with a hole is ever saved
        from . import copy_desk as _cd
        md = _cd.honest_slots(md, user, finished=True)   # v6 P1-15: no blank link, no file said to be attached, no "Your Company goes here"
        from . import told_numbers as _tn, member_context as _mct
        md = _tn.fix(md, text or "", _mct.THREAD_SAID.get(), _mct.own_words(_fb_prof(user) or {}), quoting=sk.get("key") in ("review", "research", "optimise", "report"))   # v6 P2-9
        if k == "webinar":
            missing = _fb.needs_input(md)
            md = webinar_copy.clean(md, supplied, price, webinar_copy.variant(text))
            if missing:
                meta["needs_input"] = list(dict.fromkeys(missing))
                meta["status"] = "needs_input"
        need = _fb.needs_input(md)   # live fix A7: a build with gaps is "needs your input", not done
        if need: meta["needs_input"] = need; meta["status"] = "needs_input"
        results.append((sk, d, md, used, meta))
        if sk.get("outbound") and not OWN_REPORT.match(text or ""):   # fix6: the member's OWN weekly report is for them; it never drafts an email to a client
            meta["queued"] = list(meta.get("queued") or []) + r.tool("approval_queue.add", {"items": len(d.get("outbound") or [])}, lambda sk=sk, d=d: _queue_outbound(sk, d, r.id, demo), plan_idx=i,
                                    summarize=lambda ids: {"queued": len(ids)}); i += 1
            if d.get("unaddressed"): meta["unaddressed"] = int(d["unaddressed"])
    r.mark(i, "doing")
    flags = []
    for sk, d, md, used, meta in results:
        f = [x for x in guardrails.scan(_unbranded(md)) if x["group"] in ("claims", "identity")]
        meta["flags"] = [x["rule"] for x in f][:6]; flags += f
    r.mark(i, "done"); i += 1
    ids = []
    for sk, d, md, used, meta in results:
        ids.append(save(user.get("username", ""), sk["key"], scrub(str(d.get("title") or sk["title"])), text, md, used, meta, r.id, demo))
    r.mark(i, "done")
    try: built = _build_real(text, user, results, ids, r) if build_real and not _NO_BUILD.get() else []   # the chat agent builds its own (agent._make_real)   # build1: a funnel / tool ask ends in real pages, a live preview and a download pack
    except Exception:
        import traceback; traceback.print_exc(); built = []
    out = {"request": _shown_ask, "skills": ks, "route": how, "sites": built, "deliverables": [{"id": x, "skill": sk["key"], "stage": sk["stage"], "title": scrub(str(d.get("title") or sk["title"]))[:160], "flags": m.get("flags", []),
                            "practice_build": bool(m.get("practice_build")), "queued": queued_count(m.get("queued")), "missing": list(m.get("missing") or []),
                            **({"unaddressed": m["unaddressed"]} if m.get("unaddressed") else {}),
                            **({"needs_input": m["needs_input"]} if m.get("needs_input") else {}),
                            **({"claims_flagged": m["claims_flagged"]} if m.get("claims_flagged") else {})} for x, (sk, d, _md, _u, m) in zip(ids, results)], "queued": sum(queued_count(m.get("queued")) for *_, m in results),
           "ai": any(m["ai"] for *_, m in results)}
    return r.finish(out)

# ---------------- build1: real files from every build entry point ----------------
TOOL_WORD = re.compile(r"calculator|quiz|check-?list|tracker|planner|assessment|scorecard|\btool\b|intake|questionnaire|lead magnet", re.I)

def _attach(did, site):
    """Stamp the built site onto its deliverable so the Deliverables view shows the pages, preview and download pack."""
    try:
        r0 = db.q("SELECT meta FROM deliverables WHERE id=?", (did,), one=True)
        if not r0: return
        m = json.loads(r0["meta"] or "{}"); m["site"] = {"slug": site["slug"], "kind": site.get("kind"), "title": site.get("title")}
        db.x("UPDATE deliverables SET meta=? WHERE id=?", (json.dumps(m, default=str)[:20000], did))
    except Exception:
        import traceback; traceback.print_exc()

def _build_real(text, user, results, ids, r):
    from . import sites, tools_builder
    target = None
    try: tk = tools_builder.detect(text) if TOOL_WORD.search(text or "") else None
    except Exception: tk = None
    if tk: target = ("tool", tk, ids[0] if ids else None, None)
    else:
        from . import agent
        for did, (sk, d, md, used, meta) in zip(ids, results):
            kind = agent._site_kind(sk["key"], text)
            if kind: target = ("site", kind, did, (d, md)); break
    if not target: return []
    what, kind, did, doc = target
    r.trace["plan"].append({"step": "Build your private draft preview pages (download pack optional)", "status": "doing"}); r._save()
    idx = len(r.trace["plan"]) - 1
    try:
        if what == "tool":
            try: site = tools_builder.build(user, text, kind=kind)
            except ValueError as e:
                r.note(str(e)); r.mark(idx, "blocked"); return []
            if did:
                m = sites._meta(site["slug"]); m["deliverable_id"] = did
                (sites.root() / site["slug"] / "site.json").write_text(json.dumps(m))
        else:
            d, md = doc
            from . import vslfunnel, webinarrun
            if kind == "vsl" and (vslfunnel.wants_funnel(text) or vslfunnel.INTENT.search(text or "")):   # webrun: Start/Ask -> the done-for-you VSL funnel
                m = vslfunnel.build_for(user, text); m["deliverable_id"] = did; vslfunnel._save(m)
                if did: _attach(did, sites.public(m))
                st = vslfunnel.state(m, user); qa = st.get("qa") or {}
                r.note(f"Your VSL funnel is built and hosted as a private preview (quality check {qa.get('score', 0)}/100). Open it from Funnels and tap Approve & go live."); r.mark(idx, "done")
                return [sites.public(m)]
            if kind == "webinar" and webinarrun.wants_hosting(text):   # webrun: Start/Ask -> the done-for-you webinar, only when hosting was asked for (A5)
                m = webinarrun.build_for(user, text); m["deliverable_id"] = did; webinarrun._save(m)
                if did: _attach(did, sites.public(m))
                st = webinarrun.state(m, user)
                r.note(f"Your webinar is built and hosted as a private preview for {st['event']['starts_label']} (quality check {st['qa']['score']}/100). "
                       "Open it from Webinars and tap Approve & go live; I run it from there and every reminder waits for your OK."); r.mark(idx, "done")
                return [sites.public(m)]
            from . import site_ask
            site = sites.build(kind, user, md or "", scrub(str(d.get("title") or "")), deliverable_id=did, ask=text, facts=site_ask.facts(text))
            if kind == "webinar":
                try:
                    from . import agent; agent._link_webinar_event(site, user, text)
                except Exception:
                    import traceback; traceback.print_exc()
        site = sites.go_live(site, user, ask=text)   # t228u + F-143: live only when the request asked to publish; otherwise a private draft preview
        _pend = bool((site.get("publish_pending") or {}).get("status") == "awaiting")   # audit 596beae5 item 1: the ask to publish became an approval card
        if did: _attach(did, site)
        site = sites.public(sites._meta(site["slug"]))
        from . import turn_evidence
        turn_evidence.record_site(site.get("url"), site.get("zip"))
        k = site.get("kit") or {}
        live = (site.get("published") or {}).get("url")
        r.note((f"Your funnel is live: {live}" if live else f"Built {_pl.n(len(site.get('pages') or []), 'real page')} for {site['title']} as a draft preview only you can open from the card. "
                + ("Publishing is waiting on its approval card: it goes live when the workspace owner taps Approve" if _pend else "Say 'publish it' when you want it live"))
               + (". A copy can be downloaded too (optional)." if k else ".")
               + (" The page copy is built from your business profile; edit any line before it goes live." if k.get("fallback") else ""))
        r.mark(idx, "done")
        return [site]
    except Exception as e:
        from . import paused_builds
        if isinstance(e, paused_builds.NeedsConfirm):   # E2: the script above is built and charged; hosting it is a separate, optional step
            r.note("Your script is built (charged above). Optional next step: " + (e.row.get("message") or "")); r.mark(idx, "todo"); return []
        if isinstance(e, paused_builds.BuildPaused):   # 0 credits: the answers are kept and it builds by itself after a top-up
            r.note(e.row.get("message") or "Paused: out of credits."); r.mark(idx, "blocked"); return []
        import traceback; traceback.print_exc()
        r.note(f"The pages didn't build this time ({type(e).__name__}); the document is saved."); r.mark(idx, "error"); return []

# Older saved docs carried a visible "not covered" disclaimer; provenance is metadata now, so it is relabelled on read.
_LEGACY_BP = re.compile(r"##\s*Not from the lessons\s*[—-]\s*best practice\s*\n+(?:_[^_\n]*(?:don't|do not) cover[^_\n]*_\s*\n+)?")
def skill_info(key):
    descriptor = BY.get(key) or EXTRA_SKILLS.get(key) or {}
    title = descriptor.get("title") or "Document"
    return {"key": key, "title": title, "stage": title, "queries": [], "sops": [], "lessons": [],
            "sections": ["Draft"], "makes": title, **descriptor}


EXTRA_SKILLS = {"playbook": {"title": "Playbook", "stage": "Playbook"}}   # capmap-v1: non-builder course playbooks (capmap.run)
# LB-13 (F-29): a card never shows a raw skill id ("METHOD_LAB", "operator_draft"); method-lab outputs are named by what they are
_ML_TITLE = {"hooks": "Hooks", "headlines": "Headlines", "headline_score": "Headline score", "ad_check": "Ad check", "market_stage": "Market stage",
             "persona": "Buyer persona", "convo_audit": "Conversation audit", "sop": "SOP"}
def _skill_title(skill, meta=None):
    sk = BY.get(skill) or EXTRA_SKILLS.get(skill)
    if sk and sk.get("title"): return sk["title"]
    if skill == "method_lab":
        return next((t for k, t in _ML_TITLE.items() if k in (meta or {})), "Marketing tool")
    if skill == "operator_draft": return "Draft"
    return str(skill or "").replace("_", " ").replace("-", " ").strip().capitalize() or "Document"
def _row(r):
    if not r: return None
    d = dict(r); d["title"] = clean_request(d.get("title") or _skill_title(d.get("skill"))); d["request"] = _dreq.display_request(d.get("request"), d["title"]); d["sources"] = json.loads(d.get("sources") or "[]"); d["meta"] = json.loads(d.get("meta") or "{}")
    d["title"] = _ct.finish(d["title"]) or _skill_title(d.get("skill"))
    if d.get("markdown"): d["markdown"] = _ct.finish(d["markdown"])   # v5 P0-7: pieces saved with markers read clean, here and in every export
    if d.get("markdown"): d["markdown"] = _LEGACY_BP.sub(f"## {BP}\n\n", d["markdown"])   # docs saved before the 03:11 order
    if d.get("markdown"):   # B6: assets saved before the seed filter never show QA seed text ("QA test ... (fake ...)"): those lines are hidden
        from . import workers as _wk
        if _wk.SEED_RX.search(d["markdown"]): d["markdown"] = "\n".join(l for l in d["markdown"].split("\n") if not _wk.SEED_RX.search(l))
    if tenancy.is_client():   # documents saved before 14 Dec carry the note in their text and meta: a member never reads it
        if d.get("markdown") and UNCITED in d["markdown"]: d["markdown"] = member_plain(d["markdown"])
        if isinstance(d.get("meta"), dict): d["meta"].pop("sources_note", None)
    sk = BY.get(d["skill"]) or EXTRA_SKILLS.get(d["skill"]) or {}
    d["stage"] = sk.get("stage", ""); d["skill_title"] = _skill_title(d["skill"], d["meta"]); return d

def deliverable(did, owner=None):
    if isinstance(did, int) and did < 0:
        from . import member_context
        draft = (member_context.TURN_DRAFTS.get() or {})[did]
        if owner and owner != draft["owner"]: raise KeyError(did)
        return draft
    init()
    r = db.q("SELECT * FROM deliverables WHERE id=?" + (" AND owner=?" if owner else ""), (did, owner) if owner else (did,), one=True)
    if not r: raise KeyError(did)
    from . import sample_scope
    if not sample_scope.visible("deliv", did): raise KeyError(did)
    return _row(r)

def _meta_json(meta, cap=20000):
    """t978u: cutting the JSON at 20000 chars left invalid JSON that broke opening and listing the piece; drop the biggest keys instead."""
    m = dict(meta or {}); j = json.dumps(m, default=str)
    while len(j) > cap and m:
        big = max(m, key=lambda k: len(json.dumps(m[k], default=str))); m.pop(big); m["meta_trimmed"] = True; j = json.dumps(m, default=str)
    return j

def queued_count(v):
    """t978u: meta "queued" is a list of queue rows for builds but a plain count for content calendars; len(int) broke the whole library list."""
    if isinstance(v, (list, tuple, set, dict)): return len(v)
    try: return max(0, int(v or 0))
    except (TypeError, ValueError): return 0

def _meta_of(raw):
    try: m = json.loads(raw or "{}")
    except (TypeError, ValueError): return {}
    return m if isinstance(m, dict) else {}

def deliverables(owner=None, skill=None, limit=60, *, for_client=None):
    init()
    sql, a = "SELECT id,owner,skill,title,request,created,demo,meta,run_id FROM deliverables WHERE 1=1", []
    if owner: sql += " AND owner=?"; a.append(owner)
    if skill: sql += " AND skill=?"; a.append(skill)
    if for_client is not None:
        sql += " AND COALESCE(CASE WHEN json_valid(meta) THEN coalesce(json_extract(meta, '$.built_for_client'),json_extract(meta,'$.client_id'),json_extract(meta,'$.for_client'),json_extract(meta,'$.chat_client')) END, '')=?"
        a.append(for_client)
    rows = db.q(sql + " ORDER BY id DESC LIMIT ?", (*a, int(limit)))
    from . import sample_scope; _hid = sample_scope.hidden("deliv")
    if _hid: rows = [r for r in rows if str(r["id"]) not in _hid]
    out = []
    for r in rows:
        d = dict(r); d["title"] = clean_request(d["title"]); d["request"] = _dreq.display_request(d.get("request"), d["title"]); m = _meta_of(d.pop("meta")); sk = BY.get(d["skill"]) or EXTRA_SKILLS.get(d["skill"]) or {}
        d.update(root=int(m.get("root") or m.get("edited_from") or r["id"]), version=int(m.get("version") or 1), stage=sk.get("stage", ""), skill_title=_skill_title(d["skill"], m), ai=bool(m.get("ai")), queued=queued_count(m.get("queued")), practice=bool(m.get("practice_build")))
        out.append(d)
    return out

def delete(did, owner=None):
    deliverable(did, owner); db.x("DELETE FROM deliverables WHERE id=?", (did,)); return {"deleted": did}

# ---------------- export ----------------
def _inline(s):
    import html
    s = html.escape(s)
    s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s); s = re.sub(r"(?<![\w*])_(.+?)_(?!\w)", r"<em>\1</em>", s)
    s = re.sub(r"\*(.+?)\*", r"<em>\1</em>", s); s = re.sub(r"`(.+?)`", r"<code>\1</code>", s)
    return re.sub(r"\[((?:S\d+)(?:, S\d+)*)\]", r'<sup class="c">[\1]</sup>', s)

def to_html(md, title):
    import html
    out, lst = [], None
    from .member_face import presentation
    title = presentation(title)
    lines = iter(enumerate(presentation(member_plain(md)).splitlines()))
    for i,line in lines:
        if line.lstrip().startswith("```"):
            if lst: out.append(f"</{lst}>"); lst=None
            code=[]
            for _,raw in lines:
                if raw.lstrip().startswith("```"): break
                code.append(html.escape(raw))
            out.append("<pre><code>"+"\n".join(code)+"</code></pre>")
            continue
        if re.fullmatch(r"\s*\|.*\|\s*",line):
            if lst: out.append(f"</{lst}>"); lst=None
            if not out or not out[-1].endswith("</table>"): out.append("<table></table>")
            if re.fullmatch(r"[\s|:\-]+",line): continue
            tag = "th" if out[-1]=="<table></table>" else "td"
            cells = "".join(f"<{tag}>{_inline(x.strip())}</{tag}>" for x in line.strip()[1:-1].split("|"))
            out[-1] = out[-1][:-8]+"<tr>"+cells+"</tr></table>"
            continue
        m = re.match(r"^\s*(#{1,4})\s+(.*)", line); b = re.match(r"^\s*[-*]\s+(.*)", line); n = re.match(r"^\s*\d+[.)]\s+(.*)", line)
        if lst and not ((lst == "ul" and b) or (lst == "ol" and n)): out.append(f"</{lst}>"); lst = None
        if m: out.append(f"<h{len(m.group(1))}>{_inline(m.group(2))}</h{len(m.group(1))}>")
        elif b or n:
            want = "ul" if b else "ol"
            if lst != want: out.append(f"<{want}>"); lst = want
            out.append(f"<li>{_inline((b or n).group(1))}</li>")
        elif line.strip() == "---": out.append("<hr>")
        elif line.strip().startswith(">"): out.append(f"<blockquote>{_inline(line.strip()[1:].strip())}</blockquote>")
        elif line.strip(): out.append(f"<p>{_inline(line)}</p>")
    if lst: out.append(f"</{lst}>")
    css = ("body{font:15px/1.6 Georgia,'Times New Roman',serif;color:#16181d;max-width:720px;margin:48px auto;padding:0 28px}h1{font-size:30px;line-height:1.15;margin:0 0 6px}"
           "h2{font:600 13px/1.4 -apple-system,Segoe UI,sans-serif;letter-spacing:.08em;text-transform:uppercase;color:#555;margin:32px 0 8px;border-top:1px solid #ddd;padding-top:18px}"
           "sup.c{font:600 10px sans-serif;color:#9a5b00}li{margin:4px 0}hr{border:0;border-top:1px solid #ddd;margin:32px 0}blockquote{border-left:3px solid #ccc;margin:0;padding-left:14px;color:#444}"
           "@media print{body{margin:0 auto}.noprint{display:none}}")
    css += "table{border-collapse:collapse;width:100%}td,th{border:1px solid #bbb;padding:.4rem;text-align:left}pre{white-space:pre-wrap;overflow-wrap:anywhere}th{background:#f4f4f4}"
    return (f"<!doctype html><html lang=en><head><meta charset=utf-8><title>{html.escape(title)}</title><style>{css}</style></head><body>"
            f"<p class=noprint style='font:13px sans-serif;color:#666'>Use your browser's Print → Save as PDF.</p>{''.join(out)}"
            "<script>if(location.search.indexOf('print=1')>=0)setTimeout(function(){print()},300)</script></body></html>")

import contextvars as _cv
_NO_BUILD = _cv.ContextVar("mbang_no_build", default=False)
def run_chat(*a, **k):
    """build1: the chat agent's call: no page build here (agent._make_real builds and attaches its own), so one ask = one site."""
    t = _NO_BUILD.set(True)
    try: return run(*a, **k)
    finally: _NO_BUILD.reset(t)

@_mm.applies(kind='coaching', text=0, kind_arg='skills')
def run(text, user, skills=None, _started=None, playbook=None, pb_score=None, build_real=True):
    """AI gating: real budget -> real AI; the pitch demo database -> the owner's existing budget via demo_proxy (daily cap, deadline,
    switch-off); otherwise rules-only, labelled. The budget setting is never changed here."""
    from . import ctx_scope, output_guard as _og0
    with ctx_scope.scoped(_og0.PROFILE):   # PR 61 B2: the price check of this build is not the next reply's
        _og0.use_profile((user or {}).get("username", "") if isinstance(user, dict) else str(user or ""))   # A3.1/A2: proof facts + guard price check
        return _run_ai(text, user, skills, _started, playbook, pb_score, build_real)


def _run_ai(text, user, skills, _started, playbook, pb_score, build_real):
    if not llm.available() and db.is_demo_db():
        from . import demo_ai
        if demo_ai.on():
            with llm.demo_proxy(90.0): return ask(text, user, skills, _started, playbook, pb_score, build_real)
    if not llm.available():
        with llm.offline(): return ask(text, user, skills, _started, playbook, pb_score, build_real)
    return ask(text, user, skills, _started, playbook, pb_score, build_real)

# ---------------- customise with AI (perfect-v1, t208u): every built piece can be revised by instruction, rebuilt from scratch, or rebuilt on the method ----------------
MODES = {"edit": "Apply my changes", "rewrite": "Rewrite it fully with my instructions", "method": "Rebuild it on the method"}

def _root_of(d):
    m = d.get("meta") or {}
    return int(m.get("root") or m.get("edited_from") or d["id"])

def versions(did, owner=None):
    """Every version of one piece (the original and each revision), oldest first."""
    d = deliverable(did, owner); root = _root_of(d)
    sql, a = "SELECT id,title,created,meta FROM deliverables WHERE skill=?", [d["skill"]]
    if owner: sql += " AND owner=?"; a.append(owner)
    out = []
    for r in db.q(sql + " ORDER BY id", tuple(a)):
        m = json.loads(r["meta"] or "{}")
        if r["id"] == root or int(m.get("root") or m.get("edited_from") or 0) == root:
            out.append({"id": r["id"], "title": clean_request(r["title"]), "created": r["created"], "version": int(m.get("version") or (1 if r["id"] == root else 2)),
                        "mode": m.get("mode") or ("edit" if m.get("edited_from") else "build"), "instruction": _dreq.display_request(str(m.get("instruction") or m.get("edit") or "Build"), r["title"])[:120], "ai": bool(m.get("ai"))})
    return out

def _next_version(d, owner):
    return max([v["version"] for v in versions(d["id"], owner)] or [1]) + 1

def _vtitle(t, n):
    t = re.sub(r"\s*\((?:edit \d+|v\d+)\)$", "", t or ""); return f"{t} (v{n})"[:160]

def _edit_doc(d, instr):
    """Targeted edit: the smallest set of exact replacements. Returns (markdown, changes, summary)."""
    md = d.get("markdown") or ""
    from . import section_edit
    target = section_edit.ITEM.search(instr)
    if target:
        return section_edit.apply(md, instr, target, _edit_body)
    return _edit_body(md, instr)


def _edit_body(md, instr):
    out, _ = llm.chat(tools.persona("copy") + "\nYou edit an existing deliverable. Apply the instruction with the smallest set of exact text replacements; a broad instruction "
                      "(tone, angle, emphasis) may need up to 12 replacements across the document. Keep headings, structure, [S#] citations and placeholders. "
                      "Never add results, testimonials, income figures, guarantees or scarcity. Never name or speak as a real person. "
                      "Return JSON {\"edits\":[{\"find\":\"exact substring copied from the document\",\"replace\":\"new text\"}],\"summary\":\"one line: what changed\"}. Max 12 edits.",
                      f"INSTRUCTION: {instr}\n\nDOCUMENT:\n{md[:30000]}", json_mode=True, max_tokens=4000, temperature=0.4)
    new, changes = md, []
    for e in (out.get("edits") or [])[:12] if isinstance(out, dict) else []:
        f, r_ = str(e.get("find") or ""), str(e.get("replace") or "")
        if f and f in new and f != r_:
            new = new.replace(f, r_, 1); changes.append({"before": f[:400], "after": r_[:400]})
    return new, changes, str((out or {}).get("summary") or "")[:300] if isinstance(out, dict) else ""

@_member_rules
def revise(did, instruction, user, mode="edit", _started=None):
    """Customise one piece with AI. edit = targeted changes; rewrite = a fresh full version that follows the instruction; method = rebuilt
    step by step on the programme's method from the sources (cited for the owner; buyer workspaces get the method unnamed). Every result is a
    NEW version; the original is kept. AI only: when the AI is unavailable nothing changes and the reply says so (never a silent template)."""
    from .runtime import scrub as _scrub
    owner = None if user.get("role") in ("owner", "coach") else user.get("username")
    d = deliverable(did, owner)
    instr = _scrub(str(instruction or "").strip())[:800]
    mode = mode if mode in MODES else "edit"
    if not instr and mode == "edit": raise ValueError("Tell me what to change, e.g. 'make the offer section more direct'.")
    sk = skill_info(d["skill"])
    if mode in ("rewrite", "method"):
        prev = re.sub(r"\n## Sources.*", "", d.get("markdown") or "", flags=re.S)[:1400]
        base = clean_request(d.get("request") or sk["title"])[:500]
        how = ("Rewrite it as a completely fresh, fully custom version for my business" if mode == "rewrite" else
               "Use the proven approach")
        text = (f"{base}. {how}." + (f" My instructions: {instr}" if instr else "") +
                f"\n\nEarlier in this chat (the previous version, for context only; change what my instructions ask): {prev}")[:2000]
        _tok = _dreq.ASKED.set(_dreq.display_request(d.get("request"), d["title"]))   # a new version keeps the original ask, not the rewrite rules
        try: out = ask(text, user, [d["skill"]], _started)
        finally: _dreq.ASKED.reset(_tok)
        ids = [x["id"] for x in (out.get("deliverables") or [])]
        if ids:
            n = _next_version(d, owner); nid = ids[0]; row = deliverable(nid)
            m = dict(row.get("meta") or {}); m.update(root=_root_of(d), parent=d["id"], version=n, mode=mode, instruction=instr)
            db.x("UPDATE deliverables SET meta=?, title=? WHERE id=?", (json.dumps(m, default=str)[:20000], _vtitle(d["title"], n), nid))
            out["deliverables"][0]["title"] = _vtitle(d["title"], n)
            out.update(revised_from=d["id"], version=n, mode=mode)
            if not out.get("ai"): out["fallback"] = "AI was unavailable, so this version was assembled from the template material. Try again when AI is back for a fully custom version."
        return out
    r = Run("mbang_revise", f"Customise: {d['title']}"[:80], {"deliverable": d["id"], "instruction": instr, "mode": mode}, subject=user.get("username", ""))
    if _started: _started(r.id)
    r.plan([f"Apply your changes to {d['title']}", "Check claims and accuracy", "Save as a new version"])
    if not (llm.available() or llm._proxied()):
        r.mark(0, "blocked"); r.note("AI is unavailable right now, so nothing was changed. Your current version is untouched.")
        return r.finish({"error": "ai_off", "message": "AI is unavailable right now, so nothing was changed. Your current version is untouched; try again in a minute.", "deliverables": []}, status="error")
    try:
        new, changes, summary = r.tool("llm.edit_deliverable", {"instruction": instr[:120]}, lambda: _edit_doc(d, instr), plan_idx=0,
                                       summarize=lambda o: {"changes": len(o[1])})
        r.llm_used.append("revise")
    except llm.LLMError as e:   # the targeted edit failed (often a long piece + broad instruction): write a full new version instead
        r.note(llm.member_visible_fallback(e)); new, changes, summary = None, [], ""
    if not changes:   # a broad instruction the replacements couldn't place: do a full rewrite with it instead of failing
        r.note("That change touches the whole piece, so I'm writing a full new version with it.")
        try: out = revise(did, instr, user, "rewrite", None)
        except llm.LLMError: out = {}
        if not out.get("deliverables"):
            return r.finish({"error": "ai_off", "message": "AI didn't answer this time, so nothing was changed. Your current version is untouched; try again in a minute.", "deliverables": []}, status="error")
        return r.finish(dict(out, redirect="rewrite"), status="done")
    from . import agent
    new = agent._clean_keep_refs(new, d["skill"]); r.mark(1, "done")
    n = _next_version(d, owner)
    meta = dict(d.get("meta") or {}); meta.pop("deck", None)
    meta.update(root=_root_of(d), parent=d["id"], version=n, mode="edit", instruction=instr, ai=True, changes=changes[:8], change_summary=summary)
    nid = save(user.get("username", ""), d["skill"], _vtitle(d["title"], n), d.get("request") or instr, new, d.get("sources") or [], meta, r.id, bool(db.is_demo_db()))
    r.mark(2, "done")
    return r.finish({"deliverables": [{"id": nid, "skill": d["skill"], "title": _vtitle(d["title"], n)}], "revised_from": d["id"], "version": n, "mode": "edit",
                     "changes": changes[:8], "summary": summary, "ai": True})

def run_revise(did, instruction, user, mode="edit", _started=None):
    """Same AI gating as run(): real budget, else the pitch demo's capped proxy, else offline (revise then says nothing changed)."""
    if not llm.available() and db.is_demo_db():
        from . import demo_ai
        if demo_ai.on():
            with llm.demo_proxy(90.0): return revise(did, instruction, user, mode, _started)
    if not llm.available():
        with llm.offline(): return revise(did, instruction, user, mode, _started)
    return revise(did, instruction, user, mode, _started)
