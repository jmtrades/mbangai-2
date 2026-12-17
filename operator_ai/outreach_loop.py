"""Approval-gated outreach loop (Junior voice stack item 3, 23 Oct 2026).

End-to-end on the PRACTICE / MOCK path only:
  opener (Instagram DM) → value follow-ups → call booking → show-up ladder.

Every outgoing draft lands in the existing approval queue. Approving an Instagram DM
"delivers" it on the MOCK transport only (channel_messages.delivered_mock). Nothing
leaves the app; email is never used for outreach; live Meta/IG needs a vault key later.

Prospect-facing copy follows standing rules: one blunt money sentence with the fixed
$50k-$100k a month range, no setup fees/pricing talk, no questions/pleasantries in
openers, targets = established high-ticket info/coaching businesses, banned names scrubbed.
"""
from __future__ import annotations
from . import swallowed as _sw   # audit 596beae5 item 31: swallowed exceptions on outbound paths are logged

import json, logging, re, time
from . import db, guardrails, channels
from . import followup_cadence as _FC   # G22
from .agents import sales as sales_agent
from .agents.common import next_slots
from .runtime import scrub

_log = logging.getLogger("operator_ai.outreach")
GO_LIVE_IG = "needs a Meta/Instagram Graph API key + approval"
CHANNEL = "instagram"  # mock transport key (channels.LABEL / deliver_mock)
SCHEMA = """
CREATE TABLE IF NOT EXISTS outreach_loops(
  id INTEGER PRIMARY KEY,
  prospect_id TEXT, brand TEXT, observation TEXT, channel TEXT, lever TEXT,
  stage TEXT, steps TEXT, by TEXT, created REAL, updated REAL, demo INTEGER DEFAULT 1
);
CREATE TABLE IF NOT EXISTS outreach_practice_prospects(
  id TEXT PRIMARY KEY, brand TEXT, niche TEXT, offer TEXT, signal TEXT, fit TEXT, created REAL, demo INTEGER DEFAULT 1
);
"""

# Fictional high-ticket info/coaching brands for the practice path (never real people).
PRACTICE_PROSPECTS = [
    {"id": "practice-0142", "brand": "Northside Physio Lab", "niche": "run-coach physio for marathoners",
     "offer": "12-week high-ticket run rehab programme", "signal": "running Meta ads to a free class",
     "fit": "established high-ticket coaching, webinar/VSL path"},
    {"id": "practice-0143", "brand": "Summit Sales Academy", "niche": "B2B closer training",
     "offer": "8-week high-ticket closer cohort", "signal": "weekly live webinar + calendar bookings",
     "fit": "info product, booked-call funnel"},
    {"id": "practice-0144", "brand": "ClearPath Coaching", "niche": "executive career coaching",
     "offer": "90-day high-ticket coaching retainer", "signal": "active Ad Library presence, VSL on site",
     "fit": "personal-brand coaching business"},
]

STAGES = ("new", "opener_queued", "opener_sent", "followup_queued", "followup_sent",
          "booking_queued", "booked", "ladder_queued", "showed", "closed", "stopped")

def init():
    c = db.conn(); c.executescript(SCHEMA); c.commit(); c.close()
    from . import live_ops
    if live_ops.no_fakes(): return   # fictional practice prospects exist only in the pitch demo database
    for p in PRACTICE_PROSPECTS:
        if not db.q("SELECT id FROM outreach_practice_prospects WHERE id=?", (p["id"],), one=True):
            db.x("INSERT INTO outreach_practice_prospects(id,brand,niche,offer,signal,fit,created,demo) VALUES(?,?,?,?,?,?,?,1)",
                 (p["id"], p["brand"], p["niche"], p["offer"], p["signal"], p["fit"], time.time()))


def _demo():
    from . import live_ops
    return not live_ops.real()


def practice_prospects():
    init()
    from . import live_ops
    if live_ops.no_fakes():
        rows = db.q("SELECT * FROM outreach_practice_prospects WHERE coalesce(demo,0)=0 ORDER BY id")
        return {"prospects": rows, "note": "No sample prospects here. Add a real brand you found (the prospect finder researches public pages "
                "and cites them). Nothing is sent without your approval.", "go_live": GO_LIVE_IG, "empty": not rows}
    rows = db.q("SELECT * FROM outreach_practice_prospects ORDER BY id")
    return {"prospects": rows, "note": "Fictional practice prospects only. ICP: established high-ticket info/coaching. Nothing is sent.",
            "go_live": GO_LIVE_IG}


# ---------- draft helpers (shared with Studio + Lead Rescue) ----------
# P9 #8: in a member workspace the drafts come from THAT member's own profile (offer, who they help, result, pain, tone),
# never the owner's agency pitch ("grow through webinars"). The owner workspace keeps its agency line as its own profile.
_PER = r"(?:\s*/\s*(?:mo|mth|month|yr|year|wk|week)\b|\s*(?:a|an|per)\s+(?:month|year|week)\b)?"
_MONEY = re.compile(r"[$£€]\s?\d[\d,.]*\s?[kKmM]?" + _PER + r"|\b\d[\d,.]*\s?(?:k|K)\b" + _PER + r"|\b\d[\d,.]*\s*(?:dollars|pounds|euros)\b")

def member_profile(user=None):
    """The member's saved profile in a member workspace; None in the owner workspace (agency default applies there)."""
    from . import tenancy
    if not tenancy.is_client(): return None
    try:
        if not user:
            r = db.q("SELECT username FROM users WHERE role='owner' ORDER BY id LIMIT 1", one=True)
            user = r and r["username"]
        from . import member_context as _mc; return _mc.profile(user or "-")   # P9 #13
    except Exception:
        return {}

# P0-2 (fix-all 81b79317): after a money removal "fitness coaches doing $20k/mo" left "fitness coaches doing /mo". The period words
# ("/mo", "/month", "per month", "a month", "a year", "monthly") and the verb that carried the figure ("doing", "making") go too.
_DANGLING = re.compile(r"(?:\s+|^)(?:from|for|at|of|only|just|starting|around|about|over|under|up to|to|in|by|with|and|or|doing|making|earning|generating|"
                       r"turning over|bringing in|clearing|hitting|on)$|\s*/\s*(?:mo|mth|month|yr|year|wk|week)$|\s+(?:per|a|an|each)\s+(?:month|year|week)$"
                       r"|\s+(?:monthly|yearly|annually|a month|per month)$", re.I)
_UNIT_LEFT = re.compile(r"(?<![\w/])/\s*(?:mo|mth|month|yr|year|wk|week)\b\.?", re.I)

def _clean(v, n=120):
    t = scrub(str(v or "")).strip()
    had_money = bool(_MONEY.search(t))
    t = _MONEY.sub("", t).replace("?", "").strip(" ,.;:-")
    if had_money: t = _UNIT_LEFT.sub("", t)   # a "/mo" left in the middle ("doing /mo who want…")
    t = re.sub(r"\s{2,}", " ", t)
    t = t[:n].rstrip(" ,.;:-")
    if had_money:   # B13: "webinar funnels from £2,000" -> "webinar funnels", never "... from"
        for _ in range(4): t = _DANGLING.sub("", t).rstrip(" ,.;:-")
    return t

def member_voice(prof):
    """Member context used by every outreach draft: what they sell, to whom, the result and the problem it removes."""
    p = prof or {}
    offer = _clean(p.get("offer"), 90)
    if re.match(r"^[A-Za-z][A-Za-z ]{2,40}:\s", offer): offer = offer.split(":", 1)[1].strip()   # "Main offer: X" -> X (keeps "1:1")
    who = _clean(p.get("avatar") or p.get("niche"), 80)
    result = "" if _MONEY.search(str(p.get("result") or "")) else _clean(p.get("result"), 90)   # an income result never reaches prospect copy
    pain = _clean(p.get("pain") or p.get("bottleneck"), 90)
    sells_webinars = bool(re.search(r"\bwebinar", " ".join(str(p.get(k) or "") for k in ("offer", "niche", "channels", "funnel", "deliverables")), re.I))
    missing = [k for k, v in (("offer", offer), ("avatar", who)) if not v]
    return {"offer": offer, "who": who, "result": result, "pain": pain, "mechanism": _clean(p.get("mechanism"), 60),
            "tone": _clean(p.get("tone"), 60), "name": _clean(p.get("business_name"), 60), "sells_webinars": sells_webinars, "missing": missing}

def _lc(t): return t[:1].lower() + t[1:] if t and t.strip() and not any(c.isupper() for c in t.split()[0][1:]) else t

# B13: the rules-only (built-in) lines must read as clean sentences whatever shape the member typed: an observation may be a noun
# phrase ("your last post") or a clause ("their booking page has no prices"); a result may be a verb phrase ("get through the workday")
# or a noun phrase ("more booked calls"). Old copy glued them in raw: "X stood out because your last post.", "use to avoid no clients yet".
_PRON = ((r"\bthey're\b", "you're"), (r"\bthey've\b", "you've"), (r"\bthey'll\b", "you'll"), (r"\btheirs\b", "yours"),
         (r"\btheir\b", "your"), (r"\bthemselves\b", "yourself"), (r"\bthem\b", "you"), (r"\bthey\b", "you"))
_SAW = re.compile(r"^(?:(?:i|we)\s+)?(?:(?:just|recently)\s+)?(?:saw|seen|see|noticed|notice|read|watched|loved|liked|spotted|found)\s+(?:that\s+)?", re.I)
_NOUNISH = {"a", "an", "the", "more", "less", "fewer", "better", "their", "your", "my", "our", "no", "zero", "consistent", "steady",
            "real", "full", "fuller", "bigger", "higher", "lower", "faster", "stronger", "clear", "clearer", "booked", "regular"}

def _observed(observation):
    """'their reel on pacing' / 'I saw their reel' / 'your last post' -> 'your reel on pacing' (said to the prospect, second person)."""
    o = _clean(observation, 110)
    if not o: return ""
    o = _SAW.sub("", o).strip()
    if not o: return ""
    if not o[:2].isupper(): o = o[:1].lower() + o[1:]
    for rx, rep in _PRON: o = re.sub(rx, rep, o, flags=re.I)
    return o

def _result_phrase(r):
    """A result the member typed, made to follow 'I help <who>': verb phrase as is, noun phrase after 'get', -ing after 'with'."""
    r = re.sub(r"^(?:to|so (?:that )?they (?:can )?|help(?:ing)?(?: them)?(?: to)?)\s+", "", _lc(r or ""), flags=re.I).strip()
    if not r: return ""
    first = r.split()[0].lower()
    if first in _NOUNISH or re.match(r"^\d", first): return f"get {r}"
    if first.endswith("ing") and first not in ("bring",): return f"with {r}"
    return r

def _what(v):
    if v["who"] and v["result"]: what = f"I help {_lc(v['who'])} {_result_phrase(v['result'])}"
    elif v["who"] and v["offer"]: what = f"I help {_lc(v['who'])} with {_lc(v['offer'])}"
    elif v["offer"]: what = f"I run {_lc(v['offer'])}"
    else: what = "I work with businesses like yours"
    if v["mechanism"]: what += f" using {v['mechanism']}"
    return what

def member_opener_line(brand, v, observation=""):
    """One statement, no question, no pleasantry, no figure: what the member does, for whom, and why this prospect."""
    obs = _observed(observation)
    line = _what(v)
    if obs:
        line += f", and I noticed {obs}"
    elif brand and brand != "your business" and not v["mechanism"]:
        line += f" — potentially a good fit for {brand}"
    line += "."
    return re.sub(r"\s{2,}", " ", line).replace(",,", ",").replace("..", ".")

def _member_ask(v):
    return "What do you sell, and who is it for?" if v["missing"] else None


def _guard(body, **kw):
    g = guardrails.check(body, prospect=True, **kw)
    return {"blocked": g["blocked"], "flags": [{"rule": f["rule"], "match": f["match"]} for f in g["flags"]]}

def _member_opener(brand, observation, prof):
    v = member_voice(prof); brand = scrub((brand or "").strip())[:80] or "your business"
    body = member_opener_line(brand, v, observation)
    out = {"body": body, "brand": brand, "channel": "member", "lever": _clean(observation, 110) or v["pain"] or "", "figure": None,
           "observation": _clean(observation, 160), "guard": _guard(body, opener=True), "member": True, "from_profile": [k for k in ("offer", "who", "result", "pain", "mechanism") if v[k]],
           "rule": "One plain opening sentence about YOUR offer and who you help. No dollar or income figure. No questions, no pleasantries, no links on cold openers."}
    if v["missing"]: out.update(missing=v["missing"], ask=_member_ask(v))
    return out

def draft_opener(brand, observation="", channel="webinars", lever=None, qualified=True, profile=None):
    """Junior standing format: one blunt money sentence. No questions, no pleasantries, no links on cold openers.
    P9 #8: in a member workspace (or with an explicit profile) the line is built from the member's own offer and audience."""
    prof = profile if profile is not None else member_profile()
    if prof is not None: return _member_opener(brand, observation, prof)
    brand = scrub((brand or "your programme").strip())[:80] or "your programme"
    ch = "webinars" if (channel or "").lower().startswith("web") else "ads"
    if not lever:
        obs = (observation or "").strip().lower()
        lever = ("the booked calls that never show up" if any(w in obs for w in ("no-show", "show", "booked"))
                 else "the ad traffic that isn't turning into booked calls" if any(w in obs for w in ("ad", "meta", "facebook", "ig "))
                 else "the registrants who never turn up live" if "webinar" in obs or "class" in obs
                 else "the leads already sitting in your pipeline")
    lever = scrub(str(lever))[:120]
    answers = {"brand": brand, "bottleneck": lever, "revenue": 15000 if qualified else 0,
               "capital": "yes" if qualified else "no", "timeline": "now" if qualified else "later",
               "decision": "yes", "business": brand}
    tg = sales_agent.target(answers, "hot" if qualified else "cold")
    tg["lever"] = lever; tg["channel"] = ch; tg["brand"] = brand
    line = sales_agent.target_line(tg)
    # Optional second line: contextual observation as a STATEMENT (never a question) — still one money figure total.
    obs = scrub((observation or "").strip())[:160]
    body = line
    if obs and "?" not in obs:
        # Keep opener as single statement line 1; context only if it doesn't break opener_flags.
        # Standing rule: line 1 is the money sentence alone. Observation stays in meta for the owner.
        body = line
    g = guardrails.check(body, prospect=True, opener=True)
    return {"body": body, "brand": brand, "channel": ch, "lever": lever, "figure": tg.get("figure"),
            "observation": obs, "guard": {"blocked": g["blocked"], "flags": [{"rule": f["rule"], "match": f["match"]} for f in g["flags"]]},
            "rule": "One plain opening sentence. No dollar or income figure. No questions, no pleasantries, no links on cold openers."}


def _member_followup(brand, day, prof, observation=""):
    v = member_voice(prof); brand = scrub((brand or "").strip())[:80] or "your business"
    l1 = member_opener_line(brand, v, observation)
    who = _lc(v["who"]) or "people in your position"; prob = _lc(v["pain"])
    offer = _lc(v["offer"])
    # B13: every line is a whole sentence whatever the profile's wording ("use to avoid no clients yet" read as broken copy)
    method = v["mechanism"] or offer or "my approach"
    if re.search(r"direct|blunt|concise", v["tone"], re.I):
        note = f"Where I'd start for {brand} — {prob or method}.\nReply 'map' for a breakdown of {method}."
    elif re.search(r"playful|fun|casual", v["tone"], re.I):
        note = f"A little experiment for {who}.\nReply 'try' and I'll send a quick exercise based on {method}."
    else:
        # The pain field may be a noun phrase, fragment or sentence.
        context = f"One sticking point I see a lot with {who}: {prob}." if prob else f"Here’s one option for {who}."
        note = f"{context}\nReply 'notes' for an example of {method}."
    assets = {
        3: f"{l1}\n{note}",
        7: f"{l1}\n" + (f"I can sketch how {offer} would work for {brand}, kept simple." if offer else f"I can sketch a simple first step for {brand}.")
           + "\nReply 'sketch' and I'll send it.",
        14: f"{l1}\nLast note from me on this.\nIf it becomes a priority for {brand}, reply here and I'll pick it up.",
    }
    body = _FC.pick(assets, day)   # G22: by step in the shared cadence (an owner cadence like 2/5/10 still gets three different texts)
    return {"body": body, "day": int(day), "brand": brand, "guard": _guard(body), "member": True,
            "rule": "Value only. Same opening line. Never 'just checking in'. No price, no income figure."}

def draft_followup(brand, day=3, channel="webinars", lever=None, profile=None, observation=""):
    """Value-only follow-up. Starts with the same money line; offers ONE asset; statements only."""
    prof = profile if profile is not None else member_profile()
    if prof is not None: return _member_followup(brand, day, prof, observation or (lever or ""))
    brand = scrub((brand or "your programme").strip())[:80] or "your programme"
    ch = "webinars" if (channel or "").lower().startswith("web") else "ads"
    lever = scrub(str(lever or "the leads already sitting in your pipeline"))[:120]
    answers = {"brand": brand, "bottleneck": lever, "revenue": 15000, "capital": "yes", "timeline": "now", "decision": "yes"}
    tg = sales_agent.target(answers, "hot"); tg["lever"] = lever; tg["channel"] = ch; tg["brand"] = brand
    l1 = sales_agent.target_line(tg)
    assets = {
        3: f"{l1}\nI mapped where {ch} usually break for programmes like yours: three fixes, in order.\nReply 'map' and it's yours.",
        7: f"{l1}\nI can run the model on your own numbers, kept conservative.\nReply 'model' and I'll send it.",
        14: f"{l1}\nLast note from me on this.\nIf it becomes a priority, reply 'clip' for a two-minute walkthrough on demo data.",
    }
    body = _FC.pick(assets, day)
    g = guardrails.check(body, prospect=True)
    return {"body": body, "day": int(day), "brand": brand, "guard": {"blocked": g["blocked"], "flags": [{"rule": f["rule"], "match": f["match"]} for f in g["flags"]]},
            "rule": "Value only. Same opening line. Never 'just checking in'. No price, no income figure."}


def draft_booking(brand, slots=None, profile=None):
    """Call-booking ask after a reply. Statements + two slots; no price; no email."""
    prof = profile if profile is not None else member_profile()
    brand = scrub((brand or "your programme").strip())[:80] or "your programme"
    slots = slots or next_slots(2)
    a, b = slots[0], slots[1] if len(slots) > 1 else slots[0]
    if prof is not None:   # P9 #8: the member's own offer, never the agency "grow through webinars" line
        v = member_voice(prof)
        rp = _result_phrase(v["result"]) if v["result"] else ""
        what = (f"how {_lc(v['offer'])} would work for {brand}" if v["offer"] else f"how {brand} could {rp}" if rp and not rp.startswith("with ") else f"what would help {brand} most")
        times = f"{a} or {b}" if a != b else str(a)
        method = v["mechanism"]
        if method and re.search(r"direct|blunt|concise", v["tone"], re.I):
            body = f"15 minutes for {brand}. I'll walk through {method} and scope {_lc(v['offer']) or 'the work'}.\nI have {times}."
        elif method and re.search(r"playful|fun|casual", v["tone"], re.I):
            body = f"Let's give {method} a 15-minute test run with {brand}.\nPick {times} for a taste of {_lc(v['offer']) or 'the session'}."
        else:
            agenda = f" We can start with {method}." if method else ""
            body = f"Let's look at {what}.{agenda}\nI'm free for a 15-minute call at {times}."
    else: body = (f"Let me help {brand} grow through webinars, starting with the one leak on your page.\n"
            f"{a} or {b} both work for a 15-minute look.")
    g = guardrails.check(body, prospect=True)
    return {"body": body, "slots": slots, "brand": brand,
            "guard": {"blocked": g["blocked"], "flags": [{"rule": f["rule"], "match": f["match"]} for f in g["flags"]]},
            "rule": "Book the call after a reply. No price in DMs. Owner sends after approval."}


def draft_ladder(brand, call_at=None, *, profile=None):
    """Show-up ladder drafts (same steps as beyond.booking_ladder), prospect-facing, no price."""
    brand = scrub((brand or "your programme").strip())[:80]
    steps = [
        ("on booking", ("Booked. Here is what we'll cover on the call: where your funnel leaks and the one fix that matters most. Reply with your main question so I can prep."
                        if member_profile() is None else "Booked. Here is what we'll cover on the call: where you are now and the one next step that matters most. Reply with your main question so I can prep.")),
        ("24 hours before", "Tomorrow's call: bring one number you want to move. If the time no longer works, reply and we'll move it."),
        ("2 hours before", "See you in two hours. Same link as before."),
        ("10 minutes before", "Jumping on in 10."),
        ("no-show, same day", "Missed you today. No problem. Want to pick a new time this week?"),
        ("no-show, +2 days", "Last nudge from me on this one: happy to find a slot if it's still useful."),
    ]
    if profile is not None:
        voice = member_voice(profile)
        topic = voice["offer"]
        prep = voice["mechanism"] or topic
        steps = [
            ("on booking", f"Thanks for booking a call about {topic}. What would you like us to cover first?"),
            ("24 hours before", f"Tomorrow we'll discuss {prep}. Bring one question and an example of what you've tried."),
            ("1 hour before", f"Our call about {topic} starts in an hour. Your calendar invite has the details. Reply if you need another time."),
        ]
    out = []
    for when, text in steps:
        g = guardrails.check(text, prospect=True)
        out.append({"when": when, "text": text, "guard": {"blocked": g["blocked"], "flags": [{"rule": f["rule"], "match": f["match"]} for f in g["flags"]]}})
    return {"brand": brand, "call_at": call_at, "drafts": out,
            "rule": "Drafts only. You send them yourself after approval. No price, no email."}


# ---------- B13: AI outreach drafts for one lead (the member-AI path) ----------
# One model call writes the opener and the follow-ups, personalised with ONLY what is stored on the lead (name, company, where they came
# from, the member's notes and observation, their own message) and the member's own profile. It runs on the same path as every member AI
# answer: the A1 gate (llm.budget_zero / available: paused AI never calls the model), one ledger row for the whole draft
# (usage.one_charge), the claim / story checker (output_guard.guard) and the prospect guardrails. The P9 #8 house rules are checked in
# code, not only asked for: a draft that breaks one (or names a fact that isn't on file) is not used, its charge is voided
# (fallback.void_charge) and the built-in version is used instead, labelled as a template. Nothing is sent from here.
TEMPLATE_LABEL = "Built-in template (no AI used, no credits)"
_CHECKING_IN = re.compile(r"\b(?:just\s+)?check(?:ing)?[\s-]+in\b|\bfollow(?:ing)?[\s-]+up\s+on\b|\bjust\s+following\s+up\b|\bbump(?:ing)?\s+(?:this|my)\b"
                          r"|\bcircl(?:e|ing)\s+back\b|\btouch(?:ing)?\s+base\b|\bfloat(?:ing)?\s+this\b|\bany\s+update\b|\bdid\s+you\s+(?:see|get)\b", re.I)
_PLEASANTRY = re.compile(r"^\s*(?:hi|hey|hiya|hello|dear|good\s+(?:morning|afternoon|evening))\b[^,.!\n]{0,40}[,.!]?\s*", re.I)
_HOPE = re.compile(r"\bhope\s+(?:you|this|all|it)\b|\bhow\s+are\s+you\b|\bquick\s+question\b", re.I)
_INCOME = re.compile(r"\b(?:income|revenue|turnover|profit|salary|six[- ]figures?|seven[- ]figures?|[0-9]+\s*x\s+(?:your|their)|double\s+your)\b", re.I)
_LINK = re.compile(r"https?://|www\.|\b[\w-]+\.(?:com|co\.uk|io|net|org)\b", re.I)
_ALLOW_CAPS = {"i", "i'm", "i've", "i'll", "i'd", "uk", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday",
               "january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december",
               "reply", "dm", "ai"}


def lead_facts(lead, observation=""):
    """What is actually stored on this lead (never researched, never guessed). Email and phone are contact details, not facts to quote."""
    lead = lead or {}
    a = lead.get("answers")
    if isinstance(a, str):
        try: a = json.loads(a or "{}")
        except Exception: a = {}
    a = a if isinstance(a, dict) else {}
    f = {}
    def put(k, v, n=300):
        t = re.sub(r"\s+", " ", scrub(str(v or ""))).strip()[:n]
        if t: f[k] = t
    put("name", lead.get("name"), 120)
    if f.get("name") and "@" in f["name"]: f.pop("name")
    put("company", a.get("company") or a.get("brand") or a.get("business"), 120)
    src = str(lead.get("source") or "").strip()
    if src.lower() not in ("added by hand", "csv import", "chat", ""): put("came_from", src, 80)
    put("notes", a.get("notes"))
    put("observation", observation or a.get("observation"))
    put("their_message", lead.get("message"), 600)
    return f


def _known(facts, profile):
    from . import review_guard
    prof = {k: v for k, v in (profile or {}).items() if k not in _PRICE_KEYS}   # the member's price is never quoted to a prospect
    return (review_guard._flat(facts) + "\n" + review_guard._flat(prof)).lower()
_PRICE_KEYS = ("price", "prices", "price_point", "fee", "fees", "revenue", "income", "monthly_revenue", "goal_income")


def member_words(profile=None, facts=None, text=""):
    """P0-2 (fix-all 81b79317): what the MEMBER told us (their message, chat, memory, profile, the lead's notes), passed to the claim
    check as member_text so a figure the member typed themselves ("$20k/mo") is never treated as invented."""
    from . import review_guard
    parts = [text or ""]
    try:
        from . import story_guard as _sg
        parts.append(_sg.MEMBER_TEXT.get() or "")
    except Exception:
        _sw.note("outreach_loop.member_words")
    parts += [review_guard._flat(profile or {}), review_guard._flat(facts or {})]
    return "\n".join(p for p in parts if p).strip()


def prospect_text(body, profile=None, member_text=""):
    """P0-2: the last pass on any prospect-facing draft (opener, follow-up, booking, outreach, client update). No slot, no 'Add:' text,
    no merge field ever reaches a prospect: the sentence is rewritten without the claim or dropped. -> (body, gaps); body '' = don't queue."""
    from . import claim_check as _cc
    t, gaps = _cc.for_prospect(body or "", profile or {}, member_text or member_words(profile))
    t = re.sub(r"\[(?:first name|name|your name|booking link|link)\]", "", t, flags=re.I)
    t = re.sub(r"[ \t]{2,}", " ", t)
    t = "\n".join(l.strip() for l in t.split("\n")).strip()
    return t, gaps


def house_rule_breaks(text, opener=False, known=""):
    """The P9 #8 house rules, checked on the text itself. Returns the broken rules ([] = clean)."""
    t = (text or "").strip(); out = []
    if not t: return ["empty"]
    if "?" in t: out.append("a question" if opener else "a question in a follow-up")
    if _MONEY.search(t) or re.search(r"[$£€]", t): out.append("a price or money figure")
    if _INCOME.search(t): out.append("an income or result claim")
    if _LINK.search(t): out.append("a link")
    if opener:
        if "\n" in t or len(re.findall(r"[.!](?=\s|$)", t)) > 1: out.append("more than one statement")
        if _PLEASANTRY.match(t) or _HOPE.search(t): out.append("a pleasantry")
    elif _CHECKING_IN.search(t): out.append("'just checking in'")
    kn = (known or "").lower()
    if opener and re.search(r"\d", t): out.append("a number")
    if any(n.strip(",.") not in kn for n in re.findall(r"\d[\d,.]*", t)): out.append("a number that isn't on file")
    for sent in re.split(r"(?<=[.!])\s+|\n+", t):
        sent = sent.lstrip(" \"'“‘(-")
        for w in (m.group(0) for m in re.finditer(r"\b[A-Z][\w'’-]*", sent) if m.start() > 0):   # a sentence's first word is capitalised anyway
            if w.lower() not in _ALLOW_CAPS and re.sub(r"['’]s$", "", w.lower()) not in kn:
                out.append(f"a name or fact that isn't on file ({w})"); break
    return list(dict.fromkeys(out))


def _rules_drafts(brand, profile, observation, days):
    op = _member_opener(brand, observation, profile)
    fus = [_member_followup(brand, d, profile, observation)["body"] for d in days]
    return op, fus


HOUSE_RULES = ("HOUSE RULES (checked in code; a draft that breaks one is thrown away): "
               "1) No digits anywhere in the opener: write numbers as words or leave them out. "
               "2) No question marks in the opener or the follow-ups. "
               "3) No greeting or pleasantry ('Hi', 'Hope you're well', 'quick question'). "
               "4) No price, money symbol or money figure. "
               "5) No income, revenue or result claims. "
               "6) No links or web addresses. "
               "7) The opener is exactly one sentence. "
               "8) Never 'just checking in', 'following up on', 'circling back' or 'bumping this'. "
               "9) No capitalised name, place or brand that isn't in MEMBER or LEAD.")


def _ai_call(facts, profile, days, fix=None):
    """P1-6 (fix-all 81b79317): the house rules are spelled out in the prompt. `fix` = the rules the previous draft broke, quoted so the
    one retry knows exactly what to change."""
    from . import llm
    pub = profile if isinstance(profile, dict) else {}
    member = {k: _clean(pub.get(k), 200) for k in ("business_name", "offer", "avatar", "niche", "result", "pain", "mechanism", "tone", "deliverables") if _clean(pub.get(k), 200)}
    sysmsg = ("You write cold outreach for a small business owner (the MEMBER) to one prospect (the LEAD). The member approves and sends it "
              "themselves, so write AS the member in the first person. Never claim to be anyone else and never mention AI. Plain UK English, "
              "warm, specific, short, contractions. Use ONLY the facts in MEMBER and LEAD. Never invent anything about the lead (posts, results, "
              "numbers, names, situation) or about the member (clients, results, testimonials). If a LEAD fact is missing, don't refer to it. "
              "OPENER: exactly ONE statement sentence under 35 words: what the member does and for whom, tied to one real LEAD fact when there "
              "is one. No question, no greeting or pleasantry, no link, no price, no number, no income or result figure. "
              f"FOLLOW-UPS ({', '.join(f'day {d}' for d in days) or 'none'}): each is 2-3 short statements that give one useful, specific piece "
              "of value or offer one concrete thing the member can send (e.g. 'Reply notes and I'll send them'). No question marks, no digits, no price, no "
              "income or result figures, no link, never 'just checking in', 'following up', 'circling back' or 'bumping this'. "
              + HOUSE_RULES + " "
              "Return JSON {\"opener\": \"...\", \"followups\": [\"...\"]} with exactly one follow-up per day listed.")
    if fix:
        sysmsg += (" YOUR LAST DRAFT WAS REJECTED because it broke these house rules: "
                   + "; ".join(f"\"{r}\"" for r in fix) + ". Write it again from scratch and keep every house rule.")
    usr = f"MEMBER: {json.dumps(member, ensure_ascii=False)}\nLEAD: {json.dumps(facts, ensure_ascii=False)}"
    out, _ = llm.chat(sysmsg, usr, json_mode=True, max_tokens=700, temperature=0.4)
    return out if isinstance(out, dict) else {}


def _tidy(t):
    t = re.sub(r"^[\s\"'“”]+|[\s\"'“”]+$", "", str(t or ""))
    return re.sub(r"[ \t]{2,}", " ", t).strip()


def lead_drafts(lead, profile, observation="", days=None, label=None):
    """-> {"opener", "followups", "ai", "template", "label", "reason", "cost_credits", "facts", "brand"} for one lead. AI when the member's
    AI is on (one charge for the lot), else the clean built-in version labelled as a template. Missing offer/audience -> {"missing", "ask"}."""
    from . import llm, fallback as _fb, usage, credits
    days = tuple(_FC.days()) if days is None else tuple(days)   # G22: the shared cadence (default 3/7/14)
    prof = profile or {}
    v = member_voice(prof)
    facts = lead_facts(lead, observation)
    brand = facts.get("company") or "your business"
    obs = facts.get("observation", "")
    base = {"facts": facts, "brand": brand, "days": list(days)}
    if v["missing"]: return {**base, "missing": v["missing"], "ask": _member_ask(v)}
    def template(reason):
        op, fus = _rules_drafts(brand, prof, obs, days)
        return {**base, "opener": op["body"], "followups": fus, "ai": False, "template": True, "label": TEMPLATE_LABEL, "reason": reason, "cost_credits": 0}
    if llm.budget_zero() or not llm.available():
        try: why = llm.ai_state().get("reason") or "AI answers are paused right now"
        except Exception: why = "AI answers are paused right now"
        return template(why)
    try: credits.check("tokens", 1)
    except usage.OutOfCredits: return template("you're out of credits, so the AI writer is paused until you top up")
    known = _known(facts, prof)
    res, broke = None, []
    with usage.one_charge("Outreach draft", label=(label or f"Outreach draft: {facts.get('name') or brand}")[:120]) as box:
        try:
            from . import output_guard as _og, claim_check as _cc
            mt = member_words(prof, facts)   # P0-2: the member's own words + profile: their own "$20k/mo" is not an invented claim
            for attempt in range(2):   # P1-6: one retry with the broken rules quoted, then the built-in version
                if attempt:
                    retried = list(dict.fromkeys(broke)); broke = []
                    _log.info("outreach AI draft broke house rule(s) %s; retrying once", retried)
                    try: db.audit("outreach", "outreach_ai_retry", f"lead:{(lead or {}).get('id') or '?'}", "retry after: " + ", ".join(retried)[:200])
                    except Exception: _sw.note("outreach_loop.lead_drafts")
                out = _ai_call(facts, prof, days, fix=retried if attempt else None)
                op = _PLEASANTRY.sub("", _tidy(out.get("opener")), count=1).strip()
                op = op[:1].upper() + op[1:] if op else op
                fus = [_tidy(x) for x in (out.get("followups") or []) if isinstance(x, str)][:len(days)]
                if len(fus) != len(days): broke.append("missing follow-ups")
                for i, t in enumerate([op] + fus):
                    broke += house_rule_breaks(t, opener=(i == 0), known=known)
                    if guardrails.check(t, prospect=True, opener=(i == 0))["blocked"]: broke.append("a safety rule")
                    with _cc.mode("prospect"): g, slots, _removed = _og.guard(t, prof, mt)
                    if g != t or slots: broke.append("an invented claim")
                if not broke: res = {"opener": op, "followups": fus}; break
        except Exception as e:   # the model failed: nothing is charged, the built-in version is used
            broke.append(f"the AI writer didn't answer ({type(e).__name__})")
        if res is None: _fb.void_charge()
    if res is None:
        return template("the AI draft broke a house rule (" + ", ".join(dict.fromkeys(broke))[:160] + "), so it wasn't used" if broke else "the AI draft wasn't usable")
    cost = int(round(box["credits"])) if box and box.get("credits") else 0
    return {**base, **res, "ai": True, "template": False, "label": "Written with AI from your profile and this lead's details", "reason": None, "cost_credits": cost}


# ---------- queue + mock IG delivery ----------
def _queue_dm(agent, kind, recipient, subject, body, meta, demo, opener=False):
    """Enqueue an Instagram DM draft. Email is never a channel here."""
    meta = dict(meta or {})
    meta.update({"prospect_facing": True, "opener": bool(opener), "transport": "mock",
                 "channel": CHANNEL, "go_live": GO_LIVE_IG, "outreach_loop": True})
    # Hard ban: never queue outreach as email
    return db.enqueue(None, agent, kind, f"{CHANNEL}_dm (MOCK transport)", recipient, subject, body, meta=meta, demo=demo)


def _log_out(recipient, text, status, queue_id=None, loop_id=None):
    channels.init()
    return db.x(
        "INSERT INTO channel_messages(channel,direction,chat_id,chat_type,external_user,username,text,status,run_id,queue_id,thread_id,created) "
        "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
        (CHANNEL, "out", str(recipient), "private", str(recipient), None, scrub(text or "")[:4000], status,
         None, queue_id, loop_id, time.time()))


def deliver_instagram_mock(queue_row):
    """Called when an Instagram outreach queue item is approved. MOCK delivery only."""
    meta = queue_row.get("meta") or {}
    if isinstance(meta, str):
        try: meta = json.loads(meta)
        except Exception: meta = {}
    mid = meta.get("channel_message")
    body = scrub(queue_row.get("body") or "")[:4000]
    if mid:
        db.x("UPDATE channel_messages SET status='delivered_mock', text=? WHERE id=?", (body, mid))
    else:
        mid = _log_out(queue_row.get("recipient") or "prospect", body, "delivered_mock", queue_row.get("id"), meta.get("loop_id"))
    db.audit(queue_row.get("decided_by") or "owner", "instagram_mock_delivered", f"queue:{queue_row['id']}",
             f"MOCK Instagram DM transport only ({GO_LIVE_IG}; nothing left the app).")
    # Advance the loop stage if linked
    lid = meta.get("loop_id")
    if lid:
        _on_delivered(lid, queue_row.get("kind") or "", queue_row.get("id"))
    return f"Delivered on the MOCK Instagram DM transport only ({GO_LIVE_IG}; nothing left the app)."


def _on_delivered(loop_id, kind, qid):
    row = db.q("SELECT * FROM outreach_loops WHERE id=?", (loop_id,), one=True)
    if not row: return
    steps = json.loads(row["steps"] or "[]")
    for s in steps:
        if s.get("queue_id") == qid:
            s["status"] = "delivered_mock"; s["delivered_at"] = time.time()
    stage = row["stage"]
    k = (kind or "").lower()
    if k in ("outreach", "opener") or k.startswith("opener"):
        stage = "opener_sent"
    elif k.startswith("follow-up") or k == "followup":
        stage = "followup_sent"
    elif k in ("booking", "call booking"):
        stage = "booked"
    elif "ladder" in k or "show-up" in k:
        stage = "ladder_queued"
    db.x("UPDATE outreach_loops SET stage=?, steps=?, updated=? WHERE id=?",
         (stage, json.dumps(steps), time.time(), loop_id))


# ---------- loop orchestration ----------
def start(brief=None, by="owner", queue_followups=True):
    """Start a practice outreach loop: opener (+ optional follow-ups) queued for approval. Never auto-sends."""
    init(); channels.init()
    demo = _demo()
    brief = brief or {}
    pid = str(brief.get("prospect_id") or brief.get("prospect") or "").strip()
    prospect = None
    if pid:
        prospect = db.q("SELECT * FROM outreach_practice_prospects WHERE id=?", (pid,), one=True)
    if not prospect:
        # Allow custom brand for practice; fall back to first practice prospect
        brand = (brief.get("brand") or "").strip()
        from . import live_ops
        if not brand and live_ops.no_fakes():
            raise ValueError("Name the real brand to write to (and what you saw on their page). Sample prospects only exist in the demo.")
        if not brand and PRACTICE_PROSPECTS:
            prospect = PRACTICE_PROSPECTS[0]
            brand = prospect["brand"]; pid = prospect["id"]
            observation = brief.get("observation") or prospect.get("signal") or ""
        else:
            brand = brand or "Acme Coaching"
            pid = pid or f"practice-custom-{int(time.time()) % 100000}"
            observation = brief.get("observation") or "your latest webinar registration page"
            prospect = {"id": pid, "brand": brand, "signal": observation}
    else:
        brand = prospect["brand"]
        observation = brief.get("observation") or prospect.get("signal") or ""

    channel = brief.get("channel") or ("webinars" if "webinar" in (observation or "").lower() or "class" in (observation or "").lower() else "ads")
    opener = draft_opener(brand, observation, channel=channel, lever=brief.get("lever"), qualified=True)
    if opener["guard"]["blocked"]:
        raise ValueError(f"Opener blocked by guardrail: {[f['rule'] for f in opener['guard']['flags']]}")

    lid = db.x("INSERT INTO outreach_loops(prospect_id,brand,observation,channel,lever,stage,steps,by,created,updated,demo) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
               (pid, brand, observation, opener["channel"], opener["lever"], "new", "[]", by, time.time(), time.time(), int(demo)))

    mid = _log_out(pid, opener["body"], "pending_approval", None, lid)
    qid = _queue_dm("sales", "outreach", pid, f"[DRAFT] Opener → {brand}", opener["body"],
                    {"loop_id": lid, "channel_message": mid, "step": "opener", "brand": brand, "observation": observation},
                    demo, opener=True)
    db.x("UPDATE channel_messages SET queue_id=? WHERE id=?", (qid, mid))

    steps = [{"step": "opener", "kind": "outreach", "queue_id": qid, "channel_message": mid, "status": "pending", "body": opener["body"]}]
    stage = "opener_queued"

    if queue_followups:
        for day in _FC.days():   # G22: the shared cadence (default day 3/7/14)
            fu = draft_followup(brand, day=day, channel=opener["channel"], lever=opener["lever"], observation=observation)
            if fu["guard"]["blocked"]: continue
            fmid = _log_out(pid, fu["body"], "pending_approval", None, lid)
            fqid = _queue_dm("sales", f"follow-up {day}", pid, f"[DRAFT] Follow-up day {day} → {brand}", fu["body"],
                            {"loop_id": lid, "channel_message": fmid, "step": "followup", "day": day, "brand": brand, "prior_contact": f"opener queue {qid}"},
                            demo, opener=False)
            db.x("UPDATE channel_messages SET queue_id=? WHERE id=?", (fqid, fmid))
            steps.append({"step": "followup", "day": day, "kind": f"follow-up {day}", "queue_id": fqid,
                          "channel_message": fmid, "status": "pending", "body": fu["body"]})

    db.x("UPDATE outreach_loops SET stage=?, steps=?, updated=? WHERE id=?", (stage, json.dumps(steps), time.time(), lid))
    db.audit(by, "outreach_loop_started", f"loop:{lid}", f"{brand}: opener + {sum(1 for s in steps if s['step']=='followup')} follow-ups queued; nothing sent")
    return get(lid)


def queue_booking(loop_id, by="owner", slots=None):
    """After a (practice) reply: queue the call-booking DM. Never auto-sends."""
    init()
    row = get(loop_id)
    if not row: raise KeyError("loop not found")
    demo = bool(row["demo"])
    slots_source = "given" if slots else "calendar"
    if not slots:
        # Real free slots from this tenant's calendar (local calendar by default; Google when live_calendar_enabled + connected).
        try:
            from . import calendar_port
            cal = calendar_port.for_tenant(); slots = [s.label for s in cal.free_slots(n=2)]; slots_source = f"calendar:{cal.kind}"
        except Exception as e:
            slots, slots_source = None, f"calendar unavailable ({type(e).__name__})"
    bk = draft_booking(row["brand"], slots=slots)
    if bk["guard"]["blocked"]:
        raise ValueError(f"Booking draft blocked: {[f['rule'] for f in bk['guard']['flags']]}")
    mid = _log_out(row["prospect_id"], bk["body"], "pending_approval", None, loop_id)
    qid = _queue_dm("sales", "booking", row["prospect_id"], f"[DRAFT] Call booking → {row['brand']}", bk["body"],
                    {"loop_id": loop_id, "channel_message": mid, "step": "booking", "brand": row["brand"],
                     "slots": bk["slots"], "slots_source": slots_source, "prior_contact": True}, demo, opener=False)
    db.x("UPDATE channel_messages SET queue_id=? WHERE id=?", (qid, mid))
    steps = row["steps"]
    steps.append({"step": "booking", "kind": "booking", "queue_id": qid, "channel_message": mid, "status": "pending",
                  "body": bk["body"], "slots": bk["slots"]})
    db.x("UPDATE outreach_loops SET stage=?, steps=?, updated=? WHERE id=?",
         ("booking_queued", json.dumps(steps), time.time(), loop_id))
    db.audit(by, "outreach_loop_booking_queued", f"loop:{loop_id}", f"queue:{qid}")
    return get(loop_id)


def queue_ladder(loop_id, by="owner"):
    """Queue show-up ladder drafts for a booked practice prospect."""
    init()
    row = get(loop_id)
    if not row: raise KeyError("loop not found")
    demo = bool(row["demo"])
    ladder = draft_ladder(row["brand"])
    steps = row["steps"]; queued = []
    for d in ladder["drafts"]:
        if d["guard"]["blocked"]: continue
        mid = _log_out(row["prospect_id"], d["text"], "pending_approval", None, loop_id)
        qid = _queue_dm("booking_ladder", "show-up reminder", row["prospect_id"],
                        f"[DRAFT] Show-up {d['when']} → {row['brand']}", d["text"],
                        {"loop_id": loop_id, "channel_message": mid, "step": "ladder", "when": d["when"],
                         "brand": row["brand"], "ladder": True, "prior_contact": True}, demo, opener=False)
        db.x("UPDATE channel_messages SET queue_id=? WHERE id=?", (qid, mid))
        steps.append({"step": "ladder", "when": d["when"], "kind": "show-up reminder", "queue_id": qid,
                      "channel_message": mid, "status": "pending", "body": d["text"]})
        queued.append(qid)
    db.x("UPDATE outreach_loops SET stage=?, steps=?, updated=? WHERE id=?",
         ("ladder_queued", json.dumps(steps), time.time(), loop_id))
    db.audit(by, "outreach_loop_ladder_queued", f"loop:{loop_id}", f"{len(queued)} drafts")
    return get(loop_id)


def practice_advance(loop_id, event, by="owner"):
    """Practice-path only: simulate a prospect reply / show / close so the owner can exercise the full loop.
    Never contacts a real person. Events: replied | showed | closed | stop."""
    init()
    row = get(loop_id)
    if not row: raise KeyError("loop not found")
    if not row["demo"] and _demo() is False:
        # Allow on demo DB always; on real owner workspace still ok for practice_* prospect ids
        if not str(row["prospect_id"]).startswith("practice-"):
            raise PermissionError("practice_advance is for practice prospects only")
    event = (event or "").lower().strip()
    if event == "replied":
        # Log inbound mock reply, then queue booking
        channels.init()
        db.x("INSERT INTO channel_messages(channel,direction,chat_id,chat_type,external_user,username,text,status,run_id,queue_id,thread_id,created) "
             "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
             (CHANNEL, "in", row["prospect_id"], "private", row["prospect_id"], None,
              "Interested. Tell me more.", "received", None, None, loop_id, time.time()))
        out = queue_booking(loop_id, by=by)
        db.audit(by, "outreach_loop_practice_replied", f"loop:{loop_id}", "mock inbound reply; booking queued")
        return out
    if event == "showed":
        db.x("UPDATE outreach_loops SET stage=?, updated=? WHERE id=?", ("showed", time.time(), loop_id))
        db.audit(by, "outreach_loop_practice_showed", f"loop:{loop_id}", "")
        return get(loop_id)
    if event == "closed":
        db.x("UPDATE outreach_loops SET stage=?, updated=? WHERE id=?", ("closed", time.time(), loop_id))
        db.audit(by, "outreach_loop_practice_closed", f"loop:{loop_id}", "")
        return get(loop_id)
    if event == "stop":
        db.x("UPDATE outreach_loops SET stage=?, updated=? WHERE id=?", ("stopped", time.time(), loop_id))
        db.audit(by, "outreach_loop_stopped", f"loop:{loop_id}", "")
        return get(loop_id)
    raise ValueError("event must be replied, showed, closed, or stop")


def run_practice_end_to_end(by="owner", approve=False, prospect_id=None):
    """One-shot practice exercise: start → (optional approve opener) → simulate reply → booking → ladder.
    If approve=False, drafts sit pending (the normal path). If approve=True, auto-approves via db.decide
    so tests can assert mock delivery without a UI. Still never leaves the app."""
    init()
    loop = start({"prospect_id": prospect_id} if prospect_id else {}, by=by, queue_followups=True)
    lid = loop["id"]
    approved = []
    if approve:
        for s in loop["steps"]:
            if s["step"] != "opener": continue
            item = db.decide(s["queue_id"], "approved", by, "practice path")
            if item and item["status"] == "approved":
                deliver_instagram_mock({**item, "meta": json.loads(item["meta"]) if isinstance(item.get("meta"), str) else (item.get("meta") or {})})
                approved.append(s["queue_id"])
        loop = get(lid)
    loop = practice_advance(lid, "replied", by=by)
    loop = queue_ladder(lid, by=by)
    return {"loop": get(lid), "approved_queue_ids": approved, "sent": 0,
            "note": "Practice path only. Every draft went through the approval queue; Instagram mock transport only; email never used."}


def get(loop_id):
    init()
    row = db.q("SELECT * FROM outreach_loops WHERE id=?", (loop_id,), one=True)
    if not row: return None
    row["steps"] = json.loads(row["steps"] or "[]")
    row["demo"] = bool(row.get("demo"))
    pending = sum(1 for s in row["steps"] if s.get("status") == "pending")
    delivered = sum(1 for s in row["steps"] if s.get("status") == "delivered_mock")
    row["summary"] = {"pending_approval": pending, "delivered_mock": delivered, "total_steps": len(row["steps"])}
    row["go_live"] = GO_LIVE_IG
    row["rules"] = ["Approval-gated: nothing auto-sends",
                    "No dollar or income figure in prospect copy",
                    "No email outreach (full stop)",
                    "Instagram live sends need Meta key later; practice uses MOCK transport",
                    "Banned names scrubbed from client-facing copy"]
    return row


def list_loops(limit=50, demo=None):
    init()
    if demo is None: demo = _demo()
    rows = db.q("SELECT id,prospect_id,brand,stage,by,created,updated,demo FROM outreach_loops WHERE COALESCE(demo,0)=? ORDER BY id DESC LIMIT ?",
                (int(demo), limit))
    return {"loops": rows, "go_live": GO_LIVE_IG,
            "note": "Approval-gated outreach loops. Approve drafts in the queue; MOCK Instagram delivery only."}


def status():
    """Owner-facing summary that existing screens / scorecard can call without new UI chrome."""
    init()
    demo = _demo()
    loops = list_loops(20, demo=demo)["loops"]
    by_stage = {}
    for r in loops:
        by_stage[r["stage"]] = by_stage.get(r["stage"], 0) + 1
    q_pending = db.q("SELECT COUNT(*) n FROM queue WHERE status='pending' AND meta LIKE '%\"outreach_loop\": true%' AND COALESCE(demo,0)=?",
                     (int(demo),), one=True)["n"]
    delivered = db.q("SELECT COUNT(*) n FROM channel_messages WHERE channel=? AND status='delivered_mock'", (CHANNEL,), one=True)["n"]
    return {"loops": len(loops), "by_stage": by_stage, "pending_in_queue": q_pending, "mock_delivered": delivered,
            "practice_prospects": len(PRACTICE_PROSPECTS), "go_live": GO_LIVE_IG,
            "feeds": {"studio_outreach": "uses draft_opener / draft_followup",
                      "booking_ladder": "queue_ladder mirrors beyond.booking_ladder",
                      "lead_rescue": "queue_rescue_dms queues DM-only drafts (never email)",
                      "opener_lab": "counts practice delivered_mock as practice sends when labelled",
                      "weekly_funnel": "loop stages map onto first_dms → replied → booked → showed"},
            "note": "Nothing auto-sends. Email never used for outreach. Live IG needs a Meta key."}


def queue_rescue_dms(leads, by="owner"):
    """Lead Rescue → loop: queue DM-only value follow-ups (never the email body). leads: [{id, brand|name, status, notes}]."""
    init(); channels.init()
    demo = _demo()
    queued = []
    for i, l in enumerate((leads or [])[:20], 1):
        brand = scrub((l.get("brand") or l.get("name") or "your programme").strip())[:80]
        pid = l.get("id") or l.get("_id") or f"rescue-{i}"
        status = (l.get("status") or "went quiet").lower()
        # Value-only DM (no email). Avoid opener rules: these are follow-ups to prior contact.
        if status == "no-show":
            body = f"Missed you on the call. I put together a 2-minute walkthrough of the first fix for {brand}. Reply 'video' and it's yours."
        elif status == "thinking":
            body = f"One thing programmes like {brand} usually weigh up here is timing. I have a one-page first-two-weeks plan. Reply 'plan' and I'll send it."
        else:
            body = f"Came across one idea that fits what you told me about {brand}. Reply 'idea' and I'll send it. No call needed."
        # Strip any accidental $ / price
        if re.search(r"[$£€]|\bprice\b|\bfee\b|\bsetup\b", body, re.I):
            continue
        g = guardrails.check(body, prospect=True)
        if g["blocked"]: continue
        mid = _log_out(pid, body, "pending_approval")
        qid = _queue_dm("lead_rescue", "follow-up", pid, f"[DRAFT] Lead rescue #{i}: {brand}", body,
                        {"channel_message": mid, "step": "rescue", "brand": brand, "why": status,
                         "prior_contact": True, "rescue": True}, demo, opener=False)
        db.x("UPDATE channel_messages SET queue_id=? WHERE id=?", (qid, mid))
        queued.append({"queue_id": qid, "brand": brand, "why": status, "body": body})
    db.audit(by, "lead_rescue_dms_queued", "queue", f"{len(queued)} DM drafts (email never queued)")
    return {"queued": queued, "sent": 0, "note": "DM drafts only in the approval queue. Email is never used for outreach.",
            "go_live": GO_LIVE_IG}
