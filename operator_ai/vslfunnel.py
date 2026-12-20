"""vslfunnel-v1 (t228u): the done-for-you VSL funnel. The member says "build my VSL funnel" once; MBang AI asks at most five questions in one
card (prefilled from the profile / memory, only the offer is required), then BUILDS and HOSTS the whole funnel on the member's own link:

  watch (VSL page, or the text-only Variant F until the video arrives) -> apply (6 questions, one per screen, saved as they go)
  -> routed ending: qualified (and soft fails while routing is "lenient") book on the last step (calendar embed or request-a-time)
  -> confirm (main video slot, next steps, 4-quadrant breakouts, survey, range proof placeholders, research links, reschedule)
  -> hard fails (and soft fails when routing is "strict") get an honest `received` page with a free resource.

Every applicant (partials included) lands in the funnel's lead inbox and the workspace leads table, with route, score, UTM, consent and a
speed-to-lead timer. Follow-ups are DRAFTS in the approval queue (confirmation text, selfie-video prompt, 24h/2h/10min reminders, quadrant
value emails, no-show re-book, nurture): approving one never sends it. The Meta pixel (if the member pastes an ID) fires PageView everywhere,
Lead only for a QUALIFIED applicant (never on `received`, never for a soft/hard fail) and Schedule/CompleteRegistration on `confirm` only for a
CONFIRMED qualified booking: a request-a-time lead fires neither (EVENT_MATRIX / pixel_events). Package 13: booking_truth() is the one place
that says whether a lead's call is requested, confirmed, cancelled or unknown (operator_ai.booking_state when a booking is linked); every copy
path (public page, every draft, ICS, pixel, CRM note) reads it, so a request never says booked. Reminders are reminder_ladder.draft_ladder.
The SPEC section 6 scorecard is the publish gate (hard fail or <70 blocks; 70-84 publish with fix list; >=85 ready); publishing is an
approval-queue item the member taps. Nothing here invents proof, prices, results, scarcity or names a real person: proof slots stay marked
placeholders (hidden on the live page) until the member supplies real results. Spec: /workspace/launch-e2e/vslfunnel/SPEC.md.

Package 27: fidelity() checks the page + script with sop_ledger.check('mastering_vsls', ..., the member's own facts) plus the SOP's
structure on the rendered page (hook first, story, mechanism, plain price + no inflated stack, one CTA); a generic page is a publish-gate
hard fail. proof_slot() / video_state(): only member-supplied verified proof and the member's own video file/link ever show; otherwise an
honest empty slot / 'video not recorded yet' with the script outline. qualify(): application answers go through the shared sales
normaliser (operator_ai.agents.sales), unknowns stored as unknown (lead.qual). flow='form_first' is the Hydra variant (application, then
VSL, then book) where not watching is never a reason to reject. mobile_a11y(): static 360px / label / focus-order checks. Indexing
metadata (canonical, description) only on the approved, published watch page; previews and per-applicant pages stay noindex."""
from __future__ import annotations
from . import plurals as _pl
from . import member_context   # P9 #13: the one member-context contract
import csv, datetime as dt, hashlib, io, json, re, secrets, threading, time, zipfile
from pathlib import Path
from urllib.parse import urlencode, urlparse, parse_qs
from fastapi import APIRouter, Body, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response, FileResponse
from . import auth, db, llm, sites, tenancy, booking_state

router = APIRouter()
R = auth.require
KIND = "vslf"
PAGES = ["watch", "apply", "book", "confirm", "received"]
for _k, _v in (("book", "Booking"), ("received", "Received (not booked)"), ("watch", "VSL page")): sites.LABEL.setdefault(_k, _v)
_LOCK = threading.RLock()
e = sites.e
UTM_KEYS = ("utm_source", "utm_medium", "utm_campaign", "utm_content", "utm_term", "fbclid", "gclid")
OWNER_TIME_STATUS = "Time arranged"   # the owner set a time themselves: "Booked" stays reserved for a provider-confirmed call
STATUSES = ["New", "Contacted", OWNER_TIME_STATUS, "Booked", "Showed", "No-show", "Won", "Lost", "Cancelled", "Opted out"]
Q4_OPTS = ["Now", "In the next 30 days", "In the next 90 days", "Just looking"]
Q5_OPTS = ["Yes", "With a payment plan", "Not right now"]
Q2_OPTS = ["Yes, that's me", "No, not really"]
TOK_RX = re.compile(r"^[A-Za-z0-9_-]{16}$")
MEDIA_RX = re.compile(r"^m-[0-9a-f]{12}\.(mp4|webm|mov)$")
MAX_UPLOAD = 300 * 1024 * 1024

# ---------------------------------------------------------------- copy safety -----------------------------------------------------------
SCARCITY = re.compile(r"\b(?:only \d+ (?:spots?|seats?|places?)|spots? (?:left|remaining)|limited (?:spots?|places?|time)|last chance|ends? (?:tonight|today|soon)|"
                      r"closing (?:soon|tonight)|act now|hurry|before it'?s gone|deadline|expires?|countdown|while (?:spots|places) last)\b", re.I)
GUARANTEE = re.compile(r"\bguarantee\w*|\bmoney[- ]back\b|\brisk[- ]free\b|\bno[- ]risk\b|\b100% (?:sure|certain)\b", re.I)
CREDIT = re.compile(r"\b(?:loans?|borrow\w*|credit cards?|financ(?:e|ing) (?:it|this)|klarna|put it on (?:a|your) card|max(?:ed)? out)\b", re.I)
HYPE = re.compile(r"\b(?:secret|revolutionary|insane|explode|skyrocket\w*|overnight|effortless\w*|magic\w*|ultimate|crush\w*|10x|life[- ]changing|"
                  r"game[- ]chang\w*|mind[- ]blowing|unbelievable|instantly|massive)\b", re.I)
FAKE_PROOF = re.compile(r"\b(?:our|my) (?:clients?|students?|customers?|members?) (?:have|got|made|saw|lost|achieved|doubled|hit|earned)\b|\b\d+\s?%|"
                        r"\b(?:hundreds|thousands|dozens) of (?:clients|people|students|customers)\b|\btestimonials? from\b|\bas seen (?:on|in)\b|\baward[- ]winning\b|"
                        r"\b(?:every|each|all|most|many)(?: of the| the| my| our)? (?:\w+ )?(?:clients?|students?|customers?|members?|dads?|people|men|women|parents|mums?|moms?) (?:I|we)(?:'ve|\u2019ve| have)? (?:coached|helped|worked with|trained)\b|"
                        r"\b(?:I|we)(?:'ve|\u2019ve| have) (?:coached|helped|trained) (?:hundreds|thousands|dozens|so many|countless)\b|"
                        r"\bhelped (?:a|one|my|another|this|that) (?:\w+ ){0,2}(?:lose|gain|drop|get|hit|make|earn|land|double|triple|build|go from)\b|"
                        r"\b(?:a|one) (?:of my |of our )?(?:clients?|students?|customers?|members?)(?: of (?:mine|ours))? (?:lost|gained|dropped|got|hit|made|earned|landed|doubled|went from)\b", re.I)
ANCHOR = re.compile(r"\b(?:worth|valued at|value of|normally|usually|was)\s+[£$€]|\bwas\s+[£$€]\s?\d[\d,]*\s*(?:now|,? today)", re.I)
REAL_PERSON = re.compile(r"\bm\.?\s?bang\b|\bhaynes\b|\bjeremy haynes\b|\bjo[eë]l (?:daniel )?mbang\b", re.I)
MONEY = re.compile(r"[£$€]\s?\d[\d,.]*\s?(?:k|K|m)?|\b\d[\d,.]*\s?(?:k|K)\b(?!g)|\b\d[\d,]*\s?(?:pounds|dollars|euros|gbp|usd|eur)\b", re.I)
NUM = re.compile(r"\d+(?:[.,]\d+)?")

def _plain(s, n=400):
    s = re.sub(r"\[S\d+\]|\*\*|__|`|#+\s*", "", str(s or ""))
    return re.sub(r"\s+", " ", s).strip()[:n]

def _norm_price(p):
    p = _plain(p, 40)
    if not p: return ""
    m = re.search(r"([£$€])?\s?(\d[\d,]*(?:\.\d{1,2})?)\s?(k|K)?", p)
    if not m: return ""
    cur = m.group(1) or ("$" if "usd" in p.lower() or "dollar" in p.lower() else "€" if "eur" in p.lower() else "£")
    try: v = float(m.group(2).replace(",", "")) * (1000 if m.group(3) else 1)
    except ValueError: return ""
    if v <= 0: return ""
    tail = ""
    tm = re.search(r"(/\s?(?:mo|month|wk|week|yr|year)\w*|per (?:month|week|year)|a month|monthly)", p, re.I)
    if tm: tail = "/" + {"m": "month", "w": "week", "y": "year", "p": "", "a": "month"}.get(tm.group(1).strip("/ ").lower()[0], "month")
    if tail == "/": tail = "/" + re.sub(r"^per\s+", "", tm.group(1).strip().lower())
    return f"{cur}{v:,.0f}{tail}" if v == int(v) else f"{cur}{v:,.2f}{tail}"

def price_num(p):
    m = re.search(r"(\d[\d,]*(?:\.\d+)?)", p or "")
    try: return float(m.group(1).replace(",", "")) if m else 0.0
    except ValueError: return 0.0

def _allowed_nums(c):
    src = " ".join(str(c.get(k) or "") for k in ("offer", "who", "result", "not_for", "mechanism", "timeframe", "price", "refund"))
    src += " " + " ".join(f"{p.get('outcome','')} {p.get('timeframe','')}" for p in c.get("proof") or [])
    return {x.replace(",", "") for x in NUM.findall(src)}

def _capacity(sent, c):
    """A capacity claim ("These calls are limited each week") the member never gave us (live b03ed11a)."""
    try:
        from . import mbang as _mb
        return bool(_mb.CAPACITY.search(sent)) and not _mb.CAPACITY.search(json.dumps(c, default=str))
    except Exception: return False


def clean_line(s, c, n=400, allow_price=True):
    """One AI-written line, made safe for a member's public page: drops any sentence with fake scarcity, a guarantee, a credit push,
    hype, invented proof, an anchor price, a money figure other than the member's own price, or a number the member never gave us."""
    s = _plain(s, n * 2)
    if not s: return ""
    from . import name_scrub
    s = name_scrub.scrub(s)
    ok_nums = _allowed_nums(c); price = c.get("price") or ""
    out = []
    for sent in re.split(r"(?<=[.!?])\s+", s):
        if not sent.strip(): continue
        if SCARCITY.search(sent) or _capacity(sent, c) or GUARANTEE.search(sent) or CREDIT.search(sent) or FAKE_PROOF.search(sent) or ANCHOR.search(sent) or REAL_PERSON.search(sent): continue
        if HYPE.search(sent): sent = HYPE.sub("", sent); sent = re.sub(r"\s{2,}", " ", sent)
        probe = sent.replace(price, "") if (allow_price and price) else sent
        if MONEY.search(probe): continue
        if any(x.replace(",", "") not in ok_nums and float(x.replace(",", "")) > 10 for x in NUM.findall(probe) if x.replace(",", "").replace(".", "").isdigit()): continue
        out.append(sent.strip())
    return re.sub(r"\s+", " ", " ".join(out)).strip()[:n]

def bad_text(t):
    """Hard-fail scan for one string (QA). Returns a list of (rule, match)."""
    out = []
    for rule, rx in (("fake scarcity or deadline", SCARCITY), ("outcome or income guarantee", GUARANTEE), ("credit or borrowing push", CREDIT),
                     ("a real person named", REAL_PERSON), ("inflated anchor price", ANCHOR)):
        mm = rx.search(t or "")
        if mm: out.append((rule, mm.group(0)))
    return out

# ---------------------------------------------------------------- intake (SPEC section 4) -----------------------------------------------------
INTENT = re.compile(r"\b(?:vsl|video sales letter)s?\b", re.I)
BUILD_VERB = re.compile(r"\b(?:build|make|create|set ?up|launch|need|want|do|start|get|give|spin up|put together|done[- ]for[- ]you)\b", re.I)
NOT_FUNNEL = re.compile(r"\b(?:review|critique|score|grade|feedback on|rewrite|edit|improve)\b|\bscript only\b|\bjust (?:the )?script\b|\bad (?:copy|script)\b|\bwebinar\b", re.I)
ANSWERS_HDR = re.compile(r"^\s*vsl funnel answers\b", re.I)
DEFAULTS = re.compile(r"^\s*(?:use (?:the )?defaults?|defaults?|go with (?:the )?defaults?|skip(?: the rest)?|just build it|build it)\b", re.I)
APPROVE = re.compile(r"^\s*(?:yes[, ]*)?(?:approve(?: it| and go live)?|go live|publish(?: it| my funnel)?|make it live|put it live)\s*[.!]*\s*$", re.I)

def wants_funnel(text):
    t = text or ""
    try:   # live 300: "need help: wat makes a good vsl!!" opened the build intake card (the "need" in the lead-in read as a build verb)
        from . import agent as _ag
        t = _ag.route_norm(t) or t
    except Exception: pass
    if len(t) > 1500 or not INTENT.search(t) or NOT_FUNNEL.search(t): return False
    from .webinarrun import coaching_question
    if coaching_question(t): return False   # 'how do I get more people to watch my VSL?' is coached, not a funnel build
    if re.search(r"\b(?:scripts?|outlines?|hooks?|copy)\b", t, re.I) and not re.search(r"\b(?:funnel|page|site|landing)\b", t, re.I): return False   # 'write my VSL script' is a document, not a funnel
    return bool(BUILD_VERB.search(t)) or bool(re.search(r"\b(?:vsl|video sales letter)\s+(?:funnel|page|site)\b", t, re.I))

FIELDS = [
    {"key": "business_name", "q": 1, "label": "Business name", "ph": "The name visitors will see"},
    {"key": "offer", "q": 1, "label": "What do you sell?", "ph": "e.g. a 12-week 1:1 fat-loss coaching programme", "required": True},
    {"key": "price", "q": 1, "label": "What does it cost?", "ph": "e.g. £3,000", "required": True},
    {"key": "who", "q": 1, "label": "Who is it for?", "ph": "e.g. busy dads over 35", "required": True},
    {"key": "result", "q": 1, "label": "What result do they get?", "ph": "e.g. lose 10 kg and keep it off", "required": True},
    {"key": "not_for", "q": 2, "label": "Who is it NOT for?", "ph": "Leave blank and I'll suggest it", "default": "I'll suggest it from your answer above"},
    {"key": "proof", "q": 3, "label": "Real client results we can show (name or initials, what changed, how long). Or 'not yet'.", "ph": "e.g. Sam R., lost 9 kg in 14 weeks", "default": "Not yet: marked placeholders, no proof written for you"},
    {"key": "booking", "q": 4, "label": "Your booking link (Calendly, Cal.com, Google, or your booking page)", "ph": "https://calendly.com/you/call", "default": "I'll collect 3 preferred times for you to confirm (earliest 48 h out)"},
    {"key": "video", "q": 5, "label": "Your video", "options": ["Launch text-only first, add the video later", "I'll record it on my phone (script + recorder ready)", "I have a video link"], "default": "Launch text-only first, add the video later"},
]

def _profile(user):
    try:
        from . import member_context as _mc
        return _mc.profile(user)   # P9 #13
    except Exception: return {}

def prefill(user, text=""):
    p = _profile(user); out = {}
    if p.get("business_name"): out["business_name"] = public_name(p["business_name"])
    if p.get("offer"): out["offer"] = _plain(p["offer"], 160)
    if p.get("price"):   # P1-3: the offer currency (this message's symbol, else the profile's), never an assumed £
        try:
            from . import member_context as _mc; _pt = _mc.price_text(p, text or None)
        except Exception: _pt = ""
        out["price"] = _norm_price(_pt or str(p["price"]))
    if p.get("avatar"): out["who"] = _plain(p["avatar"], 120)
    if p.get("result"): out["result"] = _plain(p["result"], 160)
    if p.get("mechanism"): out["mechanism"] = _plain(p["mechanism"], 80)
    if p.get("timeframe_days"):
        try: d = int(float(p["timeframe_days"])); out["timeframe"] = f"{d // 7} weeks" if d % 7 == 0 and d >= 14 else f"{d} days"
        except Exception: pass
    if p.get("pain"): out["pain"] = _plain(p["pain"], 120)
    from .market_patterns import split_references
    text, directive = split_references(text)
    if directive: out["_research_request"] = directive
    got = parse_free(text)   # anything said in the ask itself ("build my VSL funnel for my £2k course for new coaches")
    out.update({k: v for k, v in got.items() if v})
    return out

CAL_HOSTS = ("calendly.com", "cal.com", "app.cal.com", "calendar.google.com", "calendar.app.google", "leadconnectorhq.com", "msgsndr.com", "tidycal.com", "savvycal.com", "zcal.co", "acuityscheduling.com", "as.me", "youcanbook.me", "hubspot.com", "oncehub.com")
VID_HOSTS = ("youtube.com", "youtu.be", "vimeo.com", "loom.com", "wistia.com", "wistia.net")
def _host(u):
    try: return (urlparse(u).hostname or "").lower()
    except Exception: return ""
def is_cal(u): h = _host(u); return u.startswith("https://") and any(h == x or h.endswith("." + x) for x in CAL_HOSTS)
def is_vid(u): h = _host(u); return any(h == x or h.endswith("." + x) for x in VID_HOSTS)

_MONEY_RX = re.compile(r"[£$€]\s?\d[\d,]*(?:\.\d+)?\s?[kK]?(?:\s?(?:/|per)\s?(?:mo|month|week|year)\w*)?|\b\d[\d,]*\s?(?:pounds|dollars|euros|gbp|usd)\b", re.I)
_QUOTED = re.compile(r"'[^'\n]{2,80}'|\"[^\"\n]{2,80}\"|\u2018[^\u2019\n]{2,80}\u2019|\u201c[^\u201d\n]{2,80}\u201d")
_INCOME_AFTER = re.compile(r"^\s*(?:-|\u2013)?\s*(?:months?\b|a\s+month\b|per\s+month\b|/\s?mo(?:nth)?\b|mrr\b|revenue\b|a\s+year\b|/\s?y(?:ea)?r\b)", re.I)
_INCOME_BEFORE = re.compile(r"\b(?:add(?:ing)?|generat(?:e|ing)|extra|additional|stuck\s+at|stuck\s+on|making|earning|doing|hit(?:ting)?|reach(?:ing)?|scale\s+to|scaling\s+to|grow\s+to|get\s+to|from|to)\s*$", re.I)
def pick_price(text):
    """F-142: the offer's price, never a figure from the offer's NAME ('Scale to £20k months') or the audience's income ('coaches stuck
    at £5k/month'). Candidates inside quotes, followed by 'months'/'a month', or after 'stuck at / from / to / scale to …' plus a month
    word are skipped. A plain '£297/month' subscription price still counts. Returns the matched text or None."""
    t = text or ""
    quoted = [(m.start(), m.end()) for m in _QUOTED.finditer(t)]
    for m in _MONEY_RX.finditer(t):
        if any(a <= m.start() < b for a, b in quoted): continue
        after = t[m.end():m.end() + 20]; before = t[max(0, m.start() - 20):m.start()]
        month_in = bool(re.search(r"(?:/|per)\s?(?:mo|month)", m.group(0), re.I))
        if re.search(r"\b(?:add(?:ing)?|generat(?:e|ing)|extra|additional)\s*$", before, re.I): continue
        if _INCOME_AFTER.match(after) and not month_in: continue          # '£20k months', '£5k a month'
        if (_INCOME_AFTER.match(after) or month_in) and _INCOME_BEFORE.search(before): continue   # 'stuck at £5k/month'
        if _INCOME_BEFORE.search(before) and re.match(r"^\s*(?:to|-|\u2013)\s*[£$€]", after): continue   # 'from £5k to £20k'
        return m.group(0).strip()
    return None

def public_name(value):
    return re.sub(r"^(?:\[?DEMO\]?)(?:\s*[:·-]\s*|\s+|$)", "", str(value or "").strip(), flags=re.I).strip()

def _offer_facts(t):
    facts = {}
    name = re.search(r"\bfunnel\s+for\s+([^.,;\n]{2,74}?)\s+(?:that\s+)?(?:helping|helps)\b", t, re.I)
    if name and not re.match(r"(?:my|our|an?|the)\s", name[1], re.I):
        facts["business_name"] = facts["offer"] = public_name(name[1])
    match = re.search(r"\bhelp(?:s|ing)?\s+([^,.;\n]{3,90}?)\s+(?:to\s+)?((?:add|generate|win|earn|reduce|grow|lose|attract|book|sell|increase|improve|build|land|sign)\b[^;\n]*?)(?=[.?!](?:\s|$)|$)", t, re.I)
    if match:
        facts.update(who=match[1].strip(), result=match[2].strip())
        if re.search(r"[£€$]\s*\d", match[2]):
            facts["client_outcome_revenue"] = facts["result"]
            # A revenue objective is not a substantiated income claim for the page.
            facts["result"] = "plan for monthly revenue growth"
    return facts

def parse_free(text):
    """Rules extraction from free text (no AI): price, booking link, video link, 'for X', 'not for X', 'not yet'."""
    t = text or ""; out = {}
    for u in re.findall(r"https?://[^\s<>\"')]+", t):
        if is_cal(u) and not out.get("booking"): out["booking"] = u
        elif is_vid(u) and not out.get("video_url"): out["video_url"] = u
    pm = pick_price(t)   # F-142: never a figure from the offer name or the audience's income
    if pm: out["price"] = _norm_price(pm)
    m = re.search(r"\bnot for ([^.\n;]{4,140})", t, re.I)
    if m: out["not_for"] = m.group(1).strip()
    m = re.search(r"\b(?:my|the|our)\s+(?:offer|programme|program|course|coaching programme|mastermind)\s+(?:is called|is named|called|named|is)\s+[\"'\u2018\u201c]?([A-Za-z0-9£$€][^\"'\u2019\u201d,.\n(]{2,80}?)[\"'\u2019\u201d]?(?=\s*(?:[,.(\n]|\bat\b|\bfor\b|\bwhich\b|$))", t, re.I)
    if m: out["offer"] = m.group(1).strip()   # F-142: "My offer is 'Scale to £20k months' at £3,000"
    m = re.search(r"\b(?:for|to|helps?|help) ((?:busy |new |first[- ]time |aspiring |experienced |established )?[a-z][a-z \-']{3,80}?(?: stuck (?:at|on) [£$€]?\d[\d,.]*[kK]?(?:\s?(?:/|a |per )\s?(?:mo|month|year)\w*)?)?)(?: who| that|,| to | so | get| lose| grow| build| make| land| sign|\.|$)", t, re.I)
    if m and not re.match(r"(?:my|me|you|the|a|an|it|this|people who)\b", m.group(1).strip(), re.I) and not re.search(r"\bnot for\b", t[max(0, m.start() - 4):m.start() + 4], re.I):
        if m[1].strip().lower() not in {"share", "build", "launch", "create", "publish", "apply", "sell", "book"}:
            out["who"] = m.group(1).strip()
    out.update(_offer_facts(t))
    if re.search(r"\bproof\b[^.\n]*\bnot yet\b|\bno (?:proof|results|testimonials)(?: yet)?\b|\bnot yet\b", t, re.I): out["proof_none"] = True
    if re.search(r"\btext[- ]only\b|\bno video\b|\bwithout (?:a )?video\b", t, re.I): out["video"] = "text"
    elif re.search(r"\brecord\b", t, re.I): out["video"] = "record"
    return out

def parse_lines(text):
    """The intake card posts 'Key: value' lines under 'VSL funnel answers'."""
    keys = {"business name": "business_name", "brand": "business_name", "offer": "offer", "what you sell": "offer", "price": "price", "cost": "price", "for": "who", "who": "who", "who it's for": "who", "result": "result",
            "not for": "not_for", "proof": "proof", "results": "proof", "booking": "booking", "booking link": "booking", "video": "video", "video link": "video_url"}
    out = {}
    for line in (text or "").splitlines():
        m = re.match(r"^\s*([A-Za-z' ]{2,20}):\s*(.*)$", line)
        if m and m.group(1).strip().lower() in keys:
            k = keys[m.group(1).strip().lower()]; v = m.group(2).strip()
            if v: out[k] = v
    return out

def ai_extract(text, pre):
    if llm.budget_zero() or not (llm.available() or llm._proxied()): return {}
    try:
        j, _ = llm.chat("Extract a coach/consultant's offer details from their message. Reply JSON with keys business_name, offer, offer_price (cost to buy), client_outcome_revenue (a target, never a price or promise), who, result (no monetary claims), not_for, mechanism, timeframe, "
                        "proof (array of {name, outcome, timeframe} ONLY if they literally gave real client results, else []), booking (a URL or ''), video ('text','record','link' or ''), "
                        "video_url. Copy their own words. Never invent a price, result or proof. Empty string when not stated.",
                        f"Already known: {json.dumps(pre)[:1500]}\n\nTheir message:\n{text[:3000]}", json_mode=True, max_tokens=500, temperature=0)
        if not isinstance(j, dict): return {}
        if j.get("offer_price"): j["price"] = j.pop("offer_price")
        allowed = {f["key"] for f in FIELDS} | {"video_url", "mechanism", "timeframe", "client_outcome_revenue"}
        return {k: v for k,v in j.items() if k in allowed and isinstance(v, (str, float, int))}
    except Exception as ex:
        print("vslfunnel ai_extract failed:", type(ex).__name__); return {}

def merge_answers(text, pre):
    """Card answers or free text -> the build inputs. 'use defaults' keeps the prefill. Q1 (offer) is the only required answer."""
    from .market_patterns import split_references
    text, directive = split_references(text)
    pre = dict(pre)
    previous = pre.pop("_research_request", "")
    a = dict(pre)
    if directive or previous: a["_research_request"] = directive or previous
    if ANSWERS_HDR.match(text or ""): got = parse_lines(text)
    elif DEFAULTS.match(text or ""): got = {}
    else:
        got = {k: v for k, v in ai_extract(text, pre).items() if v not in (None, "", [])}
        fallback = parse_free(text)
        for k, v in fallback.items(): got.setdefault(k, v)
        if fallback.get("business_name") or fallback.get("client_outcome_revenue"):
            got.update(_offer_facts(text))
            if fallback.get("price"): got["price"] = fallback["price"]
            elif fallback.get("client_outcome_revenue"): got.pop("price", None)
        first = re.split(r"[.\n]", text or "")[0]
        if (not got.get("offer") and len((text or "").split()) >= 4 and not a.get("offer")
                and not re.match(r"(?i)^\s*(?:hey|hi|ok|okay|so|please|can you|could you|i want you to|i need you to)?[,\s]*(?:build|make|create|set up|run|do|write|launch)\b", first)):
            got["offer"] = _plain(first, 160)   # F-142: "Build me a VSL funnel for …" is the request, never the offer's name
    for k, v in got.items():
        if k == "proof" and isinstance(v, list): a["proof_list"] = v; continue
        if k == "proof" and isinstance(v, str):
            if re.search(r"\bnot yet\b|^\s*no(?:ne)?\b|placeholder", v, re.I): a["proof_none"] = True
            else: a["proof_text"] = v
            continue
        if k == "video" and isinstance(v, str):
            vl = v.lower()
            a["video"] = "record" if "record" in vl else "link" if ("link" in vl or "http" in vl) else "text"
            mm = re.search(r"https?://\S+", v)
            if mm: a["video_url"] = mm.group(0)
            continue
        if k == "booking" and isinstance(v, str):
            mm = re.search(r"https?://\S+", v); a["booking"] = mm.group(0) if mm else ""; continue
        a[k] = v if not isinstance(v, str) else _plain(v, 300)
    for key in ("business_name", "offer"):
        if a.get(key): a[key] = public_name(a[key])
    if a.get("price"): a["price"] = _norm_price(a["price"]) or ""
    return a

def missing(a): return [k for k in ("offer", "price", "who", "result") if not a.get(k)]

# ---------------------------------------------------------------- pending intake (per chat thread) ---------------------------------------------
def _ensure():
    db.x("CREATE TABLE IF NOT EXISTS vsl_intake(thread_id TEXT PRIMARY KEY, username TEXT, prefill TEXT, created REAL)")
    db.x("CREATE TABLE IF NOT EXISTS vsl_leads(token TEXT PRIMARY KEY, slug TEXT, lead_id INTEGER, name TEXT, email TEXT, phone TEXT, consent INTEGER DEFAULT 0, "
         "answers TEXT, route TEXT, score INTEGER, partial INTEGER DEFAULT 1, step INTEGER DEFAULT 0, utm TEXT, status TEXT DEFAULT 'New', booked INTEGER DEFAULT 0, "
         "booked_at TEXT, windows TEXT, survey TEXT, created REAL, updated REAL, contacted_at REAL, demo INTEGER DEFAULT 0, px TEXT DEFAULT '', drafts TEXT DEFAULT '')")
    db.x("CREATE INDEX IF NOT EXISTS vsl_leads_slug ON vsl_leads(slug, created)")
    _add_cols("vsl_leads", ("booking_id TEXT", "personal_video TEXT", "opted_out INTEGER DEFAULT 0", "qual TEXT DEFAULT ''", "watched REAL DEFAULT 0",
                            "self_reported REAL DEFAULT 0"))   # self_reported: when the lead SAID they booked on the embed (a pending signal, never a confirmation)   # Package 27: normalised qualification (asked / unanswered); Hydra watch-page-opened time (info only)

def _add_cols(table, defs):
    """Idempotent ALTER TABLE ... ADD COLUMN (Package 13 columns: linked booking, consented personal video, opt-out flag)."""
    import sqlite3
    try: cols = {r["name"] for r in db.q(f"PRAGMA table_info({table})")}
    except Exception: cols = set()
    for c in defs:
        if c.split()[0] in cols: continue
        try: db.x(f"ALTER TABLE {table} ADD COLUMN {c}")
        except sqlite3.OperationalError as ex:
            if "duplicate column" not in str(ex).lower(): raise

def _pending(tid):
    if not tid: return None
    _ensure(); r = db.q("SELECT * FROM vsl_intake WHERE thread_id=?", (str(tid),), one=True)
    if not r or time.time() - (r["created"] or 0) > 6 * 3600: return None
    return json.loads(r["prefill"] or "{}")

def _set_pending(tid, user, pre):
    _ensure(); db.x("INSERT OR REPLACE INTO vsl_intake(thread_id, username, prefill, created) VALUES(?,?,?,?)", (str(tid), user["username"], json.dumps(pre), time.time()))
def _clear_pending(tid):
    _ensure(); db.x("DELETE FROM vsl_intake WHERE thread_id=?", (str(tid),))

# ---------------------------------------------------------------- copy (AI with a rules fallback) ---------------------------------------------
VERBS = {"plan", "increase", "compare", "review", "lose", "get", "build", "grow", "make", "sign", "land", "book", "fix", "scale", "find", "start", "hit", "reach", "double", "add", "win", "close", "launch",
         "earn", "save", "reduce", "stop", "become", "feel", "sleep", "run", "sell", "attract", "create", "replace", "quit", "buy", "pass", "move", "turn", "keep", "gain", "cut", "learn", "hold", "speak", "write", "deliver", "complete", "improve", "manage", "lead", "return", "use"}
def _res(result):
    r = (result or "").strip().rstrip(".")
    w = (r.split() or [""])[0].lower()
    return r if (w in VERBS or not r) else f"get {r}"
def _cap(s): s = (s or "").strip(); return s[:1].upper() + s[1:]
def _short(s, n=60):
    s = _plain(s, 200)
    return s if len(s) <= n else s[:n].rsplit(" ", 1)[0]

SECTIONS = ["Hook", "Credibility", "Opportunity", "Offer", "Objections", "Who it's for / not for", "Call to action", "Proof", "Recap and final call to action"]
TIMES = {"short": ["0:00–0:30", "0:30–1:15", "1:15–2:15", "2:15–3:15", "3:15–4:15", "4:15–4:45", "4:45–5:00", "5:00–5:30", "5:30–6:00"],
         "long": ["0:00–1:00", "1:00–3:00", "3:00–7:00", "7:00–11:00", "11:00–15:00", "15:00–16:00", "16:00–16:30", "16:30–18:30", "18:30–20:00"]}

def _lesson_copy(a, brand, demo):
    """A worked example through the nine VSL beats and the application follow-up."""
    who, offer, method, outcome = (str(a[k]).strip().rstrip(".") for k in ("who", "offer", "mechanism", "result"))
    price = a.get("price") or ""
    cost = f" Price — {price}." if price else ""
    scope = f"{_cap(offer)}.{cost}"
    timing = f" in {a['timeframe']}" if a.get("timeframe") else ""
    headline = f"We help {who} {_res(outcome)}{timing}."
    wrong = a.get("not_for") or demo.boundary
    issue = str(a.get("pain") or "").strip().rstrip(".")
    included = str(a.get("deliverables") or "").strip().rstrip(".")
    details = f" Includes {included}." if included else ""
    intro, middle, last = demo.beats
    trailer = f"For {who}. {demo.opening} We'll walk through {method}."
    invite = f"Apply below to discuss {method}. Then choose a call time."
    concern = next((text.strip() for text in re.split(r"[;\n]", str(a.get("objections") or ""))
                    if text.strip().endswith("?") and not bad_text(text)), "")
    objection = concern or f"Is {offer} the right fit?"
    answer = f"Consider this example. {middle[2]} {demo.question}"
    proof = f"[Proof for {offer}. Use a verified result with permission. Otherwise omit.]"
    script = {}
    for length in TIMES:
        more = length == "long"
        say = [
            trailer,
            f"At {brand} we work with {who}. {demo.bring}" + (f" {intro[2]}" if more else ""),
            f"Our starting point — {issue}. {demo.question} " + (middle[2] if more else intro[2]),
            f"{scope}{details} Our approach uses {method}." + (f" {last[2]}" if more else ""),
            f"{objection} Before committing, ask how much time {method} would take. {demo.bring}" if more else f"{objection} {answer}",
            f"{_cap(offer)} is for {who}. Who should skip it? {_cap(wrong)}." if a.get("not_for") else
            f"{_cap(offer)} is for {who}. What falls outside the scope? {demo.boundary}.",
            invite,
            proof,
            f"{demo.takeaway}. That's one way to work towards your goal — {outcome}. {scope} " + (f"{a['refund']} " if a.get("refund") else "") + "Apply below for a call.",
        ]
        # Time the actual narration at roughly 135 words per minute. Reserve an
        # editable hold for verified proof instead of reading the cue aloud.
        def stamp(seconds):
            return f"{seconds // 60}:{seconds % 60:02d}"

        elapsed = 0
        script[length] = []
        for i, title in enumerate(SECTIONS):
            pauses = len(re.findall(r"[.?!]\s", say[i]))
            duration = 8 if say[i] == proof else max(3, round(len(say[i].split()) * 60 / 135 + pauses / 2))
            slot = f"{stamp(elapsed)}–{stamp(elapsed + duration)}"
            script[length].append({"n": i + 1, "section": title, "time": slot, "say": say[i]})
            elapsed += duration
    topics = [(demo.question, intro[2]), (f"What does {offer} involve?", scope + details),
              (f"How do we explore {method}?", middle[2]), ("What should I bring?", demo.bring)]
    return {
        "headlines": [headline, f"{demo.title} — {offer}", f"For {who}. {demo.question}"],
        "headline": headline, "eyebrow": demo.title, "sub": f"{demo.opening} A closer look at {method}.",
        "chapters": [b[0] for b in demo.beats] + [_cap(offer)],
        "bullets": [b[2] for b in demo.beats] + [demo.takeaway],
        "for": [_cap(who), f"Your aim — {outcome}", f"You want to explore {method}"],
        "not_for": [_cap(wrong)],
        "letter": [{"h": demo.title, "p": f"{demo.opening} Think about {issue}."},
                   {"h": intro[0], "p": intro[2]}, {"h": middle[0], "p": middle[2]},
                   {"h": last[0], "p": f"{last[2]} {scope}{details}"}],
        "faq": [{"q": q, "a": answer} for q, answer in topics[1:]],
        "cta": "Apply for a call", "script": script,
        "confirm": {"headline": f"Your call with {brand} is booked", "welcome": f"{demo.bring} We'll discuss {method}.",
                    "breakouts": [{"q": q, "say": answer, "answer": answer} for q, answer in topics],
                    "survey": [demo.question, f"What have you tried for {issue}?", f"What should we cover about {offer}?"]},
        "received": {"headline": f"{brand} received your application.", "line": f"Thanks for your interest in {offer}.",
                     "resource": {"title": demo.title, "points": [b[2] for b in demo.beats]}},
        "questions": {"q2": f"Does this describe you — {who}?", "q3": demo.question, "q6": f"Can you set aside time for {method}?"},
        "emails": [{"subject": question, "body": f"{answer}\n\n{brand}"} for question, answer in topics],
        "nurture": {"subject": demo.title, "body": f"{demo.opening} {intro[2]} {demo.question}"},
    }


def rules_copy(a, brand):
    from .teaching_example import lesson
    demo = lesson(a.get("offer"), a.get("mechanism"), a.get("who"), a.get("result"))
    if demo and a.get("pain"):
        return _lesson_copy(a, brand, demo)
    offer, who, result = a.get("offer") or "my programme", a.get("who") or "people like you", a.get("result") or "the result you want"
    price, mech, tf = a.get("price") or "", a.get("mechanism") or "", a.get("timeframe") or ""
    not_for = a.get("not_for") or f"people looking for a quick fix or someone to do it all for them"
    r = _res(result)
    h1 = f"We help {who} {r}" + (f" using the {mech}" if mech else "") + (f" in {tf}" if tf else "") + "."
    h2 = f"The {_short(offer, 50)} that helps {who} {r}, even if you've tried before."
    h3 = f"Not for {_short(not_for, 60)}. For {who} ready to {r}."
    sub = f"Watch this short video to see how it works, who it's for, and what happens next, so you can decide if a call makes sense."
    script = {}
    for L in ("short", "long"):
        more = L == "long"
        say = [
            f"If you're one of the {who} who wants to {r}, this video is for you. In the next few minutes I'll show you how it works, who it's for, and how to get started.",
            f"I'm the person behind {brand}. I work with {who} on exactly this. [Add one real, specific credibility point here: years doing it, who you've worked with, what you've done yourself.]",
            f"For {who}, the first question is what needs to change to {r}." + (f" That's why I built the {mech}." if mech else "") +
            (" Walk through the three biggest mistakes you see, and why now is the right time to fix them." if more else ""),
            f"Here's the offer: {offer}." + (f" It's {price}." if price else " [Say your price here: the page states it too.]") + " I'll walk you through exactly what you get and how it works, step by step.",
            "You might be thinking: will this work for me, do I have the time, is it worth the money? " + ("[Take each one in turn and answer it honestly, using the real questions people ask you on calls.]" if more else "[Answer each one in a sentence, honestly.]"),
            f"This is for {who} who are ready to put the work in. It's not for {not_for}.",
            "If that sounds like you, click the button below this video. It's a short application, then you pick a time for a call. On the call we'll talk about price, start date and whether it's the right fit.",
            "[Proof: show a real client result here, with their permission: name, what changed and how long it took. Leave this out until you have one.]",
            f"So: {offer}, for {who} who want to {r}." + (f" It's {price}." if price else "") + (f" {a['refund']}" if a.get("refund") else "") + " Click below to apply, and I'll see you on the call.",
        ]
        script[L] = [{"n": i + 1, "section": s, "time": TIMES[L][i], "say": say[i]} for i, s in enumerate(SECTIONS)]
    draft = {
        "headlines": [h1, h2, h3], "headline": h1, "sub": sub, "eyebrow": f"For {who}",
        "chapters": [f"Why most {who} stay stuck", "How it works, step by step", "What you get and what it costs", "Who it's for (and who it isn't)"],
        "bullets": [f"A clear plan to {r}", "What to stop doing straight away", "How the programme works week by week", "Exactly what happens on the call"],
        "for": [f"{_cap(who)} who want to {r}", "You can make time each week to do the work", "You want a plan, not more information"],
        "not_for": [_cap(not_for)] + (["Anyone after a quick fix"] if "quick fix" not in not_for.lower() else []) + ["Anyone not ready to start in the next 90 days"],
        "letter": [{"h": "Is this for you?", "p": f"If you're one of the {who} who wants to {r}, this page is for you. It shows how it works, who it's for, and how to get started."},
                   {"h": "Where to start", "p": f"For {who}, the first question is what needs to change to {r}." + (f" That's why we built the {mech}." if mech else "")},
                   {"h": "What we do", "p": f"{_cap(offer)}." + (f" The investment is {price}." if price else "") + " On a short call we walk you through exactly what you get, how it works week by week, and whether it's the right fit."},
                   {"h": "Will it work for me?", "p": f"That's what the call is for. We'll look at where you are now and tell you straight if it isn't the right fit, and point you somewhere better."}],
        "faq": [{"q": "What happens on the call?", "a": "We look at where you are now, whether this is the right fit, the price and when you'd start. No pressure either way."},
                {"q": "How much time does it take?", "a": "Tell people the real weekly time it takes here."},
                {"q": "What if it isn't right for me?", "a": "Then we'll say so on the call, and point you somewhere better."}],
        "cta": "Apply for a call", "script": script,
        "confirm": {"headline": "Your call is booked: 2 quick steps before we speak",
                    "welcome": f"Hi, it's me from {brand}. Thanks for booking. Before we speak I want to help you do your research, so you get the most from the call. Below are short videos "
                               "that answer the questions people ask most. Watch them, add the call to your calendar, and reply READY to my text or email so I know it reached you.",
                    "breakouts": [{"q": f"What exactly do you do, and how do I {r}?", "say": f"Open with the question. Walk through how {offer} works, step by step, and what they'll do each week.",
                                   "answer": f"{_cap(offer)}. On the call we'll walk you through how it works step by step, and what you'd do each week."},
                                  {"q": f"Is it for someone like me?", "say": f"Open with the question. Tell one real story of a client like them ({who}), with permission. If you don't have one yet, explain who it works best for.",
                                   "answer": f"It's built for {who}. If it isn't the right fit for you, we'll say so on the call."},
                                  {"q": "Is it worth the price, and do I have the time?", "say": "Open with the question. Handle the top objection honestly: the price, the time it takes and the risk. No pressure, no hype.",
                                   "answer": (f"The investment is {price}. " if price else "") + "We'll go through the cost, the time it takes each week and what's involved, so you can decide with no pressure."},
                                  {"q": "What happens on the call, and in the first 30 days?", "say": "Open with the question. Walk through the call, what happens straight after, and the first 30 days.",
                                   "answer": "We look at where you are now and where you want to be, answer your questions, and if it's a fit, map out your first 30 days."}],
                    "survey": ["What's the #1 thing you want answered on the call?", "What have you already tried?", "Anything else I should know before we speak?"]},
        "received": {"headline": "Thanks, we've got your application", "line": "Someone from our team will contact you within 24 hours to talk through the best next step for you.",
                     "resource": {"title": f"While you wait: 3 things {who} can do this week", "points": [f"Write down exactly where you are now and where you want to be.", "Pick one thing to stop doing this week, and stick to it.", "List the questions you'd want answered before you start anything new."]}},
        "questions": {"q2": f"Are you one of the {who}?", "q3": "What's your biggest challenge with this right now?", "q6": "Can you commit a few hours a week to this?"},
        "emails": [{"subject": f"How {_short(offer, 40)} works", "body": f"Here's exactly how {offer} works and how {who} use it to {r}. [2–3 short paragraphs: the steps, in plain words.]"},
                   {"subject": "Is this for someone like you?", "body": f"Here's who this works best for, and who it doesn't. [One real client story like theirs, with permission, or the 'who it's for' list.]"},
                   {"subject": "The question most people ask before the call", "body": "Most people ask about the price, the time it takes, and the risk. Here are straight answers. [Answer each in 2 lines.]"},
                   {"subject": "What happens on our call (and after)", "body": "Here's what we'll cover on the call, what happens straight after, and what your first 30 days look like."}],
        "nurture": {"subject": "A quick resource for you", "body": f"Thanks for applying. I put together a short guide for {who} on the first steps to {r}. Would it help if I sent it over?"},
    }

    from . import growth_brief
    return growth_brief.apply(draft, a)

COPY_SYS = """You write direct-response VSL funnel copy for a coach or consultant (the member), in their voice, for their own funnel.
Method (follow it exactly): a 9-part VSL: 1 Hook (say exactly what you help with and who it's for, then a 30-second trailer of what the video covers),
2 Credibility (believable, specific, no bragging; leave a [bracketed placeholder] for any real fact you don't know), 3 Opportunity (bigger picture, why now, why the
usual fixes fail), 4 Offer (what they get and how it works; state the price exactly as given, no inflated 'worth' or anchor price), 5 Objections (real ones: will it work
for me, time, money), 6 Who it's for / not for, 7 CTA ('click below to apply', short form then pick a time), 8 Proof (ONLY a [bracketed placeholder] telling the member
to add a real client result), 9 Recap + final CTA (mention a refund policy only if one is given).
Spoken lines, short sentences, no lead-in. One video, one action. Headlines: 3 variants: F1 "We help [who] get [result] (without [pain]) (using [mechanism]) (in [timeframe])",
F2 "The only [category] that [outcome] even if [objection]", F3: frame a concrete question the audience has. Positive, complete, max 18 words and 110 characters each. Specific and believable,
no ranges, no hype words, no guarantee.
NEVER: invent testimonials, client results, statistics, numbers, income figures or credentials; mention any price other than the one given; fake scarcity, deadlines or
'limited spots'; guarantees; loans/credit/borrowing; name any real person or other company; shame the reader; pretend automation is a human.
Reply as JSON with keys: headlines (3 strings), sub (one line selling the click on the video), eyebrow (max 5 words), chapters (4 short strings), bullets (4-5 benefit
bullets), for (3), not_for (3), faq (3 objects {q,a}, one-line answers), cta (max 4 words, states the next step), script_short (9 strings, ~6 min total, one per section in order),
script_long (9 strings, ~20 min total; longer, with more teaching in 3-5), confirm_welcome (60-90 second spoken welcome for the confirmation page: thanks, 'I'll help you do your
research', what's on the page, what happens next), breakouts (4 objects {q, say} in this order: what exactly do you do and how do I get the result; is it for someone like me;
top objection price/time/risk; what happens on the call and the first 30 days), survey (3 questions), received_line (honest: someone will contact them within 24 hours),
resource_title, resource_points (3 practical tips), q2 (a yes/no 'are you [ICP condition]?' question mirroring the ad), q3 (their biggest challenge, open), q6 (a commitment/time
question), emails (4 objects {subject, body}, value-dense, in the same 4-quadrant order, 80-140 words each, use {first_name} for the name), nurture ({subject, body}: value first,
asks permission, never 'just checking in')."""

def ai_copy(a, brand, ground_notes):
    if llm.budget_zero() or not (llm.available() or llm._proxied()): return None
    facts = {k: a.get(k) for k in ("offer", "price", "who", "result", "not_for", "mechanism", "timeframe", "pain", "refund", "deliverables", "objections", "tone") if a.get(k)}
    try:
        from . import member_method
        guidance = member_method.writer_notes("vsl", " ".join(str(facts.get(k) or "") for k in ("offer", "who", "mechanism")))
        j, _ = member_method.writer_chat(guidance, COPY_SYS, f"BRAND: {brand}\nFACTS (the only facts you may use): {json.dumps(facts)}\n" + (f"METHOD NOTES: {ground_notes[:1500]}\n" if ground_notes else ""),
                        json_mode=True, max_tokens=4200, temperature=0.45)
    except Exception as ex:
        print("vslfunnel ai_copy failed:", type(ex).__name__, str(ex)[:120]); return None
    return j if isinstance(j, dict) and j.get("headlines") else None

def hero_ok(h):
    from . import verifier
    return bool(isinstance(h, str) and h.strip() and len(h) <= 110 and len(h.split()) <= 18
                and not re.search(r"^\W*not\s+for\b|\d+\s?(?:-|–|to)\s?\d+|\b(?:and|or|the|with|to|for|in|a|using|your)$|[,:;…-]$", h.strip(), re.I)
                and not re.search(r"\bget (?:plan for|increase your|build a)\b", h, re.I)
                and not verifier.inspect(h))

def _merge_ai(base, j, c):
    """Take each AI field only if it survives the scrub; otherwise keep the rules version."""
    L = lambda s, n=300: clean_line(s, c, n)
    def lst(key, n, cur, size=200):
        xs = [L(x, size) for x in (j.get(key) or []) if isinstance(x, str)]
        xs = [x for x in xs if x]
        return xs[:n] if len(xs) >= min(n, 2) else cur
    out = dict(base)
    hs = [h for h in (L(x, 110) for x in (j.get("headlines") or []) if hero_ok(x)) if hero_ok(h)]
    if hs: out["headlines"] = (hs + base["headlines"])[:3]; out["headline"] = out["headlines"][0]
    for k, n in (("sub", 220), ("eyebrow", 48), ("cta", 32)):
        v = L(j.get(k) or "", n)
        if v: out[k] = v
    out["chapters"] = lst("chapters", 4, base["chapters"], 80); out["bullets"] = lst("bullets", 5, base["bullets"], 140)
    if out["bullets"] != base["bullets"]: out.pop("bullets_title", None)
    out["for"] = lst("for", 3, base["for"], 140); out["not_for"] = lst("not_for", 3, base["not_for"], 140)
    fq = [{"q": L(x.get("q"), 140), "a": L(x.get("a"), 260)} for x in (j.get("faq") or []) if isinstance(x, dict)]
    fq = [x for x in fq if x["q"] and x["a"]]
    if len(fq) >= 2: out["faq"] = fq[:3]
    for L_, key in (("short", "script_short"), ("long", "script_long")):
        xs = j.get(key) or []
        if isinstance(xs, list) and len(xs) >= 9:
            sc = []
            for i in range(9):
                s = xs[i] if isinstance(xs[i], str) else (xs[i] or {}).get("say") or (xs[i] or {}).get("text") or ""
                s = L(s, 2400 if L_ == "long" else 900)
                if i == 7: s = "[Proof: show a real client result here, with their permission: name, what changed and how long it took. Leave this out until you have one.]"
                sc.append({"n": i + 1, "section": SECTIONS[i], "time": TIMES[L_][i], "say": s or base["script"][L_][i]["say"]})
            out["script"] = {**out["script"], L_: sc}
    cf = dict(base["confirm"])
    w = L(j.get("confirm_welcome") or "", 1400)
    if w: cf["welcome"] = w
    bo = [{"q": L(x.get("q"), 140), "say": L(x.get("say"), 900)} for x in (j.get("breakouts") or []) if isinstance(x, dict)]
    if len(bo) >= 4 and all(x["q"] and x["say"] for x in bo[:4]):
        old = cf.get("breakouts") or []
        cf["breakouts"] = [{**x, "answer": (old[i].get("answer") if i < len(old) else "")} for i, x in enumerate(bo[:4])]
    sv = [L(x, 140) for x in (j.get("survey") or []) if isinstance(x, str)]
    if len([x for x in sv if x]) >= 2: cf["survey"] = [x for x in sv if x][:3]
    out["confirm"] = cf
    rc = dict(base["received"])
    rl = L(j.get("received_line") or "", 240)
    if rl and re.search(r"\b24 hours\b|\bwithin\b", rl): rc["line"] = rl
    rt = L(j.get("resource_title") or "", 120); rp = [x for x in (L(p, 220) for p in (j.get("resource_points") or []) if isinstance(p, str)) if x]
    if rt and len(rp) >= 2: rc["resource"] = {"title": rt, "points": rp[:4]}
    out["received"] = rc
    qs = dict(base["questions"])
    for k in ("q2", "q3", "q6"):
        v = L(j.get(k) or "", 160)
        if v: qs[k] = v if v.endswith("?") else v + "?"
    out["questions"] = qs
    em = [{"subject": L(x.get("subject"), 90), "body": L(x.get("body"), 1400)} for x in (j.get("emails") or []) if isinstance(x, dict)]
    if len(em) >= 4 and all(x["subject"] and x["body"] for x in em[:4]): out["emails"] = em[:4]
    nu = j.get("nurture") if isinstance(j.get("nurture"), dict) else {}
    if L(nu.get("subject"), 90) and L(nu.get("body"), 900): out["nurture"] = {"subject": L(nu.get("subject"), 90), "body": L(nu.get("body"), 900)}
    return out

def _ground_notes(owner):
    try:
        from . import autofunnel
        g, _ = autofunnel.ground("vsl", owner=owner)
        from . import name_scrub
        return " | ".join(name_scrub.scrub(x.get("excerpt") or "")[:220] for x in g[:5]), g
    except Exception: return "", []

def _proof_from(a):
    out = []
    for p in a.get("proof_list") or []:
        if isinstance(p, dict) and (p.get("name") or "").strip() and (p.get("outcome") or "").strip():
            out.append({"name": _plain(p["name"], 60), "outcome": _plain(p["outcome"], 200), "timeframe": _plain(p.get("timeframe"), 60), "quote": ""})
    if not out and a.get("proof_text"):
        for part in re.split(r"[;\n]|(?<=\.)\s+", a["proof_text"]):
            mm = re.match(r"\s*([A-Z][\w.'-]*(?:\s[A-Z][\w.'-]*)?)[,:\-–]\s*(.{6,200})", part)
            if mm: out.append({"name": mm.group(1), "outcome": mm.group(2).strip().rstrip("."), "timeframe": "", "quote": ""})
    return out[:6]

def _brand(user, a):
    if public_name(a.get("business_name")):
        return _plain(public_name(a["business_name"]), 48)
    if member_context.FOR_CLIENT.get():
        return _plain(member_context.profile(user)["business_name"], 48)
    b = sites._signup_name() if hasattr(sites, "_signup_name") else ""
    p = _profile(user)
    if not b: b = _plain(p.get("business_name") or "", 48)
    b = b or _plain(a.get("brand") or "", 48) or _plain(p.get("brand") or "", 48)
    if not b and tenancy.is_client():   # the workspace was opened under the member's business name: still their own onboarding, never invented
        b = _plain(str((tenancy.current() or {}).get("name") or ""), 48)
    return public_name(b) or "Your business"   # placeholder: QA hard-fails (gate_brand) and the intake card asks for the name

def _client_copy(base, a):
    """Build the text-only pitch around the actual method and contents. Never
    splice a full instruction into a noun phrase like 'using the <method>'."""
    def read(key):
        return clean_line(a.get(key) or "", a, 240).strip(" .")

    def lines(key):
        return [s.strip(" .") for s in re.split(r"[;•]|->|→", read(key)) if s.strip(" .")][:5]

    steps, included = lines("mechanism"), lines("deliverables")
    offer, who, result = read("offer"), read("who"), read("result")
    if not steps or not (offer and who and result):
        return
    pain = read("pain")
    question = next((v for v in lines("objections") if v.endswith("?")), "")
    process = ". ".join(map(_cap, steps)) + "."
    benefit = f"{_cap(offer)} for {who}"
    lead = question or (pain if pain.endswith("?") else benefit)
    if len(steps) > 2:
        lead = _cap(result)
    base["headline"] = lead
    base["headlines"] = [lead, _cap(offer) if lead != offer else _cap(result), f"How {_short(offer, 50)} works"]
    base["sub"] = (f"{_cap(offer)}. " if lead != benefit else "") + process
    base["letter"] = [
        {"h": "The starting point", "p": pain if pain.endswith("?") else f"{_cap(pain)}."} if pain and pain != lead else
        {"h": "Who it’s for", "p": f"{_cap(offer)} is designed for {who}."},
        {"h": "What you’ll practise" if len(steps) > 1 else "The method", "p": process},
        {"h": "Your goal", "p": _cap(result) + "."},
    ]
    if included:
        base["bullets"] = included
    base["questions"]["q2"] = f"Does this describe you? {_cap(who)}."
    base["questions"]["q3"] = f"What would you like help with in {offer}?"
    base["confirm"]["breakouts"][0]["answer"] = process
    base["received"]["resource"] = {
        "title": f"Before your call about {offer}",
        "points": [f"Think about your goal for {offer}.", "Bring an example of the challenge you’re facing.",
                   "Which part of the process would you like to see in detail?"],
    }


def build(user, a, thread_id=None):
    from . import copy_gate; copy_gate.require_ai("VSL funnel")   # no template funnel when AI is off
    owner = _is_owner(user)
    a = dict(a)
    research_request = a.pop("_research_request", "")
    if a.get("offer"): a["offer"] = public_name(a["offer"])
    brand = public_name(_brand(user, a)) or "Your business"
    if member_context.FOR_CLIENT.get():
        from . import workshop_slides
        brief = workshop_slides.confirmed(user)
        a = {**{k: brief[k] for k in ("deliverables", "objections", "tone", "pain", "mechanism") if brief.get(k)}, **a}
    if not a.get("not_for"): a["not_for"] = "people looking for a quick fix or a done-for-you shortcut"
    base = rules_copy(a, brand)
    if member_context.FOR_CLIENT.get(): _client_copy(base, a)
    notes, g = _ground_notes(owner)
    c0 = {**a, "price": a.get("price") or ""}
    from . import market_patterns
    brief = " ".join(str(a.get(k) or "") for k in ("niche", "offer", "who"))
    report = market_patterns.collect(user, brief=(brief + "\n" + research_request).strip())
    j = ai_copy(a, brand, (market_patterns.direction(report) + "\n" + (notes or "")).strip())
    copy = _merge_ai(base, j, c0) if j else base
    if not hero_ok(copy["headline"]):
        choices = list(copy["headlines"]) + [f"How {brand} works", "See how the offer works"]
        copy["headline"] = next(h for h in choices if hero_ok(h))
        copy["headlines"] = [copy["headline"]] + [h for h in choices if h != copy["headline"] and hero_ok(h)][:2]
    if not j:   # P9 #36: the built-in template wrote this (AI off or failed): labelled ai False and the fixed build price is not charged
        from . import fallback as _fb; _fb.void_charge()
    pn = price_num(a.get("price"))
    c = {**copy, "price_note": PRICE_NOTE, "brand": brand, "accent": "#2f5bff", "offer": a.get("offer") or "", "price": a.get("price") or "", "who": a.get("who") or "", "result": a.get("result") or "",
         "not_for_text": a.get("not_for") or "", "mechanism": a.get("mechanism") or "", "timeframe": a.get("timeframe") or "", "refund": a.get("refund") or "",
         "length": "short" if pn >= 3000 or pn == 0 else "long", "video": "", "video_file": "", "confirm_video": "", "confirm_video_file": "",
         "video_plan": a.get("video") or "text", "booking_url": a.get("booking") if is_cal(a.get("booking") or "") else "", "gap_hours": 48, "routing": "lenient",
         "pixel": "", "proof": _proof_from(a), "proof_confirmed": False, "rep": _rep_name(user), "research": [], "ad_promise": "", "hours": 24, "reschedule": "",
         "flow": "form_first" if a.get("flow") in ("form_first", "hydra") else "vsl_first"}
    # funnelpro: per-member design (STANDARDS S-P3/S-X1) — accent/type/hero from their profile, never a shared template look
    try:
        from . import design_system as DS   # design-variety: persisted per member, matches their other pages and ads
        prof = member_context.profile(user["username"])
        design = DS.for_member(user["username"], {**prof, "niche": a.get("niche") or prof.get("niche"), "tone": a.get("tone") or prof.get("tone"),
                                "offer": a.get("offer") or prof.get("offer"), "avatar": a.get("who") or prof.get("avatar")}, brand=brand)
        # A new page may reuse an older member palette. Leave saved designs intact.
        design = {**design, "touch_targets": 1}
        c["accent"] = design["accent"]
    except Exception:
        design = None
    if a.get("video_url"):
        emb = sites.video_embed(a["video_url"])
        if emb: c["video"] = emb
    slug = secrets.token_hex(6)
    d = sites.root() / slug; d.mkdir(parents=True, exist_ok=False)
    m = {"slug": slug, "kind": KIND, "market_review": report, "title": f"{brand}: VSL funnel", "tenant": sites._tid(), "username": user["username"], "thread_id": thread_id, "created": time.time(),
         "pages": list(PAGES), "preview_guide": 1, "copy": c, "ai": bool(j), "brand": brand, "intake": {k: v for k, v in a.items() if isinstance(v, (str, bool, int, float))},
         "grounding": [({"title": x.get("title"), "path": x.get("path"), "lines": x.get("lines")} if owner else {"title": x.get("title")}) for x in g[:6]],
         **({"design": design} if design else {})}
    from . import site_identity
    site_identity.capture(m, d)
    _save(m)
    from . import sample_scope; sample_scope.own("site", slug)
    return m

def build_for(user, text, thread_id=None, fallback_offer=""):
    """webrun: the Start/Ask and goals entry point. One call builds the full done-for-you VSL funnel (a private preview until the member approves it)."""
    a = merge_answers(text or "", prefill(user, text or ""))
    if not a.get("offer"): a["offer"] = _plain(fallback_offer or "your coaching programme", 160)
    from . import paused_builds   # billed at funnel_build; raises paused_builds.BuildPaused at 0 credits (answers kept)
    if paused_builds.needs_confirm("funnel_build"):   # charged workspace: waits for Go ahead (NeedsConfirm is a BuildPaused)
        raise paused_builds.NeedsConfirm(paused_builds.request_confirm("funnel_build", user, a, thread_id=thread_id))
    return paused_builds.billed_build("funnel_build", user, a, thread_id=thread_id)

def _rep_name(user):
    if member_context.FOR_CLIENT.get(): return ""
    n = ""
    try:
        from . import settings
        n = (settings.get("profile") or {}).get("first_name") or ""
    except Exception: pass
    if not n and isinstance(user, dict): n = (user.get("name") or "").split(" ")[0]
    n = _plain(n, 30)
    return "" if (not n or REAL_PERSON.search(n) or "@" in n) else n

def _is_owner(user):
    t = tenancy.current()
    return (not t or t.get("kind") == "owner") and (user or {}).get("role") in ("owner", None)

def _save(m):
    with _LOCK: sites._save_site(sites.root() / m["slug"] / "site.json", m)

def load(slug):
    m = sites._meta(slug)
    if m.get("kind") != KIND: raise HTTPException(404, "not found")
    return m

def own(slug, u):
    m = sites._own(slug, u)
    if m.get("kind") != KIND: raise HTTPException(404, "not found")
    return m

# ---------------------------------------------------------------- pages ------------------------------------------------------------------------
XCSS = """
.vb{background:#111827;color:#fde68a;font:600 13px system-ui;padding:8px 12px;text-align:center}
.hero2{padding:44px 0 28px}.hero2 .center{max-width:860px}.hero2 h1{font-size:clamp(30px,4.6vw,52px)}.hero2 .sub{margin:0 auto 22px;max-width:640px}
.vwrap{max-width:860px;margin:0 auto}.player video{position:absolute;inset:0;width:100%;height:100%;background:#000}
.cta{display:flex;flex-direction:column;align-items:center;gap:8px;margin:22px auto 0;max-width:520px}.cta .btn{margin:0;min-height:52px;display:flex;align-items:center;justify-content:center}
.price{font-size:14px;color:var(--muted)}.chap{display:grid;grid-template-columns:repeat(2,1fr);gap:10px;margin-top:18px;text-align:left}
.chap div{background:#fff;border:1px solid var(--line);border-radius:12px;padding:12px 14px;font-weight:600;font-size:15px}
.proofs{display:grid;grid-template-columns:repeat(3,1fr);gap:14px}.proof{background:#fff;border:1px solid var(--line);border-radius:16px;padding:18px}
.proof b{display:block}.proof span{color:var(--muted);font-size:14px}
.two{display:grid;grid-template-columns:1fr 1fr;gap:20px}.two .tile h3{margin-bottom:10px}.no div::before{background:#fde8e8 url("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'><path d='M7 7l10 10M17 7L7 17' fill='none' stroke='%23b42318' stroke-width='2.6' stroke-linecap='round'/></svg>") center/14px no-repeat}
.letter{max-width:720px;margin:0 auto}.letter p{font-size:18px;margin:0 0 16px}.letter h3{margin:26px 0 8px;font-size:15px;letter-spacing:.04em;text-transform:uppercase;color:var(--acc)}
.sticky{position:sticky;bottom:0;z-index:6;background:rgba(255,255,255,.96);border-top:1px solid var(--line);padding:10px 16px;display:none}
.sticky .btn{margin:0;min-height:48px;display:flex;align-items:center;justify-content:center}
.stepbar{height:6px;background:var(--line);border-radius:99px;overflow:hidden;margin-bottom:18px}.stepbar i{display:block;height:100%;background:var(--acc)}
.opts{display:grid;gap:10px;margin-top:8px}.opts label{display:flex;gap:12px;align-items:center;border:1px solid #d5d9e0;border-radius:12px;padding:14px 16px;margin:0;font-size:16px;font-weight:600;min-height:52px;cursor:pointer;background:#fff}
.opts input{width:20px;height:20px;flex:none;accent-color:var(--acc)}.opts label:has(input:checked){border-color:var(--acc);background:var(--soft)}
.chk{display:flex;gap:10px;align-items:flex-start;font-weight:500;font-size:14px;margin-top:16px}.chk input{width:20px;height:20px;flex:none;margin-top:2px}
.back{display:inline-block;margin-top:14px;font-size:14px;color:var(--muted)}.narrow{max-width:620px;margin:0 auto}
.cal{width:100%;min-height:720px;border:0;border-radius:16px;background:#fff}.grid4{display:grid;grid-template-columns:repeat(2,1fr);gap:16px}
.bo{background:#fff;border:1px solid var(--line);border-radius:16px;padding:18px}.bo .player{border-radius:12px;margin-bottom:12px}.bo h3{font-size:17px;margin-bottom:6px}.bo p{color:var(--muted);font-size:15px}
.checks{display:grid;gap:10px;margin:18px 0}.checks div{display:flex;gap:12px;background:#fff;border:1px solid var(--line);border-radius:12px;padding:14px 16px;font-weight:600}
.checks div span{flex:none;width:26px;height:26px;border-radius:8px;border:2px solid var(--acc)}.ph{border:2px dashed #b45309;background:#fffbeb;color:#7a4b00;padding:16px;border-radius:12px;font-size:14px}
.res{display:grid;gap:8px}.res a{display:block;background:#fff;border:1px solid var(--line);border-radius:12px;padding:12px 16px;font-weight:600;text-decoration:none}
.fine2{font-size:12px;color:var(--muted);max-width:760px;line-height:1.5}
img,video,iframe{max-width:100%}body{overflow-wrap:break-word}.outline{margin:10px 0 0 18px;padding:0}.outline li{margin:6px 0}
@media(max-width:860px){.sticky{display:block}.proofs,.two,.grid4,.chap{grid-template-columns:1fr}.hero2{padding:26px 0 18px}.letter p{font-size:17px}}
"""

def _qs(utm, **kw):
    d = {k: v for k, v in (utm or {}).items() if k in UTM_KEYS and v}
    d.update({k: v for k, v in kw.items() if v not in (None, "")})
    return ("?" + urlencode(d)) if d else ""

def _pixel_id(c): return re.sub(r"\D", "", str(c.get("pixel") or ""))[:20]

def _pixel(c, events, eids=None):
    pid = _pixel_id(c)
    if not pid: return ""
    eids = eids or {}
    return "".join(f'<img alt="" height="1" width="1" style="display:none" src="https://www.facebook.com/tr?id={pid}&amp;ev={ev}'
                   + (f'&amp;eid={eids[ev]}' if eids.get(ev) else '') + '&amp;noscript=1">' for ev in events)

# Addendum s12 / journey.tracking_decision: nothing reaches an ad platform unless the visitor opted in, the page is published (a preview says
# "nothing is sent to anyone"; a download pack has no server to gate it), the pixel is the one the connected ad account is bound to, and the
# conversion passes the journey decision (objective, qualification, once per event id).
TRACK_FACT = {"Lead": "qualified", "Schedule": "booking_confirmed", "CompleteRegistration": "webinar_registered"}
TRACK_OBJECTIVE = {"Lead": "qualified_call", "Schedule": "qualified_call", "CompleteRegistration": "registration"}   # objectives are never mixed (journey.TRACKING_MATRIX)
TRACK_COOKIE_DAYS = 180
def tracking_cookie(slug): return "trk_" + re.sub(r"[^a-zA-Z0-9]", "", str(slug))[:40]

def tracking_consent(m, request):
    """True (opted in), False (declined or revoked) or None (no choice yet). None and False both keep every tag off."""
    return {"1": True, "0": False}.get(request.cookies.get(tracking_cookie(m["slug"])))

def _bound_pixel(pid):
    """The pixel this site may report to: the connected Meta account's pixel when one is connected, else the owner's own pasted id."""
    try:
        from . import meta_ads
        return meta_ads._conn().get("pixel_id") or pid
    except Exception: return None

def tracked_events(m, ctx, events):
    """-> (events allowed onto this page, {event: dedupe id}). Fail closed: any missing condition means no tag at all."""
    c = m["copy"]; pid = _pixel_id(c); lead = ctx.get("lead") or ctx.get("reg") or {}; slug = m["slug"]   # a webinar registrant plays the lead's part on its own pages
    if not pid or not m.get("published") or ctx.get("download") or ctx.get("tracking_consent") is not True: return [], {}
    bound = _bound_pixel(pid)
    if bound != pid: return [], {}
    from . import journey
    route = lead.get("route") or ""; out = []; eids = {}
    for ev in events:
        fact = TRACK_FACT.get(ev)
        if fact is None:
            if ev == "PageView": out.append(ev)   # no conversion claim: consent and the binding above are its whole gate
            continue
        tok = lead.get("token")
        if not tok: continue
        eid = hashlib.sha256(f"{tok}:{ev}".encode()).hexdigest()[:24]   # the lead's private page token never leaves this server
        d = journey.tracking_decision(fact, subject=f"{m.get('kind') or 'vsl'}:{eid[:12]}", objective=TRACK_OBJECTIVE[ev], consent=True, site_id=slug, bound_site_id=slug,
                                      account_id=pid, bound_account_id=bound, qualification={"Q": "qualified", "S": "not_qualified", "H": "not_qualified"}.get(route),
                                      event_id=eid, channel="browser", record=bool(ctx.get("record_tracking")))
        if d["fire"]: out.append(ev); eids[ev] = eid
    return out, eids

_TRK_BTN = "flex:1 1 120px;min-height:44px;padding:8px 14px;border:1px solid currentColor;border-radius:10px;background:transparent;color:inherit;font:inherit;font-weight:600;cursor:pointer"   # the same look for both answers
def _tracking_controls(m, ctx):
    """The visitor's own choice, off until they allow it; both answers are equally easy, and it can be changed from any page later."""
    c = m["copy"]
    if not _pixel_id(c) or not m.get("published") or ctx.get("download"): return "", ""
    act = f"/s/{e(m['slug'])}/tracking-consent"; nxt = f'<input type="hidden" name="next" value="{e(ctx.get("here") or "")}">'
    choice = ctx.get("tracking_consent")
    if choice is None:
        return (f'<form method="post" action="{act}" style="display:flex;flex-wrap:wrap;gap:8px;align-items:center;max-width:720px;margin:0 auto;padding:10px 16px;font-size:14px">{nxt}'
                f'<span style="flex:1 1 100%">{e(c["brand"])} would like to use a Meta pixel to measure its ads. It stays off unless you allow it.</span>'
                f'<button name="choice" value="allow" type="submit" style="{_TRK_BTN}">Allow</button>'
                f'<button name="choice" value="decline" type="submit" style="{_TRK_BTN}">No thanks</button></form>'), ""
    label, val = ("Turn off ad tracking", "decline") if choice else ("Allow ad tracking", "allow")
    return "", (f'<form method="post" action="{act}" style="display:inline">{nxt}<button name="choice" value="{val}" type="submit" '
                f'style="background:none;border:0;padding:0;min-height:44px;font:inherit;color:inherit;text-decoration:underline;cursor:pointer">{label}</button></form>')

async def tracking_choice(m, request):
    """POST /s/<slug>/tracking-consent: store the visitor's choice in a first-party cookie, then back to the page they were on."""
    raw = await request.body()
    if len(raw) > 4000: raise HTTPException(413, "too large")
    form = {k: v[0] for k, v in parse_qs(raw.decode("utf-8", "ignore"), keep_blank_values=True).items()}
    choice = form.get("choice"); s = m["slug"]; nxt = form.get("next") or ""
    if choice not in ("allow", "decline"): raise HTTPException(400, "bad choice")
    if not nxt.startswith(f"/s/{s}/") or "//" in nxt or "\\" in nxt: nxt = f"/s/{s}/"
    r = RedirectResponse(nxt, status_code=303, headers={"Cache-Control": "no-store"})
    r.set_cookie(tracking_cookie(s), "1" if choice == "allow" else "0", max_age=TRACK_COOKIE_DAYS * 86400, httponly=True, samesite="lax", secure=request.url.scheme == "https", path=f"/s/{s}")
    return r

# Package 13/48: the explicit pixel event matrix. page -> route (Q qualified / S soft fail / H not a fit) -> booking state -> events.
# Lead is a QUALIFIED-applicant event: it never fires on `received` or for S/H. Schedule fires only for a CONFIRMED qualified booking: a
# request-a-time lead (state 'requested'), an unknown outcome or a cancelled booking does not fire it. CompleteRegistration belongs to the
# registration objective (journey.TRACKING_MATRIX), so a call booking never fires it. This matrix is what a page MAY fire; tracked_events() decides.
EVENT_MATRIX = {
    "watch": ["PageView"], "apply": ["PageView"], "book": ["PageView"],
    "confirm": {"Q": {"confirmed": ["PageView", "Lead", "Schedule"], "rescheduled": ["PageView", "Lead"], "requested": ["PageView", "Lead"],
                      "unknown": ["PageView", "Lead"], "none": ["PageView", "Lead"], "cancelled": ["PageView"],
                      "owner_reported": ["PageView", "Lead"], "recorded_local": ["PageView", "Lead"]},   # never Schedule without a provider-confirmed booking
                "S": {"*": ["PageView"]}, "H": {"*": ["PageView"]}, "": {"*": ["PageView"]}},
    "received": {"Q": {"*": ["PageView"]}, "S": {"*": ["PageView"]}, "H": {"*": ["PageView"]}, "": {"*": ["PageView"]}},
}
def _ai_footer():
    from . import sites
    return sites.ai_footer_on()

def pixel_events(page, route, state, px=None):
    """Events for one render, from EVENT_MATRIX, minus the once-only events this lead already fired (px flags)."""
    spec = EVENT_MATRIX.get(page, ["PageView"])
    if isinstance(spec, list): return list(spec)
    by = spec.get(route or "", spec[""]); evs = list(by.get(state) or by.get("*") or ["PageView"])
    px = px or {}
    if px.get("lead"): evs = [x for x in evs if x != "Lead"]
    if px.get("sched"): evs = [x for x in evs if x != "Schedule"]
    return evs

TRUTH_LABEL = {"requested": "call requested, not yet confirmed", "confirmed": "call confirmed", "rescheduled": "call confirmed (moved)",
               "cancelled": "call cancelled", "unknown": "booking outcome unknown, being checked", "none": "",
               "self_reported": "lead says they booked on your calendar: pending until the calendar confirms it",
               "owner_reported": "call time set by you, not confirmed by a calendar provider",
               "recorded_local": "held on your in-app calendar only: not confirmed, nobody invited"}
def booking_truth(lead, rec=None):
    """The ONE place that says what is true about a funnel lead's call. Reads the linked Package 12 booking record when there is one
    (lead['booking_id'] -> operator_ai.booking_state: requested / confirmed / rescheduled / cancelled / unknown); otherwise:
    the owner set the time themselves -> 'owner_reported' (shown as such: never provider-confirmed, never `booked`, no Schedule pixel; a
    neutral time reminder may run because the person agreed the time with the owner); the lead clicked 'I've booked' on the calendar embed, came back
    through the calendar's redirect / a ?booked=1 link / the thank-you page -> still PENDING ('requested', source self_reported): only an
    authenticated provider signal (signed webhook or authenticated API read-back, booking_state.AUTH_SIGNALS) links a confirmed booking
    record; ticked request-a-time windows -> 'requested' (nothing is on a calendar, nobody was invited); else 'none'. `booked` is True
    only for a confirmed booking, so a request never reads as booked anywhere (page, drafts, ICS, pixel, CRM note, reminders)."""
    lead = lead or {}
    if rec is None and lead.get("booking_id"):
        try: rec = booking_state.get(lead["booking_id"])
        except Exception: rec = None
    base = {"rec": rec, "label": "", "headline": None, "reminders": False}
    if rec:
        w = booking_state.wording(rec); st = rec["state"]
        return {**base, "state": st, "booked": bool(w["booked"]) and booking_state.is_confirmed(rec), "requested": st in ("requested", "unknown", "recorded_local"), "cancelled": st == "cancelled",
                "guest_line": w["guest_line"], "headline": w["headline"], "when": w["when"], "tz": rec.get("tz") or "Europe/London", "start_utc": rec["start_utc"],
                "source": "booking_state", "reminders": booking_state.reminders_allowed(rec), "label": TRUTH_LABEL[st]}
    if (lead.get("booked") or lead.get("self_reported")) and not lead.get("booked_at"):
        # a self-reported click (or a legacy row from the old embed click: booked=1 with no time and no booking record) is a CLAIM, not a booking
        return {**base, "state": "requested", "booked": False, "requested": True, "cancelled": False, "when": None, "tz": "Europe/London", "start_utc": None,
                "guest_line": "Thanks: we've noted that you picked a time. It shows as confirmed once our calendar confirms it, so look out for the calendar invite.",
                "source": "self_reported", "label": TRUTH_LABEL["self_reported"]}
    if lead.get("booked_at"):
        at = _parse_at(lead.get("booked_at")); when = sites.when_label(dt.datetime.fromtimestamp(at, sites.UK)).replace(" UK time", " (UK time)") if at else None
        return {**base, "state": "owner_reported", "booked": False, "requested": False, "cancelled": False, "when": when, "tz": "Europe/London",
                "guest_line": f"Your call time is {when}, as arranged with the team." if when else "Your call time has been arranged with the team.",
                "start_utc": booking_state.iso_utc(dt.datetime.fromtimestamp(at, dt.timezone.utc)) if at else None,
                "headline": "Call time arranged by you, not confirmed by a calendar provider",
                "source": "owner_reported", "reminders": bool(at), "label": TRUTH_LABEL["owner_reported"]}
    if lead.get("windows"):
        ws = "; ".join(lead.get("windows") or [])
        return {**base, "state": "requested", "booked": False, "requested": True, "cancelled": False, "when": ws + " (UK time)", "tz": "Europe/London", "start_utc": None,
                "guest_line": "Request received: we'll confirm one of your times by " + ("text or " if lead.get("consent") else "") + "email. Nothing is booked until you hear from us.",
                "source": "request", "label": TRUTH_LABEL["requested"]}
    return {**base, "state": "none", "booked": False, "requested": False, "cancelled": False, "when": None, "tz": "Europe/London", "start_utc": None, "guest_line": "", "source": "none"}

def _seo_meta(m):
    """Indexing metadata ONLY after the approval-queue publish (a preview keeps noindex): canonical = the approved live URL, description =
    the member's own sub-head. No invented dates, ratings, reviews or schema claims."""
    url = live_url(m); sub = _plain((m.get("copy") or {}).get("sub"), 160)
    return (f'<link rel="canonical" href="{e(url)}">' if url.startswith("https://") else "") + (f'<meta name="description" content="{e(sub)}">' if sub else "")

_GUIDE_CSS = """
aside.vsl-guide{background:#111827;color:#f8fafc;padding:0 16px;overflow-wrap:anywhere;
  font:500 14px/1.5 system-ui,sans-serif;text-align:left}
aside.vsl-guide>div{max-width:1080px;margin:auto;display:flex;align-items:baseline;flex-wrap:wrap;gap:0 24px}
.vsl-guide .status{padding:12px 0;flex:1 1 290px;color:#cbd5e1;font-size:13px}
.vsl-guide .status b{color:#fff}.vsl-guide details{padding:0;border:0;min-width:0;max-width:100%}
.vsl-guide summary{color:#fff;min-height:44px;align-items:center;gap:16px;font:600 14px system-ui}
.vsl-guide summary:after{color:#a5b4fc}.vsl-guide summary:focus-visible{outline:2px solid #a5b4fc;outline-offset:2px}
.vsl-guide details[open]{flex:1 1 100%}.vsl-guide .note{padding:16px 0;border-top:1px solid #374151}
.vsl-guide .note b{color:#fff}.vsl-guide .note ol{margin:12px 0 0;padding-left:24px;color:#e2e8f0}
.vsl-guide li+li{margin-top:8px}
@media print{aside.vsl-guide{display:none}}
"""


def _guide(notes):
    """Keep production tasks together, outside the design being reviewed."""
    label = "Review permissions" if any('data-proof="unverified"' in note for note in notes) else "Editing notes"
    return ('<aside class="vsl-guide" aria-label="Private preview"><div>'
            '<span class="status"><b>PRIVATE PREVIEW</b> · Entries stay in your workspace. Nothing is sent.</span>'
            f'<details><summary>{label} ({len(notes)})</summary>{"".join(notes)}</details></div></aside>')


def _shell(m, ctx, title, body, cta=None, events=("PageView",)):
    c = m["copy"]; live = bool(m.get("published")) or ctx.get("download")
    acc = c.get("accent") or "#2f5bff"
    try: soft = sites._soft(acc)
    except Exception: soft = "#eef2ff"
    bar = "" if live else '<div class="vb">PREVIEW, not live yet · entries stay in your workspace · nothing is sent to anyone</div>'
    guide_css = ""
    if not live and ctx.get("_editor_notes"):
        bar = _guide(ctx["_editor_notes"])
        guide_css = _GUIDE_CSS
    nav = f'<a class="navcta" href="{e(cta[1])}">{e(cta[0])}</a>' if cta else ""
    sticky = f'<div class="sticky"><a class="btn" href="{e(cta[1])}">{e(cta[0])}</a></div>' if cta else ""
    earn = MONEY.search(c.get("result") or "") is not None
    disc = ("Results vary from person to person and depend on your effort and circumstances; nothing on this page is a promise of any result" +
            (" or income" if earn else "") + ". " + ("Page copy drafted with AI and approved by the business. " if m.get("ai") and (not live or _ai_footer()) else "") +
            f"Your details are only used by {e(c['brand'])} to contact you about your application.")
    allowed, eids = tracked_events(m, ctx, events)
    if ctx.get("fired") is not None: ctx["fired"].extend(allowed)
    trk_banner, trk_footer = _tracking_controls(m, ctx)
    html_doc = (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'{_seo_meta(m) if (m.get("published") and ctx.get("page") == "watch") else ""}<meta name=robots content="noindex, nofollow"><title>{e(title)} · {e(c["brand"])}</title>'
            f'<style>{sites.CSS}{XCSS}{guide_css}:root{{--acc:{e(acc)};--soft:{soft}}}</style></head><body>{bar}{trk_banner}'
            f'<nav><div class="wrap"><div class="mark"><span class="dot"></span>{e(c["brand"])}</div>{nav}</div></nav>{body}{sticky}'
            f'<footer><div class="wrap"><span>© {time.strftime("%Y")} {e(c["brand"])}</span><span class="fine2">{disc} {trk_footer}</span></div></footer>'
            f'{_pixel(c, allowed, eids)}</body></html>')
    design = m.get("design")
    if not design and m.get("username"):
        try:
            from . import design_system as DS
            design = DS.for_member(m["username"], brand=(c.get("brand") or ""), persist=False)
        except Exception:
            design = None
    if design:
        try:
            from . import funnel_design as FD
            html_doc = FD.apply(html_doc, design, base=ctx.get("base") or "")
        except Exception:
            pass
    from . import site_identity
    return site_identity.render(m, html_doc)

EMBED_HOSTS = tuple(x.split("//", 1)[1] for x in sites.FRAME_SRC.split())
def video_state(m, which="watch"):
    """Package 27: the ONLY videos a funnel page plays are the member's own: an uploaded file that really exists in this funnel's folder,
    or an official embed of a link they pasted (YouTube / Vimeo / Loom / Wistia, via sites.video_embed). Anything else (a missing file,
    a generated or unknown-host URL) is 'not_recorded': the page says so and shows the script outline; no recording is ever implied."""
    c = m.get("copy") or {}; url = c.get("video" if which == "watch" else "confirm_video") or ""; f = c.get("video_file" if which == "watch" else "confirm_video_file") or ""
    if f and MEDIA_RX.match(f) and m.get("slug") and (sites.root() / m["slug"] / f).is_file(): return {"state": "member_file", "src": f}
    if url and _host(url) in EMBED_HOSTS and url.startswith("https://"): return {"state": "member_url", "src": url}
    return {"state": "not_recorded", "src": None}

def _player(m, which, ctx):
    vs = video_state(m, which); url = vs["src"] if vs["state"] == "member_url" else ""; f = vs["src"] if vs["state"] == "member_file" else ""
    if f:
        src = f"{ctx['base']}/s/{m['slug']}/{f}" if ctx.get("download") else f"/s/{m['slug']}/{f}"
        return f'<div class="player"><video controls playsinline preload="metadata" src="{e(src)}"></video></div>'
    if url: return (f'<div class="player"><iframe src="{e(url)}" title="Video" allow="autoplay; fullscreen; picture-in-picture" allowfullscreen '
                    f'style="position:absolute;inset:0;width:100%;height:100%;border:0"></iframe></div>')
    return ""

def has_video(c, which="watch"):   # copy-level check (older callers); pages and the QA gate use video_state(m), which also verifies the file / host
    return bool(c.get("video" if which == "watch" else "confirm_video") or c.get("video_file" if which == "watch" else "confirm_video_file"))

def _proof_block(m, ctx, kind="strip"):
    from . import funnel_assets
    stories = funnel_assets.render(m, ctx)
    if stories and not m["copy"].get("proof"):
        return stories
    return stories + _results_block(m, ctx, kind)


def _results_block(m, ctx, kind="strip"):
    c = m["copy"]; ps = c.get("proof") or []
    if ps and c.get("proof_confirmed"):
        cards = "".join(f'<div class="proof"><b>{e(p["name"])}</b>{e(p["outcome"])}{(" <span>· " + e(p["timeframe"]) + "</span>") if p.get("timeframe") else ""}'
                        f'{("<p>“" + e(p["quote"]) + "”</p>") if p.get("quote") else ""}</div>' for p in ps[:6])
        return f'<section><div class="wrap"><h2>{"Real results" if kind == "strip" else "Results across the range"}</h2><div class="proofs">{cards}</div>' \
               f'<p class="fine2" style="margin-top:12px">Individual results, shared with permission. Your results will vary.</p></div></section>'
    if m.get("published") or ctx.get("download"): return ""   # live page: no placeholder, nothing invented
    if ctx.get("_editor_notes") is not None:
        if ps:
            note = ('<div class="note" data-proof="unverified"><b>Confirm permission to share.</b> '
                    'Your results stay private until you confirm they are accurate and you have permission.</div>')
        else:
            note = ('<div class="note" data-proof="empty"><b>Client results are optional.</b> '
                    'Add a result with permission, the time it took and what changed. Leave it blank to omit this section.</div>')
        ctx["_editor_notes"].append(note)
        return ""
    if ps and not c.get("proof_confirmed"):   # Package 27: member-supplied but not yet confirmed as real: shown nowhere until they tick it
        return (f'<section><div class="wrap"><div class="ph" data-proof="unverified"><b>Confirm permission to share</b> You added {_pl.n(len(ps), 'result')}. '
                'Tick "these are real results, shared with permission" to show them. Until then nothing shows on your live page.</div></div></section>')
    what ="a home-run result, an average result and a less-than-ideal one" if kind == "range" else "name, what changed and how long it took, with their permission"
    return f'<section><div class="wrap"><div class="ph" data-proof="empty"><b>Add verified results</b> Add real client results here ({what}). Nothing has been written for you. This box is hidden on your live page until you add real proof.</div></div></section>'

def proof_slot(m):
    """'verified' (member-supplied AND confirmed as real, shared with permission) / 'unverified' (supplied, not confirmed: shown nowhere) /
    'empty' (nothing supplied: an honest empty slot the member fills). Proof is never written for them."""
    c = m.get("copy") or {}; ps = c.get("proof") or []
    from . import funnel_assets
    shown = list(ps) if c.get("proof_confirmed") is True else []
    shown.extend(funnel_assets._stories(m))
    st = "verified" if shown else "unverified" if ps else "empty"
    return {"state": st, "items": shown, "shown_live": bool(shown)}

PRICE_NOTE = "You can see the real price before you apply. No payment is taken on this page."
_LEGACY_PRICE_NOTE = "That is the real price, with no made-up 'worth' figure and nothing knocked off it for effect."
def _offer_line(c):
    p = c.get("price")
    return f'{e(c.get("offer") or "The programme")} · {e(p)}' if p else ""

def _visitor_line(line):
    return re.sub(r"\[[^]]+\]", "", line).strip()

def _not_recorded(m, ctx):
    """No member video yet: an explicit 'video not recorded yet' state. Preview: plus the 9-part script outline to record from.
    Live: one honest line; the page itself carries the message. No generated or stand-in recording is ever shown or implied."""
    c = m["copy"]
    if m.get("published") or ctx.get("download"):
        return ('<section><div class="wrap narrow"><p class="fine" data-video-state="not-recorded">Video not recorded yet: '
                'everything it will cover is written on this page.</p></div></section>')
    sc = (c.get("script") or {}).get(c.get("length") or "short") or []
    items = "".join(f'<li><b>{e(x["section"])}</b> ({e(x["time"])}): {e(_short(_visitor_line(x["say"]), 160))}</li>' for x in sc)
    if ctx.get("_editor_notes") is not None:
        ctx["_editor_notes"].append(
            '<div class="note" data-video-state="not-recorded"><b>Video not recorded yet.</b> '
            'Your page works as text. Only your own recordings appear here, and none is generated for you. '
            'Use the outline below to record your video, then add a file or video link in the editor.'
            f'<ol>{items}</ol></div>')
        return ""
    return (f'<section><div class="wrap narrow"><details class="ph" data-video-state="not-recorded"><summary>Video not recorded yet · View recording guide</summary> No video has been added and none is '
            f'generated for you. Record it on your phone from this outline, upload it or paste your own YouTube / Vimeo / Loom / Wistia link. '
            f'Until then the page runs as text.<ol class="outline">{items}</ol></details></div></section>')

def render_page(m, page, ctx):
    ctx = {**ctx, "page": page}; c = m["copy"]; s = m["slug"]; utm = ctx.get("utm") or {}
    # Notes belong to this one private render. Never persist them or take them from caller data.
    ctx["_editor_notes"] = [] if m.get("preview_guide") == 1 and not (m.get("published") or ctx.get("download")) else None
    link = ctx.get("link") or (lambda p, **kw: f"/s/{s}/{p}" + _qs(utm, **kw))
    apply = link("apply"); cta = c.get("cta") or "Apply for a call"
    lead = ctx.get("lead") or {}
    hydra = form_first(c) and lead.get("token") and lead.get("partial") == 0
    if page == "watch" and hydra:   # Hydra (form before VSL): they've applied; the one action is booking, watched or not
        apply = link("book", t=lead["token"]); cta = "Pick a time for your call"
    if page == "watch":
        vid = _player(m, "watch", ctx)
        price = f'<span class="price">{_offer_line(c)}</span>' if c.get("price") else ""
        sub_cta = ("Thanks for applying. Watching is optional: you can pick a time whether or not you watch." if hydra else "2-minute application, then pick a time")
        ctab = f'<div class="cta"><a class="btn" href="{e(apply)}">{e(cta)}</a>{price}<span class="fine">{e(sub_cta)}</span></div>'
        if vid:
            chap = "".join(f"<div>{e(x)}</div>" for x in c.get("chapters") or [])
            hero = (f'<header class="hero2"><div class="wrap center"><span class="pill"><i></i>{e(c.get("eyebrow"))}</span><h1>{e(c["headline"])}</h1><p class="sub">{e(c.get("sub"))}</p></div>'
                    f'<div class="wrap vwrap">{vid}{ctab}<div class="chap">{chap}</div></div></header>')
            body_letter = ""
        else:   # Variant F: text-only landing until the member's video arrives; the page carries the whole message on its own
            hero = (f'<header class="hero2"><div class="wrap center"><span class="pill"><i></i>{e(c.get("eyebrow"))}</span><h1>{e(c["headline"])}</h1>'
                    f'<p class="sub">{e(re.sub(r"(?i)watch this (?:short )?video", "Read this short page", c.get("sub") or ""))}</p>{ctab}</div></header>')
            paras = "".join(f'<h3>{e(x["h"])}</h3><p>{e(x["p"])}</p>' for x in c.get("letter") or [] if not re.search(r"\[", x.get("p") or ""))
            body_letter = f'<section><div class="wrap letter">{paras}<div class="cta"><a class="btn" href="{e(apply)}">{e(cta)}</a></div></div></section>' if paras else ""
            body_letter = _not_recorded(m, ctx) + body_letter
        bullets_label = e(c.get("bullets_title")) if c.get("bullets_title") else "What you&#39;ll get"
        bl = "".join(f"<div>{e(b)}</div>" for b in c.get("bullets") or [])
        fo = "".join(f"<div>{e(b)}</div>" for b in c.get("for") or []); no = "".join(f"<div>{e(b)}</div>" for b in c.get("not_for") or [])
        faq = "".join(f"<details><summary>{e(x['q'])}</summary><p>{e(x['a'])}</p></details>" for x in c.get("faq") or [] if not re.search(r"^Tell people", x.get("a") or ""))
        band = lambda h: f'<section><div class="wrap"><div class="band"><h2>{e(h)}</h2><a class="btn" href="{e(apply)}">{e(cta)}</a></div></div></section>'
        body = (hero + _proof_block(m, ctx) + body_letter +
                f'<section><div class="wrap"><h2>{bullets_label}</h2><div class="list">{bl}</div><div class="cta"><a class="btn" href="{e(apply)}">{e(cta)}</a></div></div></section>'
                f'<section><div class="wrap two"><div class="tile"><h3>This is for you if</h3><div class="list">{fo}</div></div><div class="tile"><h3>This is not for you if</h3><div class="list no">{no}</div></div></div></section>'
                + (f'<section><div class="wrap narrow"><h2>The offer</h2><p style="font-size:18px">{e(c.get("offer"))}. The investment is <b>{e(c["price"])}</b>. '
                   f'{e(c.get("price_note", _LEGACY_PRICE_NOTE))} '
                   + ("Pick a time below and we&#39;ll talk through whether it&#39;s the right fit." if hydra else "Apply below and we&#39;ll talk through whether it&#39;s the right fit.")
                   + '</p></div></section>' if c.get("price") else "")
                + (f'<section><div class="wrap narrow"><h2>Questions</h2>{faq}</div></section>' if faq else "")
                + band("Ready to see if it's a fit?"))
        return _shell(m, ctx, c["headline"], body, (cta, apply))
    if page == "apply": return _apply_page(m, ctx)
    if page == "book": return _book_page(m, ctx)
    if page == "confirm": return _confirm_page(m, ctx)
    if page == "received": return _received_page(m, ctx)
    raise HTTPException(404, "not found")

def _questions(c):
    q = c.get("questions") or {}
    price = c.get("price") or "[your price]"
    return [
        {"n": 1, "key": "contact", "label": "First, where can we reach you?"},
        {"n": 2, "key": "q2", "label": q.get("q2") or f"Are you one of the {c.get('who')}?", "opts": Q2_OPTS},
        {"n": 3, "key": "q3", "label": q.get("q3") or "What's your biggest challenge right now?", "text": True},
        {"n": 4, "key": "q4", "label": "When are you looking to get started?", "opts": Q4_OPTS},
        {"n": 5, "key": "q5", "label": f"{_cap(c.get('offer') or 'The programme')} is {price}. If it's the right fit, are you able to invest at that level now?", "opts": Q5_OPTS},
        {"n": 6, "key": "q6", "label": q.get("q6") or "Can you commit a few hours a week to this?", "opts": ["Yes", "Probably, I'd need to plan it", "Not at the moment"], "optional": True},
    ]

def _hidden(d): return "".join(f'<input type="hidden" name="{e(k)}" value="{e(v)}">' for k, v in d.items() if v not in (None, ""))

def _apply_page(m, ctx):
    c = m["copy"]; lead = ctx.get("lead"); qs = _questions(c)
    step = 1 if not lead else max(2, min(6, int(ctx.get("step") or (lead.get("step") or 1) + 1)))
    q = qs[step - 1]; pct = int(step / 7 * 100)
    act = ctx.get("submit") or f"/s/{m['slug']}/submit"
    err = ctx.get("err")
    alert = f'<p role="alert" style="color:#b42318;font-weight:600;margin-bottom:10px">{e(err)}</p>' if err else ""
    hid = {"_page": "apply", "_step": step, "t": (lead or {}).get("token"), **{k: v for k, v in (ctx.get("utm") or {}).items() if k in UTM_KEYS}}
    if step == 1:
        fields = (sites._in("name", "First name", ph="Your first name") + sites._in("email", "Email", "email", ph="you@example.com") +
                  '<label for="phone">Mobile number</label><input id="phone" name="phone" type="tel" inputmode="tel" autocomplete="tel" required maxlength="30" placeholder="Your mobile">'
                  '<label class="chk"><input type="checkbox" name="consent" value="1"> <span>Yes, you can text me about my application. (Optional. Reply STOP any time.)</span></label>' + _call_box())
    elif q.get("opts"):
        fields = f'<div class="opts" role="radiogroup" aria-labelledby="qlabel">' + "".join(f'<label><input type="radio" name="a" value="{e(o)}" {"required" if not q.get("optional") else ""}> {e(o)}</label>' for o in q["opts"]) + "</div>"
    else:
        fields = f'<textarea id="a" name="a" aria-labelledby="qlabel" maxlength="1500" required placeholder="A sentence or two is plenty"></textarea>'
    back = f'<a class="back" href="/s/{m["slug"]}/apply{_qs(ctx.get("utm"), t=lead["token"], s=step - 1)}">← Back</a>' if lead and step > 2 else ""
    body = (f'<header class="hero2"><div class="wrap narrow"><div class="stepbar"><i style="width:{pct}%"></i></div><p class="n">STEP {step} OF 6</p>'
            f'<form class="card" method="post" action="{e(act)}">{alert}<h3 id="qlabel" style="font-size:22px;margin-bottom:12px">{e(q["label"])}</h3>{_hidden(hid)}'
            f'<input class="hp" tabindex="-1" autocomplete="off" name="website" aria-hidden="true">{fields}'
            f'<button class="btn" type="submit">{"Continue" if step < 6 else "Submit application"}</button>'
            f'<p class="fine">{"Takes about 2 minutes. Your answers are saved as you go." if step == 1 else ("Optional: you can skip this one." if q.get("optional") else "")}</p></form>{back}</div></header>')
    return _shell(m, ctx, "Apply", body, None)

def windows(c, now=None):
    """Request-a-time fallback: 6 windows starting gap_hours out (UK time, weekdays), the lead ticks up to 3."""
    now = (now or dt.datetime.now(sites.UK)).astimezone(sites.UK)
    start = now + dt.timedelta(hours=int(c.get("gap_hours") or 48)); out = []; d = start.date()
    while len(out) < 6:
        if d.weekday() < 5:
            for lab, h in (("morning (9am–12pm)", 9), ("afternoon (1pm–5pm)", 13), ("evening (6pm–8pm)", 18)):
                w = dt.datetime(d.year, d.month, d.day, h, tzinfo=sites.UK)
                if w >= start and len(out) < 6: out.append(f"{w.strftime('%a')} {w.day} {w.strftime('%b')}, {lab}")
        d += dt.timedelta(days=1)
    return out

def cal_embed(c, lead):
    u = c.get("booking_url") or ""
    if not is_cal(u): return ""
    sep = "&" if "?" in u else "?"
    pre = {"name": (lead or {}).get("name") or "", "email": (lead or {}).get("email") or ""}
    h = _host(u)
    if "calendly.com" in h: pre.update({"embed_type": "Inline", "hide_gdpr_banner": "1"})
    elif "cal.com" in h: pre.update({"embed": "true"})
    elif "calendar.google.com" in h: pre = {"gv": "true"}
    return u + sep + urlencode({k: v for k, v in pre.items() if v})

def _book_page(m, ctx):
    c = m["copy"]; lead = ctx.get("lead")
    if not lead: return RedirectResponse(f"/s/{m['slug']}/apply", status_code=303)
    tok = lead["token"]; act = ctx.get("submit") or f"/s/{m['slug']}/submit"
    src = cal_embed(c, lead)
    if src:
        inner = (f'<iframe class="cal" src="{e(src)}" title="Pick a time"></iframe>'
                 f'<form method="post" action="{e(act)}">{_hidden({"_page": "book", "t": tok, "booked": "1", **(ctx.get("utm") or {})})}'
                 f'<button class="btn" type="submit">I&#39;ve booked my time</button></form>'
                 f'<p class="fine">Calendar not loading? <a href="{e(c["booking_url"])}" target="_blank" rel="noopener">Open it in a new tab</a>, book, then tap the button above.</p>')
        head = "Last step: pick a time for your call"
    else:
        opts = "".join(f'<label><input type="checkbox" name="w" value="{e(w)}"> {e(w)}</label>' for w in windows(c))
        inner = (f'<form class="card" method="post" action="{e(act)}">{_hidden({"_page": "book", "t": tok, **(ctx.get("utm") or {})})}<h3 id="wlabel">Pick up to 3 times that suit you</h3>'
                 f'<p class="hint">UK time. We&#39;ll confirm one of them by {"text or " if lead.get("consent") else ""}email.</p><div class="opts" role="group" aria-labelledby="wlabel">{opts}</div>'
                 f'<button class="btn" type="submit">Request my call</button></form>')
        head = "Last step: when suits you for a call?"
    body = (f'<header class="hero2"><div class="wrap narrow"><div class="stepbar"><i style="width:100%"></i></div><p class="n">FINAL STEP</p>'
            f'<h2 style="margin-bottom:14px">{e(head)}</h2>{inner}</div></header>')
    return _shell(m, ctx, "Book your call", body, None)

def _confirm_page(m, ctx):
    c = m["copy"]; cf = c.get("confirm") or {}; lead = ctx.get("lead") or {}
    truth = booking_truth(lead) if lead else booking_truth({})
    requested = truth["requested"]; cancelled = truth["cancelled"]
    if requested and truth.get("source") == "self_reported": head = "Thanks: we're confirming your booking"
    elif requested: head = "Request received: we'll confirm your time by " + ("text or " if lead.get("consent") else "") + "email"
    elif cancelled: head = "Your call has been cancelled"
    elif truth["state"] == "owner_reported": head = "Your call time is arranged: 2 quick steps before we speak"
    else: head = cf.get("headline") or "Your call is booked: 2 quick steps before we speak"
    vid = _player(m, "confirm", ctx)
    if not vid and not (m.get("published") or ctx.get("download")):
        if ctx.get("_editor_notes") is not None:
            ctx["_editor_notes"].append(
                '<div class="note"><b>Welcome video.</b> Your written welcome is ready. '
                'To replace it, record a short introduction and add it to your confirmation page.</div>')
        else:
            vid = '<div class="ph"><b>[Welcome video]</b> Record a 1–3 minute welcome video (script in your funnel card) and it plays here. Until then your welcome note shows as text on the live page.</div>'
    wt = ("Thanks for applying. Nothing is booked yet: we'll confirm one of your times shortly. " if requested else
          "Your call is no longer booked. Reply to our message if you'd like a new time. " if cancelled else
          "Thanks: your call time is arranged with the team. " if truth["state"] == "owner_reported" else "Thanks for booking. ") + \
         "Before we speak, here are quick answers to the questions people ask most, so you get the most from the call."
    welcome = "" if video_state(m, "confirm")["state"] != "not_recorded" else f'<div class="card" style="margin-top:14px"><p style="font-size:17px">{e(wt)}</p></div>'
    status_line = f'<p class="sub" style="margin:8px auto 0">{e(truth["guest_line"])}</p>' if truth.get("guest_line") and truth["state"] != "none" else ""
    ics = f"/s/{m['slug']}/ics" + _qs({}, t=lead.get("token")) if (truth["booked"] or truth["state"] == "owner_reported") and truth.get("start_utc") else ""
    steps = [(("Look out for our message confirming your time (nothing is booked until then)" if requested else "Add the call to your calendar" + ("" if ics else " (the invite is in your booking email)")), ics),
             ("Reply READY to our " + ("text or " if lead.get("consent") else "") + "email, so we know it reached you", ""),
             ("Check your spam or promotions folder for our email", ""), (("Watch the short videos" if any(b.get("video") for b in (cf.get("breakouts") or [])[:4]) else "Read the answers") + " below before the call", "")]
    checks = "".join(f'<div><span></span>{(f"<a href={chr(34)}{e(u)}{chr(34)}>" + e(t) + "</a>") if u else e(t)}</div>' for t, u in steps)
    bos = []
    for b in (cf.get("breakouts") or [])[:4]:
        bv = ""
        if b.get("video"): bv = f'<div class="player"><iframe src="{e(b["video"])}" title="{e(b["q"])}" allowfullscreen style="position:absolute;inset:0;width:100%;height:100%;border:0"></iframe></div>'
        txt = b.get("answer") or ("" if (m.get("published") or ctx.get("download")) else b.get("say")) or ""
        bos.append(f'<div class="bo">{bv}<h3>{e(b["q"])}</h3>' + (f'<p>{e(txt)}</p>' if (txt and not bv) else "") + '</div>')
    anyv = any(b.get("video") for b in (cf.get("breakouts") or [])[:4])
    sv_act = ctx.get("submit") or f"/s/{m['slug']}/submit"
    survey = "".join(f'<label for="sv{i}">{e(q)}</label><textarea id="sv{i}" name="sv{i}" maxlength="800"></textarea>' for i, q in enumerate(cf.get("survey") or [], 1))
    svform = (f'<form class="card" method="post" action="{e(sv_act)}">{_hidden({"_page": "survey", "t": lead.get("token")})}<h3>Help us prepare for your call</h3>{survey}'
              f'<button class="btn" type="submit">Send my answers</button></form>') if lead.get("token") and not lead.get("survey") else \
             ('<div class="card"><h3>Thanks, we&#39;ve got your answers.</h3></div>' if lead.get("survey") else "")
    res = "".join(f'<a href="{e(r["url"])}" target="_blank" rel="noopener">{e(r["label"])}</a>' for r in c.get("research") or [] if r.get("url", "").startswith("https://"))
    if not res and not (m.get("published") or ctx.get("download")): res = '<div class="ph"><b>[Do your research]</b> Add links where people can check you out: reviews, profiles, articles about you.</div>'
    resched = c.get("reschedule") or c.get("booking_url") or ""
    rs = f'<p class="fine">Need a different time? <a href="{e(resched)}" target="_blank" rel="noopener">Reschedule here</a>.</p>' if resched.startswith("https://") else \
         '<p class="fine">Need a different time? Reply to our email or text and we&#39;ll move it.</p>'
    body = (f'<header class="hero2"><div class="wrap center"><div class="check">✓</div><h1 style="font-size:clamp(28px,4vw,44px)">{e(head)}</h1>{status_line}</div>'
            f'<div class="wrap vwrap">{vid}{welcome}<div class="checks">{checks}</div></div></header>'
            f'<section><div class="wrap"><h2>{"Watch these" if anyv else "Quick answers"} before we speak</h2><div class="grid4">{"".join(bos)}</div></div></section>'
            f'<section><div class="wrap narrow">{svform}</div></section>' + _proof_block(m, ctx, "range") +
            (f'<section><div class="wrap narrow"><h2>Do your research</h2><div class="res">{res}</div></div></section>' if res else "") +
            f'<section><div class="wrap narrow">{rs}</div></section>')
    ev = pixel_events("confirm", lead.get("route"), truth["state"], lead.get("px") or {}) if lead else ["PageView"]
    return _shell(m, ctx, "Request received" if requested else "Call cancelled" if cancelled else "You're booked", body, None, events=ev)

def _received_page(m, ctx):
    c = m["copy"]; rc = c.get("received") or {}; lead = ctx.get("lead") or {}
    line = rc.get("line") or "Someone from our team will contact you within 24 hours."
    line = re.sub(r"\b24 hours\b", f"{int(c.get('hours') or 24)} hours", line)
    r = rc.get("resource") or {}
    pts = "".join(f"<div>{e(p)}</div>" for p in r.get("points") or [])
    body = (f'<header class="hero2"><div class="wrap center"><div class="check">✓</div><h1 style="font-size:clamp(28px,4vw,44px)">{e(rc.get("headline") or "Thanks, we have your application")}</h1>'
            f'<p class="sub" style="margin:0 auto">{e(line)}</p></div></header>'
            + (f'<section><div class="wrap narrow"><h2>{e(r.get("title"))}</h2><div class="list">{pts}</div></div></section>' if pts else ""))
    ev = pixel_events("received", lead.get("route"), booking_truth(lead)["state"] if lead else "none", lead.get("px") or {}) if lead else ["PageView"]
    return _shell(m, ctx, "Application received", body, None, events=ev)

# ---------------------------------------------------------------- leads, routing, drafts ------------------------------------------------------
from contextlib import contextmanager
@contextmanager
def _T(m):
    """Bind the funnel's own workspace (public pages arrive without a session)."""
    tid = m.get("tenant") or "main"; cur = tenancy.current()
    if cur and cur.get("id") == tid: yield; return
    try: cm = tenancy.use(tid); cm.__enter__()
    except Exception:
        if tid != "main": raise HTTPException(404, "not found")
        yield; return
    try: yield
    finally: cm.__exit__(None, None, None)

def _lead(m, tok):
    if not TOK_RX.match(tok or ""): return None
    _ensure(); r = db.q("SELECT * FROM vsl_leads WHERE token=? AND slug=?", (tok, m["slug"]), one=True)
    if not r: return None
    r = dict(r)
    D = ("answers", "utm", "px", "drafts", "personal_video", "qual")
    for k in ("answers", "utm", "windows", "survey", "px", "drafts", "personal_video", "qual"):
        try: r[k] = json.loads(r.get(k) or ("{}" if k in D else "[]")) if r.get(k) not in (None, "") else ({} if k in D else [])
        except Exception: r[k] = {} if k in D else []
    return r

def _upd(tok, **kw):
    kw["updated"] = time.time()
    for k in ("answers", "utm", "windows", "survey", "px", "drafts", "personal_video", "qual"):
        if k in kw and not isinstance(kw[k], str): kw[k] = json.dumps(kw[k])
    db.x(f"UPDATE vsl_leads SET {', '.join(k + '=?' for k in kw)} WHERE token=?", (*kw.values(), tok))

# Package 27 (with Package 11): every application answer goes through the ONE shared sales normaliser (operator_ai.agents.sales):
# option answers map to its canonical values; free text (an embedded/external form, a typed answer) is parsed by it, so 'not now' /
# 'not ready' / 'not me' are never positive and '1.5k' is 1,500. Asked-but-unanswered and unreadable answers stay UNKNOWN (stored on the
# lead as qual.unanswered / qual.unknown): an unknown is never a negative and never a positive, it routes to 'S' (ask first), not 'H'.
Q2_CANON = {"Yes, that's me": "yes", "No, not really": "no"}
Q4_CANON = {"Now": "now", "In the next 30 days": "1-3 months", "In the next 90 days": "1-3 months", "Just looking": "later"}
Q5_CANON = {"Yes": "yes", "With a payment plan": "some", "Not right now": "no"}
Q6_CANON = {"Yes": "yes", "Probably, I'd need to plan it": "some", "Not at the moment": "no"}
QUAL_MAP = (("identity", "q2"), ("timeline", "q4"), ("capital", "q5"), ("commitment", "q6"))
QUAL_CORE = ("identity", "timeline", "capital")
_YES_RX = re.compile(r"\b(?:yes|yeah|yep|yup|that'?s me|i am|i'?m one|definitely|absolutely|of course|sure|correct|exactly)\b", re.I)

def _canon(raw, table):
    return {"status": "answered", "value": table[raw], "raw": raw, "why": None, "contradiction": None}

def _identity(v):
    from .agents import sales as S
    raw = _plain(v, 200)
    if raw in Q2_CANON: return _canon(raw, Q2_CANON)
    out = {"status": S.UNKNOWN, "value": S.UNKNOWN, "raw": raw, "why": None, "contradiction": None}
    if S.NON_ANSWER_RX.match(raw.lower()): return {**out, "why": "not answered" if not raw else f"non-answer '{raw}'"}
    pos, negpos = S._hits(_YES_RX, raw)
    neg = [m.group(0) for m in S.NEG_RX.finditer(raw)] + negpos
    if pos and neg: return {**out, "contradiction": f"identity: both '{pos[0]}' and '{neg[0]}' in '{raw}'", "why": "contradictory answer"}
    if pos: return {**out, "status": "answered", "value": "yes"}
    if neg: return {**out, "status": "answered", "value": "no", "why": f"negative answer ('{raw}')"}
    return {**out, "why": f"could not read '{raw}'"}

def _capital(v, price=""):
    from .agents import sales as S
    raw = _plain(v, 200)
    if raw in Q5_CANON: return _canon(raw, Q5_CANON)
    f = S.norm_choice(raw, "capital")
    t = S.words_to_digits(raw.lower()); p = price_num(price) * (1000 if re.search(r"\d\s?[kK]\b", price or "") else 1)
    if re.search(r"\d", t) and not S.NEG_RX.search(t) and p > 0:
        pm = S.parse_money(raw)
        if pm["status"] == "answered" and (pm["low"] or 0) > 0:   # a figure they can invest, compared with the member's own price
            val = "yes" if pm["low"] >= p else "some"
            return {**f, "status": "answered", "value": val, "amount": pm["low"], "contradiction": None,
                    "why": f"can invest {pm['low']:,.0f} against a price of {p:,.0f}" + (" (payment plan or gap to discuss)" if val == "some" else "")}
    return f

def _timeline(v):
    from .agents import sales as S
    raw = _plain(v, 200)
    return _canon(raw, Q4_CANON) if raw in Q4_CANON else S.norm_choice(raw, "timeline")

def _commitment(v):
    from .agents import sales as S
    raw = _plain(v, 200)
    if raw in Q6_CANON: return _canon(raw, Q6_CANON)
    f = S.norm_choice(raw, "capital")   # yes / some / no reading of a free-text 'can you commit the time?' answer, negation-aware
    return f

def qualify(ans, price="", asked=None):
    """Application answers -> {'fields', 'asked', 'unanswered', 'unknown', 'contradictions', 'route', 'reasons'} through the shared
    sales normaliser. Route: identity 'no' or two misses (not ready + no budget) = H; any core unknown/contradiction = S (ask first,
    nothing assumed); one miss = S; else Q. Not watching the video is not an input here (Hydra: never a reason to reject)."""
    ans = dict(ans or {})
    asked = [q for q in (asked if asked is not None else [k for _, k in QUAL_MAP if k in ans])]
    F = {"identity": _identity(ans.get("q2")), "timeline": _timeline(ans.get("q4")), "capital": _capital(ans.get("q5"), price), "commitment": _commitment(ans.get("q6"))}
    unanswered, unknown, contradictions = [], [], []
    for k, q in QUAL_MAP:
        f = F[k]
        if f.get("contradiction"): f["status"] = "contradictory"; contradictions.append(f["contradiction"])
        if f["status"] != "answered":
            if not str(ans.get(q) or "").strip(): f["why"] = "asked, not answered" if q in asked else "not asked"
            if q in asked: unanswered.append(q)
            if k in QUAL_CORE: unknown.append(k)
    idv = F["identity"]; misses = []
    if F["timeline"]["status"] == "answered" and F["timeline"]["value"] == "later": misses.append("timing: not ready yet")
    if F["capital"]["status"] == "answered" and F["capital"]["value"] == "no": misses.append("investment: not right now")
    reasons = []
    if idv["status"] == "answered" and idv["value"] == "no": route = "H"; reasons.append("says they are not the person this is for")
    elif len(misses) >= 2: route = "H"; reasons += misses
    elif unknown or contradictions:
        route = "S"; reasons += misses + [f"unknown: {', '.join(unknown)} (ask before the call; not assumed)"] if unknown else misses
        reasons += [f"contradiction to clear up: {c}" for c in contradictions]
    elif misses: route = "S"; reasons += misses
    else: route = "Q"; reasons.append("fits on identity, timing and investment")
    return {"fields": F, "asked": asked, "unanswered": unanswered, "unknown": unknown, "contradictions": contradictions, "route": route, "reasons": reasons,
            "normaliser": "operator_ai.agents.sales"}

def route_of(ans, price=""):
    """SPEC 3.3 via the shared normaliser: qualified = identity yes, can invest (yes / plan), timing not 'just looking'. One miss or an
    unknown = soft, identity no (or two misses) = hard."""
    return qualify(ans, price)["route"]

def score_of(ans, price=""):
    s = 0; F = qualify(ans, price)["fields"]
    v = lambda k: F[k]["value"] if F[k]["status"] == "answered" else None
    s += 30 if v("identity") == "yes" else 0
    s += {"Now": 25, "In the next 30 days": 20, "In the next 90 days": 10}.get(ans.get("q4") or "", {"now": 25, "1-3 months": 15}.get(v("timeline"), 0))
    s += {"yes": 30, "some": 20}.get(v("capital"), 0)
    s += {"yes": 15, "some": 8}.get(v("commitment"), 0)
    return s

def form_first(c): return (c or {}).get("flow") == "form_first"
def sees_calendar(c, route): return route == "Q" or (route == "S" and (c.get("routing") or "lenient") == "lenient")
ROUTE_LABEL = {"Q": "Qualified", "S": "Soft fail", "H": "Not a fit yet"}

def _notify(m, title, body="", kind="lead"):
    try:
        from . import notifications
        notifications.add(m["username"], title[:140], f"#/funnels/{m['slug']}", kind=kind, body=body[:300])
    except Exception as ex: print("vslfunnel notify failed:", type(ex).__name__)

def _q(m, lead, kind, channel, recipient, subject, body, template, send_at=None, internal=False):
    meta = {"prospect_facing": not internal, "prior_contact": "applied via your funnel" if not internal else None, "vsl_funnel": m["slug"], "lead": lead["token"],
            "template": template, "send_at": send_at, "note": "Draft only: approving marks it ready to send. Nothing is sent automatically."}
    if internal: meta["prior_contact"] = "internal note to you"; meta["internal"] = True
    try: return db.enqueue(None, "vsl_funnel", kind, channel, recipient, subject, body, meta=meta, demo=bool(m.get("demo") or lead.get("demo")))
    except Exception as ex: print("vslfunnel enqueue failed:", type(ex).__name__, str(ex)[:120]); return None

def _first(lead): return (lead.get("name") or "there").split(" ")[0][:40]
def _sig(c): return f"{c['rep']}, {c['brand']}" if c.get("rep") else f"The {c['brand']} team"
def _ch(lead): return ("sms", lead["phone"]) if lead.get("consent") and lead.get("phone") else ("email", lead.get("email") or "")

def _queue_finish(m, lead, truth=None):
    """Finish drafts, worded from booking_truth(): a REQUEST gets 'we've got your request, nothing is booked yet' (no congratulations,
    no selfie prompt yet); a CONFIRMED booking gets the confirmation text and the selfie-video prompt (to the member). The quadrant value
    emails go once in either state (pre-call education says nothing about a booking). All drafts in the approval queue; nothing is sent."""
    from . import reminder_ladder as RL
    c = m["copy"]; done = lead.get("drafts") or {}; truth = truth or booking_truth(lead)
    if truth["state"] in ("none", "cancelled", "unknown"): return
    if RL.suppression_reason(lead): return
    key = "finish_request" if truth["requested"] else "finish"
    if done.get(key): return
    ids = []; nm = _first(lead); ch, to = _ch(lead); stop = " Reply STOP to opt out." if ch == "sms" else ""
    if truth["requested"] and truth.get("source") == "self_reported":
        body = (f"Hi {nm}, it's {_sig(c)}. Thanks for picking a time for your call. It isn't confirmed on our side yet: you'll get the calendar invite once our "
                f"calendar shows the booking, and if it doesn't arrive we'll get in touch by {'text or ' if lead.get('consent') else ''}email. Meanwhile your prep page "
                f"has quick answers to the questions people ask most: {{confirm_link}}" + stop)
        ids.append(_q(m, lead, "vsl-request-received", ch, to, "We're confirming your call", body, "request-received"))
        ids.append(_q(m, lead, "vsl-booking-reported", "internal", m["username"], f"{nm} says they booked: not confirmed yet",
                      f"{lead.get('name')} ({lead.get('email')}) clicked 'I've booked' on your calendar page. That is their word, not your calendar's: it stays "
                      f"PENDING (no 'booked' status, no reminders, no Schedule pixel) until a signed calendar webhook or an authenticated read-back of your calendar "
                      f"confirms it, or you set the time yourself in the lead inbox.", "booking-reported", internal=True))
    elif truth["requested"]:
        body = (f"Hi {nm}, it's {_sig(c)}. Thanks for asking for a call; you picked {truth['when']}. Nothing is booked yet: we'll confirm one of those times by "
                f"{'text or ' if lead.get('consent') else ''}email and you'll get a calendar invite then. Meanwhile your prep page has quick answers to the questions people ask most: "
                f"{{confirm_link}}" + stop)
        ids.append(_q(m, lead, "vsl-request-received", ch, to, "We've got your call request", body, "request-received"))
    elif truth["state"] == "owner_reported":
        when = f" {truth['when']}" if truth.get("when") else " the time we agreed"
        body = (f"Hi {nm}, it's {_sig(c)}. As we arranged, our call is{when}. Please reply READY so I know this reached you, and send me any questions before we speak. "
                f"Your prep page: {{confirm_link}}" + stop)
        ids.append(_q(m, lead, "vsl-confirmation", ch, to, "Our call time", body, "confirmation-owner-reported"))
    else:
        when = f" for {truth['when']}" if truth.get("when") else ""
        body = (f"Hi {nm}, it's {_sig(c)}. Thanks for booking your call{when}. Please reply READY so I know this reached you, and send me any questions before we speak. "
                f"Your prep page: {{confirm_link}}" + stop)
        ids.append(_q(m, lead, "vsl-confirmation", ch, to, "Your call is booked", body, "confirmation"))
        ids.append(_q(m, lead, "vsl-selfie-prompt", "internal", m["username"], f"Record a 30-second hello for {nm}",
                      f"{nm} just booked. Record a 30-second selfie video: say their name, thank them, and tell them one thing you'll cover on the call "
                      f"(their biggest challenge: \"{_plain((lead.get('answers') or {}).get('q3'), 200)}\"). Then send it from your own phone, or attach it to the lead "
                      f"with consent so the 24-hour reminder can link it. Until a real video exists, no message mentions one.", "selfie", internal=True))
    if not done.get("quadrant"):
        for i, em in enumerate((c.get("emails") or [])[:4]):
            ids.append(_q(m, lead, "vsl-quadrant-email", "email", lead.get("email") or "", em["subject"],
                          em["body"].replace("{first_name}", nm) + f"\n\n{_sig(c)}", f"quadrant-{i + 1}", send_at=time.time() + 3600 * (2 + 20 * i)))
        done["quadrant"] = 1
    done[key] = [x for x in ids if x]; _upd(lead["token"], drafts=done)

def _queue_reminders(m, lead, now=None, pre_education=False):
    """24h / 2h / 10min reminder drafts via reminder_ladder: only for a confirmed live booking, past-due steps skipped (never a catch-up
    burst), suppression re-checked before each step, a personal video mentioned only when a real consented one is attached."""
    from . import reminder_ladder as RL
    return RL.draft_ladder(m, lead, now=now, pre_education=pre_education)

def _queue_noshow(m, lead):
    c = m["copy"]; done = lead.get("drafts") or {}
    if done.get("noshow"): return
    nm = _first(lead); ch, to = _ch(lead)
    body = (f"Hi {nm}, we missed you on the call today, no problem at all. Would you like to pick another time? You can book here: {{booking_link}}. {_sig(c)}" +
            (" Reply STOP to opt out." if ch == "sms" else ""))
    done["noshow"] = _q(m, lead, "vsl-noshow", ch, to, "Want to pick another time?", body, "no-show"); _upd(lead["token"], drafts=done)

def _queue_nurture(m, lead):
    c = m["copy"]; done = lead.get("drafts") or {}
    if done.get("nurture"): return
    nu = c.get("nurture") or {}; nm = _first(lead)
    done["nurture"] = _q(m, lead, "vsl-nurture", "email", lead.get("email") or "", nu.get("subject") or "A quick resource for you",
                         f"Hi {nm},\n\n" + (nu.get("body") or "").replace("{first_name}", nm) + f"\n\n{_sig(c)}", "nurture", send_at=time.time() + 3600 * 24)
    _upd(lead["token"], drafts=done)

def _call_box():
    try:
        from . import auto_dial; return auto_dial.consent_field_html()
    except Exception: return ""

def _parse_at(s):
    if not s: return None
    try:
        w = dt.datetime.fromisoformat(str(s)); w = w.replace(tzinfo=sites.UK) if w.tzinfo is None else w
        return w.timestamp()
    except ValueError:
        try: return dt.datetime.fromisoformat(sites.parse_when(str(s))["iso"]).timestamp()
        except Exception: return None

def _new_lead(m, f, utm):
    tok = secrets.token_urlsafe(12)[:16]
    while not TOK_RX.match(tok): tok = secrets.token_urlsafe(12)[:16]
    now = time.time(); demo = int(bool(m.get("demo")))
    lid = db.x("INSERT INTO leads(name,email,source,message,answers,status,created,demo) VALUES(?,?,?,?,?,'new',?,?)",
               (f["name"], f["email"], f"vsl funnel:{m['slug']}"[:120], f"Started the application (phone {f['phone'] or 'not given'})", "[]", now, demo))
    db.x("INSERT INTO vsl_leads(token,slug,lead_id,name,email,phone,consent,answers,route,score,partial,step,utm,status,created,updated,demo) VALUES(?,?,?,?,?,?,?,?,?,?,1,1,?,'New',?,?,?)",
         (tok, m["slug"], lid, f["name"], f["email"], f["phone"], int(f["consent"]), "{}", "", 0, json.dumps(utm), now, now, demo))
    return tok

def _sync_leads_row(lead):
    if not lead.get("lead_id"): return
    qs = _questions({"who": "", "offer": ""})
    ans = [{"q": q["key"], "a": (lead.get("answers") or {}).get(q["key"])} for q in qs[1:] if (lead.get("answers") or {}).get(q["key"])]
    try:
        truth = booking_truth(lead); note = f" · {truth['label']}" if truth.get("label") else ""
        un = (lead.get("qual") or {}).get("unknown") or []
        if un: note += " · unknown (ask, not assumed): " + ", ".join(un)
        db.x("UPDATE leads SET answers=?, message=? WHERE id=?", (json.dumps(ans), f"VSL funnel: {ROUTE_LABEL.get(lead.get('route'), 'application in progress')} · score {lead.get('score') or 0}{note}", lead["lead_id"]))
        try: db.x("UPDATE leads SET score=?, tier=? WHERE id=?", (lead.get("score") or 0, ROUTE_LABEL.get(lead.get("route"), "partial"), lead["lead_id"]))
        except Exception: pass
    except Exception as ex: print("vslfunnel leads sync failed:", type(ex).__name__)

EMAIL_RX = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[a-z]{2,}$", re.I)
def _utm(params): return {k: str(params.get(k))[:120] for k in UTM_KEYS if params.get(k)}
def _go(m, page, utm=None, **kw): return RedirectResponse(f"/s/{m['slug']}/{page}" + _qs(utm or {}, **kw), status_code=303)

async def submit(m, request):
    raw = await request.body()
    if len(raw) > 20000: raise HTTPException(413, "too large")
    form = {k: v[0] for k, v in parse_qs(raw.decode("utf-8", "ignore"), keep_blank_values=True).items()}
    wl = parse_qs(raw.decode("utf-8", "ignore")).get("w", [])
    page = form.get("_page", ""); utm = _utm(form); tok = form.get("t", "")
    if form.get("website"): return _go(m, "received")   # honeypot
    c = m["copy"]
    with _T(m):
        _ensure()
        if page == "apply" and not tok:
            f = {"name": _plain(form.get("name"), 80), "email": _plain(form.get("email"), 200), "phone": re.sub(r"[^\d+ ()-]", "", form.get("phone") or "")[:30], "consent": form.get("consent") == "1", "call_consent": form.get("call_consent") == "1"}
            if not f["name"] or not EMAIL_RX.match(f["email"]): return _go(m, "apply", utm, e="contact")
            if (db.q("SELECT COUNT(*) n FROM vsl_leads WHERE slug=?", (m["slug"],), one=True) or {}).get("n", 0) >= 5000: raise HTTPException(429, "This funnel has reached its entry limit")
            tok = _new_lead(m, f, utm)
            try:
                from . import auto_dial; auto_dial.capture(f, "form", f"vsl funnel:{m['slug']}")
            except Exception: pass
            _notify(m, f"New applicant on your VSL funnel: {f['name']}", "They've started the application. Speed matters: text first, then call." if f["phone"] else "They've started the application.")
            return _go(m, "apply", utm, t=tok)
        lead = _lead(m, tok)
        if not lead: return _go(m, "apply", utm)
        utm = utm or lead.get("utm") or {}
        if page == "apply":
            step = max(2, min(6, int(form.get("_step") or 2) if str(form.get("_step") or "").isdigit() else 2))
            q = _questions(c)[step - 1]; a = _plain(form.get("a"), 1500)
            if q.get("opts") and a and a not in q["opts"]: a = _plain(a, 200)   # free text (an embedded form / typed answer): the shared normaliser reads it, never a default
            if not a and not q.get("optional"): return _go(m, "apply", utm, t=tok, s=step, e="answer")
            ans = dict(lead.get("answers") or {}); ans[q["key"]] = a
            if step < 6:
                _upd(tok, answers=ans, step=step); return _go(m, "apply", utm, t=tok, s=step + 1)
            ql = qualify(ans, c.get("price") or "", asked=[x["key"] for x in _questions(c)[1:]])
            route = ql["route"]; score = score_of(ans, c.get("price") or "")
            _upd(tok, answers=ans, step=6, partial=0, route=route, score=score, qual=ql)
            lead = _lead(m, tok); _sync_leads_row(lead)
            from . import funnel_delivery
            funnel_delivery.capture(m, lead.get("lead_id"))
            nm = lead.get("name") or lead.get("email")
            if route == "Q":
                _notify(m, f"Qualified applicant: {nm} (score {score})", ("Text them now, then call: " + lead["phone"]) if lead.get("phone") else "Email them now, then call.")
            elif route == "S":
                _notify(m, f"Applicant to call: {nm} (one answer didn't fit)", ("Worth a quick call: " + lead["phone"]) if lead.get("phone") else "Worth a quick reply.", kind="alert")
            if sees_calendar(c, route): return _go(m, "watch" if form_first(c) else "book", utm, t=tok)   # Hydra: form first, then the VSL, then book
            _queue_nurture(m, lead)
            return _go(m, "received", utm, t=tok)
        if page == "book":
            if not lead.get("route") or not sees_calendar(c, lead["route"]): return _go(m, "received", utm, t=tok)
            if form.get("booked") == "1":   # the lead's own click: recorded as a pending claim, never as a booking (no status/pixel/reminders)
                if not lead.get("self_reported"): _upd(tok, self_reported=time.time())
            else:
                ws = [w for w in wl if w in windows(c)][:3]
                if not ws: return _go(m, "book", utm, t=tok, e="pick")
                _upd(tok, windows=ws, status="New")
                lead = _lead(m, tok)
                _q(m, lead, "vsl-time-request", "internal", m["username"], f"{_first(lead)} asked for a call: pick a time",
                   f"{lead.get('name')} ({lead.get('email')}) asked for one of: {'; '.join(ws)} (UK time). Open your funnel's lead inbox, set the time, and the confirmation, "
                   f"calendar file and reminders are drafted for you to approve.", "time-request", internal=True)
            lead = _lead(m, tok); _queue_finish(m, lead, booking_truth(lead)); _sync_leads_row(lead)
            return _go(m, "confirm", utm, t=tok)
        if page == "survey":
            sv = [_plain(form.get(f"sv{i}"), 800) for i in (1, 2, 3)]
            if any(sv): _upd(tok, survey=sv)
            return _go(m, "confirm", utm, t=tok)
    return _go(m, "watch", utm)

def _csp(m, c):
    fr = [] 
    if c.get("video") or any(b.get("video") for b in (c.get("confirm") or {}).get("breakouts") or []) or c.get("confirm_video"): fr.append(sites.FRAME_SRC)
    if c.get("booking_url"):
        u = urlparse(c["booking_url"]); fr.append(f"https://{u.netloc}")
    img = "'self' data:" + (" https://www.facebook.com" if c.get("pixel") else "")
    anc = "*" if m.get("published") and c.get("allow_iframe") else "'self'"
    return (f"default-src 'none'; style-src 'unsafe-inline'; font-src 'self' data:; img-src {img}; media-src 'self'; form-action 'self'; frame-ancestors {anc}; base-uri 'none'"
            + (f"; frame-src {' '.join(fr)}" if fr else ""))

def ics(m, lead):
    """The calendar file says the TRUE state: a linked booking record renders through booking_state.ics (TENTATIVE for a request,
    CONFIRMED, or METHOD:CANCEL); a request without a record has no ICS at all (404); a confirmed time gets STATUS:CONFIRMED."""
    truth = booking_truth(lead) if lead else None
    if not truth or truth["state"] == "none": raise HTTPException(404, "not found")
    hdr = {"Content-Disposition": 'attachment; filename="call.ics"', **{k: v for k, v in sites._HDR.items() if k != "Content-Security-Policy"}}
    if truth["rec"] is not None: return Response(booking_state.ics(truth["rec"]), media_type="text/calendar", headers=hdr)
    at = _parse_at(lead.get("booked_at")) if (truth["booked"] or truth["state"] == "owner_reported") else None
    if not at: raise HTTPException(404, "not found")   # a request-a-time lead is not on any calendar: nothing to add
    st = dt.datetime.fromtimestamp(at, dt.timezone.utc); en = st + dt.timedelta(minutes=45); f = "%Y%m%dT%H%M%SZ"
    c = m["copy"]; esc = lambda v: re.sub(r"[,;\\\n]", " ", v or "")
    body = ("BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//funnel//EN\r\nMETHOD:REQUEST\r\nBEGIN:VEVENT\r\n"
            f"UID:{lead['token']}@{m['slug']}\r\nDTSTAMP:{dt.datetime.now(dt.timezone.utc).strftime(f)}\r\nDTSTART:{st.strftime(f)}\r\nDTEND:{en.strftime(f)}\r\n"
            + ("STATUS:CONFIRMED\r\n" if truth["booked"] else "STATUS:TENTATIVE\r\nX-OPERATOR-BOOKING-STATE:owner_reported\r\n") +
            f"SUMMARY:Call with {esc(c['brand'])}\r\nDESCRIPTION:Your call about {esc(c.get('offer') or 'the programme')}."
            + ("" if truth["booked"] else " Time arranged with the team directly; not confirmed by a calendar provider.") + "\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n")
    return Response(body, media_type="text/calendar", headers=hdr)

def page(m, page, request):
    s = m["slug"]
    if m.get("archived"): raise HTTPException(404, "not found")
    from . import funnel_assets
    if MEDIA_RX.fullmatch(page) or funnel_assets.IMAGE.fullmatch(page):
        if not funnel_assets.attached(m, page):
            raise HTTPException(404, "not found")
        f = sites.root() / s / page
        if not f.is_file(): raise HTTPException(404, "not found")
        return FileResponse(f, headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})
    alias = {"thanks": "confirm", "thank-you": "confirm", "index": "watch", "index.html": "watch", "vsl": "watch", "booking": "book", "calendar": "book"}.get(page, page)
    if alias != page: return RedirectResponse(f"/s/{s}/{alias}" + (("?" + request.url.query) if request.url.query else ""))
    qp = request.query_params; tok = qp.get("t", ""); utm = _utm(qp)
    with _T(m):
        lead = _lead(m, tok) if tok else None
        if page == "ics": return ics(m, lead)
        if page not in PAGES: raise HTTPException(404, "not found")
        if page in ("book", "confirm") and not lead and not (qp.get("preview") and not m.get("published")):
            return RedirectResponse(f"/s/{s}/apply" + _qs(utm), status_code=303)
        if page == "book" and lead and not (lead.get("route") and sees_calendar(m["copy"], lead["route"])): return RedirectResponse(f"/s/{s}/received" + _qs(utm, t=tok), status_code=303)
        if page == "confirm" and lead and lead.get("route") == "H": return RedirectResponse(f"/s/{s}/received" + _qs(utm, t=tok), status_code=303)
        if page == "watch" and form_first(m["copy"]) and not lead and not (qp.get("preview") and not m.get("published")):
            return RedirectResponse(f"/s/{s}/apply" + _qs(utm), status_code=303)   # Hydra: the short application comes before the VSL
        if page == "watch" and lead and form_first(m["copy"]) and not lead.get("watched") and lead.get("partial") == 0:
            _upd(lead["token"], watched=time.time())   # first-party, bound to this applicant's own token in this workspace; informational only, never a gate
        ctx = {"utm": utm or (lead or {}).get("utm") or {}, "lead": lead, "step": qp.get("s"), "base": "", "tracking_consent": tracking_consent(m, request),
               "here": request.url.path + (("?" + request.url.query) if request.url.query else ""), "record_tracking": True, "fired": []}
        if qp.get("e") == "contact": ctx["err"] = "Please add your first name and a valid email."
        elif qp.get("e") == "answer": ctx["err"] = "Please pick an answer to carry on."
        elif qp.get("e") == "pick": ctx["err"] = "Please tick at least one time."
        if page == "apply" and lead and lead.get("partial") == 0:
            nxt = ("watch" if form_first(m["copy"]) else "book") if sees_calendar(m["copy"], lead.get("route")) else "received"
            return RedirectResponse(f"/s/{s}/{nxt}" + _qs(ctx["utm"], t=tok), status_code=303)
        h = render_page(m, page, ctx)
        if isinstance(h, Response): return h
        if lead and page in ("confirm", "received"):
            px = dict(lead.get("px") or {}); fired = ctx["fired"]   # what really went on the page: a declined visitor can still fire it after opting in
            if "Lead" in fired: px["lead"] = 1
            if "Schedule" in fired: px["sched"] = 1   # only a CONFIRMED qualified booking; a request fires nothing booking-shaped
            if px != (lead.get("px") or {}): _upd(lead["token"], px=px)
        _count_view(s, page)
    return HTMLResponse(h, headers={**sites._HDR, "X-Robots-Tag": "noindex, nofollow", "Content-Security-Policy": _csp(m, m["copy"])})

def _count_view(slug, page):
    f = sites.root() / slug / "views.json"
    with _LOCK:
        try: v = json.loads(f.read_text())
        except Exception: v = {}
        v[page] = int(v.get(page, 0)) + 1
        try: f.write_text(json.dumps(v))
        except OSError: pass

# ---------------------------------------------------------------- QA scorecard (SPEC section 6): the publish gate ----------------------------------
QA = [(1, "Headline names who it's for and the result", 8, "T:c6ylwiroxn:L61-66"), (2, "Headline is specific and believable (no range, no hype)", 5, "T:c6ylwiroxn:L73-88"),
      (3, "Page matches the ad's promise", 4, "C:Direct_Response...Expanded:L919-922"), (4, "One ideal client, one action", 4, "T:jkdlko33hn:L369-371"),
      (5, "Video in the first screen; sub-head sells the click", 5, "S:mastering_vsls:L116-117"), (6, "VSL script has all 9 sections in order", 10, "S:mastering_vsls:L22-99"),
      (7, "First 30 seconds: who it's for, a trailer, credibility early", 6, "T:c6ylwiroxn:L282-292"), (8, "Price disclosed; no fake value stack", 5, "S:mastering_vsls:L52-54"),
      (9, "VSL length fits the audience", 3, "S:mastering_vsls:L105-113"), (10, "Proof under the hero (real, or a marked placeholder)", 5, "T:jkdlko33hn:L423-457"),
      (11, "A call to action after every scroll", 4, "T:jkdlko33hn:L469-471"), (12, "Who it's for / not for section", 3, "S:mastering_vsls:L69-75"),
      (13, "Application has 6 questions or fewer, calendar on the last step", 5, "T:w36u8a19vo:L405-432"), (14, "Routing: qualified book, others get an honest received page", 6, "T:hq1iux85k9:L230-276"),
      (15, "Confirmation: main video, next steps, 4 breakouts, range proof", 8, "S:confirmation_page:L176-268"), (16, "Reminders at 24 h, 2 h and 10 min drafted", 4, "S:confirmation_page:L298-304"),
      (17, "Speed-to-lead alert and text-then-call draft", 4, "T:eazh0497l6:L8-14"), (18, "Pixel fires on qualified bookings only; UTMs pass through", 4, "S:mastering_webinars:L790-805"),
      (19, "Mobile: single column, big taps, sticky button", 4, "inferred"), (20, "Brand: one accent colour, short text, footer disclaimers", 3, "T:jkdlko33hn:L462-499")]
HARD = {"scarcity": "Fake scarcity or deadline", "guarantee": "Outcome or income guarantee", "credit": "Credit or borrowing push", "real_person": "A real person named",
        "fake_proof": "Invented or unattributed result", "anchor": "Inflated anchor price", "sms_consent": "SMS without consent", "undisclosed_auto": "Automated 'personal' message not disclosed"}

def _all_text(m):
    c = m["copy"]; parts = [c.get(k) or "" for k in ("headline", "sub", "eyebrow", "cta", "offer", "result")]
    parts += c.get("headlines") or []; parts += c.get("bullets") or []; parts += c.get("for") or []; parts += c.get("not_for") or []; parts += c.get("chapters") or []
    parts += [x.get("q", "") + " " + x.get("a", "") for x in c.get("faq") or []]
    for L in ("short", "long"): parts += [x["say"] for x in (c.get("script") or {}).get(L) or []]
    cf = c.get("confirm") or {}; parts += [cf.get("welcome") or "", cf.get("headline") or ""] + [b.get("q", "") + " " + b.get("say", "") for b in cf.get("breakouts") or []]
    rc = c.get("received") or {}; parts += [rc.get("line") or "", (rc.get("resource") or {}).get("title") or ""] + list((rc.get("resource") or {}).get("points") or [])
    parts += [x.get("subject", "") + " " + x.get("body", "") for x in c.get("emails") or []]
    return "\n".join(parts)

# ---------------------------------------------------------------- Package 27: SOP fidelity x member personalisation (mastering_vsls ledger) -----------
def member_facts(m):
    """This member's own facts for the ledger (nothing invented: unknown stays None). Extra raw strings (who/result/timeframe/
    mechanism) let the ledger accept numbers the member gave us ('lose 10 kg')."""
    c = m.get("copy") or {}; it = m.get("intake") or {}
    brand = c.get("brand") if (c.get("brand") or "Your business") != "Your business" else None
    ps = proof_slot(m)["state"]
    return {"offer": c.get("offer") or None, "niche": c.get("who") or None, "price": c.get("price") or None, "business_name": brand, "tenant": m.get("tenant"),
            "has_clients": True if ps == "verified" else (False if it.get("proof_none") else None),
            "result": c.get("result") or "", "timeframe": c.get("timeframe") or "", "mechanism": c.get("mechanism") or "", "who": c.get("who") or ""}

def vsl_payload(m):
    """The watch page + the recommended-length VSL script, in page order, as one payload for sop_ledger.check."""
    c = m["copy"]; sc = (c.get("script") or {}).get(c.get("length") or "short") or []
    return {"headline": c.get("headline") or "", "sub": c.get("sub") or "",
            "offer": (f"{c.get('offer')}. The investment is {c['price']}. {c.get('price_note', _LEGACY_PRICE_NOTE)}" if c.get("price") else (c.get("offer") or "")),
            "for": c.get("for") or [], "not_for": c.get("not_for") or [], "faq": [f"{x.get('q')} {x.get('a')}" for x in c.get("faq") or [] if not re.search(r"^Tell people", x.get("a") or "")],
            "cta": c.get("cta") or "", "script": [f"{x['section']}: {x['say']}" for x in sc]}

_HREF = re.compile(r'<a\b[^>]*\bhref="([^"]+)"', re.I)
def fidelity(m, others=None):
    """sop_ledger.check('mastering_vsls', page+script, THIS member's facts) plus the SOP's structural rules on the real rendered page:
    hook within the first seconds naming who it's for, story (credibility, opportunity) before the offer, the member's mechanism when they
    gave one, the price stated plainly when they gave one (and never an inflated value stack), ONE clear call to action, proof only when
    verified, the member's own video or an explicit 'not recorded yet'. A generic page (none of the member's facts) fails."""
    from . import sop_ledger
    c = m["copy"]; facts = member_facts(m); pay = vsl_payload(m)
    led = sop_ledger.faithful_check("mastering_vsls", pay, facts, others=others)   # + private procedure-ledger provenance when the claim holds
    if led.get("anchors"):   # internal provenance stays server-side (audit), never in the member payload
        try: db.audit("system", "sop_provenance", f"vslfunnel:{m.get('slug') or '-'}", ",".join(sorted({x["procedure_id"] for x in led["anchors"]}))[:900])
        except Exception: pass
    claims = [u for u in led["unsupported_details"] if re.search(r"[£$€%]|\dk\b", u["value"], re.I)]   # unsupported money / percent figures are claims
    sc = (c.get("script") or {}).get(c.get("length") or "short") or []
    who = (c.get("who") or "").lower(); price = c.get("price") or ""
    html_w = render_page(m, "watch", {"utm": {}})
    # A consented client video isn't the main sales video. Exclude exactly
    # those approved cards when checking that an unrecorded hero is empty.
    from . import funnel_assets
    stories_html = funnel_assets.render(m, {"utm": {}})
    hero_page = html_w.replace(stories_html, "") if stories_html else html_w
    hook = sc[0] if sc else {}
    st = {
        "hook_first": bool(sc) and hook.get("section") == "Hook" and str(hook.get("time") or "").startswith("0:00") and bool(who) and who[:18] in (hook.get("say") or "").lower()
                      and len((hook.get("say") or "").split()) <= 70 and who[:18] in (c.get("headline") or "").lower(),
        "order": [x.get("section") for x in sc] == SECTIONS,
        "story": len(sc) >= 3 and bool(sc[1].get("say")) and bool(sc[2].get("say")),
        "mechanism": (not c.get("mechanism")) or c["mechanism"].lower() in " ".join(x.get("say") or "" for x in sc).lower(),
        "price_plain": bool(price) and e(price) in html_w and price in (sc[3].get("say") if len(sc) > 3 else "") and e(c.get("price_note", _LEGACY_PRICE_NOTE)) in html_w,
        "no_inflated_stack": not ANCHOR.search(_all_text(m) + "\n" + sop_ledger._flatten(pay)),
        "one_cta": len(set(_HREF.findall(html_w)) - {"#"}) == 1,
        "proof_truthful": proof_slot(m)["state"] == "verified" or 'class="proof"' not in html_w,
        "video_truthful": video_state(m)["state"] != "not_recorded" or ('data-video-state="not-recorded"' in html_w and "<video" not in hero_page and "<iframe" not in hero_page),
    }
    try:
        from . import positioning as _POS
        pv = _POS.validate_vsl_usp(sop_ledger._flatten(pay), price_known=bool(price))
        st["no_inflated_stack"] = st["no_inflated_stack"] and pv.get("no_inflated_stack", True)
    except Exception:
        pv = None
    issues = [f"structure: {k}" for k, v in st.items() if not v]
    if not price: issues.append("price not supplied: the SOP says state it upfront; ask the member (never invented)")
    if led["constraints_missing"]: issues.append("ledger constraints missing: " + ", ".join(led["constraints_missing"]))
    if led["generic"]: issues.append("generic: none of the member's own facts (offer, who it's for, business name, price) appear")
    if led["violations"]: issues.append("ledger refusals hit: " + ", ".join(v["id"] for v in led["violations"]))
    if led["cross_tenant"]: issues.append("another workspace's facts appear on this page")
    if claims: issues.append("unsupported figures: " + ", ".join(u["value"] for u in claims))
    ok = not issues
    return {"ok": ok, "structure": st, "issues": issues, "ledger": {k: led[k] for k in ("constraints_met", "constraints_missing", "skipped_conditional", "generic", "member_refs",
            "unsupported_details", "cross_tenant", "violations", "copied_spans", "score", "source_present", "claims_sop_faithful")}, "positioning": pv,
            "proof": proof_slot(m)["state"], "video": video_state(m)["state"], "flow": c.get("flow") or "vsl_first"}

# ---------------------------------------------------------------- Package 27: static mobile / accessibility checks on rendered HTML -------------------
_TAG = lambda name: re.compile(r"<" + name + r"\b([^>]*)>", re.I)
def _attr(a, k):
    mm = re.search(r'\b' + k + r'\s*=\s*"([^"]*)"', a or "", re.I) or re.search(r"\b" + k + r"\s*=\s*([^\s>]+)", a or "", re.I)
    return mm.group(1) if mm else None
def mobile_a11y(html_doc):
    """Static checks a public funnel page must pass at a 360px-wide phone: viewport meta, lang, every visible form control labelled
    (label[for], a wrapping <label>, or aria-label/aria-labelledby pointing at a real id), named radio/checkbox groups, no positive
    tabindex (DOM focus order = reading order), titled iframes, alt on images, media capped at 100% width, and no fixed width /
    min-width over 360px anywhere in the CSS or inline styles (so nothing forces a horizontal scroll)."""
    h = html_doc or ""; issues = []
    if not re.search(r'<meta name="viewport" content="width=device-width,\s?initial-scale=1"', h): issues.append("viewport meta missing")
    if not re.search(r'<html lang="[a-z]{2}', h): issues.append("html lang missing")
    ids = set(re.findall(r'\bid="([^"]+)"', h)); fors = set(re.findall(r'<label[^>]*\bfor="([^"]+)"', h))
    wrapped = " ".join(re.findall(r"<label\b[^>]*>.*?</label>", h, re.S | re.I))
    for name in ("input", "textarea", "select"):
        for mm in _TAG(name).finditer(h):
            a = mm.group(1); typ = (_attr(a, "type") or "").lower()
            if typ in ("hidden", "submit", "button") or (_attr(a, "aria-hidden") or "") == "true": continue
            if _attr(a, "aria-label"): continue
            lb = _attr(a, "aria-labelledby")
            if lb and all(x in ids for x in lb.split()): continue
            if _attr(a, "id") and _attr(a, "id") in fors: continue
            if mm.group(0) in wrapped: continue
            issues.append(f"unlabelled {name}: {mm.group(0)[:80]}")
    for mm in re.finditer(r'role="(radiogroup|group)"([^>]*)', h):
        lb = _attr(mm.group(2), "aria-labelledby")
        if not (lb and lb in ids) and not _attr(mm.group(2), "aria-label"): issues.append(f"{mm.group(1)} without a name")
    for mm in re.finditer(r'tabindex="(-?\d+)"', h):
        if int(mm.group(1)) > 0: issues.append("positive tabindex breaks focus order")
    for mm in _TAG("iframe").finditer(h):
        if not _attr(mm.group(1), "title"): issues.append("iframe without title")
    for mm in _TAG("img").finditer(h):
        if _attr(mm.group(1), "alt") is None: issues.append("img without alt")
    if re.search(r"<(?:video|iframe)\b", h) and not re.search(r"(?:img,)?video,iframe\{max-width:100%\}", h): issues.append("media not capped at 100% width")
    for mm in re.finditer(r"(?<![\w-])(width|min-width)\s*:\s*(\d+(?:\.\d+)?)px", h):
        if float(mm.group(2)) > 360: issues.append(f"fixed {mm.group(1)} {mm.group(2)}px forces horizontal scroll at 360px")
    for mm in re.finditer(r'\bwidth="(\d+)"', h):
        if int(mm.group(1)) > 360: issues.append(f"width attribute {mm.group(1)} too wide for 360px")
    if re.search(r"minmax\(\s*(?:3[6-9]\d|[4-9]\d\d|\d{4,})px", h): issues.append("grid minmax wider than 360px")
    return {"ok": not issues, "issues": issues}

def qa_score(m, owner=None):
    c = m["copy"]; owner = _is_owner({"role": "owner"}) if owner is None else owner
    txt = _all_text(m); h = c.get("headline") or ""; fails = []
    hard = []
    if not hero_ok(h): hard.append({"rule":"hero","label":"Use a complete positive headline of up to 18 words and 110 characters.","match":"headline"})
    fid = fidelity(m)   # Package 27: the mastering_vsls ledger check for THIS member is part of the publish gate
    if fid["ledger"]["generic"]: hard.append({"rule": "generic", "label": "Generic page: none of your own facts", "match": "the page names none of your offer, who it's for, business name or price"})
    for v in fid["ledger"]["violations"]: hard.append({"rule": "sop_" + v["id"], "label": v["text"][:80], "match": v["id"]})
    if not fid["structure"]["proof_truthful"] or not fid["structure"]["video_truthful"]: hard.append({"rule": "phantom_asset", "label": "Proof or video shown that the member never supplied", "match": "proof/video"})
    for rule, mt in bad_text(txt):
        if rule == "fake_proof" and re.search(r"\[[^\]]*" + re.escape(mt[:20]), txt): continue
        hard.append({"rule": rule, "label": HARD.get(rule, rule), "match": mt[:80]})
    from . import copy_gate
    if (c.get("brand") or "Your business") == "Your business": hard.append({"rule": "gate_brand", "label": "No business name yet: the pages say 'Your business'", "match": "add your business name"})
    hard += copy_gate.hard_fails(txt)   # stress test 12 Nov: leftovers, filler, unfilled slots and income claims used to score 81-90
    if c.get("proof") and not c.get("proof_confirmed"): hard.append({"rule": "fake_proof", "label": HARD["fake_proof"], "match": "proof added but not confirmed as real (tick 'these are real results, shared with permission')"})
    sc = (c.get("script") or {}).get(c.get("length") or "short") or []
    got = {}
    def chk(n, ok, fix, part=None):
        pts = next(p for i, _, p, _ in QA if i == n)
        v = pts if ok is True else (0 if ok is False else int(ok))
        got[n] = v
        if v < pts: fails.append({"n": n, "lost": pts - v, "fix": fix})
    who, res = (c.get("who") or "").lower(), (c.get("result") or "").lower()
    hl = h.lower(); res_words = [w for w in re.findall(r"[a-z]{4,}", res)][:4]
    chk(1, bool(who) and who[:18] in hl and (not res_words or any(w in hl for w in res_words)), "Put who it's for and the result in the headline: 'We help [who] get [result]'.")
    chk(2, not (HYPE.search(h) or re.search(r"\d+\s?(?:-|–|to)\s?\d+", h)) and len(h.split()) <= 26, "Make the headline one specific, believable claim: no ranges or hype words.")
    chk(3, 4 if not c.get("ad_promise") or any(w in hl for w in re.findall(r"[a-z]{5,}", c["ad_promise"].lower())[:6]) else 0, "Use the same promise in the headline as in your ad.")
    chk(4, len(set(re.findall(r'href="([^"]+)"', render_page(m, "watch", {"utm": {}})) ) - {"#"}) <= 2, "Keep one action on the page: every button goes to the application.")
    chk(5, 5 if video_state(m)["state"] != "not_recorded" else 3, "Add your video (record it on your phone in the card): it goes straight into the first screen.")
    chk(6, len(sc) == 9 and all(x["say"] for x in sc), "Regenerate the script: it needs all 9 sections in order.")
    chk(7, bool(sc) and bool(who) and (who.split()[0] in sc[0]["say"].lower()), "Open the video by saying exactly who it's for and what the video covers.")
    chk(8, bool(c.get("price")) and not ANCHOR.search(txt), "State your real price on the page and in the offer section, with no 'worth £X' stack.")
    chk(9, True, "")
    chk(10, True if (c.get("proof") and c.get("proof_confirmed")) else 5, "Add real client results under the headline.")   # a marked placeholder still passes (SPEC 6 #10)
    chk(11, bool(c.get("cta")), "Add a clear button label that says the next step.")
    chk(12, bool(c.get("for")) and bool(c.get("not_for")), "Add a 'This is for you / not for you' section.")
    chk(13, len(_questions(c)) <= 6, "Cut the application to 6 questions.")
    chk(14, True, "")
    chk(15, 8 if video_state(m, "confirm")["state"] != "not_recorded" else 6, "Record your 1–3 minute welcome video for the confirmation page.")
    chk(16, True, "")
    chk(17, True, "")
    chk(18, 4 if c.get("pixel") else 3, "Paste your Meta pixel ID so ads can optimise for qualified bookings.")
    chk(19, True, "")
    chk(20, bool(re.match(r"^#[0-9a-fA-F]{6}$", c.get("accent") or "")), "Pick one accent colour.")
    score = sum(got.values())
    if hard: grade, can = "blocked", False
    elif score >= 85: grade, can = "ready", True
    elif score >= 70: grade, can = "fix", True
    else: grade, can = "blocked", False
    cite = (lambda n: next(s for i, _, _, s in QA if i == n)) if owner else (lambda n: "Built-in guide")
    return {"score": score, "grade": grade, "can_publish": can, "hard_fails": hard, "fidelity": {k: fid[k] for k in ("ok", "issues", "structure", "proof", "video", "flow")},
            "checks": [{"n": i, "label": lab, "pts": p, "got": got.get(i, 0), "source": cite(i)} for i, lab, p, _ in QA],
            "fixes": [{**f, "source": cite(f["n"]), "label": next(l for i, l, _, _ in QA if i == f["n"])} for f in sorted(fails, key=lambda f: -f["lost"])]}

# ---------------------------------------------------------------- state for the card / publish ----------------------------------------------------
def _base():
    try:
        from . import oauth_connect; return oauth_connect.public_base(None) or ""
    except Exception: return ""

def live_url(m):
    p = m.get("published") or {}
    return p.get("url") or ""

def todo(m):
    c = m["copy"]; t = []
    if (c.get("brand") or "Your business") == "Your business": t.append({"key": "brand", "label": "Add your business name (the pages say 'Your business' until you do)."})
    if video_state(m)["state"] == "not_recorded": t.append({"key": "video", "label": "Record or add your VSL video (script ready). Until then the page runs as a text page."})
    if video_state(m, "confirm")["state"] == "not_recorded": t.append({"key": "confirm_video", "label": "Record a short welcome video for the confirmation page."})
    if not c.get("member_stories") and not (c.get("proof") and c.get("proof_confirmed")): t.append({"key": "proof", "label": "Add real client results (proof boxes stay hidden on the live page until you do)."})
    if not c.get("booking_url"): t.append({"key": "booking", "label": "Paste your calendar link, or keep the request-a-time form (you confirm each time)."})
    if not c.get("pixel"): t.append({"key": "pixel", "label": "Optional: paste your Meta pixel ID."})
    return t

def state(m, u=None):
    c = m["copy"]; s = m["slug"]; qa = qa_score(m)
    try:
        _ensure(); n = dict(db.q("SELECT COUNT(*) n, SUM(CASE WHEN route='Q' THEN 1 ELSE 0 END) q FROM vsl_leads WHERE slug=?", (s,), one=True) or {})
        b = orep = 0
        for r in db.q("SELECT token FROM vsl_leads WHERE slug=? AND (booked=1 OR COALESCE(booking_id,'')!='')", (s,)) or []:
            st_ = booking_truth(_lead(m, r["token"]) or {})
            b += int(bool(st_["booked"])); orep += int(st_["state"] == "owner_reported")
        n["b"], n["owner_reported"] = b, orep   # booked = provider-confirmed only
    except Exception: n = {}
    try: views = json.loads((sites.root() / s / "views.json").read_text())
    except Exception: views = {}
    off = bool(m.get("archived"))   # fix prompt v2 P0: an offline funnel never reports a stale `published` flag
    url = "" if off else live_url(m)
    return {"slug": s, "kind": KIND, "story_count": len(c.get("member_stories", [])), "title": m["title"], "brand": c["brand"], "created": m["created"], "ai": m.get("ai"), "demo": bool(m.get("demo")),
            "preview": f"/s/{s}/watch", "pages": [{"key": p, "label": sites.LABEL.get(p, p), "url": f"/s/{s}/{p}" + ("?preview=1" if p in ("book", "confirm") else "")} for p in PAGES],
            "published": None if off else m.get("published"), "live_url": url, "qa": qa, "todo": todo(m),
            "copy": {k: c.get(k) for k in ("headline", "headlines", "sub", "cta", "offer", "price", "who", "result", "length", "booking_url", "gap_hours", "routing", "pixel",
                                           "rep", "accent", "video", "video_file", "confirm_video", "confirm_video_file", "proof", "proof_confirmed", "research", "reschedule", "hours", "ad_promise", "allow_iframe", "flow")},
            "video_state": video_state(m)["state"], "proof_slot": proof_slot(m)["state"],
            "script": c.get("script"), "confirm": c.get("confirm"), "questions": [q["label"] for q in _questions(c)],
            "stats": {"views": views, "applications": n.get("n") or 0, "qualified": n.get("q") or 0, "booked": n.get("b") or 0, "owner_reported": n.get("owner_reported") or 0},
            "embed": embed(m) if url else None, "download": f"/api/assistant/vslfunnel/{s}/download.zip", "script_txt": f"/api/assistant/vslfunnel/{s}/script.txt"}

def embed(m):
    url = live_url(m) or f"{_base()}/s/{m['slug']}/watch"; cta = m["copy"].get("cta") or "Apply for a call"; acc = m["copy"].get("accent") or "#2f5bff"
    btn = (f'<a href="{e(url)}" style="display:inline-block;background:{acc};color:#fff;padding:16px 28px;border-radius:12px;font:700 17px system-ui,sans-serif;'
           f'text-decoration:none">{e(cta)}</a>')
    return {"button": btn, "link": url, "redirect": f'<meta http-equiv="refresh" content="0; url={e(url)}">',
            "iframe": f'<iframe src="{e(url)}" style="width:100%;min-height:900px;border:0" title="{e(m["copy"]["brand"])}"></iframe>' if m["copy"].get("allow_iframe") else None}

def request_publish(slug, u):
    """The member's 'Approve & go live' tap: QA gate, then an approval item decided by that same tap (so the queue keeps the record)."""
    m = own(slug, u); qa = qa_score(m)
    recent = db.q("SELECT id FROM queue WHERE kind='funnel-publish' AND status='approved' AND decided>? AND meta LIKE ?", (time.time() - 20, f'%"vsl_funnel": "{slug}"%'), one=True)
    if recent:   # agentichard-v1: a double tap on 'Approve & go live' publishes (and notifies) once
        db.audit(u["username"], "funnel_publish_repeat_ignored", slug, f"queue:{recent['id']}"); return {**state(m), "already": True}
    if not qa["can_publish"]:
        why = "; ".join(h["label"] for h in qa["hard_fails"]) or f"score {qa['score']}/100 is under 70"
        raise HTTPException(400, f"Not ready to go live yet: {why}. Fix the items in the card first.")
    qid = db.enqueue(None, "vsl_funnel", "funnel-publish", "web", u["username"], f"Put your VSL funnel live: {m['title']}"[:140],
                     f"Publishes your funnel on your hosted link. QA score {qa['score']}/100.", meta={"prospect_facing": False, "prior_contact": "your own funnel", "vsl_funnel": slug, "qa": qa["score"]},
                     demo=bool(m.get("demo")))
    item = db.decide(qid, "approved", by=u["username"], note="Approve & go live tapped in the funnel card")
    if (item or {}).get("status") != "approved": raise HTTPException(400, "That approval was held by the safety check. Open your approval queue to see why.")
    m = load(slug)
    from . import journey   # page lifecycle: approved for publication on the hosted link; never "public" without an external readback
    journey.record_approved_publication(m, qa_score=qa["score"], approval_id=qid, by=u["username"]); _save(m)
    return state(m)

def on_queue_decision(item, decision, by="owner"):
    if decision != "approved": return
    try: meta = json.loads(item.get("meta") or "{}")
    except Exception: meta = {}
    slug = meta.get("vsl_funnel")
    if not slug: return
    m = load(slug)
    if m.get("tenant") != sites._tid(): return
    m["published"] = {"at": time.time(), "by": by, "where": "hosted", "url": f"{_base()}/s/{slug}/watch", "qa": meta.get("qa")}
    _save(m)
    _notify(m, "Your funnel is live", live_url(m), kind="info")

SETTABLE = {"brand", "booking_url", "gap_hours", "routing", "pixel", "rep", "accent", "headline", "sub", "cta", "price", "hours", "ad_promise", "reschedule", "allow_iframe", "proof", "proof_confirmed", "research",
            "video_url", "confirm_video_url", "breakout_video", "flow", "video", "confirm_video"}
VIDEO_ALIAS = {"video": "video_url", "confirm_video": "confirm_video_url"}   # the funnel card posts these names (t1037u: they were silently ignored)
def settings_(slug, u, p):
    with _LOCK:
        return _save_settings(slug, u, p)


def _save_settings(slug, u, p):
    m = own(slug, u); c = m["copy"]; errs = []
    # Confirm the supplied results, regardless of JSON key order.
    for k, v in sorted((p or {}).items(), key=lambda item: item[0] == "proof_confirmed"):
        if k not in SETTABLE: continue
        k = VIDEO_ALIAS.get(k, k)
        if k == "booking_url":
            v = str(v or "").strip()[:400]
            if v and not is_cal(v): errs.append("That calendar link isn't one I can embed (Calendly, Cal.com, Google, or your booking page). Paste the https:// booking link."); continue
            c["booking_url"] = v
        elif k == "gap_hours": c["gap_hours"] = 24 if v in (24, "24") else 72 if v in (72, "72") else 48
        elif k == "routing": c["routing"] = "strict" if v == "strict" else "lenient"
        elif k == "flow": c["flow"] = "form_first" if v in ("form_first", "hydra") else "vsl_first"   # Package 27: Hydra = short application BEFORE the VSL
        elif k == "pixel":
            v = re.sub(r"\D", "", str(v or ""))[:20]
            if v and len(v) < 10: errs.append("A Meta pixel ID is 15–16 digits."); continue
            c["pixel"] = v
        elif k in ("video_url", "confirm_video_url"):
            v = str(v or "").strip()
            emb = sites.video_embed(v) if v else ""
            if v and not emb: errs.append("Paste a YouTube, Vimeo, Loom or Wistia link, or upload the video file."); continue
            c["video" if k == "video_url" else "confirm_video"] = emb or ""
            if emb: c["video_file" if k == "video_url" else "confirm_video_file"] = ""
        elif k == "breakout_video":
            i = int((v or {}).get("i", -1)); emb = sites.video_embed((v or {}).get("url") or "")
            bo = (c.get("confirm") or {}).get("breakouts") or []
            if 0 <= i < len(bo): bo[i]["video"] = emb or ""
        elif k == "brand":
            v = _plain(public_name(v), 48)
            if not v or REAL_PERSON.search(v) or bad_text(v): errs.append("Use your own business name."); continue
            old = c.get("brand") or ""
            def sw(x, old=old, v=v):
                if isinstance(x, str): return x.replace(old, v) if old else x
                if isinstance(x, list): return [sw(y) for y in x]
                if isinstance(x, dict): return {kk: sw(vv) for kk, vv in x.items()}
                return x
            if old and old != v:
                for kk in list(c.keys()):
                    if kk not in ("booking_url", "video", "confirm_video", "pixel", "research", "reschedule"): c[kk] = sw(c[kk])
                m["title"] = m["title"].replace(old, v)
            c["brand"] = v
        elif k == "rep":
            v = _plain(v, 30)
            if REAL_PERSON.search(v): errs.append("Use your own (or your setter's) first name."); continue
            c["rep"] = v
        elif k == "accent":
            if re.match(r"^#[0-9a-fA-F]{6}$", str(v or "")): c["accent"] = v
        elif k in ("headline", "sub", "cta", "ad_promise"):
            v = _plain(v, 200 if k != "cta" else 32)
            bad = bad_text(v)
            if bad: errs.append(f"I left the {k} as it was: '{bad[0][1]}' breaks the rules ({HARD.get(bad[0][0], bad[0][0])})."); continue
            if v: c[k] = v
        elif k == "price":
            c["price"] = _norm_price(v)
        elif k == "hours":
            try: c["hours"] = max(1, min(72, int(v)))
            except (TypeError, ValueError): pass
        elif k == "reschedule":
            v = str(v or "").strip()[:400]; c["reschedule"] = v if v.startswith("https://") else ""
        elif k == "allow_iframe": c["allow_iframe"] = bool(v)
        elif k == "proof":
            ps = []
            if isinstance(v, str): v = _proof_from({"proof_text": v})
            for x in (v or [])[:6]:
                if isinstance(x, dict) and _plain(x.get("name"), 60) and _plain(x.get("outcome"), 200):
                    ps.append({"name": _plain(x["name"], 60), "outcome": _plain(x["outcome"], 200), "timeframe": _plain(x.get("timeframe"), 60), "quote": _plain(x.get("quote"), 300)})
            c["proof"] = ps; c["proof_confirmed"] = False
        elif k == "proof_confirmed": c["proof_confirmed"] = v is True and bool(c.get("proof"))
        elif k == "research":
            c["research"] = [{"label": _plain(x.get("label"), 60) or "Read more", "url": str(x.get("url") or "")[:400]} for x in (v or [])[:6]
                             if isinstance(x, dict) and str(x.get("url") or "").startswith("https://")]
    _save(m)
    out = state(m); out["errors"] = errs
    return out

async def upload_video(slug, u, which, name, ct, request):
    """Raw body upload (the phone recorder or a picked file), streamed to disk, never held in memory."""
    m = own(slug, u)
    ext = (Path(name or "").suffix or ".mp4").lower().lstrip(".")
    ct = (ct or "").lower().split(";")[0]
    if ct.startswith("video/webm"): ext = "webm"
    elif ct in ("video/quicktime",): ext = "mov"
    if ext not in ("mp4", "webm", "mov") or not (ct.startswith("video/") or ct in ("application/octet-stream", "")): raise HTTPException(400, "Upload an MP4, WebM or MOV video.")
    ext = "webm" if ext == "webm" else "mp4"
    name = f"m-{secrets.token_hex(6)}.{ext}"; dest = sites.root() / slug / name; n = 0
    source = dest.with_suffix(".upload")
    try:
        with source.open("xb") as out:
            async for b in request.stream():
                n += len(b)
                if n > MAX_UPLOAD: raise HTTPException(413, "That video is over 300 MB. Upload it to YouTube (unlisted) and paste the link instead.")
                out.write(b)
        if n < 1000:
            raise HTTPException(400, "That file looks empty.")
        import asyncio
        from . import funnel_assets
        await asyncio.to_thread(funnel_assets.prepare_movie, source, dest, "." + ext)
    except BaseException:
        dest.unlink(missing_ok=True)
        raise
    finally:
        source.unlink(missing_ok=True)
    with _LOCK:
        try:
            current = own(slug, u)
            if funnel_assets.revision(current) != funnel_assets.revision(m):
                raise HTTPException(409, "Your page changed during the upload. Refresh it and try again.")
            m = current
            c = m["copy"]; key = "video_file" if which == "watch" else "confirm_video_file"
            old = c.get(key)
            c[key] = name; c["video" if which == "watch" else "confirm_video"] = ""
            _save(m)
        except BaseException:
            dest.unlink(missing_ok=True)
            raise
        if old and MEDIA_RX.fullmatch(old) and not funnel_assets.attached(m, old):
            (sites.root() / slug / old).unlink(missing_ok=True)
    return state(m)

def leads(slug, u):
    m = own(slug, u); _ensure()
    rows = db.q("SELECT * FROM vsl_leads WHERE slug=? ORDER BY created DESC LIMIT 500", (slug,)) or []
    out = []
    for r in rows:
        r = _lead(m, r["token"])
        r["route_label"] = ROUTE_LABEL.get(r.get("route") or "", "Partial (didn't finish)")
        w = dt.datetime.fromtimestamp(r["created"], sites.UK)
        r["when"] = f"{w.strftime('%a')} {w.day} {w.strftime('%b')}, {w.strftime('%H:%M')} UK time"   # %-d is glibc-only (fails on Windows)
        r["booking"] = {k: v for k, v in booking_truth(r).items() if k != "rec"}
        if r.get("status") == "Booked" and not r["booking"]["booked"]: r["status"] = OWNER_TIME_STATUS   # older rows: shown truthfully, the stored row is not rewritten
        r["wait_mins"] = int(((r.get("contacted_at") or time.time()) - r["created"]) // 60)
        r.pop("px", None)
        out.append(r)
    return out

def set_lead(slug, tok, u, p):
    m = own(slug, u); _ensure(); lead = _lead(m, tok)
    if not lead: raise HTTPException(404, "not found")
    kw = {}
    st = p.get("status")
    if st in STATUSES: kw["status"] = st
    if st == "Contacted" and not lead.get("contacted_at"): kw["contacted_at"] = time.time()
    if "booked_at" in p:
        v = str(p.get("booked_at") or "").strip()[:60]
        if v:
            at = _parse_at(v)
            if not at: raise HTTPException(400, "I couldn't read that time. Try 2026-11-12T15:00 or 'Thursday 3pm'.")
            v = sites.when_label(dt.datetime.fromtimestamp(at, sites.UK)).replace(" UK time", "") if hasattr(sites, "when_label") else v
            kw.update(booked_at=dt.datetime.fromtimestamp(at, sites.UK).isoformat(timespec="minutes"), booked=1)
            kw.setdefault("status", OWNER_TIME_STATUS)
    from . import reminder_ladder as RL
    if "booking_id" in p:
        bid = str(p.get("booking_id") or "").strip()[:40]
        rec = booking_state.get(bid) if bid else None
        if bid and not rec: raise HTTPException(404, "No booking with that id in this workspace.")
        kw["booking_id"] = bid or None
        if rec and booking_state.is_confirmed(rec):
            kw["booked"] = 1; kw["booked_at"] = booking_state.local_start(rec).astimezone(sites.UK).isoformat(timespec="minutes"); kw.setdefault("status", "Booked")
        elif rec and rec["state"] == "cancelled": kw["booked"] = 0; kw.setdefault("status", "Cancelled")
        elif rec: kw["booked"] = 0; kw["booked_at"] = None   # requested / unknown: nothing is booked
    if "personal_video" in p:
        pv = p.get("personal_video") or {}
        url = str(pv.get("url") or "").strip() if isinstance(pv, dict) else ""
        if url and (not url.startswith("https://") or not pv.get("consent")):
            raise HTTPException(400, "A personal video needs an https:// link to the real recording AND your consent to send it; nothing is attached otherwise.")
        kw["personal_video"] = {"url": url, "consent": True, "recorded_by": _plain(pv.get("recorded_by"), 40) or u.get("username"), "at": time.time()} if url else {}
    if p.get("opted_out") is True or st == "Opted out": kw["opted_out"] = 1; kw["consent"] = 0; kw["status"] = "Opted out"
    if kw: _upd(tok, **kw)
    lead = _lead(m, tok); truth = booking_truth(lead)
    if kw.get("status") == "Booked" and not truth["booked"]:   # only the calendar's own confirmation may say Booked, whatever the dropdown sent
        kw["status"] = OWNER_TIME_STATUS; _upd(tok, status=OWNER_TIME_STATUS); lead = _lead(m, tok)
    if kw.get("opted_out") or kw.get("status") == "Cancelled" or truth["cancelled"]:
        RL.stop_ladder(m, lead, "lead opted out" if kw.get("opted_out") else "booking cancelled", by=u.get("username") or "owner")
    elif kw.get("booked_at") or "booking_id" in kw:
        _queue_finish(m, lead, truth); lead = _lead(m, tok); _queue_reminders(m, lead)
    _sync_leads_row(lead)
    if kw.get("status") == "No-show" and not RL.suppression_reason(lead): _queue_noshow(m, lead)
    try:
        if lead.get("lead_id") and kw.get("status"): db.x("UPDATE leads SET status=? WHERE id=?", (kw["status"].lower(), lead["lead_id"]))
    except Exception: pass
    return {"lead": _lead(m, tok)}

def leads_csv(slug, u):
    rows = leads(slug, u); buf = io.StringIO(); w = csv.writer(buf)
    w.writerow(["submitted (UK time)", "name", "email", "phone", "texts ok", "route", "score", "status", "finished", "booked", "booked time", "requested times",
                "identity", "biggest challenge", "timing", "investment", "commitment", "survey", "utm_source", "utm_medium", "utm_campaign", "utm_content", "minutes to first contact"])
    for r in rows:
        a = r.get("answers") or {}; ut = r.get("utm") or {}
        w.writerow([r["when"], r["name"], r["email"], r["phone"], "yes" if r["consent"] else "no", r["route_label"], r.get("score") or 0, r["status"], "no" if r["partial"] else "yes",
                    "yes" if (r.get("booking") or {}).get("booked") else "no", r.get("booked_at") or "", "; ".join(r.get("windows") or []), a.get("q2", ""), a.get("q3", ""), a.get("q4", ""), a.get("q5", ""), a.get("q6", ""),
                    " | ".join(r.get("survey") or []), ut.get("utm_source", ""), ut.get("utm_medium", ""), ut.get("utm_campaign", ""), ut.get("utm_content", ""), r["wait_mins"]])
    return buf.getvalue()

def script_txt(m):
    c = m["copy"]; out = [f"{c['brand']}: your VSL script", "", "HEADLINE OPTIONS"] + [f"  {i}. {h}" for i, h in enumerate(c.get("headlines") or [], 1)]
    for L, lab in (("short", "SHORT VERSION (about 6 minutes)"), ("long", "LONG VERSION (about 20 minutes)")):
        out += ["", lab + (" <- recommended for your price" if c.get("length") == L else "")]
        for x in (c.get("script") or {}).get(L) or []: out += ["", f"{x['n']}. {x['section'].upper()} ({x['time']})", x["say"]]
    cf = c.get("confirm") or {}
    out += ["", "CONFIRMATION PAGE WELCOME VIDEO (1-3 minutes)", cf.get("welcome") or "", "", "FOUR SHORT 'BEFORE THE CALL' VIDEOS"]
    for i, b in enumerate(cf.get("breakouts") or [], 1): out += [f"{i}. {b['q']}", f"   {b.get('say')}"]
    out += ["", "Read it in your own words. Record on your phone, landscape, face to camera, good light. Proof lines in [brackets] are for real results only."]
    return "\n".join(out)

def download_zip(m):
    """Optional copy for members who want files: every page as static HTML whose forms post back to the hosted funnel (leads still land in the inbox)."""
    base = _base(); buf = io.BytesIO()
    ctx = {"utm": {}, "download": True, "base": base, "submit": f"{base}/s/{m['slug']}/submit", "link": lambda p, **kw: f"{base}/s/{m['slug']}/{p}"}
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("index.html", render_page(m, "watch", ctx))
        z.writestr("received.html", render_page(m, "received", ctx))
        z.writestr("apply.html", render_page(m, "apply", ctx))
        z.writestr("vsl-script.txt", script_txt(m))
        z.writestr("README.txt", f"Your funnel already runs at {live_url(m) or base + '/s/' + m['slug'] + '/watch'}. You don't need these files.\n"
                   "If you want them on your own host: upload index.html. Applications still go to your lead inbox.\n")
    return buf.getvalue()

# ---------------------------------------------------------------- chat --------------------------------------------------------------------------
def _latest_vslf(user, tid=None):
    best = None
    for s in sites.mine(user):
        if s.get("kind") != KIND: continue
        try: m = sites._meta(s["slug"])
        except Exception: continue
        if tid and m.get("thread_id") == tid: return m
        best = best or m
    return best

def intake_card(pre):
    miss = missing(pre)
    return {"t": "card", "kind": "vsl_intake", "title": "Your VSL funnel: a few quick answers",
            "intro": "I'll write, build and host the whole funnel on your own link. Only the first part is needed; I'll use sensible defaults for the rest.",
            "fields": [{**f, "value": (pre.get(f["key"]) if not isinstance(pre.get(f["key"]), (list, dict)) else "") or ""} for f in FIELDS], "missing": miss,
            "submit_header": "VSL funnel answers", "defaults_text": "Use defaults"}

def _say_built(turn, m, qa):
    review = f"Your funnel is built as a private preview. It scored {qa['score']}/100 on the page checks."
    if video_state(m)["state"] == "not_recorded":
        review += " Review the script and add your recording when you have it."
    if qa["can_publish"]:
        next_step = ("Check the application and booking steps, then tap **Approve & go live** "
                     "when you want to publish. Nothing is sent to leads without separate approval.")
    else:
        next_step = "Fix the items on the card before publishing. The preview will stay private until you approve it."
    if getattr(turn, "atts", None):
        review += " Open Videos & testimonials on this card to choose which chat files to show. Nothing has been shared."
    turn.say(review + "\n\n" + next_step)

OTHER_ASK = re.compile(r"^\s*(?:please\s+)?(?:(?:can|could|would)\s+you\s+|i\s+(?:want|need|'d\s+like)\s+(?:you\s+)?to\s+)?(?:write|draft|make|create|generate|show|list|give|undo|redo|delete|remove|send|schedule|review|research|find|summari[sz]e|explain|open|export|download|turn|rewrite|shorten|edit|change|update|add|include|swap|replace|rename|build|what|how|why|who|where|when|do\s+i|can\s+i|is\s+it|are\s+you)\b", re.I)


def _other_card_open(tid, slug):
    """True when the last finished reply in this chat offered an approval card for a different page."""
    try: rows = db.q("SELECT text, meta FROM messages WHERE thread_id=? AND role='assistant' ORDER BY id DESC LIMIT 3", (tid,))
    except Exception: return False
    for r in rows or []:
        meta = r["meta"] or ""
        if not (r["text"] or "").strip() and '"ex_action"' not in meta: continue   # this turn's own empty reply
        if '"ex_action"' in meta and '"awaiting"' in meta: return f'"slug": "{slug}"' not in meta
        return False
    return False

def chat_turn(turn, tid, user, text, force=False):
    """True when this module handled the turn. Never raises (the normal pipeline takes over on any error)."""
    try:
        # File text is context for review, never permission to publish,
        # a testimonial, or part of the customer-facing offer brief.
        attached = bool(getattr(turn, "atts", None))
        t = ((getattr(turn, "raw_text", "") if attached else text) or "").strip()
        if attached and APPROVE.match(t):
            return False
        if not t: return False
        pend = _pending(tid)
        if APPROVE.match(t):
            m = _latest_vslf(user, tid)
            if not m or m.get("published") or m.get("thread_id") != tid: return False
            if _other_card_open(tid, m["slug"]): return False   # t984u live: 'publish it' answers the card just offered for another page, never this funnel
            turn.step("v1", label="Quality check and go live", tool="vsl_funnel", status="running")
            try: st = request_publish(m["slug"], user)
            except HTTPException as ex:
                turn.step("v1", status="error"); turn.emit({"t": "card", "kind": "vsl_funnel", "funnel": state(load(m["slug"]))}); turn.say(str(ex.detail)); return True
            turn.step("v1", label="Your funnel is live", status="done", detail=st["live_url"])
            turn.emit({"t": "card", "kind": "vsl_funnel", "funnel": st})
            turn.say(f"Your funnel is live:\n{st['live_url']}\n\nShare that link in your ads, bio or emails. Every application lands in your lead inbox on the card.")
            return True
        if not pend and not (force or wants_funnel(t)): return False   # force: C-12 routed a paid page build here
        if not pend:
            pre = prefill(user, t)
            if t and len(t.split()) > 12:   # a detailed ask: pull the answers out of it too
                pre = merge_answers(t, pre)
            if not missing(pre) and (pre.get("business_name") and pre.get("business_name") in public_name(t) or pre.get("not_for") or pre.get("booking") or pre.get("proof_text") or pre.get("proof_none") or pre.get("video")):
                return _build_turn(turn, tid, user, pre)
            _set_pending(tid, user, pre)
            turn.emit(intake_card(pre))
            have = [k for k in ("offer", "price", "who", "result") if pre.get(k)]
            turn.say("Let's build your VSL funnel. I've filled in what I already know" + (f" ({', '.join(have)})" if have else "") +
                     ". Check the card, fill in anything missing and tap **Build my funnel**, or just reply here in your own words. Say \"use defaults\" for anything you want me to decide.")
            return True
        if re.match(r"^\s*(?:cancel|stop|never ?mind|forget it)\b", t, re.I): _clear_pending(tid); turn.say("No problem, I've stopped the funnel setup."); return True
        if not (ANSWERS_HDR.match(t) or DEFAULTS.match(t) or wants_funnel(t)):
            if re.search(r"\?\s*$", t) and not re.search(r"[£$€]", t): return False   # a side question: answer normally, the card stays open
            got = parse_free(t)
            if OTHER_ASK.match(t) and not any(got.get(k) for k in ("price", "booking", "video_url", "not_for")) \
                    and not (got.get("who") and re.match(r"^\s*(?:please\s+)?(?:make|build|create)\b", t, re.I)):
                return False   # t980u: "write me 3 emails for new leads" read "new leads" as the audience; a different ask goes to the normal chat, the card stays open
            if not any(got.get(k) for k in ("price", "who", "booking", "video_url", "not_for")):
                ex = {k: v for k, v in ai_extract(t, pend).items() if k in ("offer", "price", "who", "result") and v}
                only_result = missing(pend) == ["result"]
                if not ex and missing(pend) and not only_result and len(t.split()) > 25: _clear_pending(tid); return False   # a different request: let the normal pipeline have it. The result answer stays.
                if not ex and OTHER_ASK.match(t): return False   # t980u live: with the card open, "write me 3 emails", "make it shorter", "undo", "show my deliverables" all got "Nearly there. I just need the price". A clear different ask goes to the normal chat; the card stays open
        before = missing(pend)
        a = merge_answers(t, pend)
        still = missing(a)
        filled_other = [k for k in before if k != "result" and k not in still]
        if still == ["result"] and not filled_other and t and not t.endswith("?") and not OTHER_ASK.match(t) and not DEFAULTS.match(t):
            a["result"] = _plain(t, 200)   # the open question is "What result do they get?"; a reply that didn't fill another field is that answer
        miss = missing(a)
        if miss:
            _set_pending(tid, user, a)
            turn.emit(intake_card(a))
            names = {"offer": "what you sell", "price": "the price", "who": "who it's for", "result": "the result they get"}
            turn.say("Nearly there. I just need " + ", ".join(names[k] for k in miss) + ". That's the only part I can't decide for you, so nothing on your page is made up.")
            return True
        return _build_turn(turn, tid, user, a)
    except Exception:
        import traceback; traceback.print_exc()
        return False

def _build_turn(turn, tid, user, a):
    from . import paused_builds as PB
    if PB.needs_confirm("funnel_build"):   # Phase 2: a funnel asked for in chat waits for Go ahead on the cost card (nothing used yet)
        row = PB.request_confirm("funnel_build", user, a, thread_id=tid); _clear_pending(tid)
        turn.emit(PB.card(row)); turn.say(row["message"]); return True
    turn.emit({"t": "plan", "how": "rules", "tools": ["Write", "Build", "Check", "Host"]})
    turn.step("v1", label="Writing your headline, 9-part VSL script and every page", tool="vsl_funnel", status="running")
    m = build(user, a, thread_id=tid)
    _clear_pending(tid)
    turn.step("v1", label="Wrote the headline, script, application, confirmation page and follow-ups", status="done")
    turn.step("v2", label="Built and hosted 5 pages on your link", tool="vsl_funnel", status="done", detail=f"/s/{m['slug']}/watch")
    qa = qa_score(m)
    turn.step("v3", label=f"Quality check: {qa['score']}/100", tool="vsl_funnel", status="done" if qa["can_publish"] else "error")
    turn.emit({"t": "card", "kind": "vsl_funnel", "funnel": state(m)})
    _say_built(turn, m, qa)
    return True

# ---------------------------------------------------------------- authenticated booking confirmation (Package 12/13) ------------------------
def _lead_for(m, token=None, email=None):
    """The funnel lead a provider signal is about: its own token when the calendar carried it back, else the newest lead with that email."""
    if token and TOK_RX.match(str(token)):
        ld = _lead(m, str(token))
        if ld: return ld
    if not email: return None
    _ensure(); r = db.q("SELECT token FROM vsl_leads WHERE slug=? AND lower(email)=lower(?) ORDER BY created DESC LIMIT 1", (m["slug"], str(email).strip()), one=True)
    return _lead(m, r["token"]) if r else None

def provider_confirmed(m, lead, *, kind, verified, provider, event_id, start, minutes=30, tz="Europe/London", readback=None, account_id, generation):
    """An AUTHENTICATED provider signal (booking_state.AUTH_SIGNALS) moves this lead's call to confirmed: a confirmed booking_state record
    is linked, CRM status, finish drafts, reminders and the Schedule pixel all follow it. Anything else raises NotConfirmed (stays pending)."""
    rec = booking_state.confirm_from_provider(kind=kind, verified=verified, provider=provider, event_id=event_id, readback=readback or {},
                                              attendee=lead.get("email") or "", start=start, minutes=minutes, tz=tz, title=f"Call with {m['copy'].get('brand') or 'us'}",
                                              account_id=account_id, generation=generation, booking_id=lead.get("booking_id"))
    _upd(lead["token"], booking_id=rec["id"], booked=1, booked_at=booking_state.local_start(rec).astimezone(sites.UK).isoformat(timespec="minutes"), status="Booked")
    lead = _lead(m, lead["token"]); truth = booking_truth(lead)
    _queue_finish(m, lead, truth); lead = _lead(m, lead["token"]); _queue_reminders(m, lead); _sync_leads_row(lead)
    db.audit(provider, "vsl_booking_confirmed", f"vsl:{m['slug']}", f"{kind}; booking {rec['id']}")
    return rec

def _calendly_account():
    from . import exec_hub as hub
    st = hub.conn_stamp("calendly")
    return (st.get("account") or "calendly"), str(st.get("gen"))

def calendly_webhook(m, raw: bytes, signature: str, now=None):
    """POST from Calendly. Verified against the member's own signing key (vault: Calendly -> webhook_signing_key) BEFORE anything is read.
    invitee.created -> confirmed; invitee.canceled -> cancelled. Unsigned / bad signature / stale timestamp -> 401, nothing changes."""
    from . import connections
    with _T(m):
        key = connections.get("calendly", "webhook_signing_key") if "calendly" in connections.CONN else None
        if not booking_state.verify_calendly_signature(raw, signature or "", key or "", now=now):
            db.audit("calendly-webhook", "webhook_signature_rejected", f"vsl:{m['slug']}", f"{len(raw or b'')} bytes; key {'set' if key else 'missing'}")
            raise HTTPException(401, "signature not verified")
        try: j = json.loads(raw or b"{}")
        except ValueError: raise HTTPException(400, "bad payload")
        pl = j.get("payload") or {}; ev = pl.get("scheduled_event") or {}
        email = pl.get("email"); tok = ((pl.get("tracking") or {}).get("utm_content") or "")
        lead = _lead_for(m, tok, email)
        if not lead: return {"ok": True, "matched": False}
        if j.get("event") == "invitee.canceled":
            if lead.get("booking_id") and booking_state.get(lead["booking_id"]):
                booking_state.cancel(lead["booking_id"], "cancelled in Calendly", by="calendly-webhook", provider_readback=True)
            _upd(lead["token"], booked=0, status="Cancelled")
            from . import reminder_ladder as RL
            RL.stop_ladder(m, _lead(m, lead["token"]), "booking cancelled", by="calendly-webhook")
            return {"ok": True, "matched": True, "state": "cancelled"}
        if j.get("event") != "invitee.created": return {"ok": True, "matched": True, "ignored": j.get("event")}
        st, en = ev.get("start_time"), ev.get("end_time")
        if not (ev.get("uri") and st): raise HTTPException(400, "no scheduled event in payload")
        try: mins = max(5, int((dt.datetime.fromisoformat(en.replace("Z", "+00:00")) - dt.datetime.fromisoformat(st.replace("Z", "+00:00"))).total_seconds() // 60)) if en else 30
        except ValueError: mins = 30
        acct, gen = _calendly_account()
        rec = provider_confirmed(m, lead, kind="webhook_signature", verified=True, provider="calendly", event_id=ev["uri"], start=st, minutes=mins,
                                 tz=pl.get("timezone") or "Europe/London", readback={"event": ev.get("uri"), "start_time": st, "end_time": en, "status": ev.get("status")},
                                 account_id=acct, generation=gen)
        return {"ok": True, "matched": True, "state": rec["state"], "booking_id": rec["id"]}

def readback_booking(slug, tok, u):
    """Owner asks: 'check the calendar for this lead'. One authenticated GET through the member's LIVE Calendly connection; only a live
    answer listing an active event for the lead's email confirms. Practice / not connected / nothing found -> stays pending, says why."""
    from . import exec_hub as hub
    m = own(slug, u); lead = _lead(m, tok)
    if not lead: raise HTTPException(404, "not found")
    hub.load_areas()
    a = hub.propose("calendly", "find_booking", {"email": lead.get("email") or ""}, u)
    res = a.get("result") or {}
    if a.get("status") != "done" or a.get("mode") != "live" or not res.get("authenticated"):
        err = a.get("error") if isinstance(a.get("error"), dict) else {}
        why = ("Not checked against a live calendar (Calendly isn't connected live), so the booking stays pending."
               if a.get("mode") != "live" else (err.get("message") or "The read-back didn't complete, so the booking stays pending."))
        return {"state": booking_truth(lead)["state"], "confirmed": False, "why": why}
    evs = res.get("events") or []
    if not evs: return {"state": booking_truth(lead)["state"], "confirmed": False, "why": "Your calendar shows no active booking for this email, so it stays pending."}
    ev = sorted(evs, key=lambda x: x.get("start_time") or "")[0]
    try: mins = max(5, int((dt.datetime.fromisoformat(ev["end_time"].replace("Z", "+00:00")) - dt.datetime.fromisoformat(ev["start_time"].replace("Z", "+00:00"))).total_seconds() // 60))
    except Exception: mins = 30
    acct, gen = _calendly_account()
    rec = provider_confirmed(m, lead, kind="api_readback", verified=True, provider="calendly", event_id=ev["uri"], start=ev["start_time"], minutes=mins,
                             readback=ev, account_id=acct, generation=gen)
    return {"state": rec["state"], "confirmed": booking_state.is_confirmed(rec), "booking_id": rec["id"]}

# ---------------------------------------------------------------- API ---------------------------------------------------------------------------
P = "/api/mbang/vslfunnel"
@router.get(P)
def api_list(u=Depends(R("mbang"))):
    out = []
    for s in sites.mine(u):
        if s.get("kind") == KIND:
            try: out.append(state(sites._meta(s["slug"]), u))
            except Exception: pass
    return {"funnels": out}
@router.post(P + "/build")
def api_build(p: dict = Body(...), u=Depends(R("mbang"))):
    a = merge_answers("VSL funnel answers\n" + "\n".join(f"{k}: {v}" for k, v in (p or {}).items() if isinstance(v, str)), prefill(u))
    if missing(a): raise HTTPException(400, "Tell me what you sell, the price, who it's for and the result first.")
    from . import paused_builds, cost_confirm, copy_gate
    copy_gate.require_ai("VSL funnel")   # before any charge or cost prompt
    try:
        m = cost_confirm.confirmed_build("funnel_build", u, a,
                                         what="Builds your VSL funnel: every page, the emails and the follow-ups.",
                                         thread_id=p.get("thread_id"))
    except paused_builds.BuildPaused as e: return JSONResponse({"paused": True, **e.row}, status_code=202)
    if p.get("demo"): m["demo"] = True; _save(m)
    return state(m)
@router.get(P + "/{slug}")
def api_state(slug: str, u=Depends(R("mbang"))): return state(own(slug, u), u)
@router.post(P + "/{slug}/settings")
def api_settings(slug: str, p: dict = Body(...), u=Depends(R("mbang"))): return settings_(slug, u, p)
@router.get(P + "/{slug}/chat-assets")
def api_assets(slug: str, u=Depends(R("mbang"))):
    from . import funnel_assets
    return JSONResponse(funnel_assets.listing(slug, u), headers={"Cache-Control": "private, no-store"})


@router.post(P + "/{slug}/chat-assets")
def api_place_asset(slug: str, p: dict = Body(...), u=Depends(R("mbang"))):
    from . import funnel_assets
    return funnel_assets.change(slug, u, p)


@router.post(P + "/{slug}/video")
async def api_video(slug: str, request: Request, which: str = "watch", name: str = "video.mp4", u=Depends(R("mbang"))):
    return await upload_video(slug, u, "confirm" if which == "confirm" else "watch", name, request.headers.get("content-type", ""), request)
@router.get(P + "/{slug}/leads")
def api_leads(slug: str, u=Depends(R("mbang"))): return {"leads": leads(slug, u), "statuses": STATUSES, "note": "Stored in your workspace. Follow-ups are drafts in your approval queue."}
@router.post(P + "/{slug}/leads/{tok}")
def api_lead(slug: str, tok: str, p: dict = Body(...), u=Depends(R("mbang"))): return set_lead(slug, tok, u, p)
@router.post(P + "/{slug}/leads/{tok}/readback")
def api_lead_readback(slug: str, tok: str, u=Depends(R("mbang"))): return readback_booking(slug, tok, u)
@router.post("/api/webhooks/vslfunnel/{slug}/calendly")
async def api_calendly_webhook(slug: str, request: Request):
    raw = await request.body()
    return calendly_webhook(load(slug), raw, request.headers.get("Calendly-Webhook-Signature", ""))
@router.get(P + "/{slug}/leads.csv")
def api_csv(slug: str, u=Depends(R("mbang"))):
    return Response(leads_csv(slug, u), media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="funnel-leads.csv"', "Cache-Control": "no-store"})
@router.post(P + "/{slug}/publish")
def api_publish(slug: str, u=Depends(R("mbang"))): return request_publish(slug, u)
@router.get(P + "/{slug}/embed")
def api_embed(slug: str, u=Depends(R("mbang"))): return embed(own(slug, u))
@router.get(P + "/{slug}/download.zip")
def api_zip(slug: str, u=Depends(R("mbang"))):
    m = own(slug, u)
    return Response(download_zip(m), media_type="application/zip", headers={"Content-Disposition": 'attachment; filename="my-funnel.zip"', "Cache-Control": "no-store"})
@router.get(P + "/{slug}/script.txt")
def api_script(slug: str, u=Depends(R("mbang"))):
    return Response(script_txt(own(slug, u)), media_type="text/plain; charset=utf-8", headers={"Content-Disposition": 'attachment; filename="vsl-script.txt"', "Cache-Control": "no-store"})
