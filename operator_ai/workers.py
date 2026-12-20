"""Skills, workers, triggers, business profile and scoped memory (SPEC_MBANG_v2.md §12 parity P2-P4). Zero AI.

Skills  = focused workflows (bottleneck, ad creative, VSL, webinar funnel, sales call, lead rescue, setter audit, offer check,
          objection library, coaching review, cohort report). Each is a deterministic function over the user's input + their
          business profile, cites the owner's material (file + line, resolved), and says what an AI pass would add (slot inactive
          while the AI budget is 0: "needs AI budget").
Workers = a saved, reusable set-up: one skill + instructions + a knowledge filter (which corpora its evidence may come from) +
          default input + a trigger (manual / daily / weekly). Shared workers (one per skill) are seeded and locked; owner/coach
          create personal ones. A trigger runs the worker on schedule; output lands as a run + a DRAFT in the approval queue.
Profile = the student's business facts (8 sections). Skills read it so nobody retypes their offer and numbers.
Memory  = facts saved from runs, scoped per project, so one client's details never show up in another project.
Nothing here sends or publishes anything. Every message a skill writes is a queue draft behind the guardrails."""
import json, re, statistics, time
from . import db, critique, guardrails, tools, settings
from .runtime import Run, scrub

SCHEMA = """
CREATE TABLE IF NOT EXISTS profiles(subject TEXT PRIMARY KEY, data TEXT, demo INTEGER DEFAULT 0, updated REAL, updated_by TEXT);
CREATE TABLE IF NOT EXISTS memories(id INTEGER PRIMARY KEY, subject TEXT, project TEXT, fact TEXT, source TEXT, created REAL);
CREATE TABLE IF NOT EXISTS workers(id INTEGER PRIMARY KEY, name TEXT, skill TEXT, instructions TEXT, corpora TEXT, trigger TEXT DEFAULT 'manual',
  shared INTEGER DEFAULT 0, owner TEXT, input TEXT, project TEXT, created REAL, last_run REAL, last_run_id INTEGER, enabled INTEGER DEFAULT 1);
"""
def init():
    for stmt in SCHEMA.strip().split(";"):
        if stmt.strip(): db.x(stmt)
    seed_shared()

AI_OFF = "needs AI budget"
RB = "Programme rulebook (course)"; SR = "Show Rate & Connection Rate guide (signed)"; IT = "If This Then That SOP (library)"
AS = "Ad Scaling SOP (library)"; VSL = "Mastering VSLs (signed)"; MW = "Mastering Webinars SOP (library)"
def C(file, quote, title): return {"file": file, "line": 0, "quote": quote, "title": title}
def _res(cs): return [r for r in (critique.resolve(c) for c in cs) if r]

# ---------------- business profile (8 sections) ----------------
PROFILE = [
 ("basics", "Business basics", [("business_name", "Business name"), ("niche", "Niche"), ("website", "Website or main profile"), ("tone", "Tone of voice (e.g. direct and blunt, warm, playful)")]),
 ("offer", "Offer and pricing", [("offer", "Main offer"), ("price", "Offer price (number)"), ("mechanism", "Named method / mechanism"), ("avatar", "Who it's for"), ("result", "Result they get"), ("pain", "What they want to avoid"), ("timeframe_days", "Timeframe in days")]),
 ("revenue", "Revenue", [("monthly_revenue", "Revenue last month (number)"), ("clients", "Active clients")]),
 ("marketing", "Marketing and funnels", [("channels", "Main channels"), ("funnel", "Funnel type (webinar, VSL, DM, call funnel)"), ("ad_spend", "Monthly ad spend (number)")]),
 ("sales", "Sales and team", [("close_rate", "Close rate % (number)"), ("show_rate", "Show rate % (number)"), ("team", "Setters / closers")]),
 ("delivery", "Delivery and capacity", [("capacity", "Clients you can take on per month"), ("deliverables", "What clients get (comma-separated)")]),
 ("goals", "Goals", [("goal_90d", "90-day goal"), ("bottleneck", "What you think is stuck")]),
 # P9 #9: what the builders need that onboarding never asked for (the "Make it yours" step)
 ("yours", "Make it yours", [("offer_type", "Offer type"), ("currency", "Currency"), ("stage", "Stage"), ("lead_gen", "How you want to find clients"),
   ("competitors", "Competitors or accounts you admire (links)"), ("objections", "Top objections you hear"), ("messaging", "Core message (from positioning)")]),
 ("tools", "Tools", [("crm", "CRM"), ("calendar", "Booking tool")]),
 ("brand", "Brand, voice and links", [("proof", "Real client results (only real ones, with permission)"), ("voice_samples", "How you write or talk (paste a post, email or caption)"),
   ("brand_style", "Brand look (colours, fonts, words you never use)"), ("links", "Links (socials, booking page, lead magnet)"), ("assets", "What you already have (videos, case studies, lead magnet)")]),
]
FIELDS = {k for _, _, fs in PROFILE for k, _ in fs}
CHOICES = {   # P9 #9: stored as the value; "" = not answered
    "offer_type": [("service", "A service I do for clients"), ("coaching", "Coaching"), ("course", "A course"), ("agency", "An agency"), ("other", "Something else")],
    "currency": [("GBP", "£ GBP"), ("USD", "$ USD"), ("EUR", "€ EUR"), ("AUD", "$ AUD"), ("CAD", "$ CAD"), ("NZD", "$ NZD")],
    "stage": [("none", "No clients yet"), ("first", "1–3 clients"), ("steady", "Steady clients"), ("scaling", "Scaling with a team")],
    "lead_gen": [("cold_calling", "Cold calling"), ("dms", "DMs"), ("content", "Content"), ("ads", "Ads"), ("referrals", "Referrals"), ("webinars", "Webinars")],
}
MULTI = {"lead_gen"}
SYMBOL = {"GBP": "£", "USD": "$", "EUR": "€", "AUD": "A$", "CAD": "C$", "NZD": "NZ$"}

_TYPED = (("A$", "AUD"), ("AU$", "AUD"), ("C$", "CAD"), ("CA$", "CAD"), ("NZ$", "NZD"), ("US$", "USD"), ("£", "GBP"), ("€", "EUR"), ("$", "USD"))
_CODES = re.compile(r"\b(GBP|USD|EUR|AUD|CAD|NZD)\b", re.I)
_NUM_STRIP = re.compile(r"(?i)[,%£€$\s]|\b(?:GBP|USD|EUR|AUD|CAD|NZD|A|C|NZ|US|AU|CA)\b(?=\$|\s|\d|$)")

def currency_typed(v):
    """A17: the currency the member typed with a price ('$2,000' -> USD, '£2k' -> GBP, '2000 EUR' -> EUR), else ''. Never guessed."""
    s = str(v or "")
    m = _CODES.search(s)
    if m: return m.group(1).upper()
    for sym, code in _TYPED:
        if sym in s: return code
    return ""

def money(prof, n):
    """A money amount in the member's OWN currency; no symbol is assumed when they haven't said which (P9 #9)."""
    try: n = float(n)
    except (TypeError, ValueError): return str(n or "")
    cur = str((prof or {}).get("currency") or "").upper(); amt = f"{n:,.0f}" if n == int(n) else f"{n:,.2f}"
    return f"{SYMBOL[cur]}{amt}" if cur in SYMBOL else amt

def _choice(k, v):
    ok = {x for x, _ in CHOICES[k]}
    if k in MULTI:
        items = [str(i).strip() for i in (v if isinstance(v, (list, tuple)) else re.split(r"\s*,\s*", str(v or ""))) if str(i).strip()]
        bad = [x for x in items if x not in ok]
        if bad: raise ValueError(f"{k}: choose from {', '.join(sorted(ok))}")
        return ", ".join(x for x, _ in CHOICES[k] if x in set(items))
    v = str(v or "").strip()
    if k == "currency": v = v.upper()
    if v and v not in ok: raise ValueError(f"{k}: choose from {', '.join(sorted(ok))}")
    return v

NUMERIC = {"price", "timeframe_days", "monthly_revenue", "clients", "ad_spend", "close_rate", "show_rate", "capacity"}

# live fix A6 / item 9: QA seed text ("QA test Brand look (fake ...)", "DELETE ME") never reaches a builder or the profile screen;
# it is dropped on read (so the next save cleans it out of the stored profile) and never saved.
SEED_RX = re.compile(r"\bQA[ _-]?test\b|\((?:fake|FAKE)\b|\bDELETE ME\b|\blivetest\b", re.I)


def is_seed(v):
    return isinstance(v, str) and bool(SEED_RX.search(v))

# G34: the member counterpart of D3 (tenancy.is_test): a chat or deliverable whose title/request carries QA seed text or a test mark
# ("(test 2)", "[test]", "DELETE ME", "QA test ...", "e2e ...") is a leftover test row and is hidden from member lists on read.
# Plain words like "A/B test plan", "Test my offer", "QA my page" or a smoke-alarm niche are real work and stay.
TEST_ROW_RX = re.compile(r"\(test|\[test\b|\bdelete[ _-]?me\b|^\s*e2e\b", re.I)

def is_test_row(*texts):
    return any(isinstance(t, str) and (is_seed(t) or bool(TEST_ROW_RX.search(t))) for t in texts)

def hide_seed(x):
    """B6/C5 (248be6d9 retest): text stored before the seed filter (old builds, ad image prompts, playbooks, memory facts) never shows
    QA seed text. Lines/sentences matching SEED_RX are dropped; dicts and lists are cleaned recursively; other values pass through."""
    if isinstance(x, str):
        if not SEED_RX.search(x): return x
        out = []
        for l in x.split("\n"):
            if SEED_RX.search(l):   # keep the sentences of this line that carry no seed text; drop the line if none are left
                l = " ".join(p for p in re.split(r"(?<=[.;!?])\s+", l) if not SEED_RX.search(p))
                if not l.strip(): continue
            out.append(l)
        return "\n".join(out).strip()
    if isinstance(x, dict): return {k: hide_seed(v) for k, v in x.items()}
    if isinstance(x, list): return [hide_seed(v) for v in x]
    return x


def get_profile(subject):
    r = db.q("SELECT * FROM profiles WHERE subject=?", (subject,), one=True)
    data = json.loads(r["data"]) if r else {}
    data = {k: v for k, v in data.items() if not is_seed(v)}
    missing = [k for k in FIELDS if data.get(k) in (None, "")]
    return {"subject": subject, "data": data, "demo": bool(r and r["demo"]), "updated": r and r["updated"], "sections": PROFILE,
            "filled": len(FIELDS) - len(missing), "total": len(FIELDS), "missing": sorted(missing)}

def put_profile(subject, data, by, demo=False):
    cur = get_profile(subject)["data"]
    prov = (data or {}).get("_provenance")
    if isinstance(prov, dict):   # P9 #9: where a value came from (e.g. "positioning:pos_ab12"); positioning.py reads m["_prov"]
        cur["_prov"] = {**(cur.get("_prov") or {}), **{str(k): str(v)[:120] for k, v in prov.items() if k in FIELDS}}
    typed = currency_typed((data or {}).get("price"))
    if typed and not str((data or {}).get("currency") or "").strip():   # A17: "$2,000" keeps its dollars (the symbol was stripped, then £ assumed)
        cur["currency"] = typed
    for k, v in (data or {}).items():
        if k not in FIELDS: continue
        if k in CHOICES: cur[k] = _choice(k, v); continue
        if k in NUMERIC and v not in (None, ""):
            try:
                t = _NUM_STRIP.sub("", str(v)); k1000 = t.lower().endswith("k")
                v = float(t[:-1] if k1000 else t) * (1000 if k1000 else 1); v = int(v) if v == int(v) else v
            except ValueError: raise ValueError(f"{k} must be a number")
        if is_seed(v): cur.pop(k, None); continue   # A6: test/seed text is not stored
        cur[k] = v   # C-06 / R-1: the member's own words are stored exactly as typed ("Haynes Fitness" is their business, not a source)
    db.x("INSERT INTO profiles(subject,data,demo,updated,updated_by) VALUES(?,?,?,?,?) ON CONFLICT(subject) DO UPDATE SET data=excluded.data, updated=excluded.updated, updated_by=excluded.updated_by",
         (subject, json.dumps(cur), int(demo), time.time(), by))
    db.audit(by, "profile_saved", f"profile:{subject}", f"{len(cur)} fields")
    return get_profile(subject)

DEMO_PROFILE = {"business_name": "Desk-to-Fit Coaching (DEMO)", "niche": "fitness coaching for office workers", "offer": "Desk-to-Fit 90-Day Coaching",
                "price": 3000, "mechanism": "Desk-to-Fit Method", "avatar": "busy professionals over 35", "result": "lose 10 kg and keep it off",
                "pain": "living in the gym or following crash diets", "timeframe_days": 90, "channels": "Instagram, YouTube", "funnel": "webinar + call funnel",
                "ad_spend": 1500, "close_rate": 18, "show_rate": 58, "team": "1 setter", "capacity": 8, "deliverables": "training plan, meal structure, weekly check-in",
                "goal_90d": "8 new clients", "bottleneck": "people book but don't show", "crm": "spreadsheet", "calendar": "booking page"}

# ---------------- scoped memory ----------------
def remember(subject, project, facts, source):
    have = {m["fact"] for m in recall(subject, project)}
    for f in facts:
        f = scrub(str(f))[:300]
        if f and f not in have: db.x("INSERT INTO memories(subject,project,fact,source,created) VALUES(?,?,?,?,?)", (subject, project or "general", f, source, time.time()))

def recall(subject, project=None):
    """Only this subject's memories, and only from this project ('general' when none): no cross-project leaks."""
    return db.q("SELECT id, project, fact, source, created FROM memories WHERE subject=? AND project=? ORDER BY id DESC LIMIT 200", (subject, project or "general"))

def forget(subject, mid):
    return db.x("DELETE FROM memories WHERE id=? AND subject=?", (mid, subject))

# ---------------- helpers ----------------
def _f(x):
    try: return float(x)
    except (TypeError, ValueError): return None
def _rate(a, b): a, b = _f(a), _f(b); return None if not a or b is None or a <= 0 else round(b / a, 4)
def _pct(x): return None if x is None else round(100 * x, 1)

def evidence(query, corpora=None, k=4):
    """Retrieved passages for a skill. corpora = the worker's knowledge filter (None = everything switched on; owner first)."""
    try:
        res = tools.search([query], k=k * 4)
        if corpora: res = [r for r in res if getattr(r["chunk"], "corpus", "course") in set(corpora)]
        res, _ex = guardrails.screen_results(res)
        return tools.evidence_from(res[:k], prefix="E", query=query)
    except Exception:
        return []

# ---------------- skills ----------------
def sk_bottleneck(inp, prof, corpora=None):
    from . import diagnostic
    p = {k: inp.get(k) for k in ("outbound", "webinar", "ads", "demo", "label") if inp.get(k) is not None}
    if not any(isinstance(p.get(k), dict) and p[k] for k in ("outbound", "webinar", "ads")):
        raise ValueError("Give at least one of outbound / webinar / ads numbers for one bounded period")
    out = diagnostic.diagnose(p)
    bn = out.get("bottleneck") or {}
    return {"headline": f"First bottleneck: {bn.get('label', 'none found at the benchmarks we have')}", "result": out,
            "check_first": "Check the stage counts against your CRM for the same period before changing ads or the offer.",
            "facts": [f"bottleneck: {bn.get('label')}"] if bn else []}

def sk_webinar_funnel(inp, prof, corpora=None):
    w = inp.get("webinar") or {}
    if not w: raise ValueError("Give webinar numbers: visitors, registrations, attendees, stayed_to_pitch, booked, sales")
    v, reg, att, stay, book, sale = (_f(w.get(k)) for k in ("visitors", "registrations", "attendees", "stayed_to_pitch", "booked", "sales"))
    stages = [("Registration (page opt-in)", _rate(v, reg), 0.30, "Mastering Webinars SOP: aim for 30-50% opt-in",
               C("sops/mastering_webinars.txt", "you should strive for 30-50% opt in rates for your average", MW)),
              ("Show-up (attended / registered)", _rate(reg, att), None, "no benchmark in your material (ask the owner)", None),
              ("Stayed to the pitch", _rate(att, stay), None, "no benchmark in your material", None),
              ("Booked / bought (after the pitch)", _rate(stay or att, book or sale), 0.05, "Webinar breakdown lesson: 5-7% of attendees",
               None)]
    rows = []
    for name, r, bench, note, cite in stages:
        rows.append({"stage": name, "rate_pct": _pct(r), "benchmark_pct": _pct(bench), "note": note, "below": bool(r is not None and bench and r < bench),
                     "citation": _res([cite])[0] if cite and _res([cite]) else None})
    meas = [x for x in rows if x["rate_pct"] is not None]
    worst = next((x for x in rows if x["below"]), None) or (min(meas, key=lambda x: x["rate_pct"]) if meas else None)
    kind = {"Registration (page opt-in)": "a registration problem (promise, page or traffic)", "Show-up (attended / registered)": "a show-rate problem (reminders, confirmation page, live bonus)",
            "Stayed to the pitch": "a content problem (people leave before the offer)", "Booked / bought (after the pitch)": "a pitch or booking problem"}.get(worst["stage"]) if worst else None
    return {"headline": f"Most likely {kind}." if kind else "Not enough numbers to call it.", "stages": rows,
            "rebuild_slides": bool(worst and worst["stage"] in ("Stayed to the pitch", "Booked / bought (after the pitch)")),
            "check_first": "Before rebuilding slides, confirm the leak isn't before the event (registration, reminders) or after it (replay, follow-up).",
            "evidence": evidence("webinar " + (kind or "show up rate"), corpora), "facts": [f"webinar leak: {worst['stage']}"] if worst else []}

def sk_ad_creative(inp, prof, corpora=None):
    a = inp.get("ad") or {}; text = (inp.get("ad_text") or "").strip()
    imp, clk, spend, leads, booked, buys, cash = (_f(a.get(k)) for k in ("impressions", "clicks", "spend", "leads", "booked", "purchases", "cash"))
    ctr = _rate(imp, clk); cpl = round(spend / leads, 2) if spend and leads else None
    lead_to_book = _rate(leads, booked); roas = round(cash / spend, 2) if cash and spend else None
    if ctr is not None and ctr < 0.02 and not (roas and roas >= 3): call = ("hook", "CTR under 2% and not clearly profitable: the first 3-5 seconds aren't stopping the right people.")
    elif lead_to_book is not None and lead_to_book < 0.1: call = ("lead quality", "Cheap leads that don't book: the hook is pulling the wrong people, or the promise and the page don't match.")
    elif booked and buys is not None and booked > 0 and buys / booked < 0.15: call = ("downstream", "The ad brings booked calls; the leak is the call or the offer, not the creative.")
    elif ctr is None: call = ("unknown", "No numbers yet: run it as a test, then judge.")
    else: call = ("scale", "No creative constraint visible at these numbers: keep it as the control and test one variable at a time.")
    control = bool(roas and roas >= 3) or (ctr is not None and ctr >= 0.02 and (lead_to_book or 0) >= 0.1)
    first = (text.splitlines() or [""])[0][:160]
    vars_ = [{"changes": "hook only", "keep": "body, proof and CTA", "draft": f"New first line (test): '{(prof.get('avatar') or 'your buyer').capitalize()}: {prof.get('result') or 'the result'} without {prof.get('pain') or 'the usual pain'}.'"},
             {"changes": "proof only", "keep": "hook, body and CTA", "draft": "Swap the proof line for one real, permission-based result or a specific process detail (no invented numbers)."},
             {"changes": "CTA only", "keep": "hook, body and proof", "draft": f"One clear next step: {'save your seat for the free workshop' if 'webinar' in str(prof.get('funnel', '')).lower() else 'book a call'}."}]
    cites = _res([C("course/rulebook.md", "When organic content underperforms, test a new opening hook first.", RB),
                  C("course/rulebook.md", "Find the majority hook, then rewrite the body copy and add a clear call to action to lift click-through rate.", RB),
                  C("course/rulebook.md", "Split-test until the data decides; simple ads often beat polished ones.", RB),
                  C("sops/if_this_then_that.txt", "Good CTR is above 2%", IT),
                  C("sops/ad_scaling.txt", "If the ratio is under 3x but still profitable enough: Optimize while scaling aggressively", AS)])
    return {"headline": f"Constraint: {call[0]}. {call[1]}", "metrics": {"ctr_pct": _pct(ctr), "cpl": cpl, "lead_to_booked_pct": _pct(lead_to_book), "cash_per_spend": roas},
            "can_be_control": control, "keep": f"Keep: '{first}'" if first and control else "Keep the offer and the page while you test the ad.",
            "variations": vars_, "citations": cites, "ai_slot": {"status": "inactive", "reason": AI_OFF, "would_add": "Write the three variants in the ad's own voice and read the creative itself."},
            "evidence": evidence("ad creative hook fatigue variation", corpora), "facts": [f"ad constraint: {call[0]}"]}

def sk_vsl(inp, prof, corpora=None):
    script = (inp.get("script") or "").strip(); m = inp.get("vsl") or {}
    views, w50, apply_, show, close = (_f(m.get(k)) for k in ("views", "watched_50", "applications", "showed", "closed"))
    facts, assumptions = [], []
    if views: facts.append(f"{int(views)} views")
    r50 = _rate(views, w50); rapp = _rate(views, apply_); rshow = _rate(apply_, show); rclose = _rate(show, close)
    if r50 is not None and r50 < 0.3: call = ("retention", "Most viewers leave before the pitch: the opening (hook and first 2 minutes) is the constraint, not the offer.")
    elif rapp is not None and rapp < 0.02: call = ("offer / CTA", "They watch but don't apply: the offer clarity, price framing or call to action is the constraint.")
    elif rshow is not None and rshow < 0.65: call = ("downstream: show rate", "Applications don't show: fix the show-up process before touching the script.")
    elif rclose is not None and rclose < 0.2: call = ("downstream: sales", "People show but don't buy: the call, not the VSL.")
    else: call = ("not proven", "The numbers don't point at the script. Don't rewrite yet.")
    if not w50: assumptions.append("No watch-time data: retention is assumed, not measured.")
    rub = critique.score(script, "vsl_script") if len(script) > 40 else None
    section = None
    if rub:
        miss = [r["label"] for r in rub["rules"] if not r["pass"]]
        section = miss[0] if miss else None
    return {"headline": f"Constraint: {call[0]}. {call[1]}", "rewrite": "one section" if section and call[0] in ("retention", "offer / CTA") else "none yet",
            "section_to_fix": section, "structure_score": rub and rub["score"], "facts": facts, "assumptions": assumptions,
            "measure_next": ["watch-time at 25/50/75%", "applications per 100 views", "show rate of applicants", "close rate on calls"],
            "rates": {"watched_50_pct": _pct(r50), "apply_pct": _pct(rapp), "show_pct": _pct(rshow), "close_pct": _pct(rclose)},
            "ai_slot": {"status": "inactive", "reason": AI_OFF, "would_add": "Judge the persuasion of the weak section and draft the rewrite."},
            "evidence": evidence("vsl hook retention offer price upfront", corpora)}

CALL_DIMS = [
 ("discovery", "Discovery: their situation, goals and what's in the way", r"\b(?:tell me about|what (?:made|brought)|where are you (?:now|at)|what does .* look like|goal|currently)\b"),
 ("qualification", "Qualification: decision, timing, ability to act", r"\b(?:decision|decide|partner|budget|timeline|when would you|ready to|how soon|who else)\b"),
 ("value", "Value: their outcome tied to the offer", r"\b(?:so that|which means|the result|outcome|what that would mean|imagine)\b"),
 ("objections", "Objection handling: isolate, then answer", r"\b(?:other than that|besides that|what's holding you back|is it the|concern|makes sense|totally fair)\b"),
 ("closing", "Close: a clear ask and the next step", r"\b(?:ready to get started|shall we|let's get you|want to move forward|next step|sign up|enrol|enroll)\b"),
]
def sk_sales_call(inp, prof, corpora=None, by="owner"):
    """Consent-gated: delegates to call_review (nothing is processed without a consent record from every party)."""
    from . import call_review
    out = call_review.review(inp.get("consent_id"), inp.get("rep") or by, by, transcript=inp.get("transcript"), demo=bool(inp.get("demo", not _real())))
    leak = out.get("biggest_leak") or {}
    return {**out, "headline": f"Overall {out['overall']}/10. Biggest leak: {leak.get('label', 'none found by the rules')}",
            "evidence": evidence("sales call objection handling close", corpora)}

def _reason(l):
    s = (l.get("status") or "").lower() + " " + (l.get("notes") or "").lower()
    if "no-show" in s or "no show" in s: return "no-show", "Missed the call: make it easy to rebook, lead with something useful."
    if "think" in s: return "thinking", "Said they'd think about it: answer the question they didn't say out loud (usually timing or trust)."
    if "price" in s or "cost" in s or "money" in s: return "money question", "Asked about money and got no answer: offer a short chat about what fits, no amounts in writing."
    if "ghost" in s or "no reply" in s or "quiet" in s: return "went quiet", "Went quiet: send one useful thing, no nudge."
    return "unclear", "No note on why: send one useful idea tied to their goal."

def sk_lead_rescue(inp, prof, corpora=None, run=None, by="owner", demo=True):
    leads = inp.get("leads") or []
    if not leads: raise ValueError("Give a list of quiet leads: name, status, notes, days_quiet")
    out = []
    for l in leads[:50]:
        why, angle = _reason(l); first = (l.get("name") or "there").split()[0]
        res = prof.get("result") or "the result you mentioned"
        txt = {"no-show": f"Hi {first}, missed you earlier, no stress. Want a 2-minute video on the first step toward {res}?",
               "thinking": f"Hi {first}, one thing people usually weigh up at this point is timing. Want a one-page plan for your first two weeks?",
               "money question": f"Hi {first}, you asked earlier about what it takes. Happy to walk through what would fit you on a short chat. Want that?",
               "went quiet": f"Hi {first}, came across an idea that fits what you told me about {res}. Want me to send it?"}.get(why, f"Hi {first}, I put together one idea for your goal. Want it?")
        email = (f"Subject: one idea for you\n\nHi {first},\n\n{(lambda a: a[:1].upper() + a[1:])(angle.split(':')[1].strip() if ':' in angle else angle)} "
                 f"Here's one thing that helps most people at this stage: pick the single next step and do it this week. "
                 f"If it's useful, I can send a short breakdown for your situation. Just reply 'yes'.\n\n{prof.get('business_name') or ''}").strip()
        days = _f(l.get("days_quiet")) or 0
        out.append({"lead": l.get("name"), "why": why, "angle": angle, "text": txt[:300], "email": " ".join(email.split()[:120]) if len(email.split()) > 120 else email,
                    "priority": (3 if why == "no-show" else 2 if why in ("thinking", "money question") else 1) * 10 - min(days, 30) / 3})
    out.sort(key=lambda x: -x["priority"])
    for i, o in enumerate(out, 1):
        o["rank"] = i
        if run is not None:
            # Email full-stop for outreach: queue the DM text only (Instagram MOCK transport). Never queue an email body.
            o["queue_id"] = db.enqueue(run.id, "lead_rescue", "follow-up", "instagram_dm (MOCK transport)", o["lead"] or "lead",
                                       f"[DRAFT{' · DEMO' if demo else ''}] Lead rescue #{i}: {o['lead']}",
                                       o["text"],
                                       {"prospect_facing": True, "client_asset": False, "skill": "lead_rescue", "why": o["why"],
                                        "rescue": True, "outreach_loop": True, "channel": "instagram", "transport": "mock",
                                        "prior_contact": True, "go_live": "needs a Meta/Instagram Graph API key + approval"}, demo)
            o["email_queued"] = False
    return {"headline": f"{len(out)} quiet leads ranked; contact {out[0]['lead']} first ({out[0]['why']})." if out else "No leads.", "leads": out,
            "citations": _res([C("course/rulebook.md", "Make every follow-up add value (an asset, an idea, a relevant insight), never a bare 'just checking in'.", RB),
                               C("sops/show_rate_sales_guide.txt", "Always go by the golden rule of earning the call with value first", SR)]),
            "ai_slot": {"status": "inactive", "reason": AI_OFF, "would_add": "Write each draft from the lead's own notes and call transcript."},
            "note": "DM drafts only in the approval queue (Instagram MOCK). Email is never queued for outreach. Nothing is sent."}

SET_STAGES = [("sent", "replies"), ("replies", "quality_conversations"), ("quality_conversations", "links_sent"), ("links_sent", "booked"), ("booked", "showed")]
def sk_setter_audit(inp, prof, corpora=None):
    setters = inp.get("setters") or []
    if not setters: raise ValueError("Give per-setter counts: name, sent, replies, quality_conversations, links_sent, booked, showed")
    med = {}
    for a, b in SET_STAGES:
        rs = [r for r in (_rate(s.get(a), s.get(b)) for s in setters) if r is not None]
        med[f"{a}->{b}"] = statistics.median(rs) if rs else None
    rows = []
    for s in setters:
        gaps = []
        for a, b in SET_STAGES:
            r = _rate(s.get(a), s.get(b)); m = med[f"{a}->{b}"]
            if r is not None and m and r < 0.75 * m: gaps.append({"stage": f"{a} -> {b}", "rate_pct": _pct(r), "team_median_pct": _pct(m), "gap": round(r / m, 2)})
        gaps.sort(key=lambda g: g["gap"])
        tip = {"sent -> replies": "Openers: lead with something specific from their content; no link, one ask.",
               "replies -> quality_conversations": "Run the DM as a checklist: situation, problem, goal, while teaching.",
               "quality_conversations -> links_sent": "Earn the link with value first and a micro-yes ('want me to send it?').",
               "links_sent -> booked": "Send the link only after a yes; confirm the time in the chat.",
               "booked -> showed": "Selfie video text and a value asset before the call; reply-to-confirm."}
        rows.append({"setter": s.get("name"), "weakest": gaps[0] if gaps else None, "coaching": tip.get(gaps[0]["stage"]) if gaps else "At or above team median on every stage."})
    return {"headline": f"{sum(1 for r in rows if r['weakest'])} of {len(rows)} setters have a stage well below the team median.", "team_median_pct": {k: _pct(v) for k, v in med.items()},
            "setters": rows, "note": "Compared with the team's own median (no programme benchmark exists for these stages).",
            "citations": _res([C("course/rulebook.md", "Open DMs with a human, creative, contextual line that refers to something specific from their content.", RB),
                               C("course/rulebook.md", "Run DM conversations as a structured checklist that gathers their situation, problem and goals while educating.", RB),
                               C("sops/show_rate_sales_guide.txt", "Selfie Videos:", SR)])}

def sk_offer_check(inp, prof, corpora=None):
    text = (inp.get("offer_text") or "").strip()
    if not text and prof.get("offer"):
        from .voice_style import fix_holes   # E-01: an empty slot never leaves "None" or a hole in the sentence
        text = fix_holes(" ".join(x for x in (
            f"We help {prof.get('avatar') or 'our clients'} {prof.get('result') or 'get the result they want'}" + (f" without {prof['pain']}" if prof.get("pain") else "") +
            (f" using the {prof['mechanism']}" if prof.get("mechanism") else "") + (f" in {prof['timeframe_days']} days" if prof.get("timeframe_days") else "") + ".",
            f"Offer: {prof.get('offer')}" + (f", ${prof['price']}" if prof.get("price") else "") + ".", "Not for people who won't do the work. Next step: book a call.") if x))
    if len(text) < 20: raise ValueError("Paste the offer, or fill in the Offer section of the business profile")
    s = critique.score(text, "offer_hook")
    fixes = [f"{r['label']}: {r['fix']}" for r in s["rules"] if not r["pass"]]
    return {"headline": "Offer passes the programme's offer checks." if s["passed"] else f"{len(fixes)} things to fix in the offer.", "score": s["score"], "fixes": fixes,
            "flags": [b.get("label") for b in s["blocking"]], "offer_text": text, "from_profile": not inp.get("offer_text"),
            "ai_slot": {"status": "inactive", "reason": AI_OFF, "would_add": "Pressure-test the offer against the avatar's real objections and rewrite it."}}

OBJECTIONS = [("time", "I don't have time"), ("think", "I need to think about it"), ("partner", "I need to ask my partner"),
              ("trust", "Will this work for me?"), ("money", "Is it worth it right now?")]
def sk_objections(inp, prof, corpora=None):
    rows = []
    for key, obj in OBJECTIONS:
        ev = evidence(f"objection {obj} sales call handle", corpora, k=2)
        rows.append({"objection": obj, "approach": {"time": "Shrink it: what the weekly commitment really is, and what not fixing it costs.",
                     "think": "Isolate: 'Other than timing, is there anything else?' Then answer the real one.",
                     "partner": "Invite them: book the follow-up with both, and send a one-page summary they can share.",
                     "trust": "Specific process and real, permission-based proof; never a guarantee.",
                     "money": "Talk value and fit on the call; never put amounts in written outreach."}[key], "evidence": ev})
    return {"headline": f"{len(rows)} objections with the approach and the course passages behind it.", "objections": rows,
            "ai_slot": {"status": "inactive", "reason": AI_OFF, "would_add": "Word-for-word answers in the student's voice for their offer."}}

def sk_coaching(inp, prof, corpora=None):
    from . import coaching
    text = (inp.get("text") or "").strip()
    if len(text) < 10: raise ValueError("Paste your draft")
    out = coaching.review(text, inp.get("kind", "auto"), max_rewrites=2, token_budget=0)
    return {"headline": f"{len(out['line_fixes'])} line fixes, score {out['score']}/100.", "result": out}

def sk_cohort_report(inp, prof, corpora=None):
    from .agents import accountability
    from . import live_ops
    if live_ops.real():   # real owner: no student cohort exists yet, so the report is the owner's own weekly numbers + Skool
        w = live_ops.weekly(4); a = live_ops.accountability(); last = w[-1] if w else {}
        return {"headline": f"Week {a['week']}: {last.get('sends_logged', 0)} sends logged, {last.get('replied', 0)} replies, {last.get('booked', 0)} booked; your risk {a['level']}.",
                "weeks": w, "flags": a["flags"], "note": "Real numbers from the send log, lead tracker and Skool log (counts only)."}
    sc = accountability.score_all() or []
    tot = db.q("SELECT SUM(outreach) o, SUM(calls_booked) b, SUM(calls_shown) s, SUM(clients) c FROM checkins", one=True) or {}
    hi = [x for x in sc if x["level"] == "high"]
    return {"headline": f"Cohort: {len(sc)} students, {len(hi)} high-risk; {tot.get('b') or 0} calls booked, show rate {round(100 * (tot.get('s') or 0) / (tot.get('b') or 1))}%.",
            "totals": tot, "high_risk": [{"student": x.get("name"), "why": x.get("reasons")} for x in hi[:10]], "note": "DEMO cohort numbers (fictional) unless real students are loaded."}

SKILLS = {
 "bottleneck_diagnosis": dict(name="Bottleneck diagnosis", fn=sk_bottleneck, roles={"owner", "coach", "student"}, group="Diagnose", inputs=["outbound", "webinar", "ads"],
                             blurb="One constraint for one bounded period, against the programme's benchmarks, with the fix."),
 "webinar_funnel_diagnosis": dict(name="Webinar funnel diagnosis", fn=sk_webinar_funnel, roles={"owner", "coach", "student"}, group="Diagnose", inputs=["webinar"],
                                 blurb="Registration, show-up, content, pitch or booking: where the event funnel leaks, before rebuilding slides."),
 "ad_creative_diagnosis": dict(name="Ad creative diagnosis", fn=sk_ad_creative, roles={"owner", "coach", "student"}, group="Diagnose", inputs=["ad", "ad_text"],
                              blurb="Hook, lead quality or downstream; whether the ad can be the control; three variations that each change one thing."),
 "vsl_diagnosis": dict(name="VSL conversion diagnosis", fn=sk_vsl, roles={"owner", "coach", "student"}, group="Diagnose", inputs=["vsl", "script"],
                      blurb="Retention, offer/CTA or downstream; facts vs assumptions; what to measure before rewriting."),
 "sales_call_review": dict(name="Sales call review", fn=sk_sales_call, roles={"owner", "coach", "closer", "setter", "student"}, group="Sell", inputs=["transcript"],
                          blurb="Discovery, qualification, value, objections and close, with the lines behind each score."),
 "lead_rescue": dict(name="Lead rescue", fn=sk_lead_rescue, roles={"owner", "coach", "closer", "setter"}, group="Sell", inputs=["leads"],
                    blurb="Quiet leads ranked, each with a reason, an angle, a text and an email, all as drafts."),
 "setter_audit": dict(name="Setter audit", fn=sk_setter_audit, roles={"owner", "coach"}, group="Sell", inputs=["setters"],
                     blurb="Each setter's weakest stage against the team median, with the coaching point."),
 "offer_check": dict(name="Offer check", fn=sk_offer_check, roles={"owner", "coach", "student"}, group="Build", inputs=["offer_text"],
                    blurb="The offer against the programme's offer rules; reads the business profile if nothing is pasted."),
 "objection_library": dict(name="Objection library", fn=sk_objections, roles={"owner", "coach", "closer", "setter", "student"}, group="Sell", inputs=[],
                          blurb="Common objections and ways to address them."),
 "coaching_review": dict(name="Line-by-line coaching", fn=sk_coaching, roles={"owner", "coach", "student"}, group="Build", inputs=["text", "kind"],
                        blurb="A DM, follow-up, pitch, bio, caption or reminder, fixed line by line."),
 "cohort_report": dict(name="Cohort report", fn=sk_cohort_report, roles={"owner", "coach"}, group="Report", inputs=[],
                      blurb="Calls, show rate and high-risk students across the cohort. Good on a weekly trigger."),
}
def catalogue(role):
    return [{"id": k, "name": v["name"], "group": v["group"], "blurb": v["blurb"], "inputs": v["inputs"], "allowed": role in v["roles"]} for k, v in SKILLS.items()]

# ---------------- workers ----------------
def seed_shared():
    for k, v in SKILLS.items():
        if not db.q("SELECT id FROM workers WHERE shared=1 AND skill=?", (k,), one=True):
            db.x("INSERT INTO workers(name,skill,instructions,corpora,trigger,shared,owner,input,project,created) VALUES(?,?,?,?,?,?,?,?,?,?)",
                 (v["name"], k, "Shared worker: follows the programme's material; locked.", json.dumps(None), "manual", 1, "system", json.dumps({}), "general", time.time()))

def list_workers(user):
    # A customer can be the owner of a tenant without being the platform owner.
    # Apply this on read so existing shared rows stay private without changing custom workers.
    show_shared = user["role"] == "owner" and not db.is_tenant_db() and not db.is_demo_db()
    rows = db.q("SELECT * FROM workers WHERE enabled=1 AND (shared=1 OR owner=?) ORDER BY shared DESC, id", (user["username"],))
    out = []
    for r in rows:
        sk = SKILLS.get(r["skill"])
        if not sk or user["role"] not in sk["roles"]: continue
        out.append({**r, "corpora": json.loads(r["corpora"] or "null"), "input": json.loads(r["input"] or "{}"), "skill_name": sk["name"], "group": sk["group"],
                    "locked": bool(r["shared"]), "instructions": r["instructions"] if not r["shared"] or show_shared else "Shared worker (locked)."})
    return out

TRIGGERS = {"manual": 0, "daily": 86400, "weekly": 7 * 86400, "on_live_change": 0}
def _real():
    from . import live_ops
    return live_ops.real()
def create_worker(user, name, skill, instructions="", corpora=None, trigger="manual", inp=None, project="general"):
    if skill not in SKILLS: raise ValueError("unknown skill")
    if user["role"] not in SKILLS[skill]["roles"]: raise PermissionError("your role can't use this skill")
    if trigger not in TRIGGERS: raise ValueError("trigger must be manual, daily, weekly or on_live_change")
    if trigger != "manual" and user["role"] not in ("owner", "coach"): raise PermissionError("only the owner or a coach can schedule a worker")
    from . import kb_sources
    if corpora: corpora = [c for c in corpora if c in kb_sources.CORPORA or c in ("course", "sops")]
    wid = db.x("INSERT INTO workers(name,skill,instructions,corpora,trigger,shared,owner,input,project,created) VALUES(?,?,?,?,?,?,?,?,?,?)",
               (scrub(name or SKILLS[skill]["name"])[:80], skill, scrub(instructions or "")[:2000], json.dumps(corpora or None), trigger, 0, user["username"], json.dumps(inp or {}), project or "general", time.time()))
    db.audit(user["username"], "worker_created", f"worker:{wid}", f"{skill} trigger={trigger}")
    return wid

def delete_worker(user, wid):
    r = db.q("SELECT * FROM workers WHERE id=?", (wid,), one=True)
    if not r or r["shared"] or (r["owner"] != user["username"] and user["role"] != "owner"): raise PermissionError("not your worker")
    db.x("UPDATE workers SET enabled=0 WHERE id=?", (wid,)); db.audit(user["username"], "worker_disabled", f"worker:{wid}")

def run_worker(wid, user, inp=None, subject=None, _started=None, triggered=False):
    w = db.q("SELECT * FROM workers WHERE id=? AND enabled=1", (wid,), one=True)
    if not w: raise ValueError("no such worker")
    if not w["shared"] and w["owner"] != user["username"] and user["role"] != "owner": raise PermissionError("not your worker")
    sk = SKILLS[w["skill"]]
    if user["role"] not in sk["roles"]: raise PermissionError("your role can't use this skill")
    subject = subject or user["username"]
    prof = get_profile(subject)["data"]; project = w["project"] or "general"
    data = {**json.loads(w["input"] or "{}"), **(inp or {})}
    demo = bool(data.get("demo", not _real()))
    r = Run("worker", f"{w['name']}" + (" (scheduled)" if triggered else ""), {"worker": wid, "skill": w["skill"], "subject": subject, "input": data}, subject=subject)
    if _started: _started(r.id)
    r.plan([f"1. {sk['name']}: rules over the input + business profile", "2. Save useful facts to this project's memory", "3. Report as a draft (nothing sent)"])
    def go():
        kw = {"run": r, "by": user["username"], "demo": demo} if w["skill"] == "lead_rescue" else ({"by": user["username"]} if w["skill"] == "sales_call_review" else {})
        return sk["fn"](data, prof, json.loads(w["corpora"] or "null"), **kw)
    try:
        out = r.tool(sk["name"], {"subject": subject}, go, plan_idx=0, summarize=lambda o: {"headline": o.get("headline")})
    except Exception as e:
        return r.finish({"error": str(e), "skill": w["skill"]}, status="error")
    facts = out.pop("facts", []) if isinstance(out, dict) else []
    r.tool("remember", {"project": project}, lambda: remember(subject, project, facts, f"worker:{wid}") or {"saved": len(facts)}, plan_idx=1)
    if triggered or w["skill"] == "cohort_report":
        db.enqueue(r.id, "worker", "client report", "internal report (not sent)", subject, f"[DRAFT] {w['name']}: {out.get('headline', '')}"[:200],
                   json.dumps(out, default=str)[:6000], {"report": True, "worker": wid, "prospect_facing": False}, demo)
    db.x("UPDATE workers SET last_run=?, last_run_id=? WHERE id=?", (time.time(), r.id, wid))
    return r.finish({"worker": w["name"], "skill": w["skill"], "skill_name": sk["name"], "project": project, "subject": subject, "demo": demo,
                     "profile_used": bool(prof), "instructions_note": "Instructions are stored; the built-in skills don't read them yet." if w["instructions"] and not w["shared"] else None,
                     **out, "sent": 0})

def due(now=None):
    now = now or time.time()
    rows = db.q("SELECT * FROM workers WHERE enabled=1 AND trigger!='manual'"); out = []
    fp = None
    for w in rows:
        if w["trigger"] == "on_live_change":
            # row 8: fires when one of the owner's Live sources changes (row count or file time), at most every 10 min
            if not _real() or now - (w["last_run"] or 0) < 600: continue
            from . import live_ops
            fp = fp or live_ops.fingerprint(); key = f"live_fp_worker_{w['id']}"
            if settings.get(key) != fp: settings.put(key, fp); out.append(w) if settings.get(key + "_armed") else settings.put(key + "_armed", True)
        elif now - (w["last_run"] or w["created"] or 0) >= TRIGGERS[w["trigger"]]: out.append(w)
    return out

def tick():
    """Run due scheduled workers as their owner. Called by the app's scheduler thread; output = runs + queue drafts only."""
    n = 0
    for w in due():
        u = db.q("SELECT username, role FROM users WHERE username=?", (w["owner"],), one=True) if w["owner"] != "system" else {"username": "system", "role": "owner"}
        if not u: continue
        try: run_worker(w["id"], dict(u), triggered=True); n += 1
        except Exception as e: db.audit("scheduler", "worker_trigger_failed", f"worker:{w['id']}", str(e)[:200])
    return n
