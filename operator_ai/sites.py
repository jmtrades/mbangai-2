"""Built funnel pages (31 Oct): the chat doesn't just write the webinar funnel / VSL page, it BUILDS it.

A site is a small set of real, designed, mobile-first HTML pages (webinar: register -> confirm -> replay -> apply; VSL: watch -> apply ->
confirm) served by the app at /s/<slug>/<page> as a shareable preview. Forms post back to the app and are stored in the workspace only
(DATA_DIR/sites/<slug>/submissions.jsonl): nothing is emailed, texted or sent anywhere. Every page carries a small 'preview, not live'
footer and an 'AI-drafted' note. Copy comes from the deliverable the chat just built (one small AI pass when the workspace has AI budget,
deterministic rules otherwise) and passes the same claim scrubs as every answer: no income claims, no testimonials, no scarcity.
The slug is a random 12-char token (unguessable). The listing / submissions / zip API only ever returns sites made in the caller's own
workspace (tenant id + username for non-owners)."""
from __future__ import annotations
from . import swallowed as _sw   # audit 596beae5 item 31: swallowed exceptions on outbound paths are logged
from . import member_context   # P9 #13: the one member-context contract
import datetime as dt, html, io, json, os, re, secrets, threading, time, zipfile
from zoneinfo import ZoneInfo
from pathlib import Path
from fastapi import APIRouter, Body, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from . import auth, config, llm, tenancy

router = APIRouter()
R = auth.require
_LOCK = threading.Lock()
SLUG_RX = re.compile(r"^[a-z0-9]{12}$")
PAGES = {"webinar": ["register", "confirm", "replay", "apply"], "vsl": ["watch", "apply", "confirm"]}
LABEL = {"optin": "Opt-in page", "register": "Registration", "confirm": "Thank-you / confirmation", "replay": "Replay", "apply": "Application", "watch": "VSL page", "order": "Order page", "app": "Tool", "thanks": "Thank-you"}
MAX_SUBS = 5000

def root() -> Path:
    d = Path(config.DATA_DIR) / "sites"; d.mkdir(parents=True, exist_ok=True); return d
def _tid(): return (tenancy.current() or {}).get("id") or "main"

_PUB_SLUG = re.compile(r"^/s/([a-z0-9]{12})(?:/|$)")
_PUB_KIT = re.compile(r"^/p/k([a-z0-9]{12})(?:/|$)")
def tenant_for_public_path(path):
    """Workspace that owns a public /s/<slug> or /p/k<slug> URL. Used to bind that workspace for signed-out visitors
    (page render is file-based; registrations and room state live in the workspace DB)."""
    m = _PUB_SLUG.match(path or "") or _PUB_KIT.match(path or "")
    if not m: return None
    slug = m.group(1)
    f = root() / slug / "site.json"
    if not f.exists(): return None   # no such site (a mistyped or stale link) is normal, not an error to log
    try:
        meta = json.loads(f.read_text())
    except (OSError, ValueError):
        _sw.note("sites.tenant_for_public_path.site_json"); return None
    tid = meta.get("tenant")
    if not tid or tid == "main": return None
    try: return tenancy.get(tid)
    except Exception: _sw.note("sites.tenant_for_public_path.tenant"); return None

def _dir(slug):
    if not SLUG_RX.match(slug or ""): raise HTTPException(404, "not found")
    d = root() / slug
    if not (d / "site.json").is_file(): raise HTTPException(404, "not found")
    return d
def _save_site(path, m):
    """sweep t981u: site.json is written to a temp file beside it and swapped in, so a crash, a full disk or a redeploy in the middle of
    a save leaves the previous good file, never half of one (a half-written file made the published page answer 500 for visitors)."""
    path = Path(path); tmp = path.with_name(f"site.json.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        tmp.write_text(json.dumps(m)); os.replace(tmp, path)
    finally:
        try:
            if tmp.exists(): tmp.unlink()
        except OSError: _sw.note("sites.save_site.cleanup")
def _meta(slug):
    try: return _tid_int(_recover(json.loads((_dir(slug) / "site.json").read_text())))
    except (OSError, ValueError): raise HTTPException(404, "not found")


def _tid_int(m):
    """t984u live: a build started from a Go ahead card (paused_builds keeps thread_id as TEXT) saved thread_id "926", so every
    'this chat's page' lookup (== the chat's int id) missed it: 'publish my landing page' offered another chat's '5-Day Challenge'."""
    t = m.get("thread_id") if isinstance(m, dict) else None
    if isinstance(t, str) and t.strip().isdigit(): m["thread_id"] = int(t.strip())
    return m   # unreadable file: a plain not-found page, never a stack trace

# Fix prompt v2 P0: before this fix "unpublish" archived the site, which hid it from its own owner (list + preview 404) and kept a stale
# `published` flag, so "restore" put it straight back on the public web. These three were taken offline that way on production; they
# come back as unpublished drafts the owner can see and preview. Idempotent (marked recovered_v2); visitors still get 404.
RECOVER_UNPUBLISHED = {"78de02c28b76", "627a96da4d1c", "9883d2f8f4e8"}

def _recover(m):
    if m and m.get("slug") in RECOVER_UNPUBLISHED and m.get("archived") and not m.get("recovered_v2"):
        m.update(archived=False, archived_at=None, published=None, unpublished_at=m.get("archived_at") or time.time(), recovered_v2=True)
        try:
            with _LOCK: _save_site(_dir(m["slug"]) / "site.json", m)
        except OSError: _sw.note("sites._recover")
    return m

# ---------------- copy ----------------
def page_words(s):
    """Strip brief metadata before turning generated text into page copy."""
    s = re.sub(r"(?im)(^|(?<=[.!?])\s+)(?:[-*]\s*)?(?:traffic source|channel|internal notes?|notes?|goal|business name|brand|company):[^\n.!?]*(?:[.!?]|$)", " ", s)
    s = re.sub(r"(?im)(^|(?<=[.!?])\s+)(?:offer|headline|benefits?)\s*:\s*", r"\1", s)
    s = re.sub(r"(?<!\.)\.[ \t]*[.,](?!\.)", ".", s)
    return re.sub(r"\b(get|build|create|find|offer|have|learn|develop|gain|with) (A|An|The|More|Better|Clear|Your)\b",
                  lambda m: m[1] + " " + m[2].lower(), s)


def _clean(s, n=220):
    from .agent import safe
    from . import mbang
    s = re.sub(r"\[S\d+\]|\*\*|__|`|#+\s*", "", str(s or ""))
    from . import source_net
    from .member_face import ready_copy
    s = ready_copy(page_words(s))
    tok = source_net.COPY.set(True)
    try: s = mbang._de_before_after(safe(s)) if hasattr(mbang, "_de_before_after") else safe(s)
    finally: source_net.COPY.reset(tok)
    return re.sub(r"\s+", " ", s).strip(" -–—:")[:n]

_INTERNAL_LINE = re.compile(r"(?:\[(?:[SE])?\d+\]|\b(?:internal (?:note|only)|sops?|rubric|source:|cited (?:in|from)|"
                            r"transcript|lesson \d+|call recording|fill (?:the|this) gap|placeholder|insert here)\b)", re.I)
def _paid_webinar(prof, lock, *texts):
    for source in (prof or {}, lock or {}):
        if any(str(source.get(k)).lower() in ("true", "yes", "1", "paid")
               for k in ("paid_event", "paid_webinar", "is_paid", "paid")):
            return True
        for key in ("ticket_price", "webinar_price", "event_price", "registration_fee"):
            amount = re.search(r"\d+(?:\.\d+)?", str(source.get(key, "")))
            if amount and float(amount[0]) > 0:
                return True
    price = r"(?:[£$€]\s*[1-9]\d*|[1-9]\d*\s*(?:GBP|USD|EUR|pounds?|dollars?|euros?))"
    event = r"(?:webinar|event|workshop|tickets?|admission|registration|entry|attendance|seats?)"
    return any(re.search(rf"\bpaid[- ]+{event}\b|{price}\s+(?:per |a |for (?:a |the )?)?{event}\b|"
                         rf"\b{event}(?: price| fee)?\s*(?:is|at|costs?|for|:|=)?\s*{price}", t or "", re.I)
               for t in texts)


def _rules_copy(kind, md, prof, lock, title):
    lines = [l.strip() for l in (md or "").splitlines() if not re.search(r"(?i)\bbuilt by MBang AI(?![a-z0-9])", l)]
    h1 = next((re.sub(r"^#+\s*", "", l) for l in lines if l.startswith("# ")), "") or title
    bullets = [re.sub(r"^(?:[-*]|\d+[.)])\s+", "", l) for l in lines if re.match(r"^(?:[-*]|\d+[.)])\s+\S", l)]
    bullets = [b for b in bullets if 18 <= len(b) <= 160 and not _INTERNAL_LINE.search(b)][:12]   # build1: no coaching-internal lines on a buyer page
    offer = (lock or {}).get("offer") or prof.get("offer") or "our team"; named = offer.strip().lower() != "our team"   # nothing saved: the page never says "the programme"
    mech = (lock or {}).get("mechanism") or prof.get("mechanism") or ""
    niche = prof.get("niche") or __import__("operator_ai.business_fit", fromlist=["x"]).audience(prof, default="business owners")
    # master I-2: the generic "a predictable way to win clients" made the copy gate hold the whole register/confirm page ("check back soon").
    # Without a saved result, use the build's own promise (the first plain line under the title), else a neutral phrase.
    para = next((l for l in lines if l and not l.startswith("#") and not re.match(r"^(?:[-*]|\d+[.)])\s", l) and 10 <= len(l) <= 140), "")
    para = re.sub(r"^(?:promise|hook|result)\s*:\s*", "", para, flags=re.I).rstrip(".")
    if re.fullmatch(r"(?:book a call|request a time|apply now|register now|save my seat)", para, re.I):
        para = ""
    result = prof.get("result") or (para[:1].lower() + para[1:] if para and not _INTERNAL_LINE.search(para) else "") or "the result they're after"
    result = re.sub(r"^(?:to|and|or)\s+", "", str(result).strip(), flags=re.I).rstrip(".") or "the result they're after"   # E-01: "want to and build"
    head = h1 if len(h1) > 20 and not re.search(r"webinar|funnel|vsl|script|deck|package", h1, re.I) else f"How {niche} get {result} without guessing"
    learn = bullets[:3] or [f"The one shift that makes {niche} stop guessing", f"The {mech or 'step-by-step'} plan, start to finish", "The first move to make this week"]
    return {"brand": offer, "eyebrow": ("Live training" if kind == "webinar" else "Watch the short video") + f" for {niche}",
            "headline": head, "highlight": "", "sub": (f"{offer[:1].upper() + offer[1:]} shows {niche} exactly how to get {result}, step by step." if named else f"See exactly how {niche} get {result}, step by step.") + (f" Built around {mech}." if mech else ""),
            "bullets": learn, "for_who": [f"{niche.capitalize()} who want {result}", "You've tried posting and hoping, and want a plan", "You'll act on a clear plan this month"],
            "cta": ("Save my seat" if _paid_webinar(prof, lock, md, title) else "Save my free seat") if kind == "webinar" else "Book a call", "steps": ["Watch for the reminder before it starts", "Block the time in your calendar", "Bring one question about your business"],
            "replay_head": "The replay", "replay_sub": "Check here for session updates.", "apply_head": f"Apply to work with {offer if named else 'us'}",
            "apply_sub": "A few short questions so the call is useful. If it isn't a fit, we'll say so.",
            "questions": ["What does your business do, and who for?", "Where are you now, and where do you want to be in 90 days?", "What's the biggest thing in the way right now?", "Why now?"],
            "faq": [{"q": "Who is it for?", "a": f"{niche.capitalize()} who want {result}."},
                    {"q": "How do I register?", "a": "Fill in the registration form on this page."}],
            "how": [f"Watch the short {'training' if kind == 'webinar' else 'video'}", "Apply for a call", "Get a plan for your business"],
            "optin_head": f"For {niche}: the step-by-step plan to get {result}", "optin_sub": "Pop your details in and the video opens straight away.", "optin_cta": "Get access"}

COPY_SYS = ("You turn a finished marketing document into the on-page copy for a built {what}. Return JSON only with keys: brand (offer/programme name), "
            "eyebrow (<=7 words), headline (<=14 words, specific, no hype), highlight (one word from the headline to emphasise), sub (<=30 words), "
            "bullets (3 or 4 'what you'll learn/get' lines, <=16 words each), for_who (3 lines), cta (2-5 words), steps (3 'what happens next' lines for the "
            "thank-you page), replay_head, replay_sub, apply_head, apply_sub, questions (4 application questions), faq (3 objects {{q,a}}), how (3 short steps), optin_head (<=12 words, the free thing they get on the opt-in page), optin_sub (<=24 words), optin_cta (2-5 words). "
            "Rules: use the document's own names and wording; never invent results, income figures, testimonials, guarantees, dates or scarcity; "
            "never invent offer features or terms the document doesn't state (no 'lifetime access', bonuses, refunds, Zoom/app names, extra modules); "
            "keep the audience as wide as the document's (don't narrow 'expats in Spain' to the one town the business is based in); "
            "no names of real people; UK spelling; plain words.")
def _ask_brand(ask):
    """'build me a VSL funnel for Acme Fitness' -> 'Acme Fitness' (a capitalised name after for/called/named)."""
    m = re.search(r"\b(?:for|called|named)\s+(?:my\s+|our\s+)?(?:(?:new\s+)?(?:client|customer),?\s+)?((?:[A-Z][\w&'’.-]*\s?){1,4})", ask or "")
    if not m: return ""
    b = re.sub(r"\s+(?:VSL|Webinar|Funnel|Page)s?$", "", m.group(1).strip()).strip(" .'’")
    return b if 2 < len(b) <= 40 and b.lower() not in ("my", "the", "a") and not descriptor(b) else ""

# v5 P1-6: "a webinar for B2B coaching" put "B2B" on the page as the brand. A market label or an audience word is never a business name.
_LABELS = re.compile(r"(?:b2b|b2c|d2c|dtc|ai|a\.i\.|saas|smb|smes?|ugc|seo|ppc|crm|vsl|roi|kpi|cta|uk|us|usa|eu|online|local|small|busy|new|free|live|high[- ]ticket|e-?commerce|business(?:es)?|coach(?:es|ing)?|consult(?:ants?|ing)|agenc(?:y|ies)|"
                     r"founders?|owners?|entrepreneurs?|freelancers?|creators?|trainers?|therapists?|dads?|mums?|moms?|parents?|women|men|people|clients?|customers?|leads?|sales|marketing|training|services?|and|&|for|the|a|an|my|our)", re.I)
_MARKET = re.compile(r"b2b|b2c|d2c|dtc|ai|a\.i|saas|smb|smes?|ugc|seo|ppc|crm|vsl|roi|kpi|cta", re.I)
def descriptor(name, strict=False):
    """True when a 'brand' is only market labels and audience words ('B2B', 'AI', 'B2B Coaches'). strict: only a bare market label, for
    a page already saved, where a real business may be called 'Online Business Coaching'."""
    w = [x.strip(".'\u2019-") or "a" for x in re.findall(r"[A-Za-z0-9&.'\u2019-]+", str(name or ""))]
    return bool(w) and all((_MARKET if strict else _LABELS).fullmatch(x) for x in w)

def _display_brand(brand):
    """Normalize the legacy register-page placeholder on new and stored pages."""
    return "Your business" if brand == "Your programme" else brand


def page_copy(kind, c):
    """The copy a visitor sees (v5 P1-6). Pages saved before this fix are healed as they are drawn: every question shown has an answer, and a market label is not shown as the brand."""
    c = dict(c or {}); rows = [x for x in c.get("faq") or [] if isinstance(x, dict) and str(x.get("q") or "").strip() and str(x.get("a") or "").strip()]
    if c.get("faq") and len(rows) < len(c["faq"]) and kind == "webinar":
        std = _rules_copy("webinar", "", {}, {}, "")["faq"][:2]; have = {x["q"].strip().casefold() for x in rows}
        rows += [x for x in std if x["q"].casefold() not in have][:max(0, 2 - len(rows))]
    c["faq"] = rows
    if c.get("brand"): c["brand"] = _display_brand(c["brand"])
    if c.get("brand") and descriptor(c["brand"], strict=True):
        c["brand"] = next((n for n in (_signup_name(), _tenant_name()) if n and not descriptor(n)), "Your business")
    return c

def _asked_cta(instruction):
    """The button text a member spelled out: 'change the button to Book my calm consult', 'CTA: "Apply now"'."""
    m = re.search(r"\b(?:button|cta|call to action)(?:\s+text)?\s*(?:to|say|says|read|reads|:|=|as)\s*[\"“‘']?([^\"”’'.,;!\n]{2,40}?)[\"”’']?\s*(?:$|[.,;!\n]|\band\b)", instruction or "", re.I)
    t = _clean(m.group(1), 40).strip() if m else ""
    return t[:1].upper() + t[1:] if 1 <= len(t.split()) <= 6 else ""

def _landing_brief(ask, prof, lock):
    """Buyer-facing fallback for site_ask forms. A form label or CTA is never a promise."""
    from . import funnel_studio
    who = _clean(prof.get("avatar") or prof.get("niche") or prof.get("ideal_client"), 70)
    offer = _clean(lock.get("offer") or prof.get("offer"), 82)
    result = _clean(prof.get("result"), 110).rstrip(".")
    if re.fullmatch(r"(?:book|request|schedule|apply for) (?:a|your|the) (?:free )?(?:call|consultation|time)", result, re.I):
        result = ""
    name = _clean(lock.get("brand") or prof.get("business_name") or prof.get("brand"), 60)
    intent = funnel_studio.profile(ask, {"brand": name, "headline": offer, "sub": result})
    audience = f"For {who}" if who else ""
    label = offer or name
    headline = label[:1].upper() + label[1:]
    if intent == "appointments":
        subject = "appointments" if re.search(r"appointments?|patients?|clinics?", ask, re.I) else "sales calls"
        label = label or "Appointment setting"
        headline = headline or f"Where do your enquiries go before they become {subject}?"
        intro = "Follow an enquiry from the first reply to a place in the calendar. See where people stop responding and which follow-up to try first."
        bullets = ["The gap between an enquiry and the first reply", "A clear way to tell which enquiries are a fit", "A next step for the people who stop replying"]
        steps = ["Count last month’s enquiries and bookings.", "Walk through one conversation that went quiet.", "Choose one change and compare the next group’s booking rate."]
        audience_fit = ["You already receive enquiries.", "People ask about availability, then disappear.", "You want to measure bookings separately from attendance."]
        question = "What figures should I bring?"
        answer = "Two totals from the same month are enough to start. Count new enquiries and the bookings that came from them. Leave names and private records out."
        closing = "Talk through your booking numbers."
    else:
        training = intent in ("learning", "practice")
        label = label or ("Training" if training else "Consultation")
        priced = label[:1] in "$£€"; the_offer = f"the {label}" if priced else label   # "Is the £95 injury assessment right for you?"
        headline = headline or (f"{label} for {who}" if who else "What would you like to work on?")
        intro = ("Bring one skill you want to practise and an example of where you get stuck. We’ll talk through how to begin."
                 if training else "Tell us what is taking up your time, what you’ve tried and where you need help. We’ll work out whether this is a fit.")
        bullets = (["Your goal for the first session", "The part you can already do independently", "What to practise next and how to check your progress"]
                   if training else [f"What {the_offer} covers" if priced else f"The scope of {label}", "What you can handle yourself", "Questions to settle before committing"])
        steps = ["Describe one specific goal.", "Share the biggest obstacle you’ve run into.", "Decide together whether to go ahead."]
        audience_fit = [audience or "You have a specific goal in mind.", "You want to understand what’s involved.", "You’re weighing up your next step."]
        question = "What should I bring?"
        answer = "One example of the problem you want to solve is enough. Leave out personal or confidential details."
        closing = f"Is {the_offer} right for you?"
    if result:
        intro = f"Your goal is to {result[3:]}. " + intro if result.lower().startswith("to ") else f"Your goal — {result}. " + intro
    from . import offer_scope
    theirs = {}
    if (offer_scope.CURRENT.get() or {}).get("business_name"):   # v5 P0-4: a client's page speaks to the client's customers, not to business owners
        theirs = {"questions": ["What would you like help with?", "How long has it been going on?", "What have you tried so far?", "When would suit you best?"],
                  "steps": ["Watch for the reminder before your appointment", "Block the time in your calendar", "Bring any questions you have"], "optin_cta": "Continue"}
    return {**theirs,
        "brand": name or label, "eyebrow": audience or "An introductory call",
        "headline": headline, "sub": intro, "bullets": bullets, "how": steps, "for_who": audience_fit,
        "apply_head": closing, "apply_sub": "Tell us what you’d like to discuss. Leave out private customer details.",
        "optin_head": headline, "optin_sub": "Enter your details to continue.",
        "faq": [{"q": question, "a": answer}, {"q": "How do I get started?", "a": "Use the button to open the short form and tell us what you want to discuss."}],
    }


def copy_for(kind, md, prof, lock, title, ask="", instruction="", current=None, mode=""):
    from . import freeform_page
    plan = {}
    landing = kind=="vsl" and not current and not _wants_video(ask,title,md)
    rb = _rules_copy(kind, md, prof, lock, title)
    if kind == "vsl" and re.search(r"(?m)^## Call to action\n(?:Book a call|Request a time)\s*$", md or ""):
        rb.update(_landing_brief(ask or "", prof or {}, lock or {}))
    base = dict(rb)
    used_ai = False
    if not llm.budget_zero() and (llm.available() or llm._proxied()):
        try:
            j, _ = llm.chat(COPY_SYS.format(what="webinar funnel (registration, thank-you, replay and application pages)" if kind == "webinar" else "landing page with application" if landing else "VSL page with application") + (freeform_page.PROMPT if landing else ""),
                            (f"MEMBER INSTRUCTIONS (apply these to the copy, within the rules): {instruction}\n" if instruction else "") +
                            (f"CURRENT PAGE COPY (revise it; keep what the instructions don't touch): {json.dumps(current)[:4000]}\n" if current else "") +
                            ("MODE: write fully custom copy from scratch for this business and these instructions; the document is background.\n" if mode == "scratch" else
                             "MODE: follow the method in the document closely (its structure, names and order).\n" if mode == "method" else "") +
                            (f"LOCKED NAMES: {json.dumps(lock)}\n" if lock else "") + f"PROFILE: {json.dumps({k: prof.get(k) for k in ('business_name','offer','niche','mechanism','result','avatar') if prof.get(k)})}\n\nDOCUMENT:\n" + (md or "")[:9000],
                            json_mode=True, max_tokens=1100, temperature=0.4)
            if isinstance(j, dict):
                if landing:
                    plan = freeform_page.hint(j.get("composition_plan"))
                for k, v in j.items():
                    if k not in base or not v:
                        continue
                    if isinstance(base[k], list):
                        if not isinstance(v, list):
                            continue
                        if k == "faq":
                            v = [row for row in v if isinstance(row,dict) and
                                 all(isinstance(row.get(field),str) and row[field].strip() for field in ("q","a"))]
                        else:
                            v = [item for item in v if isinstance(item,str) and item.strip()]
                    elif not isinstance(v,str) or not v.strip():
                        continue
                    if v:
                        base[k] = v
                        used_ai = True
        except Exception: _sw.note("sites.copy_for")
    out = {}
    for k, v in base.items():
        if isinstance(v, list):
            if k == "faq": out[k] = [{"q": _clean(x.get("q"), 120), "a": _clean(x.get("a"), 300)} for x in v if isinstance(x, dict) and _clean(x.get("q"), 120) and _clean(x.get("a"), 300)][:4]   # v5 P1-6: a question with no answer never reaches a page
            else: out[k] = [c for c in (_clean(x, 160) for x in v) if c][:5]
        else: out[k] = _clean(v, 240)
    if not out.get("faq"): out["faq"] = [dict(x) for x in rb.get("faq") or []]
    for k, v in rb.items():   # anything the scrub emptied falls back to the rules copy
        if isinstance(v, str) and not out.get(k): out[k] = _clean(v, 240)
    def _generic(b):   # "Webinar plan & script", "VSL Landing Page Map": a document label, not a name; "The Done-For-You Webinar System" is a real name
        rest = re.sub(r"\b(?:the|a|an|your|my|full|webinar|plan|script|funnel|vsl|video|sales|letter|package|landing|page|map|deck|outline|and|for|of|programme|program)\b|[&+:|–—-]", " ", b or "", flags=re.I)
        return len(rest.split()) < 2
    if not out.get("brand") or _generic(out["brand"]) or len(out["brand"]) > 48 or descriptor(out["brand"]):
        t0 = re.split(r"[:|–—]| (?:That|Which|Who|To|For|So) ", title or "")[0].strip()
        out["brand"] = ("" if _generic(t0) or len(t0) > 48 or descriptor(t0) else _clean(t0, 60)) or _clean(str(prof.get("business_name") or prof.get("brand") or ""), 60) \
        or next((_clean(str(prof.get(k)), 48) for k in ("offer", "mechanism") if prof.get(k) and len(str(prof.get(k))) <= 48 and not descriptor(prof.get(k))), "") or _ask_brand(ask) or _signup_name() or _tenant_name() or "Your programme"
        out["brand"] = _display_brand(out["brand"])
    try:   # fix3 #3: a member's own pages carry their business name, not an offer phrase the AI picked ("Free Whitening Consult")
        from . import tenancy
        bn = _clean(str(prof.get("business_name") or ""), 60)
        if bn and tenancy.is_client() and not re.search(r"\bfor (?:a|an|my client|this client)\b", ask or "", re.I): out["brand"] = bn
    except Exception: _sw.note("sites.copy_for")
    if member_context.FOR_CLIENT.get() and prof.get("business_name"):
        out["brand"] = _clean(str(prof["business_name"]), 60)
    elif (lock or {}).get("brand") and not descriptor(lock["brand"], strict=True): out["brand"] = _clean(str(lock["brand"]), 60) or out["brand"]   # domains-v1: a named brand always wins over guesses
    out["brand"] = out["brand"][:1].upper() + out["brand"][1:]
    member = member_money(prof, lock, (ask or "") + "\n" + (instruction or ""))   # Package 27/55: the member's own price / terms / refund / qualifier sentences stay; AI money goes
    _apply_money(out, rb, member)
    if kind == "vsl" and re.search(r"regist|seat|spot", out.get("cta", ""), re.I): out["cta"] = "Apply for a call"
    if kind == "webinar" and not re.search(r"seat|regist|save|join|reserve|spot|attend", out.get("cta", ""), re.I): out["cta"] = rb["cta"]
    want_cta = _asked_cta(instruction)   # fix3 #3: "change the button to Book my calm consult" was overwritten by the webinar seat rule above
    if want_cta and not _money.search(want_cta): out["cta"] = want_cta
    for k in ("bullets", "for_who", "steps", "questions", "how"):   # a thin list refills from the rules copy, through the same money policy (never a raw money line back in)
        if len(out.get(k) or []) < 2: out[k] = _money_list([_clean(x, 160) for x in rb[k]], member) or [_clean(x, 160) for x in _rules_copy(kind, "", prof, lock, title)[k]]
    _niche = _clean(str(prof.get("niche") or ""), 60)
    for k, fb in (("headline", (f"Live training for {_niche}" if _niche else "Live training") if kind == "webinar" else (f"A clear plan for {_niche}" if _niche else "A clear plan, step by step")),
                  ("eyebrow", "Live training" if kind == "webinar" else "Watch the short video"), ("sub", "")):
        if not (out.get(k) or "").strip() or "[" in (out.get(k) or ""):   # fix5: a scrubbed headline left the published page with an empty <h1>
            out[k] = fb or out.get(k) or ""
    _apply_money(out, rb, member)   # every fallback above went through the same policy; this is the belt to those braces
    from .voice_style import fix_holes   # addendum c87a9f85 E-01: no "to and" / repeated outcome phrase on a hosted page
    for k, v in list(out.items()):
        if isinstance(v, str): out[k] = fix_holes(v)
        elif isinstance(v, list): out[k] = [fix_holes(x) if isinstance(x, str) else ({kk: fix_holes(vv) for kk, vv in x.items()} if isinstance(x, dict) else x) for x in v]
    brief = " ".join([md or "", title or "", ask or "", instruction or "", json.dumps(lock or {}), json.dumps({k: v for k, v in (prof or {}).items() if isinstance(v, (str, int, float))})])
    if current: brief += " " + json.dumps(current)
    copy_check(out, rb, brief)
    _programme_steps(out, prof, lock)
    _outcome_bullets(out, prof, lock, brief)
    _apply_money(out, rb, member)   # anything the copy check refilled goes through the same money policy
    if plan:
        out["composition_plan"] = plan
    if kind == "webinar" and (_paid_webinar(prof, lock, md, title, ask, instruction) or (current or {}).get("paid_event")):
        out["paid_event"] = True
        if not want_cta or re.search(r"\bfree\b", out["cta"], re.I):
            out["cta"] = "Save my seat"
    return out, used_ai

# ---------------- copy check (t936u) ----------------
# A built page said "A simple, way to get fit" (the scrub removed "proven" and left the comma) and "No. We design the plan using what you
# have access to at home or at a local gym" / "Create simple nutrition plans" (offer features the member never stated). The check below
# runs on every built page: an empty-modifier phrase is repaired, and a line that states a feature, term or figure that is not in the
# brief (the member's ask, profile, locked names, instructions or the current copy) is dropped or replaced by the rules copy.
_EMPTY_MOD = re.compile(r"\b([A-Za-z][\w-]*),\s+(way|plan|system|method|approach|process|path|programme|program|routine|guide|option|solution|start|step|framework|place|team)\b")
_HOLE = re.compile(r"\b(?:a|an|the|your|our|and|or|with|for|to)\s+([,.;:!?])|,\s*[,.]|\s+([,.;:!?])")
CLAIM_TERMS = re.compile(r"\b(?:equipment|at home|home workouts?|gym|nutrition|meal plans?|diet|macros?|app|zoom|whatsapp|telegram|slack|facebook group|community|"
                         r"lifetime|guarantee\w*|money[- ]back|refund\w*|bonus(?:es)?|certif\w+|qualified|accredit\w+|years? of experience|award\w*|"
                         r"one[- ]to[- ]one|1[:-]1|1[- ]on[- ]1|weekly|daily|each week|every week|each day|every day|check[- ]?ins?|support|accountability|feedback|personali[sz]ed|coaching calls?|24/7|cancel any ?time|no contract|testimonials?|"
                         r"\d+\s?%|\d+\s?(?:days?|weeks?|months?|sessions?|calls?|modules?|workouts?|clients?|members?|people|kg|lbs?|pounds))\b", re.I)


def _programme_steps(out, prof, lock):
    """t936u: 'Book a call' was on the page six times, including as How-it-works step 1. The steps now describe the programme; the
    call-to-action stays on the buttons only."""
    cta = (out.get("cta") or "").strip().lower()
    offer = str((lock or {}).get("offer") or (prof or {}).get("offer") or "").strip()
    def is_cta(x):
        t = str(x or "").strip().lower().rstrip(".")
        return bool(t) and (t == cta or t.startswith(("book a call", "book your call", "book a free call", "apply for a call", "request a call")))
    how = [x for x in (out.get("how") or []) if not is_cta(x)]
    first = "Tell us where you are now and what you want to change"
    rest = [f"We plan your {offer} around your week" if offer else "We plan it around your week", f"You start {offer} with a clear plan" if offer else "You start with a clear plan"]
    if len(how) < 3: how = [first] + [x for x in how if x != first] + [r for r in rest if r not in how]
    out["how"] = [tidy_holes(x) for x in how[:3]]


def _outcome_bullets(out, prof, lock, brief):
    """t936u: 'What you'll get' repeated the How-it-works steps. Tiles that restate a step are replaced by outcomes and deliverables built
    only from the member's own details (offer, audience, result); nothing else is claimed."""
    toks = lambda x: set(re.findall(r"[a-z0-9]+", str(x).lower()))
    steps = [str(x) for x in (out.get("how") or []) + (out.get("steps") or [])]
    def dupe(b):
        tb = toks(b); fw = " ".join(re.findall(r"[a-z0-9]+", str(b).lower())[:4])
        for st in steps:
            ts = toks(st)
            if tb and ts and len(tb & ts) / min(len(tb), len(ts)) >= 0.6: return True
            if fw and fw == " ".join(re.findall(r"[a-z0-9]+", st.lower())[:4]): return True
        return False
    keep = [b for b in (out.get("bullets") or []) if not dupe(b)]
    if len(keep) >= 3: out["bullets"] = keep[:4]; return
    offer = str((lock or {}).get("offer") or (prof or {}).get("offer") or "").strip()
    who = str((prof or {}).get("avatar") or (prof or {}).get("niche") or "").strip()
    result = re.sub(r"^(?:to|and|or)\s+", "", str((prof or {}).get("result") or "").strip().rstrip("."), flags=re.I)
    cand = []
    if offer: cand.append(f"A {offer}" + (f" made for {who}" if who else "") if not re.match(r"(?i)^(?:a|an|the|my|our)\b", offer) else f"{offer[:1].upper() + offer[1:]}" + (f", made for {who}" if who else ""))
    if result and len(result) <= 90: cand.append(f"Progress towards {result}")
    cand += ["A call to talk it through and see if it's a fit", "Straight answers on whether it's right for you", "Know exactly what your next step is"]
    for c0 in cand:
        if len(keep) >= 3: break
        if dupe(c0) or unstated(c0, brief) or _money.search(c0): continue
        keep.append(c0)
    if len(keep) >= 2: out["bullets"] = keep[:4]


def tidy_holes(s):
    """'A simple, way' -> 'A simple way'; 'the .' / ' ,' leftovers from a removed word are closed up."""
    if not isinstance(s, str) or not s: return s
    s = _EMPTY_MOD.sub(lambda m: f"{m.group(1)} {m.group(2)}" if m.group(1).lower() not in ("and", "or") else m.group(0), s)
    s = re.sub(r"\b(?:a|an|the|your|our)\s+([,.;:!?])", r"\1", s)
    s = re.sub(r",\s*([,.;:!?])", r"\1", s)
    s = re.sub(r"\s+([,.;:!?])", r"\1", s)
    return re.sub(r"\s{2,}", " ", s).strip()


def unstated(line, brief):
    """Claim terms in a line of page copy that the brief never states (empty list = fine)."""
    low = (brief or "").lower()
    out = []
    for m in CLAIM_TERMS.finditer(str(line or "")):
        t = m.group(0).lower()
        stem = re.sub(r"(?:es|s)$", "", t)
        if t in low or stem in low: continue
        if re.fullmatch(r"\d+\s?\w*", t) and re.match(r"\d+", t).group(0) in re.findall(r"\d+", low): continue
        out.append(m.group(0))
    return out


def copy_check(out, rb, brief):
    """In place: repair empty-modifier phrases, then drop / replace lines with claims not in the brief. Returns the problems found."""
    found = []
    def ok(x):
        bad = unstated(x, brief)
        if bad: found.append((x[:80], bad))
        return not bad
    for k, v in list(out.items()):
        if isinstance(v, str):
            v = tidy_holes(v); out[k] = v
            if k in ("brand", "accent", "when_label") or ok(v): continue
            fb = tidy_holes(rb.get(k)) if isinstance(rb.get(k), str) else ""
            out[k] = fb if fb and not unstated(fb, brief) else ("" if k in ("highlight", "sub", "replay_sub", "apply_sub", "optin_sub") else fb)
        elif isinstance(v, list):
            if k == "faq":
                out[k] = [{"q": tidy_holes(x.get("q")), "a": tidy_holes(x.get("a"))} for x in v if isinstance(x, dict) and ok(f"{x.get('q', '')} {x.get('a', '')}")]
                if len(out[k]) < 2: out[k] = [x for x in (rb.get("faq") or []) if isinstance(x, dict) and not unstated(f"{x.get('q', '')} {x.get('a', '')}", brief)][:3]
            else:
                keep = [tidy_holes(x) for x in v if isinstance(x, str) and ok(x)]
                if len(keep) < 2 and isinstance(rb.get(k), list): keep += [x for x in rb[k] if isinstance(x, str) and x not in keep and not unstated(x, brief) and not _money.search(x)][:3 - len(keep)]
                out[k] = keep
    return found

# ---------------- money on a page (Package 27/55) ----------------
# Pages used to drop EVERY sentence that carried a money figure (`_nomoney`). That deleted required price, budget, refund and
# qualifier sentences the member had written ("Refunds within 14 days unless you attended the first session, which costs £500").
# Policy now, per sentence:
#   * member-supplied money stays as written: a field the member filled (profile price / offer / deliverables / proof, a locked value,
#     their own instruction text) or an explicit keep_money flag on the lock or profile;
#   * an AI-written sentence that carries a condition, negation or refund/qualifier term is KEPT with the figure redacted to "[price]"
#     (the condition is the meaning; the number belongs on the call);
#   * any other AI-written money sentence (a bare price or an income figure aimed at the prospect) is dropped.
# Preview pages stay noindex regardless; nothing here publishes.
_money = re.compile(r"[£$€]\s?\d[\d,]*(?:\.\d+)?(?:\s?[kKmM])?\b|\b\d[\d,]*(?:\.\d+)?\s?[kK]\b|\b\d[\d,]*(?:\.\d+)?\s?(?:pounds|dollars|euros|quid)\b")
_MONEY_COND = re.compile(r"\b(?:unless|only\s+(?:if|when|for|after|once)|if|when|whenever|until|once|never|not|no|without|except|excluding|refund\w*|"
                         r"non[- ]?refundable|deposit|cancel\w*|minimum|maximum|terms|conditions?|eligib\w+|qualif\w+|provided|before|after)\b|n[’']t\b", re.I)
PRICE_PH = "[price]"
def _amounts(text):
    """Money figures in `text` as plain integers: '£3,000' -> 3000, '$10k' -> 10000, '1.5k' -> 1500."""
    out = set()
    for m in _money.finditer(str(text or "")):
        raw = m.group(0); num = re.search(r"\d[\d,]*(?:\.\d+)?", raw)
        if not num: continue
        try: v = float(num.group(0).replace(",", ""))
        except ValueError: _sw.note("sites._amounts"); continue
        tail = raw[num.end():].strip().lower()
        if tail.startswith("k"): v *= 1000
        elif tail.startswith("m"): v *= 1_000_000
        out.add(int(round(v)))
    return out
def _msent_norm(s): return re.sub(r"[^a-z0-9£$€]+", " ", str(s or "").lower()).strip()
def member_money(prof, lock, instruction=""):
    """What the member wrote themselves: {keep: keep_money flag, amounts: the money figures they stated, sentences: their own money sentences (normalised)}."""
    prof = prof or {}; lock = lock or {}
    keep = bool(lock.get("keep_money") or prof.get("keep_money"))
    amounts, sents = set(), set()
    pr = prof.get("price")
    if pr not in (None, "", 0):
        try: amounts.add(int(round(float(str(pr).replace(",", "").replace("$", "").replace("£", "").replace("€", "")))))
        except ValueError: amounts |= _amounts(pr)
    srcs = [instruction or ""] + [v for v in lock.values() if isinstance(v, str)] + [prof.get(k) for k in ("offer", "deliverables", "proof", "terms", "refund_policy") if isinstance(prof.get(k), str)]
    for src in srcs:
        amounts |= _amounts(src)
        for x in re.split(r"(?<=[.!?])\s+|\n+", src):
            if _money.search(x): sents.add(_msent_norm(x))
    return {"keep": keep, "amounts": amounts, "sentences": sents}
def money_policy(text, member=None, member_filled=False):
    """Apply the money policy above to one page field (a sentence or a few). Returns the text to show (may be empty)."""
    member = member or {"keep": False, "amounts": set(), "sentences": set()}
    out = []
    for x in re.split(r"(?<=[.!?])\s+", str(text or "")):
        if not x.strip(): continue
        if not _money.search(x): out.append(x); continue
        own = _amounts(x)
        if member_filled or member["keep"] or (own and own <= member["amounts"]) or _msent_norm(x) in member["sentences"]:
            out.append(x); continue   # the member's own price / terms sentence, as written
        if _MONEY_COND.search(x):
            out.append(re.sub(r"\s+", " ", _money.sub(PRICE_PH, x)).strip()); continue   # the condition is kept; the figure belongs on the call
        # an AI-written bare price / money claim aimed at the prospect: dropped
    return " ".join(out).strip()
def _money_list(items, member):
    return [y for y in (money_policy(x, member) for x in (items or [])) if y]
def _apply_money(out, rb, member):
    """Run money_policy over every copy field in place; a field it empties falls back to the policy-filtered rules copy."""
    for k, v in list(out.items()):
        if k == "brand": continue
        if isinstance(v, str): out[k] = money_policy(v, member) or (money_policy(_clean(rb[k], 240), member) if isinstance(rb.get(k), str) else "")
        elif k == "faq":
            fq = [{"q": money_policy(x["q"], member), "a": money_policy(x["a"], member)} for x in v if isinstance(x, dict)]
            out[k] = [x for x in fq if x["q"] and x["a"]] or [x for x in ({"q": money_policy(y["q"], member), "a": money_policy(y["a"], member)} for y in rb["faq"]) if x["q"] and x["a"]]
        elif isinstance(v, list): out[k] = _money_list(v, member) or _money_list([_clean(x, 160) for x in rb.get(k, [])], member)

# ---------------- design ----------------
CSS = """
*{box-sizing:border-box;margin:0;padding:0}
:root{--ink:#0d1117;--muted:#5b6472;--line:#e6e8ec;--bg:#fafaf7;--card:#fff;--acc:#2f5bff;--acc-ink:#fff;--soft:#eef2ff}
html{-webkit-text-size-adjust:100%}body{font:16px/1.6 Inter,ui-sans-serif,system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;color:var(--ink);background:var(--bg)}
a{color:inherit}.wrap{max-width:1120px;margin:0 auto;padding:0 24px}
nav{position:sticky;top:0;z-index:5;background:rgba(250,250,247,.92);backdrop-filter:blur(8px);border-bottom:1px solid var(--line)}
nav .wrap{display:flex;align-items:center;justify-content:space-between;height:64px}
.mark{font-weight:800;letter-spacing:-.02em;font-size:18px;display:flex;gap:10px;align-items:center}
.dot{width:12px;height:12px;border-radius:4px;background:var(--acc)}
.navcta{font-size:14px;font-weight:600;padding:9px 16px;border-radius:999px;background:var(--ink);color:#fff;text-decoration:none}
.hero{padding:72px 0 56px}.grid{display:grid;grid-template-columns:1.15fr .85fr;gap:56px;align-items:start}
.pill{display:inline-flex;gap:8px;align-items:center;font-size:13px;font-weight:600;color:var(--acc);background:var(--soft);padding:6px 12px;border-radius:999px}
.pill i{width:7px;height:7px;border-radius:50%;background:var(--acc);display:block}
h1{font-size:clamp(34px,5.2vw,58px);line-height:1.04;letter-spacing:-.035em;font-weight:800;margin:18px 0 18px}
h1 em{font-style:normal;color:var(--acc)}
h2{font-size:clamp(26px,3.2vw,36px);letter-spacing:-.025em;line-height:1.15;font-weight:800;margin-bottom:24px}
.sub{font-size:19px;color:var(--muted);max-width:560px}
.card{background:var(--card);border:1px solid var(--line);border-radius:20px;padding:28px;box-shadow:0 1px 2px rgba(13,17,23,.04),0 12px 32px -12px rgba(13,17,23,.12)}
.card h3{font-size:20px;letter-spacing:-.01em;margin-bottom:4px}.card .hint{color:var(--muted);font-size:14px;margin-bottom:18px}
label{display:block;font-size:13px;font-weight:600;margin:14px 0 6px}
input,textarea,select{width:100%;font:inherit;padding:13px 14px;border:1px solid #d5d9e0;border-radius:12px;background:#fff;color:var(--ink)}
input:focus,textarea:focus{outline:2px solid var(--acc);outline-offset:1px;border-color:transparent}
textarea{min-height:96px;resize:vertical}
.btn{display:block;width:100%;margin-top:20px;padding:15px 18px;border:0;border-radius:12px;background:var(--acc);color:var(--acc-ink);font:inherit;font-weight:700;font-size:16px;cursor:pointer;text-align:center;text-decoration:none}
.btn:hover{filter:brightness(1.06)}.fine{font-size:12px;color:var(--muted);margin-top:12px;text-align:center}
.trust{display:flex;gap:18px;flex-wrap:wrap;margin-top:28px;color:var(--muted);font-size:14px}.trust span::before{content:"✓ ";color:var(--acc);font-weight:700}
section{padding:64px 0;border-top:1px solid var(--line)}
.cols{display:grid;grid-template-columns:repeat(3,1fr);gap:20px}
.n{font-size:13px;font-weight:800;color:var(--acc);margin-bottom:10px;letter-spacing:.04em}
.tile{background:var(--card);border:1px solid var(--line);border-radius:16px;padding:24px;font-weight:600;line-height:1.45}
.list{display:grid;gap:12px}.list div{display:flex;gap:12px;align-items:flex-start;font-size:17px}
.list div::before{content:"";flex:none;width:22px;height:22px;margin-top:2px;border-radius:7px;background:var(--soft) url("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'><path d='M6 12.5l4 4 8-9' fill='none' stroke='%232f5bff' stroke-width='2.6' stroke-linecap='round' stroke-linejoin='round'/></svg>") center/16px no-repeat}
details{border-bottom:1px solid var(--line);padding:18px 0}summary{cursor:pointer;font-weight:700;list-style:none;display:flex;justify-content:space-between}
summary::after{content:"+";color:var(--acc);font-weight:800}details[open] summary::after{content:"–"}details p{color:var(--muted);margin-top:10px}
.player{position:relative;aspect-ratio:16/9;border-radius:20px;overflow:hidden;background:#0d1117;display:grid;place-items:center;color:#fff;text-align:center}
.player .play{width:84px;height:84px;border-radius:50%;background:var(--acc);display:grid;place-items:center;margin:0 auto 14px;box-shadow:0 0 0 12px rgba(47,91,255,.18)}
.player .play::after{content:"";border-left:24px solid #fff;border-top:15px solid transparent;border-bottom:15px solid transparent;margin-left:6px}
.player small{color:#9aa3b2;display:block;font-size:13px;margin-top:4px}
.center{text-align:center;max-width:720px;margin:0 auto}.check{width:76px;height:76px;border-radius:50%;background:var(--soft);display:grid;place-items:center;margin:0 auto 20px;color:var(--acc);font-size:38px;font-weight:800}
.steps{counter-reset:s;display:grid;gap:14px;text-align:left;margin-top:32px}.steps div{counter-increment:s;display:flex;gap:14px;align-items:center;background:#fff;border:1px solid var(--line);border-radius:14px;padding:16px 18px;font-weight:600}
.steps div::before{content:counter(s);flex:none;width:30px;height:30px;border-radius:50%;background:var(--ink);color:#fff;display:grid;place-items:center;font-size:14px}
.band{background:var(--ink);color:#fff;border-radius:24px;padding:48px;display:flex;justify-content:space-between;align-items:center;gap:24px}
.nw{white-space:nowrap}.band h2{margin:0;color:#fff}.band .btn{width:auto;margin:0;padding:15px 26px;white-space:nowrap}
footer{padding:36px 0 48px;color:var(--muted);font-size:13px;border-top:1px solid var(--line)}footer .wrap{display:flex;justify-content:space-between;gap:16px;flex-wrap:wrap}
.preview{display:inline-flex;gap:6px;align-items:center;background:#fff6e0;color:#7a5400;border:1px solid #f1dfb0;padding:4px 10px;border-radius:999px;font-weight:600}
.hp{position:absolute;left:-9999px}
@media(max-width:860px){nav .wrap{gap:12px}.mark{min-width:0;font-size:15px;line-height:1.15}.mark .dot{flex:none}.navcta{flex:none;font-size:13px;padding:8px 12px}.grid{grid-template-columns:1fr;gap:32px}.cols{grid-template-columns:1fr}.hero{padding:40px 0 36px}.band{flex-direction:column;align-items:flex-start;padding:32px}.band .btn{width:100%}section{padding:44px 0}.wrap{padding:0 18px}.sub{font-size:17px}.card{padding:22px}}
"""
def e(s): return html.escape(str(s or ""), quote=True)
_HYPH = re.compile(r"(?<![\w&#;-])(\w+(?:-\w+)+)(?![\w-])")
def _nw(h):
    """t936u: '12-week' never breaks across lines in a heading (escaped HTML in, escaped HTML out)."""
    return _HYPH.sub(r'<span class="nw">\1</span>', h)

def _hl(head, word):
    h = _nw(e(head))
    if word and len(word) > 2 and re.search(r"\b" + re.escape(e(word)) + r"\b", h): return re.sub(r"\b(" + re.escape(e(word)) + r")\b", r"<em>\1</em>", h, count=1)
    return h

def _shell(c, title, body, nav_cta=None):
    cta = f'<a class="navcta" href="{e(nav_cta[1])}">{e(nav_cta[0])}</a>' if nav_cta else ""
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<meta name="robots" content="noindex"><title>{e(title)} · {e(c["brand"])}</title><style>{CSS}</style></head><body>'
            f'<nav><div class="wrap"><div class="mark"><span class="dot"></span>{e(c["brand"])}</div>{cta}</div></nav>{body}'
            f'<footer><div class="wrap"><span>© {time.strftime("%Y")} {e(c["brand"])}</span>'
            f'<span class="preview">Preview, not live · form entries stay in your workspace, nothing is emailed · page drafted with AI</span></div></footer></body></html>')

def _form(action, fields, cta, page, hint=""):
    f = "".join(fields)
    return (f'<form class="card" method="post" action="{e(action)}"><input type="hidden" name="_page" value="{e(page)}">'
            f'<input class="hp" tabindex="-1" autocomplete="off" name="website" aria-hidden="true">{f}<button class="btn" type="submit">{e(cta)}</button>'
            f'<p class="fine">{e(hint or "We only use this to send you the details. No spam.")}</p></form>')
def _in(name, label, typ="text", req=True, ph=""):
    return f'<label for="{e(name)}">{e(label)}</label><input id="{e(name)}" name="{e(name)}" type="{typ}" {"required" if req else ""} placeholder="{e(ph)}" maxlength="200">'
def _call_box():
    """Auto-dial: the optional call-consent tick box, only while the page's workspace has consent capture on."""
    try:
        from . import auto_dial; return auto_dial.consent_field_html()
    except Exception: _sw.note("sites.call_box"); return ""
def _render_as_site(m, page, act):
    """Render in the page's own workspace (its settings decide e.g. whether the call-consent box shows)."""
    from . import tenancy
    tid = m.get("tenant") or "main"; cur = tenancy.current()
    if tid == "main" or (cur and cur.get("id") == tid): return render(m["kind"], page, m["copy"], act)
    try: cm = tenancy.use(tid); cm.__enter__()
    except Exception: return render(m["kind"], page, m["copy"], act)
    try: return render(m["kind"], page, m["copy"], act)
    finally: cm.__exit__(None, None, None)
def _ta(name, label): return f'<label for="{e(name)}">{e(label)}</label><textarea id="{e(name)}" name="{e(name)}" maxlength="2000" required></textarea>'

def _faq(c): return "".join(f"<details><summary>{e(x['q'])}</summary><p>{e(x['a'])}</p></details>" for x in c.get("faq") or [])

def _pay_href(c, act):
    """Checkout URL when it is real; otherwise the apply / booking page. Never '#'."""
    from . import cta_dest
    pay = cta_dest.clean(c.get("pay_url") or "")
    if pay: return pay
    nxt = ""
    try: nxt = act("apply")
    except Exception: nxt = ""
    return cta_dest.clean(nxt) or cta_dest.html_href(checkout=c.get("pay_url"), fallback="#cta-form")

def render(kind, page, c, act):
    from . import member_face
    c = member_face.scrub_run_output(c)
    """act(page) -> URL of another page / the form post target (differs between the hosted preview and the zip)."""
    c = page_copy(kind, c)
    for key in ("headline", "sub", "eyebrow", "optin_head", "optin_sub", "replay_head", "replay_sub", "apply_head", "apply_sub"):
        if c.get(key):
            c[key] = page_words(c[key]).strip()
    if page == "optin":   # build1: the funnel's first step, a short opt-in (name + email) that opens the VSL / sales page
        side = _form(act("submit"), [_in("name", "First name", ph="Your first name"), _in("email", "Email", "email", ph="you@business.com")],
                     c.get("optin_cta") or "Get access", page, "Free. We only use this to send you " + ("the next step." if c.get("landing") and not c.get("video") else "the video and the next step."))
        learn = "".join(f'<div class="tile"><div class="n">0{i}</div>{e(b)}</div>' for i, b in enumerate(c["bullets"][:3], 1))
        body = (f'<header class="hero" id="top"><div class="wrap grid"><div><span class="pill"><i></i>{e(c["eyebrow"])}</span><h1>{_hl(c.get("optin_head") or c["headline"], c.get("highlight"))}</h1>'
                f'<p class="sub">{e(c.get("optin_sub") or c["sub"])}</p><div class="trust"><span>Free</span><span>Instant access</span><span>No spam</span></div></div>{side}</div></header>'
                f'<section><div class="wrap"><h2>What you&#39;ll get</h2><div class="cols">{learn}</div></div></section>')
        return _shell(c, LABEL[page], body, (c.get("optin_cta") or "Get access", "#top"))
    if page in ("register", "watch"):
        if page == "register":
            side = _form(act("submit"), [_in("name", "First name", ph="Your first name"), _in("email", "Email", "email", ph="you@business.com"),
                                         _in("phone", "Mobile (optional)", "tel", req=False, ph="For a text reminder"), _call_box()], c["cta"], page,
                         ("Free to attend. " if c["cta"] == "Save my free seat" else "") + "We only use this to send your joining details.")
            side = f'<div><div class="card" style="margin-bottom:14px;padding:18px 22px"><div class="n">LIVE TRAINING</div><b>{e(c.get("when_label") or "Date and time to be announced")}</b><small style="display:block;margin-top:4px;color:var(--muted)">Online. Joining link sent after you register.</small></div>{side}</div>'
        else:
            nxt = act("order") if c.get("pay_url") else act("apply")
            if c.get("landing") and not c.get("video"):   # landing page: a booking card where the player would be
                side = (f'<div><div class="card"><div class="n">NEXT STEP</div><h3 style="margin:6px 0 10px">{_nw(e(c.get("apply_head") or c["cta"]))}</h3>'
                        f'<a class="btn" href="{e(nxt)}">{e(c["cta"])}</a><p class="fine">Takes 2 minutes. If it isn\'t a fit, we\'ll say so.</p></div></div>')
            else:
                side = (f'<div><div class="player"><div><div class="play"></div><b>Your VSL plays here</b><small>Paste the video link in the workspace</small></div></div>'
                        f'<a class="btn" href="{e(nxt)}">{e(c["cta"])}</a><p class="fine">Takes 2 minutes. If it isn\'t a fit, we\'ll say so.</p></div>')
        learn = "".join(f'<div class="tile"><div class="n">0{i}</div>{e(b)}</div>' for i, b in enumerate(c["bullets"][:3], 1))
        who = "".join(f"<div>{e(x)}</div>" for x in c["for_who"])
        cta_href = "#top" if page == "register" else (act("order") if c.get("pay_url") else act("apply"))
        body = (f'<header class="hero" id="top"><div class="wrap grid"><div><span class="pill"><i></i>{e(c["eyebrow"])}</span><h1>{_hl(c["headline"], c.get("highlight"))}</h1>'
                f'<p class="sub">{e(c["sub"])}</p><div class="trust">{"".join(f"<span>{e(x)}</span>" for x in (["Live training", "Online"] if page == "register" else (["Short video", "Clear next step", "No pressure"] if not (c.get("landing") and not c.get("video")) else ["Free to book", "Clear next step", "No pressure"])))}</div></div>{side}</div></header>'
                f'<section><div class="wrap"><h2>{"What you&#39;ll learn" if page == "register" else "What you&#39;ll get"}</h2><div class="cols">{learn}</div></div></section>'
                f'<section><div class="wrap grid"><div><h2>Who this is for</h2><div class="list">{who}</div></div><div><h2>How it works</h2><div class="list">{"".join(f"<div>{e(x)}</div>" for x in c["how"][:3])}</div></div></div></section>'
                f'<section><div class="wrap"><h2>Questions</h2>{_faq(c)}</div></section>'
                f'<section><div class="wrap"><div class="band"><h2>{_nw(e(c["headline"]))}</h2><a class="btn" href="{e(cta_href)}">{e(c["cta"])}</a></div></div></section>')
        if page == "watch" and c.get("landing") and not c.get("video") and c.get("experience") in ("appointments", "service", "practice", "learning"):
            from . import funnel_studio
            from . import page_composer, page_stories
            if c.get("composition") in page_composer.STORIES:
                body = page_stories.render(c, _hl(c["headline"], c.get("highlight")), cta_href)
                doc = _shell(c, "Landing page", body)
                doc = re.sub(r"<nav>.*?</nav>", "", doc, count=1, flags=re.S)
                css = page_stories.CSS
                if c["composition"] == "freeform":
                    from . import freeform_page
                    css += freeform_page.CSS
                return doc.replace("</head>", f"<style>{css}</style></head>", 1)
            body = funnel_studio.landing(c, _hl(c["headline"], c.get("highlight")), cta_href, _faq(c), learn, who)
            return _shell(c, "Landing page", body, (c["cta"], cta_href)).replace("</head>", f"<style>{funnel_studio.CSS}</style></head>", 1)
        return _shell(c, "Landing page" if page == "watch" and c.get("landing") and not c.get("video") else LABEL[page], body, (c["cta"], cta_href))
    if page == "confirm":
        bkc = bool(c.get("booking")) and kind != "webinar"   # t936u: after a call request the page says what really happens: the time is confirmed by email
        steps = "".join(f"<div>{e(x)}</div>" for x in (["We email you to confirm your call time", "You talk it through with us", "You decide if it's a fit"] if bkc else c["steps"][:3]))
        nxt = (f'<p style="margin-top:28px"><a class="btn" style="display:inline-block;width:auto;padding:14px 26px" href="{e(act("replay"))}">Preview the replay page</a></p>' if kind == "webinar" else "")
        body = (f'<header class="hero"><div class="wrap center"><div class="check">✓</div><span class="pill"><i></i>{"You&#39;re registered" if kind == "webinar" else ("Call request received" if bkc else "Application received")}</span>'
                f'<h1>{"You&#39;re in. Here&#39;s what happens next." if kind == "webinar" else ("Thanks. We&#39;ll confirm your call time by email." if bkc else "Thanks. We&#39;ll review it and come back to you.")}</h1>' +
                (f'<p class="sub" style="margin:0 auto 10px"><b>{e(c["when_label"])}</b></p>' if kind == "webinar" and c.get("when_label") else "") +
                f'<p class="sub" style="margin:0 auto">{e(c["sub"])}</p><div class="steps">{steps}</div>{nxt}</div></header>')
        return _shell(c, LABEL[page], body)
    if page == "replay":
        chapters = "".join(f'<div>{e(b)}</div>' for b in c["bullets"][:4])
        body = (f'<header class="hero"><div class="wrap"><span class="pill"><i></i>Replay</span><h1>{e(c["replay_head"])}</h1><p class="sub">{e(c["replay_sub"])}</p>'
                f'<div class="grid" style="margin-top:36px"><div class="player"><div><div class="play"></div><b>Replay plays here</b><small>Paste the recording link in the workspace</small></div></div>'
                f'<div class="card"><h3>In this training</h3><p class="hint">Jump to the part you need.</p><div class="list">{chapters}</div><a class="btn" href="{e(act("apply"))}">{e(c["apply_head"] if len(c["apply_head"]) <= 34 else "Apply for a call")}</a></div></div></div></header>'
                f'<section><div class="wrap"><h2>Questions</h2>{_faq(c)}</div></section>')
        return _shell(c, LABEL[page], body, ("Apply", act("apply")))
    if page == "apply":
        qs = [_in("name", "Full name", ph="Your name"), _in("email", "Email", "email", ph="you@business.com"), _in("phone", "Mobile", "tel", req=False, ph="Optional"), _call_box()]
        bk = bool(c.get("booking"))
        if bk: qs.append(_in("when", "Best day and time for your call", req=True, ph="e.g. Thursday after 3pm"))
        qs += [_ta(f"q{i}", q) for i, q in enumerate(c["questions"][:(3 if bk else 5)], 1)]
        body = (f'<header class="hero"><div class="wrap grid"><div><span class="pill"><i></i>{"Book a call" if bk else "Application"}</span><h1>{_nw(e(c["apply_head"]))}</h1><p class="sub">{e(c["apply_sub"])}</p>'
                f'<div class="list" style="margin-top:28px">{"".join(f"<div>{e(x)}</div>" for x in c["how"][:3])}</div></div>'
                f'{_form(act("submit"), qs, "Request my call" if bk else "Send my application", page, ("We confirm your time by email. " if bk else "") + "Your answers stay private to this business.")}</div></header>')
        return _shell(c, "Book a call" if bk else LABEL[page], body)
    if page == "order":
        body = (f'<header class="hero"><div class="wrap grid"><div><span class="pill"><i></i>Order</span><h1>{e(c.get("order_head") or c["headline"])}</h1>'
                f'<p class="sub">{e(c.get("order_sub") or c["sub"])}</p><div class="list" style="margin-top:28px">{"".join(f"<div>{e(b)}</div>" for b in c["bullets"][:4])}</div></div>'
                f'<div class="card"><h3>{e(c["brand"])}</h3><p class="hint">Checkout opens on Stripe\'s secure page. You see the full price there before you pay.</p>'
                f'<a class="btn" href="{e(_pay_href(c, act))}" rel="noopener" target="_top">{"Pay securely with Stripe" if c.get("pay_url") else (c.get("cta") or "Apply for a call")}</a>'
                f'<p class="fine">Questions first? <a href="{e(act("apply"))}">Apply for a call</a> instead.</p></div></div></header>')
        return _shell(c, LABEL[page], body)
    raise KeyError(page)

# ---------------- edits after the build (headline, colour, video, payment link) and publishing ----------------
COLORS = {"blue": "#2f5bff", "navy": "#1e3a8a", "dark blue": "#1e3a8a", "light blue": "#0ea5e9", "sky": "#0ea5e9", "red": "#dc2626", "green": "#16a34a",
          "dark green": "#166534", "emerald": "#059669", "teal": "#0d9488", "purple": "#7c3aed", "violet": "#7c3aed", "pink": "#db2777",
          "orange": "#ea580c", "gold": "#b45309", "yellow": "#ca8a04", "black": "#111827", "grey": "#4b5563", "gray": "#4b5563", "brown": "#92400e"}
_BAD_CLAIM = re.compile(r"[£$€]\s?\d|\d\s?(?:k|K)\b|\b\d[\d,]*\s?(?:pounds|dollars|euros)\b|guarantee|money[- ]back|risk[- ]free|only \d+ (?:spots|seats|places)|"
                        r"spots? left|last chance|ends tonight|\bclose[sd]? (?:tonight|soon)\b", re.I)

def _soft(hx):
    r, g, b = (int(hx[i:i + 2], 16) for i in (1, 3, 5))
    return "#%02x%02x%02x" % tuple(int(v + (255 - v) * .9) for v in (r, g, b))

def video_embed(url):
    """A YouTube / Vimeo / Loom / Wistia link -> its official embed URL (nothing else is embedded)."""
    u = (url or "").strip()
    m = re.search(r"(?:youtube\.com/(?:watch\?(?:.*&)?v=|shorts/|embed/|live/)|youtu\.be/)([\w-]{11})", u)
    if m: return f"https://www.youtube-nocookie.com/embed/{m.group(1)}"
    m = re.search(r"vimeo\.com/(?:video/)?(\d{6,12})", u)
    if m: return f"https://player.vimeo.com/video/{m.group(1)}"
    m = re.search(r"loom\.com/(?:share|embed)/([0-9a-f]{20,40})", u)
    if m: return f"https://www.loom.com/embed/{m.group(1)}"
    m = re.search(r"(?:wistia\.com/medias/|wi\.st/)([a-z0-9]{8,12})", u)
    if m: return f"https://fast.wistia.net/embed/iframe/{m.group(1)}"
    return None
FRAME_SRC = "https://www.youtube-nocookie.com https://player.vimeo.com https://www.loom.com https://fast.wistia.net"
_PLAYER = re.compile(r'<div class="player"><div><div class="play"></div><b>(?:Your VSL|Replay) plays here</b><small>[^<]*</small></div></div>')

import re as _re_live
_LIVE_SUBS = [(r"LIVE TRAINING", "RECORDED TRAINING"), (r"Live, with Q&amp;A|Live, with Q&A", "Recorded, shown at a set time"),
              (r"\bLive training\b", "Free recorded training"), (r"\bfree live training\b", "free recorded training"),
              (r"\bLive training\b", "Recorded training"), (r"\blive training\b", "recorded training"),
              (r"\bLive (session|webinar|workshop|class|masterclass|event)\b", r"Recorded \1"), (r"\blive (session|webinar|workshop|class|masterclass|event)\b", r"recorded \1"),
              (r"Missed it live\?", "Missed it?"), (r"\bjoin (us |me )?live\b", "join"), (r"\b(?:live|real-time) Q&amp;A\b|\b(?:live|real-time) Q&A\b", "questions answered"),
              (r"\bLIVE\b", "RECORDED"), (r"\b[Ll]ive on\b", "on")]
def webinar_variant(m):
    """Master v2 I-3: what a webinar page may promise. A page tied to a quick webinar event is recorded unless the member picked live."""
    v = m.get("variant")
    if v: return v
    return "recorded" if m.get("webinar") else None
def unlive(h):
    for a, b in _LIVE_SUBS: h = _re_live.sub(a, b, h)
    return h

def finish(m, h):
    """Per-site extras applied on every render (hosted page, Netlify bundle, zip): colour, embedded video, published footer."""
    if m.get("kind") == "webinar" and webinar_variant(m) not in (None, "live"): h = unlive(h)   # never call a recording live
    c = m.get("copy") or {}
    design = m.get("design")
    if 'class="sheet ' in h:
        from . import page_composer
        h = page_composer.finish(m, h)
        button = (design or {}).get("cta") or "pill"
        h = h.replace('<main id="start"', f'<main id="start" data-button="{e(button)}"', 1)
    if design:
        try:
            from . import funnel_design as FD
            h = FD.apply(h, design)   # design layer wins over sites.CSS; fonts from /fx/fonts
            # a colour the member asked for after the build ("make it green") wins over the design's own accent: it was being
            # recorded as "main colour -> green" but never reached the page
            if c.get("accent") and str(c["accent"]).lower() != str(design.get("accent") or "").lower():
                h = h.replace("</head>", f"<style>:root{{--acc:{c['accent']};--soft:{_soft(c['accent'])}}}</style></head>", 1)
        except Exception:
            if c.get("accent"): h = h.replace("</head>", f"<style>:root{{--acc:{c['accent']};--soft:{_soft(c['accent'])}}}</style></head>", 1)
    elif c.get("accent"):
        h = h.replace("</head>", f"<style>:root{{--acc:{c['accent']};--soft:{_soft(c['accent'])}}}</style></head>", 1)
    if c.get("video"):
        h = _PLAYER.sub(f'<div class="player"><iframe src="{e(c["video"])}" title="Video" allow="autoplay; fullscreen; picture-in-picture" allowfullscreen '
                        f'style="position:absolute;inset:0;width:100%;height:100%;border:0"></iframe></div>', h, count=1)
    elif m.get("published"):   # live page with no video yet: a clean "what happens next" card instead of an editor hint
        steps = "".join(f'<li><span>{i}</span>{e(x)}</li>' for i, x in enumerate((c.get("how") or ["Apply", "We review it", "Book your call"])[:3], 1))
        h = h.replace("<span>Short video</span>", "<span>2-minute application</span>", 1)
        h = _PLAYER.sub(f'<div class="card nextcard"><div class="n">WHAT HAPPENS NEXT</div><ol>{steps}</ol></div>', h, count=1)
        h = h.replace("</head>", "<style>.nextcard{padding:26px 26px 22px;margin-bottom:14px}.nextcard ol{list-style:none;margin-top:12px;display:grid;gap:12px}"
                      ".nextcard li{display:flex;gap:12px;align-items:flex-start;font-weight:600}.nextcard li span{flex:none;width:28px;height:28px;border-radius:50%;"
                      "background:var(--soft);color:var(--acc);display:grid;place-items:center;font-size:13px;font-weight:800}</style></head>", 1)
    if m.get("published"):   # launch D5: the AI label on LIVE pages follows ai_footer_on() (default off); the preview keeps it
        h = h.replace("Preview, not live · form entries stay in your workspace, nothing is emailed · page drafted with AI", "Page drafted with AI" if ai_footer_on() or (not m.get("ai") and m.get("kind") != "tool") else "")   # a template build becomes TEMPLATE_PUB below
    if not m.get("ai") and m.get("kind") != "tool":   # build1: never say 'drafted with AI' on a template (AI-off / sample) build
        h = h.replace("page drafted with AI", TEMPLATE_NOTE).replace("Page drafted with AI", TEMPLATE_PUB if m.get("published") else TEMPLATE_NOTE[0].upper() + TEMPLATE_NOTE[1:])
    if c.get("language"):
        from . import funnel_language
        h = funnel_language.localize(h, c)
    return h

TEMPLATE_NOTE = "built-in draft (AI writing was off): edit it anytime, before or after it goes live"
TEMPLATE_PUB = "Built-in draft · the business can edit it anytime"   # visitor-facing; must not contain copy_gate HOLD_RX ("template copy") or the live page is replaced with PAGE_HELD
_PREVIEW_RE = re.compile(r"Preview, not live · form entries stay in your workspace, nothing is emailed · (page drafted with AI|" + re.escape(TEMPLATE_NOTE) + ")")
def ai_footer_on():
    """Launch D5 (decision pending with Junior): show 'Page drafted with AI' on LIVE member pages? Per-workspace owner setting
    site_ai_footer wins; else env OPERATOR_SITE_AI_FOOTER (default 0 = off). Previews always keep their label; ad-platform AI
    disclosure flags and the asset library's AI labels are separate and unaffected."""
    try:
        from . import settings
        v = settings.get("site_ai_footer", None)
    except Exception: v = None
    if v is not None and v != "": return v is True or str(v).strip().lower() in ("1", "true", "on", "yes")
    return (os.environ.get("OPERATOR_SITE_AI_FOOTER") or "0").strip() == "1"

def unpreview(h, ai_tail=""):
    """Drop the 'Preview, not live' part of the footer for a published page or a download; keep the template note, and the AI note
    only when ai_footer_on()."""
    return _PREVIEW_RE.sub(lambda mm: (("Page drafted with AI" + ai_tail) if ai_footer_on() else "") if mm.group(1).startswith("page drafted") else TEMPLATE_PUB, h)

def own_funnel_in_thread(user, tid):
    """The VSL / webinar-run funnel built in this chat (those publish from their own card), else None."""
    if not tid: return None
    for s in mine(user)[:60]:
        if s["kind"] not in ("vslf", "webr"): continue
        try:
            if _meta(s["slug"]).get("thread_id") == tid: return s
        except Exception: _sw.note("sites.own_funnel_in_thread")
    return None

def edit_target(user, tid):
    """Resolve only the latest artefact in this conversation, including non-editable tools."""
    if not tid:
        return None
    from . import agent, member_context, threads
    threads.init()
    scope = member_context.FOR_CLIENT.get() or ""
    def allowed(meta):
        return (meta.get("thread_id") == tid and meta.get("username") == user["username"]
                and (meta.get("for_client") or "") == scope and not meta.get("archived"))
    for row in reversed(agent._hist(tid, 40)):
        if row["role"] != "assistant":
            continue
        events = row["meta"].get("events") or []
        slug = next((ev["site"]["slug"] for ev in reversed(events)
                     if ev.get("kind") == "site" and (ev.get("site") or {}).get("slug")), None)
        if slug:
            meta = _own(slug, user)
            return public(meta) if allowed(meta) else None
        if row["deliverables"] or any(ev.get("kind") in ("creative","image","video") for ev in events):
            return None
    candidates = [_meta(s["slug"]) for s in mine(user)]
    newest = max((m for m in candidates if allowed(m)), key=lambda m:m.get("created", 0), default=None)
    return public(newest) if newest else None


def latest(user, tid=None, kind=None):
    """The funnel a follow-up ('change the headline', 'publish it') means: the newest one built in this chat, else the newest in the workspace."""
    ss = [s for s in mine(user) if (s["kind"] == kind if kind else s["kind"] not in ("tool", "vslf", "webr"))]   # built tools / VSL funnels (vslfunnel.py) never hijack page follow-ups
    if tid:
        for s in ss:
            try:
                if _meta(s["slug"]).get("thread_id") == tid: return s
            except Exception: _sw.note("sites.latest")
        if not kind and own_funnel_in_thread(user, tid): return None   # t984u live: a VSL/webinar-run funnel chat's "publish my page" never means another chat's page
    for s in ss:   # audit 596beae5 item 1: otherwise the requester's OWN newest page. An owner or coach sees every page in the workspace
        try:       # (mine), but "it" in their chat never means a page somebody else built.
            if _meta(s["slug"]).get("username") == user["username"]: return s
        except Exception: _sw.note("sites.latest")
    return None

def edit(slug, user, changes):
    """Apply copy/design changes to a built funnel. Returns (public(meta), list of human-readable changes). Raises ValueError on a refused change."""
    m = _own(slug, user); c = m["copy"]; done = []
    if is_live(m) and not gate_is_open(slug): raise NeedsTap(LIVE_EDIT_TAP)
    _before = {"at": time.time(), "copy": json.loads(json.dumps(c)), "instruction": m.get("last_instruction") or "",
               **({"design": json.loads(json.dumps(m["design"]))} if m.get("design") else {})}   # t974u: every edit keeps the version before it
    if m.get("kind") in ("vslf", "webr") and set(changes) - {"design"}: raise ValueError("Change this from its card: Edit copy, Booking, Video or Tracking.")
    if m.get("kind") == "tool": raise ValueError("Tools are rebuilt rather than edited: ask me to build it again with the change.")
    for k in ("headline", "sub", "cta", "eyebrow", "order_head"):
        v = changes.get(k)
        if v is None: continue
        if _BAD_CLAIM.search(str(v)): raise ValueError("Pages don't carry prices, income figures, guarantees or countdown pressure, so I left that line as it was.")
        v = _clean(v, 160 if k != "sub" else 240)
        if not v: raise ValueError(f"The new {k} is empty.")
        if _BAD_CLAIM.search(v): raise ValueError("Pages don't carry prices, income figures, guarantees or countdown pressure, so I left that line as it was.")
        if k == "headline" and c.get("highlight") and c["highlight"].lower() not in v.lower(): c["highlight"] = ""
        c[k] = v; done.append(f"{ {'sub': 'subheadline', 'cta': 'button text', 'order_head': 'order headline'}.get(k, k)} → “{v}”")
    if changes.get("visual"):
        from . import page_composer
        if set(changes) != {"visual"}:
            raise ValueError("Apply visual changes separately.")
        updated = page_composer.prepare(m, changes["visual"])
        c = m["copy"] = updated["copy"]
        m["design"], m["brand"] = updated["design"], c["brand"]
        done.append("Updated page design and content")
    if changes.get("brand"):
        v = _clean(changes["brand"], 48)
        if v: c["brand"] = v; m["brand"] = v; done.append(f"business name → “{v}”")
    if changes.get("accent"):
        c["accent"] = changes["accent"]; done.append(f"main colour → {changes.get('accent_name') or changes['accent']}")
        if m.get("design"):
            try:
                from . import design_system as DS
                m["design"] = DS.recolour(m["design"], changes["accent"]); c["accent"] = m["design"]["accent"]   # palette rebuilt, still AA
            except Exception: _sw.note("sites.edit.recolour")
    if changes.get("design"):   # design-variety: 'give it a new look', 'serif fonts', 'make it darker', 'different layout'
        from . import design_system as DS
        tw = dict(changes["design"]) if isinstance(changes["design"], dict) else {"regenerate": True}
        if c.get("accent") and changes.get("accent"): tw["accent"] = c["accent"]
        t = DS.regenerate(user["username"], tw, brand=c.get("brand") or "")
        m["design"] = t; c["accent"] = t["accent"]
        if c.get("experience") and (tw.get("regenerate") or tw.get("layout")):
            from . import funnel_studio
            funnel_studio.compose(c, "", t, m.get("market_review") or {}, secrets.token_hex(12), c.get("composition"))
        done.append(f"design → {DS.describe(t)}")
    if "video" in changes:
        emb = video_embed(changes["video"]) if changes["video"] else None
        if changes["video"] and not emb: raise ValueError("I can embed YouTube, Vimeo, Loom or Wistia links. Paste one of those.")
        c["video"] = emb; done.append("video embedded on the VSL page" if emb else "video removed")
    if "pay_url" in changes:
        u = (changes["pay_url"] or "").strip()
        if u and not re.match(r"^https://(?:buy\.stripe\.com|checkout\.stripe\.com|donate\.stripe\.com)/[\w/-]{3,200}$", u):
            raise ValueError("That isn't a Stripe payment link (they start with https://buy.stripe.com/).")
        c["pay_url"] = u or None
        if u and "order" not in m["pages"]: m["pages"].insert(1, "order")
        if not u and "order" in m["pages"]: m["pages"].remove("order")
        done.append("order page added with your Stripe payment link" if u else "order page removed")
    if not done: raise ValueError("I couldn't tell what to change. Try 'change the headline to …', 'make it green', or 'add my video https://youtu.be/…'.")
    if m.get("kind") not in ("vslf", "webr", "tool"):
        vs = m.setdefault("versions", []); vs.append(_before); m["versions"] = vs[-10:]; m["last_instruction"] = "; ".join(done)[:200]
    m.setdefault("edits", []).append({"at": time.time(), "by": user["username"], "what": done})
    _save_site(_dir(slug) / "site.json", m)
    return public(m), done

def customise(slug, user, instruction, mode=""):
    """Customise with AI (t208u): rewrite the page copy from a free-text instruction ('more aggressive on the offer', 'aim it at dentists'),
    from scratch, or on the method. The previous copy is kept in versions. AI only: when it is unavailable nothing changes and it says so."""
    m = _own(slug, user)
    if is_live(m) and not gate_is_open(slug): raise NeedsTap(LIVE_EDIT_TAP)
    if m.get("kind") in ("vslf", "webr"): raise ValueError("Change this from its card: Edit copy, Booking, Video or Tracking.")
    if m.get("kind") == "tool": raise ValueError("Tools are rebuilt rather than customised: ask me to build it again with the change.")
    instruction = _clean(str(instruction or ""), 800)
    if not instruction and not mode: raise ValueError("Tell me what to change, e.g. 'make the headline more direct and aim it at dentists'.")
    if llm.budget_zero() or not (llm.available() or llm._proxied()): raise ValueError("AI is unavailable right now, so nothing was changed. Your pages are untouched; try again in a minute.")
    try:
        prof = member_context.profile(user["username"])
    except Exception: prof = {}
    md = ""
    if m.get("deliverable_id"):
        try:
            from . import mbang; md = mbang.deliverable(int(m["deliverable_id"])).get("markdown") or ""
        except Exception: md = ""
    old = m["copy"]; keep = {k: old.get(k) for k in ("brand", "accent", "video", "pay_url", "when_label", "landing", "booking", "experience", "composition", "ornament", "flow", "emphasis", "sections", "photo", "focus", "alt", "note", "note_title", "responses", "language", "labels") if old.get(k) is not None}
    from . import audience_locale
    language = old.get("language", "en")
    rule = audience_locale.guidance(language, (m.get("market_review") or {}).get("region", ""))
    c, ai = copy_for(m["kind"], md or json.dumps(old), prof, {"brand": old.get("brand")} if old.get("brand") else {}, m["title"], instruction=(instruction + "\n" + rule).strip(), current={k:v for k,v in old.items() if k!="labels"}, mode=mode)
    if not ai: raise ValueError("AI didn't answer this time, so nothing was changed. Your pages are untouched; try again in a minute.")
    c.update(keep)
    vs = m.setdefault("versions", []); vs.append({"at": time.time(), "copy": old, "instruction": (m.get("last_instruction") or "")}); m["versions"] = vs[-10:]
    m["copy"] = c; m["ai"] = True; m["last_instruction"] = instruction or mode
    m.setdefault("edits", []).append({"at": time.time(), "by": user["username"], "what": [f"copy rewritten with AI: {instruction or mode}"[:200]]})
    with _LOCK: _save_site(_dir(slug) / "site.json", m)
    return public(m)

def restore(slug, user, idx):
    """Go back to an earlier copy version (the current one is kept as a version too)."""
    m = _own(slug, user); vs = m.get("versions") or []
    if is_live(m) and not gate_is_open(slug): raise NeedsTap(LIVE_EDIT_TAP)
    if not (0 <= idx < len(vs)): raise ValueError("That version doesn't exist.")
    cur = {"at": time.time(), "copy": m["copy"], "instruction": m.get("last_instruction") or "", **({"design": m["design"]} if m.get("design") else {})}
    v = vs.pop(idx); m["copy"] = v["copy"]; m["last_instruction"] = v.get("instruction") or ""; vs.append(cur); m["versions"] = vs[-10:]
    m["brand"] = m["copy"].get("brand") or m.get("brand")
    if v.get("design"): m["design"] = v["design"]   # t974u: 'make it darker' is undone with the copy
    with _LOCK: _save_site(_dir(slug) / "site.json", m)
    return public(m)

def set_when(slug, user, when):
    """Write a webinar page's date (and its linked event). On a live page this runs only inside gate_open (the approved card)."""
    m = _own(slug, user)
    if is_live(m) and not gate_is_open(slug): raise NeedsTap(LIVE_EDIT_TAP)
    if not (isinstance(when, dict) and when.get("iso") and when.get("label")): raise ValueError("That date couldn't be read.")
    m["when"] = when; m["copy"]["when_label"] = when["label"]
    if m.get("webinar"):   # t215u: the linked event (reminder timing, calendar file) moves with the page date
        try:
            from . import webinar_system as _W
            ev = _W.load(m["webinar"]); ev["when"] = {**_W.when_obj(dt.datetime.fromisoformat(when["iso"]).timestamp(), ev["when"].get("tz") or "Europe/London"), "picked": True}; _W.save(ev)
        except Exception as ex: print("webinar date sync failed:", type(ex).__name__)
    with _LOCK: _save_site(root() / slug / "site.json", m)
    return public(m)

def set_domain(slug, d):
    m = _meta(slug); m["domain"] = d; _save_site(_dir(slug) / "site.json", m)

def pending_domains():
    out = []
    for f in root().glob("*/site.json"):
        try: m = json.loads(f.read_text())
        except Exception: _sw.note("sites.pending_domains"); continue
        if m.get("tenant") == _tid() and (m.get("domain") or {}).get("status") == "pending": out.append(m)
    return out

def landing_url(user):
    """Where ads should send people when the request names no link: the user's newest PUBLISHED funnel (never a placeholder)."""
    try:
        for s in mine(user):
            u = (s.get("published") or {}).get("url") or ""
            if u.startswith("https://"): return u
    except Exception: _sw.note("sites.landing_url")
    return ""

# ---- audit 596beae5 item 1: ONE gate for everything that changes what the public can open ---------------------------------------
# publish_hosted, and edit / customise / restore on a page that is already live, run only inside gate_open(slug). The only code that
# opens it is the approved 'hosted_site' action in areas/publish_site.py (the workspace owner's tap on its approval card, kind "post").
# Chat, goals, builds and the HTTP routes ask through request_change(); none of them can publish by calling these functions.
import contextlib as _ctxlib, contextvars as _ctxvars
_GATE = _ctxvars.ContextVar("site_gate_open", default=None)
class NeedsTap(ValueError):
    """Raised when a publish or a live-page change is tried outside an approved card."""
NEEDS_TAP = "Publishing waits for the workspace owner's tap on its approval card, so nothing went live."
LIVE_EDIT_TAP = "This page is live, so the change waits for the workspace owner's tap on its approval card. Nothing on the live page changed."

@_ctxlib.contextmanager
def gate_open(slug):
    tok = _GATE.set(slug)
    try: yield
    finally: _GATE.reset(tok)

def gate_is_open(slug): return _GATE.get() == slug
def is_live(m): return bool((m.get("published") or {}).get("url")) and not m.get("archived")

def request_change(slug, user, op, payload=None, thread_id=None, tap=False):
    """Ask for a publish / live edit / domain. Always creates (or returns) the one approval card; nothing changes here. tap=True is the
    workspace owner's own explicit button press over HTTP: the card is created and decided by that same tap, so it is still on record."""
    from . import exec_hub as hub
    hub.load_areas()
    m = _own(slug, user)
    import hashlib as _hl
    # the page's state right now is part of the request: asking twice for the same thing on the same state is the same card, but
    # publish -> unpublish -> publish again (or headline A -> B -> A) is a new request, never a copy of the finished one
    _state = [(m.get("published") or {}).get("at"), m.get("unpublished_at"), bool(m.get("unpublished")), bool(m.get("archived")), m.get("copy"), m.get("when"), m.get("domain")]
    p = {"slug": slug, "title": m.get("title") or "your page", "by": user["username"], **(payload or {}),
         "rev": _hl.sha1(json.dumps(_state, sort_keys=True, default=str).encode()).hexdigest()[:10]}
    a = hub.propose("hosted_site", op, p, user, thread_id)
    if tap and a.get("status") == "awaiting" and hub.can_approve(user): a = hub.decide(a["id"], "approved", user, wait=True)
    return a

def _live_change(slug, u, op, payload):
    """An HTTP button press that changes a LIVE page. The workspace owner's press is the tap (card created and decided on the record);
    anyone else's becomes a pending card for the owner and the live page is untouched."""
    act = request_change(slug, u, op, payload, tap=True)
    if act.get("status") == "awaiting":
        return {**public(_meta(slug)), "pending": True, "action": act.get("id"),
                "message": "This page is live, so the change was sent for approval. The live page is unchanged until the workspace owner taps Approve."}
    if act.get("status") == "failed": raise ValueError(((act.get("error") or {}).get("message")) if isinstance(act.get("error"), dict) else "Nothing was changed.")
    return public(_meta(slug))

def pre_publish_check(slug, user):
    """Every reason publish_hosted would refuse, raised as ValueError before any card is made (so a card is never queued for a page
    that can't go live)."""
    m = _own(slug, user)
    if m.get("kind") in ("vslf", "webr"): raise ValueError("This goes live from its own card after the quality check: tap Approve & go live there.")
    eng = m.get("engine")
    if eng and eng.get("demo"): raise ValueError("This is demo content, so it can't be published.")
    if eng and not eng.get("publishable"): raise ValueError("This funnel didn't pass the quality check yet: " + ", ".join((eng.get("gate") or {}).get("failed") or ["see the to-do list"]) + ".")
    held = held_pages(m)
    if held:
        names = {"register": "Registration", "confirm": "Confirmation", "optin": "Opt-in", "watch": "Video", "apply": "Application"}
        raise ValueError(f"{names.get(held[0], held[0].capitalize())} isn't built, so I can't put this live: it still has template wording. "
                         "Ask me to rewrite the page copy, then publish again.")
    return m

def publish_hosted(slug, user, base):
    """'Publish it' with no Netlify: the app itself hosts the pages at the public URL (the preview footer goes away).
    Runs only inside gate_open(slug): see the gate note above."""
    m = _own(slug, user)
    if not gate_is_open(slug): raise NeedsTap(NEEDS_TAP)
    if m.get("kind") in ("vslf", "webr"): raise ValueError("This goes live from its own card after the quality check: tap Approve & go live there.")   # webrun: no QA-gate bypass
    eng = m.get("engine")
    if eng and eng.get("demo"): raise ValueError("This is demo content, so it can't be published.")
    if eng and not eng.get("publishable"): raise ValueError("This funnel didn't pass the quality check yet: " + ", ".join((eng.get("gate") or {}).get("failed") or ["see the to-do list"]) + ".")
    held = held_pages(m)
    if held:   # master I-2: never a public "please check back"; the owner is told and nothing goes live
        names = {"register": "Registration", "confirm": "Confirmation", "optin": "Opt-in", "watch": "Video", "apply": "Application"}
        raise ValueError(f"{names.get(held[0], held[0].capitalize())} isn't built, so I can't put this live: it still has template wording. "
                         "Ask me to rewrite the page copy, then publish again.")
    m["published"] = {"at": time.time(), "by": user["username"], "where": "hosted", "url": f"{base}/s/{slug}/{page_path(m, m['pages'][0])}"}
    from . import journey
    # addendum 12: a link on a local / private host is not proof a public page exists: say so on the record, never claim public reachability
    m["published"]["local_only"] = journey.is_local_url(m["published"]["url"]); m["published"]["public_verified"] = False
    _save_site(_dir(slug) / "site.json", m)
    return m["published"]["url"]

def held_pages(m):
    """Pages the public copy gate would hold (template leftovers / unfilled slots). Empty in the offline suite's template mode."""
    from . import copy_gate
    if copy_gate.fallback_allowed() or m.get("kind") == "tool": return []
    out = []
    try:
        from . import build_kit
        for p in m.get("pages") or []:
            try:
                if copy_gate.held(build_kit.page_html(m, p, live=True)): out.append(p)
            except Exception: _sw.note("sites.held_pages")
    except Exception: return []
    return out

def page_state(slug):
    """The page's lifecycle state (journey.PAGE_STATES) with its evidence history; a site built before lifecycles existed reads as preview."""
    m = _meta(slug); lc = m.get("lifecycle") or {}
    return {"state": lc.get("state") or "preview", "history": lc.get("history") or [], "indexable": bool(lc.get("indexable")),
            "robots": __import__("operator_ai.journey", fromlist=["robots_for"]).robots_for(m)}

def advance_page(slug, user, to, evidence=None):
    """Move one page through draft -> preview -> reviewed_package -> approved_publication -> submitted_deployment -> publicly_reachable ->
    domain_bound (or rolled_back), each with its evidence (journey.page_evidence_problem). Owner/creator only; persisted in site.json."""
    from . import journey
    m = _own(slug, user)
    if not (m.get("lifecycle") or {}).get("state"):
        m["lifecycle"] = {"state": "preview", "history": [{"from": None, "to": "preview", "evidence": {"legacy": True}, "by": "system", "at": m.get("created") or time.time()}]}
    journey.page_transition(m, to, evidence, by=user["username"])
    with _LOCK: _save_site(_dir(slug) / "site.json", m)
    return page_state(slug)


# F-143: a chat build is a private draft preview until the member asks for it to go live ('publish it', 'put it live'). Only an
# explicit ask in the same message publishes on build; anything else waits for 'publish it' (areas/publish_site.t_pub).
PUBLISH_ASK = re.compile(r"\b(?:publish(?:ed|ing)?|go(?:es)?[\s-]+live|(?:put|make|take|push|set|get)\s+(?:it|them|this|that|these|(?:the|my)\s+\w+(?:\s+\w+)?)\s+(?:up\s+)?(?:live|online|public)|launch\s+(?:it|them|this))\b", re.I)
_NO_PUBLISH = re.compile(r"\b(?:don'?t|do\s+not|never|not|without|before\s+you)\s+(?:\w+\s+){0,2}(?:publish|go(?:ing)?\s+live|put\s+it\s+live|launch)", re.I)
_ASKS_STATE = re.compile(r"^\s*(?:is|are|was|were|has|have|did|does|do|when|where|why|how|what|which|who|can you tell me)\b[^.!]*\?\s*$", re.I)
def is_question(text):
    """A question about state ('Is my landing page online yet?', 'Has it been published?'). Questions never act."""
    return bool(_ASKS_STATE.match(str(text or "").strip()))
def asked_to_publish(text):
    t = str(text or "")
    if is_question(t): return False
    return bool(PUBLISH_ASK.search(t)) and not _NO_PUBLISH.search(t)

def go_live(site, user, ask=None):
    """t228u: a member's build RUNS live on their own public link (the app hosts it; no files to handle).
    F-143: when the caller passes the member's request (`ask`), it publishes only if that request asked for it; otherwise the build
    stays a draft preview that only the workspace can open (draft_gate) until 'publish it'. Returns the refreshed public site; never raises."""
    try:
        if not site or site.get("kind") in ("tool", "vslf", "webr"): return site   # webrun: VSL funnels / webinars publish only through their QA-gated approval
        if ask is not None and not asked_to_publish(ask): return site   # F-143: draft until approved
        if (_meta(site["slug"]).get("published") or {}).get("url"): return {**site, **public(_meta(site["slug"]))}
        from . import oauth_connect
        base = (oauth_connect.public_base(None) or "").rstrip("/")
        if not base.startswith("https://"): return site
        a = request_change(site["slug"], user, "publish", {"base": base}, thread_id=site.get("thread_id") or _meta(site["slug"]).get("thread_id"))   # item 1: a card, never a publish
        return {**site, **public(_meta(site["slug"])), "publish_pending": {"action": a.get("id"), "status": a.get("status")}}
    except Exception:
        import traceback; traceback.print_exc(); return site

# ---------------- webinar date & time ----------------
UK = ZoneInfo("Europe/London")
_DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
_MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"]
def parse_when(text, now=None):
    """The date/time the user asked for ('next Tuesday 8pm', '12 November at 19:30', 'tomorrow 7pm'); otherwise the next Thursday 7pm UK.
    Returns {"iso", "label", "picked"}; picked=False means it is the default and the owner should confirm it."""
    now = (now or dt.datetime.now(UK)).astimezone(UK); t = (text or "").lower()
    day = None
    m = re.search(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?(" + "|".join(x[:3] for x in _MONTHS) + r")[a-z]*\b", t) or \
        re.search(r"\b(" + "|".join(x[:3] for x in _MONTHS) + r")[a-z]*\s+(\d{1,2})(?:st|nd|rd|th)?\b", t)
    if m:
        a, b = m.groups(); d_, mo = (int(a), b) if a.isdigit() else (int(b), a)
        mon = [x[:3] for x in _MONTHS].index(mo[:3]) + 1
        for y in (now.year, now.year + 1):
            try:
                cand = dt.date(y, mon, d_)
                if cand >= now.date(): day = cand; break
            except ValueError: break
    if day is None:
        m = re.search(r"\b(tomorrow|today|tonight)\b", t)
        if m: day = now.date() + dt.timedelta(days=1 if m.group(1) == "tomorrow" else 0)
    if day is None:
        m = re.search(r"\b(next\s+)?(" + "|".join(_DAYS) + r")\b", t)
        if m:
            from .dates import days_ahead, week_later
            day = now.date() + dt.timedelta(days=days_ahead(_DAYS.index(m.group(2)), now.weekday(), week_later(t)))
    hh, mm = None, 0
    m = re.search(r"\b(\d{1,2})(?:[:.](\d{2}))?\s*(am|pm)\b", t) or re.search(r"\b(?:at\s+)?([01]?\d|2[0-3])[:.]([0-5]\d)\b", t)
    if m:
        hh, mm = int(m.group(1)), int(m.group(2) or 0)
        ap = m.group(3) if m.lastindex and m.lastindex >= 3 else None
        if ap == "pm" and hh < 12: hh += 12
        if ap == "am" and hh == 12: hh = 0
        if hh > 23: hh = None
    picked = day is not None or hh is not None
    if day is None:
        ahead = (3 - now.weekday()) % 7 or 7
        if ahead < 3: ahead += 7   # at least a few days to fill the room
        day = now.date() + dt.timedelta(days=ahead)
    if hh is None: hh, mm = 19, 0
    w = dt.datetime(day.year, day.month, day.day, hh, mm, tzinfo=UK)
    return {"iso": w.isoformat(), "label": when_label(w), "picked": picked}

def when_label(w):
    if isinstance(w, str): w = dt.datetime.fromisoformat(w)
    w = w.astimezone(UK)
    tm = (f"{w.hour % 12 or 12}{':%02d' % w.minute if w.minute else ''}{'pm' if w.hour >= 12 else 'am'}")
    return f"{w.strftime('%A')} {w.day} {w.strftime('%B')} · {tm} UK time"

# ---------------- build / store ----------------
def _tenant_name():
    from . import member_context
    if member_context.FOR_CLIENT.get(): return ""
    """addendum c87a9f85 E-07: the workspace's own name before the generic "Your business" on a register page."""
    try:
        from . import tenancy
        t = tenancy.current() or {}
        n = _clean(str(t.get("name") or ""), 48)
        return "" if not n or n.lower() in ("default", "owner", "main") else n
    except Exception: _sw.note("sites._tenant_name"); return ""

# E-07: a date agreed in the build ("Date: Wed 26 Nov, 7pm" in the plan, or the build's title) goes on the page, not "to be announced"
_WHEN_LINE = re.compile(r"^\s*[-*#>]*\s*\**\s*(?:date|when|date and time|date & time|scheduled(?: for)?|live on|goes live|starts?)\b\s*\**\s*[:\-–]\s*(.{4,80})$", re.I | re.M)

def _agreed_when(ask, title, md):
    w = parse_when(ask or "")
    if w.get("picked"): return w
    for src in [title or ""] + [m.group(1) for m in _WHEN_LINE.finditer(md or "")][:3]:
        if not re.search(r"\d", src): continue
        w2 = parse_when(src)
        if w2.get("picked"): return w2
    return w

_DATED = re.compile(r"\b(?:tomorrow|tonight|" + "|".join(_DAYS) + r")\b|\b\d{1,2}(?:st|nd|rd|th)?\s+(?:of\s+)?(?:" + "|".join(x[:3] for x in _MONTHS) + r")[a-z]*\b|\b(?:" + "|".join(x[:3] for x in _MONTHS) + r")[a-z]*\s+\d{1,2}\b", re.I)
_EVENT = re.compile(r"\b(?:webinar|training|master\s?class|workshop|live (?:class|session|event)|event|go(?:es|ing)? live|host(?:ing)? it|run(?:ning)? it|date)\b", re.I)

def _chat_when(thread_id):
    """v5 P1-6: the date the member already gave for this webinar earlier in the same chat (their latest one). None when they gave none."""
    if not thread_id: return None
    try:
        from . import db
        rows = db.q("SELECT text FROM messages WHERE thread_id=? AND role='user' ORDER BY id DESC LIMIT 12", (thread_id,))
    except Exception: _sw.note("sites._chat_when"); return None
    for x in rows or []:
        t = str(x["text"] or "")
        if len(t) > 1500 or not _DATED.search(t) or not (_EVENT.search(t) or len(t.split()) <= 8): continue
        for s in re.split(r"(?<=[.!?])\s+|\n", t):
            if _DATED.search(s):
                w = parse_when(s)
                if w.get("picked"): return w
    return None

def _signup_name():
    from . import member_context
    if member_context.FOR_CLIENT.get(): return ""
    """The business name the workspace owner typed at sign-up (settings 'business'), read in the CURRENT tenant only. Never invented."""
    try:
        from . import settings
        return _clean(str((settings.get("business") or {}).get("name") or ""), 48)
    except Exception: _sw.note("sites._signup_name"); return ""

_VIDEO = re.compile(r"\bvsls?\b|\bvideo\b|sales letter|\bwatch page\b", re.I)
def _wants_video(ask, title, md=""):
    return bool(_VIDEO.search(f"{ask or ''} {title or ''}")) or bool(re.search(r"^#[^\n]*\b(?:vsl|video sales letter)\b", md or "", re.I | re.M))

OPTIN_ASK = re.compile(r"\bopt-?in\b|lead magnet|squeeze|\bfunnel\b", re.I)
NO_OPTIN = re.compile(r"\blanding page\b|\bbooking page\b|\bsales page\b|\bvsl page\b|\bone page\b|\bsingle page\b|\bwebinar\b|\bno opt-?in\b", re.I)
BOOK_ASK = re.compile(r"\bbooking (?:page|form|step)|\bbook(?:ing)?[- ]a[- ]call (?:page|form)|\bcall booking\b|\b(?:calendar|appointment|consult\w*) (?:page|form)\b", re.I)

_VIDEO_WORDS = re.compile(r"\b(?:video|watch|replay|training|webinar|vsl)\b", re.I)
def landing_tidy(c):
    """t975u: a landing page has no video. The fallback copy (and sometimes the AI's) still said 'Watch the short video', 'Is there a
    replay?' and 'the video opens straight away'. Those lines are rewritten to what really happens: a short call / the next page."""
    if c.get("video"): return c
    eb = str(c.get("eyebrow") or "")
    if _VIDEO_WORDS.search(eb): c["eyebrow"] = re.sub(r"(?i)^.*?\bfor\b\s+", "For ", eb, count=1) if re.search(r"(?i)\bfor\b", eb) else "Free to book"
    c["how"] = ["Have a short call to talk it through" if _VIDEO_WORDS.search(str(x)) else x for x in (c.get("how") or [])]
    swap = iter([{"q": "What happens on the call?", "a": "We talk through where you are now and what you want, and say honestly whether it's a fit."},
                 {"q": "Is there any obligation?", "a": "No. If it isn't a fit, we'll say so."}])
    faq = []
    for x in c.get("faq") or []:
        if isinstance(x, dict) and _VIDEO_WORDS.search(f"{x.get('q')} {x.get('a')}"):
            x = next(swap, None)
        if x: faq.append(x)
    c["faq"] = faq
    if _VIDEO_WORDS.search(str(c.get("optin_sub") or "")): c["optin_sub"] = "Pop your details in and the next page opens straight away."
    if _VIDEO_WORDS.search(str(c.get("optin_head") or "")): c["optin_head"] = re.sub(r"(?i)\b(?:the\s+)?(?:free\s+)?(?:video|training|webinar|vsl)\b", "the plan", c["optin_head"])
    return c

def is_landing(m):
    """A page set whose first page is a landing page (copy only, no video). Its public address says /landing, not /watch."""
    c = m.get("copy") or {}
    return m.get("kind") == "vsl" and (m.get("pages") or [""])[0] == "watch" and bool(c.get("landing")) and not c.get("video")

def page_path(m, p):
    """The URL segment a page is served at: audit 596beae5 item 30 (a published landing page was served at /s/<slug>/watch)."""
    return "landing" if p == "watch" and is_landing(m) else p

def page_label(m, p):
    c = m.get("copy") or {}
    if p == "apply" and c.get("booking"): return "Booking page"
    return "Landing page" if p == "watch" and c.get("landing") and not c.get("video") else LABEL.get(p) or {"registered": "You're registered", "room": "Webinar room", "replay": "Replay", "register": "Registration"}.get(p, p.replace("-", " ").title())   # webrun pages

def build(kind, user, md, title, deliverable_id=None, thread_id=None, lock=None, ask="", facts=None):
    kind = kind if kind in PAGES else "webinar"
    try:
        prof = member_context.profile(user["username"])
    except Exception: prof = {}
    from . import webinar_copy
    if kind == "webinar":
        price, _ = webinar_copy.supplied(ask, prof, user)
        if price:
            prof = {**prof, "price": price}
    if facts: prof = {**prof, **{k: v for k, v in facts.items() if v}}   # t936u (B): details the member spelled out in the ask win over the saved profile
    from . import market_patterns, audience_locale, funnel_language
    lang, region = audience_locale.resolve(prof, ask)
    market = market_patterns.collect(user, prof, ask or "")
    market.update(language=lang, region=region)
    if cid := member_context.FOR_CLIENT.get():
        selected = member_context._client(user["username"], cid)
        prof = {**prof, "business_name": selected["facts"].get("business_name") or selected["name"]}
    c, ai = copy_for(kind, md, prof, lock or {}, title, ask, instruction=market_patterns.direction(market))
    try:   # funnelpro: one design system per member (STANDARDS S-P3/S-P7/S-X1); two members never share the same page skeleton
        from . import design_system as DS   # design-variety: the member's persisted system, so all their pages and ads match
        design = DS.for_member(user["username"], prof, brand=c.get("brand") or "", named_colour=c.get("accent"))
        c["accent"] = design["accent"]
    except Exception:
        design = None
    if facts and facts.get("business_name") and not (lock or {}).get("brand"):
        c["brand"] = _clean(facts["business_name"], 60) or c["brand"]
    if kind == "webinar":
        c = webinar_copy.page(c, ask, prof, user)
    when = _agreed_when(ask, title, md) if kind == "webinar" else None
    if when and not when.get("picked"): when = _chat_when(thread_id) or when
    if when and when.get("picked"): c["when_label"] = when["label"]   # master I-3: a date the member never chose is never printed on the page
    if kind == "vsl" and BOOK_ASK.search(ask or ""): c["booking"] = True   # t214: "a landing page and a booking page": the call step is a booking request page
    if kind == "vsl" and not _wants_video(ask, title, md): c["landing"] = True; landing_tidy(c)   # fix3 #3: "a landing page / funnel for my offer" isn't a VSL; no empty "Your VSL plays here" box
    if kind == "vsl" and c.get("landing"):
        from . import funnel_studio
        c["experience"] = funnel_studio.profile(ask, c)
        # Accent and type follow the client's kit unless this particular brief asks for a change.
        tweak = DS.parse_tweak(ask) if design else None
        if tweak and any(k in tweak for k in ("mode", "pair_kind", "fonts", "colours", "regenerate")):
            pins = {k: design[k] for k in ("mode", "accent", "pair") if k in design and not tweak.get("regenerate")}
            if tweak.get("pair_kind") or tweak.get("fonts"): pins.pop("pair", None)
            if tweak.get("colours"): pins.pop("accent", None)
            design = DS.generate(prof, c["brand"], nonce=secrets.randbits(32), lock={**pins, **tweak})
            c["accent"] = design["accent"]
        funnel_studio.compose(c, ask or "", design, market, secrets.token_hex(12))
        from . import page_composer
        from . import freeform_page
        if freeform_page.automatic(ask or ""):
            freeform_page.initial(c,ask or "",market)
        else:
            c.pop("composition_plan",None)
            c["composition"] = page_composer.suggest(c, ask, market, scope=(_tid(), user["username"],member_context.FOR_CLIENT.get()))
    funnel_language.prepare(c, kind, lang)
    pages = list(PAGES[kind])
    if kind == "vsl" and OPTIN_ASK.search(ask or "") and not NO_OPTIN.search(ask or ""): pages = ["optin"] + pages   # build1: "build me a funnel" = opt-in, sales/VSL, apply/book, thank-you
    slug = secrets.token_hex(6)
    d = root() / slug; d.mkdir(parents=True, exist_ok=False)
    if c.get("landing") and str(title or "").strip().lower() in ("", "vsl page", "vsl funnel"):
        title = c.get("headline") or "Landing page"
    meta = {"slug": slug, "kind": kind, "for_client": member_context.FOR_CLIENT.get(), "market_review": market, "title": _clean(title, 120) or ("Webinar funnel" if kind == "webinar" else "VSL page"), "tenant": _tid(), "username": user["username"],
            "deliverable_id": deliverable_id, "thread_id": thread_id, "created": time.time(), "pages": pages, "copy": c, "ai": ai, "brand": c["brand"], "when": when,
            **({"design": design} if design else {})}
    if kind == "webinar" and webinar_copy.variant(ask):
        meta["variant"] = webinar_copy.variant(ask)
    if kind == "webinar" and engine_on():   # master prompt Appendix F: competitor-modelled engine (off unless OPERATOR_FUNNEL_ENGINE=1)
        try:
            eng = engine_build(slug, d, prof, c, when, user)
            meta["engine"] = eng; meta["pages"] = ["register", "confirm"]
        except Exception as ex:
            print("funnel engine failed, using the classic builder:", type(ex).__name__)
    _save_site(d / "site.json", meta)
    from . import sample_scope; sample_scope.own("site", slug)
    from . import turn_evidence
    site = public(meta)
    turn_evidence.record_site(site["url"], site["zip"], *(p["url"] for p in site["pages"]))
    return site

def engine_on(): return os.environ.get("OPERATOR_FUNNEL_ENGINE", "0").strip() == "1"

def _engine_others(limit=200):
    out, tid = [], _tid()
    for f in sorted(root().glob("*/site.json"), key=lambda x: -x.stat().st_mtime)[:limit]:
        try: m = json.loads(f.read_text()); fp = (m.get("engine") or {}).get("fingerprint")
        except Exception: _sw.note("sites._engine_others"); continue
        if fp and m.get("tenant") != tid: fp = {k: fp[k] for k in ("variants", "identity", "ref_id", "niche") if k in fp}   # P9 #18: structure only across workspaces
        if fp: out.append(fp)
    return out

def engine_intake(prof, c, when, slug):
    prof = prof or {}
    ev = {"start": when["iso"], "tz": prof.get("timezone") or "Europe/London", "tz2": prof.get("timezone2") or "", "minutes": 60,
          "replay": prof.get("replay_policy") or "none", "title": c.get("headline") or "Live training"} if when and when.get("iso") else None
    return {"niche": prof.get("niche") or "", "offer": prof.get("offer") or "", "audience": prof.get("audience") or prof.get("ideal_client") or "",
            "outcome": prof.get("outcome") or prof.get("promise") or "", "mechanism": prof.get("mechanism") or "", "brand": c.get("brand") or "",
            "host_name": prof.get("name") or prof.get("host_name") or "", "bio": prof.get("bio") or "", "photos": prof.get("photos") or [],
            "proof": prof.get("proof") or [], "timeframe": prof.get("timeframe") or "", "meta_pixel_id": prof.get("meta_pixel_id"), "gtm_id": prof.get("gtm_id"),
            "event": ev, "brand_colour": c.get("accent"), "register_action": f"/s/{slug}/engine-register", "confirm_url": f"/s/{slug}/confirm",
            "demo": bool(prof.get("demo") or prof.get("sample")), "countries": prof.get("countries") or ["GB"], "funnel_type": "webinar",
            "links_text": " ".join(str(prof.get(k) or "") for k in ("competitors", "links")).strip()}   # P9 #18: their saved competitors and pasted links first

def engine_build(slug, d, prof, c, when, user):
    from .funnel_engine import engine as EN
    intake = engine_intake(prof, c, when, slug)
    r = EN.build(intake, _tid(), member={"proof": intake["proof"]}, others=_engine_others(), owner=(user or {}).get("role") == "owner")
    (d / "engine").mkdir(exist_ok=True)
    for role, h in r["pages"].items(): (d / "engine" / f"{role}.html").write_text(h, encoding="utf-8")
    if r.get("ics"): (d / "engine" / "event.ics").write_text(r["ics"], encoding="utf-8")
    g = r["gate"]
    return {"v": 1, "ref_id": r["blueprint"]["ref_id"], "gate": {k: g[k] for k in ("ok", "failed", "structure", "truth", "distinctness")} | {"originality": {"ok": g["originality"]["ok"], "problems": g["originality"]["problems"][:5]}},
            "todos": r["todos"], "why": r["why"], "sources": r["sources"], "publishable": r["publishable"], "demo": r["demo"], "flagged": r["flagged"],
            "fingerprint": r["fingerprint"]}

ENGINE_CSP = ("default-src 'none'; style-src 'unsafe-inline'; font-src 'self' data:; img-src 'self' data: https:; script-src 'unsafe-inline' https://connect.facebook.net "
              "https://www.googletagmanager.com; connect-src 'self' https://www.facebook.com https://www.google-analytics.com; form-action 'self'; frame-ancestors 'self'; base-uri 'none'")

def public(m):
    base = f"/s/{m['slug']}"
    return {"slug": m["slug"], "kind": m["kind"], "title": m["title"], "brand": m.get("brand"), "created": m["created"], "ai": m.get("ai"),
            "url": f"{base}/{page_path(m, m['pages'][0])}", "pages": [{"key": p, "label": page_label(m, p), "url": f"{base}/{page_path(m, p)}"} for p in m["pages"]],
            "zip": f"/api/assistant/sites/{m['slug']}/zip", "submissions": _count(m["slug"]), "when": m.get("when"),
            "published": None if m.get("archived") else m.get("published"), "unpublished_at": m.get("unpublished_at"), "domain": m.get("domain"), "accent": (m.get("copy") or {}).get("accent"), "pay_url": (m.get("copy") or {}).get("pay_url"),
            "versions": [{"index": i, "at": v.get("at"), "instruction": v.get("instruction") or ""} for i, v in enumerate(m.get("versions") or [])], "last_instruction": m.get("last_instruction") or "",
            **({"login": _login_state(m)} if m.get("kind") == "tool" else {}), "kit": _kit(m),
            **({"fields": {k: str((m.get("copy") or {}).get(k) or "") for k in ("headline", "sub", "cta", "eyebrow", "brand")}} if m.get("kind") in ("vsl", "webinar") else {})}   # t974u: the card's Edit text form

def _kit(m):
    if m.get("kind") in ("vslf", "webr"): return None   # vslfunnel.py / webinarrun.py has its own single download
    try:
        from . import build_kit
        return build_kit.summary(m)
    except Exception as ex:
        print("kit summary failed:", type(ex).__name__); return None

def _login_state(m):
    from . import app_logins
    return app_logins.state(m)

def _count(slug):
    f = root() / slug / "submissions.jsonl"
    if not f.exists(): return 0   # t963u: no submissions yet is normal, not an error (was hundreds of "swallowed" log lines an hour)
    try: return sum(1 for _ in f.open())
    except OSError: _sw.note("sites._count"); return 0

_IDX: dict = {}   # site.json path -> (mtime, tenant): one stat per site per call instead of a JSON read, and no global top-200 cut
def for_deliverable(did):
    """build1: the newest site in this workspace built from deliverable `did` (older builds were never stamped on the deliverable)."""
    tid, best = _tid(), None
    for f in root().glob("*/site.json"):
        try: m = json.loads(f.read_text())
        except Exception: _sw.note("sites.for_deliverable"); continue
        if m.get("tenant") == tid and str(m.get("deliverable_id") or "") == str(did) and (not best or m.get("created", 0) > best.get("created", 0)): best = m
    return best["slug"] if best else None

def mine(u):
    out, tid, live = [], _tid(), set()
    files = []
    for f in root().glob("*/site.json"):
        try: mt = f.stat().st_mtime
        except OSError: _sw.note("sites.mine"); continue
        k = str(f); live.add(k); hit = _IDX.get(k)
        if not hit or hit[0] != mt:
            try: hit = (mt, json.loads(f.read_text()).get("tenant"))
            except Exception: _sw.note("sites.mine"); continue
            _IDX[k] = hit
        if hit[1] == tid: files.append((mt, f))
    for k in [k for k in _IDX if k not in live]: _IDX.pop(k, None)
    from . import sample_scope; _hid = sample_scope.hidden("site")
    for _, f in sorted(files, key=lambda x: -x[0])[:200]:   # this workspace's newest 200
        try: m = _tid_int(_recover(json.loads(f.read_text())))
        except Exception: _sw.note("sites.mine"); continue
        if m.get("tenant") != tid: continue
        if u["role"] not in ("owner", "coach") and m.get("username") != u["username"]: continue
        if m.get("slug") in _hid: continue   # another sample visitor's build, or an expired one
        if m.get("archived"): continue   # fix6 t214: a deleted tracker leaves the lists (files kept so it can be restored)
        out.append(public(m))
    return out

def unpublish(slug, u):
    """Fix prompt v2 P0: take a page off the public web and KEEP it the owner's. Visitors get 404 (draft_gate: no `published`); the owner
    still sees it in their list (published: null) and can preview it logged in. Only an explicit publish puts it back."""
    m = _own(slug, u)
    if m.get("kind") in ("webr", "webinar"): m["unpublished"] = True   # webinarrun.suppressed() / webinar_system.suppress_reason(): no reminders
    if m.get("webinar"):   # master I-3: a light webinar's pending reminder drafts are withdrawn with the page
        try:
            from . import webinar_system as _W; _W.withdraw_pending(m["webinar"], by=u.get("username") or "owner", why="page unpublished")
        except Exception: _sw.note("sites.unpublish")
    m.update(published=None, unpublished_at=time.time(), archived=False, archived_at=None)
    lc = m.get("lifecycle")
    if isinstance(lc, dict): lc["indexable"] = False
    with _LOCK: _save_site(root() / slug / "site.json", m)
    return m

def archive(slug, u, on=True):
    """fix6 t214: 'delete that tracker' takes it offline and out of the lists; the files stay so 'bring it back' can restore it."""
    m = _own(slug, u); m["archived"] = bool(on); m["archived_at"] = time.time() if on else None
    with _LOCK: _save_site(root() / slug / "site.json", m)
    return m

def archived(u, tid=None):
    out = []
    for f in root().glob("*/site.json"):
        try: m = json.loads(f.read_text())
        except Exception: _sw.note("sites.archived"); continue
        if m.get("tenant") == _tid() and m.get("archived") and (u["role"] in ("owner", "coach") or m.get("username") == u["username"]): out.append(m)
    out.sort(key=lambda m: -(m.get("archived_at") or 0))
    return [m for m in out if m.get("thread_id") == tid] + [m for m in out if m.get("thread_id") != tid]

def _own(slug, u):
    m = _meta(slug)
    if m.get("tenant") != _tid() or (u["role"] not in ("owner", "coach") and m.get("username") != u["username"]): raise HTTPException(404, "not found")
    from . import sample_scope
    if not sample_scope.visible("site", slug): raise HTTPException(404, "not found")
    return m

def _live_base():
    """t1042u: exported pages keep their backend. Forms in a downloaded copy post to the hosted /s/<slug>/submit route, so every entry
    still lands in the workspace (Leads, follow-ups, any connected CRM) wherever the files are hosted."""
    b = (os.environ.get("OPERATOR_PUBLIC_URL") or "https://mbangai.com").strip().rstrip("/")
    return b if b.startswith("https://") or b.startswith("http://") else "https://mbangai.com"

def zip_bytes(m):
    slug = m.get("slug") or ""
    submit_url = f"{_live_base()}/s/{slug}/submit"
    if m.get("kind") == "tool":
        from . import tools_builder
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            h = tools_builder.render(m, "app")
            if slug: h = h.replace(f'action="/s/{slug}/submit"', f'action="{submit_url}"')
            z.writestr("index.html", h)
            z.writestr("README.txt", "A single-page tool built in your MBang AI workspace. Upload index.html to any host.\n"
                       f"Its form still posts to {submit_url}, so entries keep landing in your workspace once the tool is published.\n")
        return buf.getvalue()
    names = {p: ("index.html" if i == 0 else f"{p}.html") for i, p in enumerate(m["pages"])}
    def act(p):
        if p == "submit": return submit_url if slug else "confirm.html"   # t1042u: the exported form stays wired to a real next step
        return names.get(p, "index.html")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for p in m["pages"]:
            from . import photo_placement
            h = photo_placement.page(m,p,finish(m, render(m["kind"], p, m["copy"], act)))
            if not slug and p in ("register", "apply", "optin"): h = h.replace('action="#"', f'action="{names["watch" if p == "optin" else "confirm"]}"').replace('method="post"', 'method="get"')
            z.writestr(names[p], h)
        z.writestr("README.txt", "Built in your MBang AI workspace. Upload these files to any host (your own domain, Netlify, WordPress, anywhere).\n"
                   + (f"Every form still posts to {submit_url}, so each lead is saved in your workspace and follows your connected CRM and\n"
                      "follow-ups, exactly like the hosted page. Publish the page in MBang AI first so the form accepts entries.\n" if slug else
                      "Connect the forms to your email tool or CRM before you go live.\n"))
    return buf.getvalue()

# ---------------- routes ----------------
_HDR = {"X-Robots-Tag": "noindex", "Cache-Control": "no-store", "Referrer-Policy": "no-referrer", "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; font-src 'self' data:; img-src 'self' data:; form-action 'self'; frame-ancestors 'self'; base-uri 'none'"}
# funnelpro: self-hosted OFL fonts for the design engine (no third-party requests on member pages)
@router.get("/fx/fonts/{name}.woff2", include_in_schema=False)
def fx_font(name: str):
    from fastapi.responses import FileResponse
    from pathlib import Path
    if not re.fullmatch(r"[a-z0-9]+", name or ""): raise HTTPException(404, "not found")
    f = Path(__file__).parent / "static" / "fonts" / f"{name}.woff2"
    if not f.is_file(): raise HTTPException(404, "not found")
    return FileResponse(f, media_type="font/woff2", headers={"Cache-Control": "public, max-age=31536000, immutable", "Access-Control-Allow-Origin": "*"})

@router.get("/s/{slug}", include_in_schema=False)
@router.get("/s/{slug}/", include_in_schema=False)
def site_root(slug: str, request: Request):
    try: m = _meta(slug)
    except (OSError, ValueError): raise HTTPException(404, "not found")
    draft_gate(m, request)   # c87 E-17: an unpublished/removed page is one 404 here, never a redirect into a 404
    if not m.get("pages"): raise HTTPException(404, "not found")
    qs = request.url.query if m.get("kind") in ("vslf", "webr") else ""   # vslfn: ad UTMs survive the short link
    return RedirectResponse(f"/s/{slug}/{page_path(m, m['pages'][0])}" + (f"?{qs}" if qs else ""))
def draft_gate(m, request):
    """Launch v2 CP-01 (Junior, 12 Nov): the ONE place that decides who may see a hosted page. Public only when the member has
    published it (the publish path is the QA-approved one) and not taken it offline. A draft is the owner's: their own login
    (owner/coach of that workspace, or the member who built it) sees it; anyone else gets 404, so drafts can't be enumerated.
    A "PREVIEW" banner is not access control. OPERATOR_DRAFT_PREVIEW_OPEN=1 exists only for the offline test suite."""
    if not m or m.get("archived"): raise HTTPException(404, "not found")
    if m.get("published"): return "public"
    if __import__("os").environ.get("OPERATOR_DRAFT_PREVIEW_OPEN") == "1": return "test-open"
    u = None
    try:
        from . import auth; u = auth.current(request)
    except Exception: u = None
    if u and m.get("tenant") == _tid() and (u.get("role") in ("owner", "coach") or m.get("username") == u.get("username")): return "owner"
    raise HTTPException(404, "not found")

@router.get("/s/{slug}/{page}", include_in_schema=False)
def site_page(slug: str, page: str, request: Request, e: str = ""):
    """Stress test 12 Nov: a public page that still carries template leftovers or unfilled slots is held, not served."""
    _m0 = _meta(slug); draft_gate(_m0, request)
    if is_landing(_m0):   # item 30: the landing page lives at /landing; an old /watch link still reaches it (permanent redirect)
        if page == "watch": return RedirectResponse(f"/s/{slug}/landing" + (f"?{request.url.query}" if request.url.query else ""), status_code=308)
        if page == "landing": page = "watch"
    resp = _site_page(slug, page, request, e)
    if isinstance(resp, HTMLResponse) and resp.status_code == 200:
        from . import member_face
        resp.body = member_face.public_html(resp.body.decode("utf-8")).encode()
        resp.headers["content-length"] = str(len(resp.body))
    try:
        if isinstance(resp, HTMLResponse) and resp.status_code == 200:
            from . import copy_gate
            if copy_gate.held(resp.body.decode("utf-8", "ignore")) and not copy_gate.fallback_allowed():   # offline suite: template pages by design
                return HTMLResponse(copy_gate.PAGE_HELD, status_code=200, headers={**_HDR, "X-Robots-Tag": "noindex, nofollow"})   # fix 13 Nov: not an outage
    except Exception: _sw.note("sites.site_page")
    return resp
WEBINAR_ALIASES = ("watch", "room", "live", "join", "registration", "signup", "sign-up")
_PAGE_LINK = re.compile(r"(/s/([0-9a-f]{12})/)(watch|room|live|join|register|registered|replay|confirm|apply|optin|landing|book|received|thanks|thank-you)\b")

def real_links(text):
    """v5 P1-6: a reply never hands out a page address its site does not have; it gives the site's first page instead."""
    if not isinstance(text, str) or "/s/" not in text: return text
    def fix(x):
        try: m = _meta(x[2])
        except HTTPException: return x[0]
        if m.get("kind") not in PAGES: return x[0]   # the hosted VSL and webinar builds route their own names
        pages = [page_path(m, p) for p in m.get("pages") or []]
        return x[0] if not pages or x[3] in pages or x[3] in ("thanks", "thank-you") else x[1] + pages[0]
    return _PAGE_LINK.sub(fix, text)

def _site_page(slug, page, request, e=""):
    m = _meta(slug)
    from . import billing_state   # billing v2 B8: 30 days after an unpaid downgrade, live pages show a neutral "paused" page
    if billing_state.funnels_paused(): return HTMLResponse(billing_state.PAUSED_HTML, status_code=503, headers=_HDR)
    if m.get("kind") == "vslf":   # vslfn: the done-for-you VSL funnel renders and routes itself
        from . import vslfunnel
        return vslfunnel.page(m, page, request)
    if m.get("kind") == "webr":   # webrun: the done-for-you webinar renders, hosts and runs itself
        from . import webinarrun
        return webinarrun.page(m, page, request)
    alias = {"thanks": "confirm", "thank-you": "confirm", "thankyou": "confirm", "index": m["pages"][0], "index.html": m["pages"][0]}.get(page)
    if page not in m["pages"] and alias in m["pages"]: return RedirectResponse(f"/s/{slug}/{alias}")   # common hand-typed names
    if m.get("kind") == "webinar" and page not in m["pages"] and page in WEBINAR_ALIASES and not m.get("archived"):   # v5 P1-6: a shared /watch link opens the first real page
        return RedirectResponse(f"/s/{slug}/{m['pages'][0]}" + (f"?{request.url.query}" if request.url.query else ""))
    if page not in m["pages"] or m.get("archived"): raise HTTPException(404, "not found")
    if m.get("kind") == "tool":   # 'build me a tool': sandboxed mini-app (tools_builder.py), opaque origin, no cookies/API/network
        from . import tools_builder, app_logins
        h = tools_builder.html_for(m, page)
        if app_logins.on(m):   # optional sign-in (app_logins.py): the owner chose who can use this app
            name = app_logins.who(m, request.cookies.get(app_logins.cookie_name(slug)))
            if not name: return RedirectResponse(f"/s/{slug}/login", status_code=303)
            h = app_logins.decorate(m, h, name)
        return HTMLResponse(h, headers={**_HDR, "Content-Security-Policy": tools_builder.TOOL_CSP})
    if m.get("engine") and page in ("register", "confirm"):
        f = _dir(slug) / "engine" / f"{page}.html"
        if f.is_file():
            from . import photo_placement
            return HTMLResponse(photo_placement.page(m,page,f.read_text(encoding="utf-8")), headers={**_HDR, "Content-Security-Policy": ENGINE_CSP + f"; frame-src {FRAME_SRC}"})
    def act(p): return f"/s/{slug}/{p}"
    from . import photo_placement
    h = photo_placement.page(m,page,finish(m, _render_as_site(m, page, act)))
    if page == "confirm" and m.get("webinar"):   # webinar_system: calendar file + the registrant's own room link
        from . import webinar_system as _W
        h = h.replace('<div class="steps">', _W.confirm_block(m["webinar"], request.query_params.get("r", "")) + '<div class="steps">', 1)
    if e == "email": h = h.replace("<body>", '<body><div role="alert" style="background:#fff4e5;color:#7a4b00;text-align:center;padding:12px 16px;font-size:15px;font-weight:600">That email doesn\'t look right. Check it and try again.</div>', 1)
    hd = dict(_HDR)
    if (m.get("copy") or {}).get("video"): hd["Content-Security-Policy"] += f"; frame-src {FRAME_SRC}"
    from . import funnel_studio
    return HTMLResponse(h, headers=funnel_studio.page_headers(hd, h))
@router.post("/s/{slug}/tracking-consent", include_in_schema=False)
async def site_tracking_consent(slug: str, request: Request):
    m = _meta(slug); draft_gate(m, request)
    if not m or m.get("kind") not in ("vslf", "webr") or m.get("archived"): raise HTTPException(404, "not found")
    from . import vslfunnel
    return await vslfunnel.tracking_choice(m, request)

@router.post("/s/{slug}/engine-register", include_in_schema=False)
async def site_engine_register(slug: str, request: Request):
    draft_gate(_meta(slug), request)
    """Funnel-engine registration (JSON). The page fires Lead/CompleteRegistration only after this returns ok, so visiting the
    thank-you page never counts as a conversion."""
    from fastapi.responses import JSONResponse
    m = _meta(slug)
    if not m.get("engine") or m.get("archived"): raise HTTPException(404, "not found")
    raw = await request.body()
    if len(raw) > 8000: raise HTTPException(413, "too large")
    try: form = json.loads(raw.decode("utf-8", "ignore") or "{}")
    except ValueError: return JSONResponse({"ok": False, "error": "Please check your details and try again."}, status_code=400)
    if not isinstance(form, dict): return JSONResponse({"ok": False, "error": "Please check your details and try again."}, status_code=400)
    fields = {re.sub(r"[^a-z0-9_]", "", str(k).lower())[:30]: str(v)[:500] for k, v in list(form.items())[:12] if k}
    if fields.pop("website", ""): return JSONResponse({"ok": True, "next": f"/s/{slug}/confirm"})   # honeypot
    if not re.match(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[a-z]{2,}$", fields.get("email", "").strip(), re.I):
        return JSONResponse({"ok": False, "error": "That email doesn't look right. Check it and try again."}, status_code=400)
    if fields.get("consent") not in ("1", "on", "true"): return JSONResponse({"ok": False, "error": "Tick the box so we can email you the link."}, status_code=400)
    with _LOCK:
        if _count(slug) >= MAX_SUBS: return JSONResponse({"ok": False, "error": "Registration is closed for this preview."}, status_code=429)
        with (root() / slug / "submissions.jsonl").open("a") as f:
            f.write(json.dumps({"page": "register", "fields": fields, "at": time.time(), "via": "engine"}) + chr(10))
    try:
        from . import autofunnel; autofunnel.capture_lead(m, "register", fields, [])
    except Exception as ex: print("engine lead capture failed:", type(ex).__name__)
    return JSONResponse({"ok": True, "next": f"/s/{slug}/confirm"})

@router.post("/s/{slug}/submit", include_in_schema=False)
async def site_submit(slug: str, request: Request):
    m = _meta(slug); draft_gate(m, request)   # launch v2 CP-01: a draft's form never works for a stranger
    if m.get("kind") == "vslf":
        from . import vslfunnel
        return await vslfunnel.submit(m, request)
    if m.get("kind") == "webr":
        from . import webinarrun
        return await webinarrun.submit(m, request)
    if m.get("archived"): raise HTTPException(404, "not found")
    raw = await request.body()
    if len(raw) > 20000: raise HTTPException(413, "too large")
    from urllib.parse import parse_qs
    form = {k: v[0] for k, v in parse_qs(raw.decode("utf-8", "ignore"), keep_blank_values=True).items()}
    page = form.pop("_page", "")
    page = page if page in m["pages"] else m["pages"][0]
    nxt = "thanks" if m.get("kind") == "tool" else "confirm"
    if page == "optin" and "watch" in m["pages"]: nxt = "watch"   # build1: the opt-in opens the VSL / sales page
    if form.pop("website", ""): return RedirectResponse(f"/s/{slug}/{nxt}", status_code=303)   # bot honeypot: pretend it worked, store nothing
    who = None
    if m.get("kind") == "tool":
        from . import app_logins
        tok = form.pop("_who", "")
        if app_logins.on(m):
            who = app_logins.who(m, tok) or app_logins.who(m, request.cookies.get(app_logins.cookie_name(slug)))
            if not who: return RedirectResponse(f"/s/{slug}/login", status_code=303)
            if m.get("tool") in ("kpi", "custom"): nxt = "app"   # a signed-in tracker goes straight back to the visitor's updated log
    fields = {re.sub(r"[^a-z0-9_]", "", k.lower())[:30]: str(v)[:2000] for k, v in list(form.items())[:20] if k}
    if not any(v.strip() for v in fields.values()): return RedirectResponse(f"/s/{slug}/{page}", status_code=303)
    if fields.get("email") and not re.match(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[a-z]{2,}$", fields["email"].strip(), re.I):
        return RedirectResponse(f"/s/{slug}/{page}?e=email", status_code=303)
    qs = (m.get("copy") or {}).get("questions") or []
    answers = [{"q": qs[int(k[1:]) - 1], "a": v} for k, v in fields.items() if re.fullmatch(r"q\d", k) and 0 < int(k[1:]) <= len(qs) and v.strip()]
    if answers: fields = {k: v for k, v in fields.items() if not re.fullmatch(r"q\d", k)}
    with _LOCK:
        if _count(slug) >= MAX_SUBS: raise HTTPException(429, "This preview has reached its entry limit")
        with (root() / slug / "submissions.jsonl").open("a") as f:
            f.write(json.dumps({"page": page, "fields": fields, **({"answers": answers} if answers else {}), **({"user": who} if who else {}), "at": time.time()}) + "\n")
    if m.get("webinar") and page == "register" and fields.get("email"):   # webinar_system: straight onto the registrant list, then their own confirm page
        from . import webinar_system as _W
        try:
            r = _W.register(m["webinar"], fields.get("name") or fields.get("first_name") or "", fields["email"], fields.get("phone", ""), "registration page")
            try:   # t215u: a registrant is a lead too (Leads page + follow-up system), and their show-up reminders queue for approval
                from . import autofunnel; autofunnel.capture_lead(m, page, fields, answers)
            except Exception as ex: print("webinar lead capture failed:", type(ex).__name__)
            try: _W.queue_person(m["webinar"], r)
            except Exception as ex: print("webinar reminder queue failed:", type(ex).__name__)
            return RedirectResponse(f"/s/{slug}/{nxt}?r={r['token']}", status_code=303)
        except Exception: _sw.note("sites.site_submit")
    if (m.get("kind") != "tool" and not m.get("webinar")) or (m.get("tool") == "form" and ((m.get("params") or {}).get("form") or {}).get("leads")):   # domains-v1: funnel form entries also land in the workspace lead pipeline (leads table, the site's own tenant)
        try:
            from . import autofunnel; autofunnel.capture_lead(m, page, fields, answers)
        except Exception as ex: print("site lead capture failed:", type(ex).__name__)
    return RedirectResponse(f"/s/{slug}/{nxt}", status_code=303)

@router.get("/api/mbang/sites")
def list_sites(u=Depends(R("mbang"))): return {"sites": mine(u)}
@router.post("/api/mbang/sites/{slug}/unpublish")
def site_unpublish(slug: str, u=Depends(R("mbang"))):
    """Stress test 12 Nov (C6): a member takes a funnel, webinar or page offline. Every /s/ page then 404s; the files stay so
    /republish brings it back. Owner/coach for any page in the workspace, a member for their own (sites._own)."""
    m = unpublish(slug, u)
    try:
        from . import db as _db; _db.audit(u["username"], "site_unpublished", slug, m.get("kind") or "")
    except Exception: _sw.note("sites.site_unpublish")
    return {"ok": True, "slug": slug, "published": None, "archived": False,
            "message": "Taken offline. Visitors now see 'not found'. It stays in your list and you can still preview it while logged in. Press Publish to put it live again."}
@router.post("/api/mbang/sites/{slug}/publish")
def site_publish(slug: str, request: Request, u=Depends(R("mbang"))):
    """Fix 13 Nov (P0 funnels): the owner's explicit 'go live' for any page they own (was a 404). Never implicit: only this tap (or the
    card's Approve & go live) publishes. VSL funnels and webinars keep their own QA-gated approval; other pages are hosted here. A page
    taken offline with /unpublish is restored first. Live pages stay noindex until the member asks otherwise."""
    m = _own(slug, u)
    if m.get("archived"): archive(slug, u, False)
    if m.get("unpublished"):   # an explicit publish lifts the webinar's unpublished hold
        m = _meta(slug); m["unpublished"] = False
        with _LOCK: _save_site(root() / slug / "site.json", m)
    kind = m.get("kind")
    try:
        if kind == "vslf":
            from . import vslfunnel; vslfunnel.request_publish(slug, u)
        elif kind == "webr":
            from . import webinarrun; webinarrun.request_publish(slug, u)
        elif kind == "tool": raise ValueError("A tool goes live from its own card.")
        elif not (_meta(slug).get("published") or {}).get("url"):
            from . import oauth_connect
            pre_publish_check(slug, u)   # the same refusals publish_hosted gives, before a card is made
            act = request_change(slug, u, "publish", {"base": (oauth_connect.public_base(request) or "").rstrip("/")}, tap=True)
            if act.get("status") == "awaiting":   # not the workspace owner: the card waits for the owner's tap, nothing is public
                return {"ok": False, "slug": slug, "published": False, "pending": True, "action": act.get("id"),
                        "message": "Sent for approval. It goes live when the workspace owner taps Approve on its card; nothing is public yet."}
            if act.get("status") == "failed": raise ValueError(((act.get("error") or {}).get("message")) if isinstance(act.get("error"), dict) else "It didn't publish.")
    except ValueError as e: raise HTTPException(400, str(e))
    m = _meta(slug); pub = m.get("published") or {}
    try:
        from . import db as _db; _db.audit(u["username"], "site_published", slug, kind or "")
    except Exception: _sw.note("sites.site_publish")
    if not pub:
        return {"ok": False, "slug": slug, "published": False, "message": "Approved, but it isn't live yet. Open its card to finish going live."}
    first = page_path(m, (m.get("pages") or [""])[0])   # round on 53d72055, D-3: the route that is served (was the stored page name, /watch for a landing page)
    return {"ok": True, "slug": slug, "published": True, "url": pub.get("url") or f"/s/{slug}/{first}", "path": f"/s/{slug}/{first}", "noindex": True,
            "message": "Live: logged-out visitors can open it now. It stays out of search engines until you ask. Unpublish takes it offline again."}
@router.post("/api/mbang/sites/{slug}/republish")
def site_republish(slug: str, u=Depends(R("mbang"))):
    """Fix prompt v2 P0: 'restore' brings a page back to the owner's list as an unpublished draft. It never goes public by itself;
    the explicit POST /publish does that."""
    return _bring_back(slug, u)

def _bring_back(slug, u):
    m = _own(slug, u)
    if m.get("archived") or m.get("unpublished_at"):
        m.update(archived=False, archived_at=None, published=None)
        with _LOCK: _save_site(root() / slug / "site.json", m)
    try:
        from . import db as _db; _db.audit(u["username"], "site_restored", slug, m.get("kind") or "")
    except Exception: _sw.note("sites._bring_back")
    return {"ok": True, "slug": slug, "archived": False, "published": None,
            "message": "Back in your list as an unpublished draft. Visitors still see 'not found' until you press Publish."}
@router.get("/api/mbang/sites/{slug}/submissions")
def site_subs(slug: str, u=Depends(R("mbang"))):
    m = _own(slug, u); rows = []
    try: rows = [json.loads(l) for l in (root() / slug / "submissions.jsonl").read_text().splitlines()[-500:]]
    except FileNotFoundError: rows = []   # no submissions yet is normal; do not log it (same as _count)
    except OSError: _sw.note("sites.site_subs")
    return {"site": public(m), "submissions": rows[::-1], "note": "Stored in your workspace only. Nothing was emailed or sent."}
@router.post("/api/mbang/sites/{slug}/when")
def site_when(slug: str, p: dict = Body(...), u=Depends(R("mbang"))):
    """Change the webinar date/time: a picker value ("2026-11-05T19:00", UK time) or plain words ("next Tuesday 8pm")."""
    m = _own(slug, u)
    if m["kind"] != "webinar": raise HTTPException(400, "Only webinar pages have a date")
    v = str(p.get("when") or "").strip()[:80]
    if not v: raise HTTPException(400, "Pick a date and time")
    try:
        w = dt.datetime.fromisoformat(v)
        w = w.replace(tzinfo=UK) if w.tzinfo is None else w.astimezone(UK)
        when = {"iso": w.isoformat(), "label": when_label(w), "picked": True}
    except ValueError:
        when = parse_when(v)
        if not when["picked"]: raise HTTPException(400, "I couldn't read that date. Try 'Thursday 12 November 7pm'.")
    if dt.datetime.fromisoformat(when["iso"]) < dt.datetime.now(UK): raise HTTPException(400, "That time has already passed")
    try:
        if is_live(m): return _live_change(slug, u, "when", {"when": when})   # item 1: a live page's date changes on the owner's tap
        return set_when(slug, u, when)
    except ValueError as e: raise HTTPException(400, str(e))
@router.get("/api/mbang/sites/{slug}/visual")
def visual_settings(slug: str, u=Depends(R("mbang"))):
    from . import page_composer
    try:
        return page_composer.form(_own(slug, u))
    except ValueError as ex:
        raise HTTPException(400, str(ex)) from None


@router.get("/api/mbang/sites/{slug}/visual/images")
def visual_images(slug: str, u=Depends(R("mbang"))):
    from . import page_composer
    try:
        return {"images": page_composer.images(_own(slug, u), u)}
    except ValueError as ex:
        raise HTTPException(400, str(ex)) from None


@router.post("/api/mbang/sites/{slug}/visual/photo")
async def visual_photo(slug: str, request: Request, u=Depends(R("mbang"))):
    from . import page_composer
    from starlette.concurrency import run_in_threadpool
    m = _own(slug, u)
    buf = bytearray()
    async for chunk in request.stream():
        if len(buf) + len(chunk) > 6_000_000:
            raise HTTPException(413, "Choose a photo under 6 MB.")
        buf.extend(chunk)
    try:
        return await run_in_threadpool(page_composer.upload, m, bytes(buf))
    except ValueError as ex:
        raise HTTPException(400, str(ex)) from None


@router.post("/api/mbang/sites/{slug}/visual/preview")
def visual_preview(slug: str, p: dict = Body(...), u=Depends(R("mbang"))):
    from . import page_composer
    try:
        m = page_composer.prepare(_own(slug, u), p)
        doc = finish(m, _render_as_site(m, "watch", lambda _: "#start"))
        return {"html": doc, "revision": page_composer.revision(m)}
    except ValueError as ex:
        raise HTTPException(400, str(ex)) from None


@router.post("/api/mbang/sites/{slug}/visual")
def visual_save(slug: str, p: dict = Body(...), u=Depends(R("mbang"))):
    from . import page_composer
    try:
        m = _own(slug, u)
        data = p.get("model")
        candidate = page_composer.prepare(m, data)
        if not p.get("preview") or page_composer.revision(candidate) != p["preview"]:
            raise HTTPException(409, "Wait for the latest preview, then review it before saving.")
        if is_live(m):
            if p.get("confirm") is not True:
                raise HTTPException(409, "Confirm the change to this live page first.")
            return _live_change(slug, u, "edit", {"changes": {"visual": data}, "what": "page design and copy"})
        with _LOCK:
            return edit(slug, u, {"visual": data})[0]
    except ValueError as ex:
        raise HTTPException(400, str(ex)) from None


@router.post("/api/mbang/sites/{slug}/customise")
def site_customise(slug: str, p: dict = Body(...), u=Depends(R("mbang"))):
    mode = p.get("mode") if p.get("mode") in ("scratch", "method") else ""
    try:
        if is_live(_own(slug, u)):   # item 1: a change to a live page is the owner's tap (on record), or waits for it
            return _live_change(slug, u, "customise", {"instruction": str(p.get("instruction") or "")[:800], "mode": mode})
        return customise(slug, u, str(p.get("instruction") or "")[:800], mode)
    except ValueError as e: raise HTTPException(400, str(e))
EDITABLE = ("headline", "sub", "cta", "eyebrow", "brand")
@router.post("/api/mbang/sites/{slug}/edit")
def site_edit(slug: str, p: dict = Body(...), u=Depends(R("mbang"))):
    """t974u: direct text editing from the page card (headline, subheadline, button, eyebrow, business name). Same checks as a chat edit
    (no prices, income figures, guarantees or countdowns); the previous version is kept and can be restored. On a LIVE page the change
    is the owner's tap on record (or waits for the owner), like every other live change."""
    raw = (p or {}).get("changes") if isinstance((p or {}).get("changes"), dict) else {}
    ch = {k: str(raw[k])[:240] for k in EDITABLE if isinstance(raw.get(k), str) and raw[k].strip()}
    if not ch: raise HTTPException(400, "Nothing to change: edit the headline, subheadline, button text or business name.")
    try:
        m = _own(slug, u)
        cur = m.get("copy") or {}
        ch = {k: v for k, v in ch.items() if v.strip() != str(cur.get(k) or "").strip()}
        if not ch: return {**public(m), "changed": []}
        if is_live(m): return _live_change(slug, u, "edit", {"changes": ch, "what": ", ".join(ch)})
        pub, done = edit(slug, u, ch)
        return {**pub, "changed": done}
    except ValueError as e: raise HTTPException(400, str(e))
@router.post("/api/mbang/sites/{slug}/restore")
def site_restore(slug: str, p: dict = Body(default={}), u=Depends(R("mbang"))):
    """Copy-version restore when an index is given; with no index on a page that was taken offline it means 'bring it back' (never public)."""
    m = _own(slug, u)
    if "index" not in (p or {}) and (m.get("archived") or m.get("unpublished_at")): return _bring_back(slug, u)
    try:
        if is_live(m): return _live_change(slug, u, "restore", {"index": int((p or {}).get("index", -1))})
        return restore(slug, u, int((p or {}).get("index", -1)))
    except (ValueError, TypeError) as e: raise HTTPException(400, str(e))
@router.get("/api/mbang/sites/{slug}/zip")
def site_zip(slug: str, u=Depends(R("mbang"))):
    m = _own(slug, u)
    if m.get("kind") == "webr":
        from . import webinarrun
        return Response(webinarrun.deck_txt(m), media_type="text/plain; charset=utf-8", headers={"Content-Disposition": 'attachment; filename="webinar-slides.txt"'})
    if m.get("kind") == "vslf":
        from . import vslfunnel
        return Response(vslfunnel.download_zip(m), media_type="application/zip", headers={"Content-Disposition": 'attachment; filename="my-funnel.zip"'})
    fn = re.sub(r"[^a-z0-9]+", "-", m["title"].lower()).strip("-")[:50] or "funnel"
    return Response(zip_bytes(m), media_type="application/zip", headers={"Content-Disposition": f'attachment; filename="{fn}-pages.zip"'})


def published_all():
    """FINAL A6: the platform owner's list of EVERY published page across all workspaces (read-only; nothing is unpublished here).
    Used by GET /api/owner/published and scripts/published_pages.py so a page published before the 'publish it' gate (the 18 Nov
    test webinar page) can be found and taken down by the owner with POST /api/mbang/sites/{slug}/unpublish in that workspace."""
    out = []
    for f in sorted(root().glob("*/site.json")):
        try: m = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError): _sw.note("sites.published_all"); continue
        pub = m.get("published") or {}
        if m.get("archived") or not (pub.get("url") or pub.get("at")): continue
        out.append({"slug": m.get("slug") or f.parent.name, "tenant": m.get("tenant") or "main", "kind": m.get("kind") or "site",
                    "title": m.get("title") or "", "url": pub.get("url"), "published_at": pub.get("at"), "published_by": pub.get("by"),
                    "built_by": m.get("username"), "where": pub.get("where")})
    out.sort(key=lambda r: -(r.get("published_at") or 0))
    return out
