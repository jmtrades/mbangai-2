"""Studio: one end-to-end flow per line of work (22 Oct overnight order, workstream 4).
outreach · ads · funnels · creatives · webinars · student training · client delivery.

Every flow is the same three steps. Rules templates always run; with AI budget on, free-form rewrite is available:
  1. DRAFT   - built from a short brief with the programme's cited rules as the template (no model call)
  2. REVIEW  - each asset is scored by the self-critique rubric for its type plus the approval-queue guardrails
  3. QUEUE   - each asset goes to the approval queue (db.enqueue). Held items ('blocked_guardrail') cannot be approved until edited clean.
NOTHING is sent, posted, launched or written to any ad/client account here. Ad plans are paused-only proposals in the queue.
Prospect-facing copy: no income figure of any kind (live fix 6: /terms says we make no income claims); client assets may state their own offer price (programme SOP). No names of people from the programme.
The pitch demo writes to the demo DB with fictional briefs; the real owner's runs write to the real DB, no demo marker anywhere."""
from . import mbang_method as _mm
import json, re, time
from . import db, critique, guardrails

SCHEMA = """CREATE TABLE IF NOT EXISTS studio_runs(id INTEGER PRIMARY KEY, domain TEXT, brief TEXT, assets TEXT, by TEXT, created REAL, demo INTEGER DEFAULT 0)"""
def init(): db.x(SCHEMA)

def _real():
    from . import live_ops
    return live_ops.real()

F = lambda i, label, ph="", long=False: {"id": i, "label": label, "placeholder": ph, "long": long}
COMMON = [F("business", "Business (the student's or client's)", "e.g. a physio studio for runners"),
          F("audience", "Who it's for", "e.g. amateur runners training for a first marathon"),
          F("outcome", "Outcome you can honestly promise (no guarantee)", "e.g. train without the knee pain that stops you at 20 km")]
DOMAINS = {
 "outreach": dict(label="Outreach", lane="Sales", what="First DM and a value-first follow-up for one established high-ticket info/coaching prospect. Drafts go to your approval queue.",
                  fields=[F("prospect", "Prospect (anonymous id or handle)", "e.g. prospect-0142"), F("observation", "Something specific you saw on their page (picks the lever; not pasted into the DM)", "e.g. their reel on pacing long runs", True), *COMMON[1:], F("business", "Brand / business name", "e.g. Northside Physio Lab")],
                  rules=["Opener: one plain sentence about what you help them do, with no income figure or promise; no questions, no pleasantries, no links", "Follow-up: the same line plus one useful asset, statements only; never 'just checking in'; no price"]),
 "ads": dict(label="Ads", lane="Sales", what="Three ad-copy angles plus a paused test plan. The plan is a proposal in the queue; nothing touches an ad account.",
             fields=[*COMMON, F("mechanism", "Name of the method", "e.g. the Stride Reset"), F("cta", "What the ad asks for", "e.g. watch the free 20-minute class")],
             rules=["Hook names the audience and the outcome, no income claim or guarantee", "Test plan stays paused; any spend or activation is the owner's tap (ads approval rule)"]),
 "funnels": dict(label="Funnels", lane="Delivery", what="Registration page, thank-you page and a show-up reminder sequence for the student's own funnel.",
                 fields=[*COMMON, F("event", "Event or lead magnet", "e.g. free class: run 30 km without knee pain"), F("when", "When it happens", "e.g. Thursday 7pm UK")],
                 rules=["Registration page: who it's for and not for, one promise, one CTA (Registration page rubric)", "Thank-you page and reminders build show rate before the event"]),
 "creatives": dict(label="Creatives", lane="Delivery", what="A creative brief, a static-design brief for Canva and a shot list, ready for a designer or editor.",
                   fields=[*COMMON, F("format", "Format", "e.g. 4:5 static + 9:16 short video"), F("proof", "Real proof you're allowed to show (leave blank if none)", "")],
                   rules=["No invented results: proof only if it's real and verifiable", "Text on the creative mirrors the ad hook; one message per creative"]),
 "webinars": dict(label="Webinars", lane="Delivery", what="Webinar outline with slide-by-slide beats, the transition to the offer and the replay follow-up.",
                  fields=[*COMMON, F("mechanism", "Name of the method", "e.g. the Stride Reset"), F("event", "Webinar title", "e.g. Run 30 km without knee pain"), F("offer", "Offer made at the end (client asset: price allowed)", "e.g. 12-week coaching, £600")],
                  rules=["Honest opening deal, show not tell, engagement every 5-10 minutes", "Permission-based transition, Q&A as the second pitch"]),
 "training": dict(label="Student training", lane="Students", what="A one-week training plan for a student or cohort: lesson, assignment, check-in questions and the number to track.",
                  fields=[F("student", "Student or cohort (anonymous id)", "e.g. cohort-oct"), F("stage", "Where they're stuck", "e.g. replies but no booked calls"), F("hours", "Hours they have this week", "e.g. 6")],
                  rules=["Fix only the weakest stage, one at a time", "Every step carries a number to report at the weekly check-in"]),
 "delivery": dict(label="Client delivery", lane="Delivery", what="A weekly client report with this week's numbers, what changed and the next three actions, plus the delivery checklist.",
                  fields=[F("client", "Client (anonymous id)", "e.g. client-07"), F("numbers", "This week's numbers (as recorded)", "e.g. 41 leads, 9 booked, 6 showed, 2 closed", True), F("changed", "What changed this week", "e.g. new hook on the main ad", True)],
                  rules=["Numbers exactly as recorded; nothing projected or invented (report guardrail)", "Next actions tied to the weakest stage"]),
}
DEMO_BRIEF = {"business": "Northside Physio (fictional demo business)", "audience": "amateur runners training for a first marathon",
              "outcome": "train through the long runs without the knee pain that stops you at 20 km", "prospect": "prospect-demo-0142",
              "observation": "your reel on why slowing your easy runs down made the long run feel shorter", "mechanism": "the Stride Reset",
              "cta": "watch the free 20-minute class", "event": "Run 30 km without knee pain", "when": "Thursday 7pm UK", "format": "4:5 static and a 9:16 short",
              "proof": "", "offer": "12-week coaching offer, $750", "student": "student-demo-03", "stage": "gets replies but no booked calls", "hours": "6",
              "client": "client-demo-07", "numbers": "41 leads, 9 booked calls, 6 showed, 2 closed", "changed": "new hook on the main ad; reminder at 2 hours added"}

# P9 #13: in a member's workspace the studio is about THEIR business (never the agency's own high-ticket outreach brief or money rule)
MEMBER_DOMAIN = {
 "outreach": dict(what="A first message and a value-first follow-up for one of your prospects, built from your Business profile. Queued for your approval; nothing is sent.",
                  rules=["The opener is built from your offer and who it's for: no income claims, no invented results", "The follow-up adds one real asset of yours; nothing is sent until you approve it"]),
}
PREFILL = (("business", "business_name"), ("audience", "avatar"), ("outcome", "result"), ("mechanism", "mechanism"), ("proof", "proof"), ("offer", "offer"))


def _member():
    try:
        from . import tenancy
        return tenancy.is_client()
    except Exception: return False


def member_prefill(user):
    """The brief fields a member doesn't have to retype, from member_context (their own facts; proof only what they added as real)."""
    from . import member_context as _mc
    cx = _mc.get(user, "studio")
    p = _mc.public(cx); out = {k: str(p[src])[:400] for k, src in PREFILL if src != "proof" and p.get(src) not in (None, "")}
    if cx.get("proof"): out["proof"] = cx["proof"][0]["claim"][:400]
    return out, cx


def _v(b, k, dflt=""):
    v = (b.get(k) or "").strip()
    return re.sub(r"\s+", " ", v)[:400] if v else dflt

def _assets(domain, b):
    from .profile_fields import clean
    b = clean(b)
    biz, aud, out = _v(b, "business", "your business"), _v(b, "audience", "the people you help"), _v(b, "outcome", "the result they're after")
    mech, ev, when, cta = _v(b, "mechanism", "the method"), _v(b, "event", "the event"), _v(b, "when", "this week"), _v(b, "cta", "Learn more")
    A = []
    def add(kind, rubric, title, body, agent="studio", channel="draft", recipient="", prospect=False, client_asset=False, report=False):
        body = re.sub(r"(?i)\b(the|a|an)\s+\1\b", r"\1", body)
        A.append(dict(kind=kind, rubric=rubric, title=title, body=body.strip(), agent=agent, channel=channel, recipient=recipient,
                      prospect=prospect, client_asset=client_asset, report=report))
    if domain == "outreach" and _member():
        # B13: a member's outreach is written with AI from their profile and only the facts they gave about this prospect (the member-AI
        # gate, one charge, the claim checker and the P9 #8 house rules: outreach_loop.lead_drafts). AI paused -> the clean built-in
        # version, labelled as a template. Never an invented observation ("your last post"): no observation means none is mentioned.
        from . import outreach_loop as _ol
        p = _v(b, "prospect", "")
        prof = _ol.member_profile() or {}
        d = _ol.lead_drafts({"name": p, "answers": {"company": p}}, prof, observation=_v(b, "observation", ""), days=(3,),
                            label=f"Studio outreach: {p or 'prospect'}")
        if d.get("missing"):   # no offer / audience on file: the plain template (the launch kit must not fail), labelled, no AI call
            op, fus = _ol._rules_drafts(p or "your business", prof, d["facts"].get("observation", ""), (3,))
            d = {"opener": op["body"], "followups": fus, "ai": False, "template": True, "label": _ol.TEMPLATE_LABEL,
                 "reason": "add what you sell and who it's for in your Business profile so the drafts can be written for you"}
        add("outreach", "dm_opener", "First message", d["opener"], agent="sales", channel="instagram_dm", recipient=p or "prospect", prospect=True)
        add("follow-up 1", "follow_up", "Follow-up with value (day 3)", d["followups"][0], agent="sales", channel="instagram_dm", recipient=p or "prospect", prospect=True)
        for a in A: a.update(ai=bool(d["ai"]), template=bool(d["template"]), label=d["label"], reason=d.get("reason"))
    elif domain == "outreach":
        # Junior standing format via outreach_loop (approval-gated; Instagram mock when approved).
        from . import outreach_loop as _ol
        p, obs = _v(b, "prospect", "prospect"), _v(b, "observation", "your last post")
        brand = _v(b, "business", biz)
        op = _ol.draft_opener(brand, obs, channel="webinars" if "webinar" in obs.lower() or "class" in obs.lower() else "ads")
        fu = _ol.draft_followup(brand, day=3, channel=op["channel"], lever=op["lever"])
        # Poisonous brief (guarantee / wrong $ in observation or brand): hold by baking the observation into a blocked review path.
        body_op, body_fu = op["body"], fu["body"]
        poison = (obs + " " + brand)
        if (op["guard"]["blocked"]
            or any(w in poison.lower() for w in ("guarantee", "you'll make", "you will make"))
            or re.search(r"[$£€]\s?\d", poison)):
            # Surface the bad brief content so guardrails hold the queue item (owner must rewrite).
            body_op = (body_op + "\n" + obs) if obs else body_op
        add("outreach", "dm_opener", "First message", body_op,
            agent="sales", channel="instagram_dm", recipient=p, prospect=True)
        add("follow-up 1", "follow_up", "Follow-up with value (day 3)", body_fu,
            agent="sales", channel="instagram_dm", recipient=p, prospect=True)
    elif domain == "ads":
        hooks = [f"{aud[:1].upper() + aud[1:]}: {out}.", f"If {aud} keep stalling at the same point, it's rarely effort. It's the plan.", f"The {mech}: what changes in week one, step by step."]
        bodies = [f"Where does progress stall for {aud}? Identify the sticking point before you change the whole plan.",
                  f"More effort alone may not help. Compare your current approach with {mech} and choose one change to test.",
                  f"Start with {mech}. Walk through the first step, practise it and decide what to adjust next."]
        ev = _v(b, "event") or _v(b, "offer") or out
        for i, h in enumerate(hooks, 1):
            add("ad copy", "ad_angle", f"Ad angle {i}", f"{h}\n\n{bodies[i-1]}\n\nCTA: {cta}.",
                agent="ads_ops", channel="meta_ads_draft", recipient="ad account (not connected)", prospect=True)
        add("ad test plan", "generic", "Test plan (paused proposal)",
            f"Campaign: {biz} - {ev}\nStatus: PAUSED proposal. Nothing is created in any ad account.\nAd sets: 1 broad audience, 3 ads (angles 1-3), equal split.\n"
            f"Read after 3 days: CTR (keep anything profitable even under 2%), cost per lead against your own history, booked calls per lead.\n"
            f"Budget and activation: left blank on purpose. Setting a budget or switching anything on is the owner's decision in the approval queue.", agent="studio", channel="internal")
    elif domain == "funnels":
        add("registration page", "registration_page", "Registration page",
            f"# {ev}\n\nFor {aud}: {out}.\nNot for people looking for a quick fix.\n\nWhen: {when}. Free, live, about an hour.\n\nVideo: a 60-second clip from the host on why it's worth turning up live.\n\nWhat you'll learn:\n- the one change to make first\n- what to stop doing this week\n- how {mech} fits around your schedule\n\n"
            f"About your host: two true lines on who runs the class and why (written by the host before approval; no invented results).\n\nField: name\nField: email\nButton: Save my seat\n\nYou'll get a confirmation email and a reminder before we start.", client_asset=True)
        add("thank-you page", "thank_you_page", "Thank-you page",
            f"# You're in. Here's what happens next.\n\n1. Add {ev} ({when}) to your calendar now.\n2. Watch this 3-minute video from the host so you arrive knowing what we'll cover.\n3. One question: what's your biggest challenge right now? Reply to the confirmation email with it and we'll answer it live.\n4. Bring a question you want answered.\n\n"
            f"Bonus for coming live: the one-page plan we use in the class.", client_asset=True)
        add("show-up sequence", "show_up_sequence", "Show-up reminders",
            f"Right after booking (short video from the host): thanks for signing up, here's why the first 10 minutes matter.\n"
            f"24 hours before (email + text): Tomorrow, {when}: {ev}. You'll learn the one change most {aud} miss. Reply YES so we know you're coming.\n"
            f"2 hours before (text): Starts in 2 hours. Why turn up live: we answer your questions on the spot. Link below.\n10 minutes before (text): We're live in 10 minutes. See you soon.", client_asset=True)
    elif domain == "creatives":
        proof = _v(b, "proof", "")
        add("creative brief", "generic", "Creative brief",
            f"Business: {biz}\nAudience: {aud}\nSingle message: {out}\nFormat: {_v(b, 'format', '4:5 static and a 9:16 short')}\n"
            f"Proof: {proof if proof else 'none yet - leave proof off the creative rather than invent it'}\nLook: calm, natural light, real setting, no stock smiles, no text over faces.\nCTA on creative: {cta}", channel="internal")
        add("canva brief", "generic", "Static design brief (Canva)",
            f"Canvas 1080x1350. Headline (max 8 words) from the ad hook. Sub-line: {mech}. One photo, lots of space, brand palette. Logo bottom right, small.\n"
            f"Variants: A headline-led, B photo-led, C question-led. Export PNG. Designer builds in Canva; nothing is published from here.", channel="internal")
        add("shot list", "generic", "Shot list (9:16, 30-40 s)",
            f"1. 0-3 s: the problem in one line, on screen and spoken.\n2. 3-12 s: what most {aud} do instead.\n3. 12-28 s: the first step of {mech}, shown not told.\n4. 28-35 s: CTA: {cta}.\nSubtitles on, keyword on screen, no music over speech.", channel="internal")
    elif domain == "webinars":
        off = _v(b, "offer", "your offer")
        add("webinar script", "webinar_script", "Webinar outline (60-75 min)",
            f"Title: {ev}\nWho it's for: {aud}. Who it's not for: anyone after a quick fix.\n\n"
            f"1. Opening (5 min): honest deal - by the end you'll leave with the first step of {mech}, even if you never buy; there's an offer at the end.\n"
            f"2. Authority (5 min): who the host is and why they teach this, in two true lines.\n3. The big opportunity (5 min): why most {aud} stall at the same point.\n"
            f"4. Personal story (5 min): the host's own story of getting it wrong first.\n5. Core teaching (25 min): {mech} in three steps, each shown on screen, a question to the chat every 5-10 minutes.\n"
            f"6. Offer (10 min): ask permission first - 'Want to hear how we can do this together?' Then {off}: who it's for, what happens after they join.\n"
            f"7. Objections and Q&A (10 min): time, cost, 'I've tried before' - Q&A is the second pitch.\n8. Close (5 min): next step - book a call to see if it fits.", client_asset=True)
        add("replay follow-up", "replay_followup", "Replay and follow-up",
            f"Within 2 hours: the replay of {ev}, a three-line summary of {mech}, and one next step: book a call if you want help applying it.\n"
            f"Next day (24 hours): the question most people asked - how this fits a busy week - answered as a short FAQ, plus the replay link.\n"
            f"48 hours: the real deadline, only if there is one (the date the offer actually closes). Book a call before then if it's a fit.\n"
            f"After that: non-buyers move to the nurture sequence (one useful email a week, no pressure).", client_asset=True)
    elif domain == "training":
        st, stage, hrs = _v(b, "student", "student"), _v(b, "stage", "the weakest stage"), _v(b, "hours", "5")
        add("training plan", "generic", "One-week training plan",
            f"For: {st} · Stuck at: {stage} · Time this week: {hrs} hours\n\nFocus on the weakest stage first.\n"
            f"Day 1 (1 h): re-read your last 20 conversations and mark where they stop.\nDay 2 (1 h): rewrite the message at that point using the small-yes rule (one question, earn the next step).\n"
            f"Days 3-5 (3 h): send to warm contacts first; log every reply in the tracker.\nDay 6 (1 h): bring 3 conversations to the review tool and fix what it flags.\n\n"
            f"Number to report at check-in: replies that reached a booked call, out of conversations started.\nCheck-in questions: What did you send? What happened? What will you change?", recipient=st, channel="student_portal")
    elif domain == "delivery":
        cl, nums, chg = _v(b, "client", "client"), _v(b, "numbers", "(numbers not entered)"), _v(b, "changed", "(nothing recorded)")
        add("client report", "generic", "Weekly client report",
            f"Client: {cl}\nThis week, as recorded: {nums}.\nWhat changed: {chg}.\n\nWhat the numbers say: look at the stage with the biggest drop first; we only change one thing at a time.\n"
            f"Next three actions:\n1. Keep the change that's working for another full week before judging it.\n2. Add a reminder before every booked call.\n3. Review the three calls that didn't close and note the objection.\n\nAll figures are this week's recorded numbers. Nothing here is a forecast.",
            recipient=cl, channel="client_report_draft", report=True)
        add("delivery checklist", "generic", "Delivery checklist",
            "[ ] Numbers pulled from the tracker (not estimated)\n[ ] One change agreed for next week\n[ ] Assets updated and sent for approval\n[ ] Call booked for the weekly review\n[ ] Anything outgoing is in the approval queue",
            channel="internal")
    return A

def review(asset):
    body = guardrails.ad_review_text(asset["body"], asset.get("offer_price")) if asset["kind"] == "ad copy" else asset["body"]
    s = critique.score(body, asset["rubric"])
    g = guardrails.check(f"{asset['title']}\n{body}", prospect=asset["prospect"], report=asset["report"], client_asset=asset["client_asset"])
    return {"score": s["score"], "pass_bar": s["pass_bar"], "rubric": "Internal test plan" if asset.get("kind") == "ad test plan" else s["label"], "passed": s["passed"] and not g["blocked"], "blocked": g["blocked"],
            "failing": [{"label": f.get("label"), "fix": f.get("fix"), "blocking": f.get("blocking", False)} for f in s["failing"]][:8],
            "flags": [{"rule": f["rule"], "match": f["match"]} for f in g["flags"]][:8],
            "sources": list(dict.fromkeys(r["source"].get("title") for r in s["rules"] if isinstance(r.get("source"), dict) and r["source"].get("title")))[:4]}

@_mm.applies(kind='coaching', text='brief', kind_arg='domain')
def run(domain, brief, by):
    if domain not in DOMAINS: raise KeyError(domain)
    from . import member_context
    demo = not _real() and not member_context.FOR_CLIENT.get()
    pre, cx = member_prefill(by) if _member() else ({}, None)
    b = {**(DEMO_BRIEF if demo else {}), **pre, **{k: v for k, v in (brief or {}).items() if isinstance(v, str) and v.strip()}}
    out = []
    if domain == "ads":
        profile = (cx or {}).get("profile") or member_context.profile(by)
        price = member_context.price_text(profile)
    for a in _assets(domain, b):
        if a["kind"] == "ad copy" and domain == "ads":
            a["offer_price"] = price
        r = review(a)
        meta = {"studio": domain, "offer_price": a.get("offer_price"), "prospect_facing": a["prospect"], "client_asset": a["client_asset"], "report": a["report"], "review": {k: r[k] for k in ("score", "passed", "rubric")}}
        meta.update({k: a[k] for k in ("ai", "template", "label") if k in a})   # B13: the queue says whether AI or the built-in template wrote it
        if cx and cx.get("built_from"): meta["built_from"] = cx["built_from"]
        if a["kind"] in ("outreach", "follow-up 1", "booking"):
            meta["opener"] = a["kind"] == "outreach"
            meta["outreach_loop"] = True
            meta["channel"] = "instagram"
            meta["transport"] = "mock"
            meta["go_live"] = "needs a Meta/Instagram Graph API key + approval"
            if a["kind"] != "outreach":
                meta["prior_contact"] = "studio follow-up / prior draft in same run"
        qid = db.enqueue(None, a["agent"], a["kind"], a["channel"], a["recipient"] or "-", a["title"], a["body"], meta=meta, demo=demo)
        st = (db.q("SELECT status FROM queue WHERE id=?", (qid,), one=True) or {}).get("status") if qid else "not_queued"   # c87 E-15
        out.append({**{k: a[k] for k in ("kind", "title", "body", "channel", "recipient", "prospect", "client_asset")}, **{k: a[k] for k in ("ai", "template", "label", "reason") if k in a},
                    "review": r, "queue_id": qid, "queue_status": st})
    rid = db.x("INSERT INTO studio_runs(domain,brief,assets,by,created,demo) VALUES(?,?,?,?,?,?)", (domain, json.dumps(b), json.dumps(out), by, time.time(), int(demo)))
    db.audit(by, "studio_run", f"studio:{rid}", f"{domain}: {len(out)} drafts queued for approval, nothing sent")
    return {"id": rid, "domain": domain, "steps": _steps(out), "assets": out, "sent": 0,
            "note": "Drafts only. Every asset is in the approval queue; nothing was sent, posted or written to any account."}

def _steps(out):
    held = sum(1 for a in out if a["queue_status"] == "blocked_guardrail")
    return [{"key": "draft", "label": "Drafted", "detail": f"{len(out)} assets from your brief"},
            {"key": "review", "label": "Reviewed", "detail": f"{sum(1 for a in out if a['review']['passed'])}/{len(out)} pass the rubric and guardrails"},
            {"key": "queue", "label": "In approval queue", "detail": f"{len(out) - held} waiting for you" + (f", {held} held until edited" if held else "")}]

def catalogue():
    demo = not _real()
    rows = db.q("SELECT id,domain,by,created,assets FROM studio_runs WHERE COALESCE(demo,0)=? ORDER BY id DESC LIMIT 20", (int(demo),))
    recent = [{"id": r["id"], "domain": r["domain"], "by": r["by"], "created": r["created"], "assets": len(json.loads(r["assets"] or "[]"))} for r in rows]
    try:
        from . import llm
        ai = "AI rewriting is on for free-form requests" if llm.available() else "AI rewriting is paused. While it’s off, drafts use templates"
    except Exception:
        ai = "AI rewriting is paused. While it’s off, drafts use templates"
    mem = _member()
    doms = [{"id": k, **{x: v[x] for x in ("label", "lane", "what", "fields", "rules")}, **(MEMBER_DOMAIN.get(k, {}) if mem else {})} for k, v in DOMAINS.items()]
    return {"domains": doms, "defaults": DEMO_BRIEF if demo else {}, "recent": recent, "ai": ai}


def catalogue_for(user):
    """The catalogue plus, in a member's workspace, their own facts prefilled and the 'Built for you from' line."""
    c = catalogue()
    if _member():
        pre, cx = member_prefill(user); c["defaults"] = {**c["defaults"], **pre}; c["built_from"] = cx.get("built_from") or ""
    return c

def get(rid):
    demo = not _real()
    r = db.q("SELECT * FROM studio_runs WHERE id=? AND COALESCE(demo,0)=?", (rid, int(demo)), one=True)
    if not r: raise KeyError(rid)
    out = json.loads(r["assets"] or "[]")
    for a in out:   # live queue status (it may have been approved/rejected since)
        q = db.q("SELECT status FROM queue WHERE id=?", (a["queue_id"],), one=True); a["queue_status"] = q["status"] if q else "gone"
    return {"id": r["id"], "domain": r["domain"], "brief": json.loads(r["brief"] or "{}"), "assets": out, "steps": _steps(out), "created": r["created"]}

# ---------------------------------------------------------------- beyond: next best action + launch kit
# Bottleneck stage (diagnostic engine) -> the Studio line that fixes it. One stage at a time.
FIX = {"open_rate": ("outreach", "Few messages get opened: rewrite the first line around something real on their page."),
       "reply_rate": ("outreach", "Opened but no conversation: one question, about them, no link."),
       "link_rate": ("outreach", "Conversations stall before the link: earn a small yes first, then offer the next step."),
       "book_rate": ("outreach", "Links sent but few bookings: follow up with value, not a nudge."),
       "show_rate": ("funnels", "Booked calls don't show: build the show-up sequence (video right after booking, text reminders, reply YES)."),
       "close_rate": ("training", "Calls show but don't close: a week of objection practice on the calls that didn't close."),
       "optin_rate": ("funnels", "Visitors don't register: rebuild the registration page (who it's for, one promise, one button)."),
       "webinar_show_rate": ("funnels", "Registrants don't attend: thank-you page and reminders that resell showing up."),
       "webinar_close_rate": ("webinars", "Attendees don't buy: rework the transition and the offer segment."),
       "ctr": ("ads", "Ads don't get clicks: three new hook angles to test (paused proposal).")}

def next_action(user=None):
    """The one Studio line to run next, from the funnel diagnosis (real tracker for the owner, fictional numbers in the demo).
    P9 #7: in a member's workspace this NEVER touches live_data (the owner's tracker / send log): it is the member's own next action."""
    from . import diagnostic as dg, tenancy
    if tenancy.is_client():
        from . import member_journey
        uname = (user or {}).get("username") if isinstance(user, dict) else user
        na = member_journey.next_action(uname or "")
        return {**na, "domain_label": DOMAINS.get(na.get("domain"), {}).get("label") if isinstance(DOMAINS.get(na.get("domain")), dict) else None}
    if _real():
        from . import live_data
        a = live_data.diagnostic(); src = "your lead tracker"
    else:
        a = dg.analyse(dg.DEMO_INPUT); src = "the fictional demo numbers"
    bn = a.get("bottleneck")
    if not bn: return {"stage": None, "domain": None, "why": f"No stage has enough volume to judge yet (at least {dg.MIN_SAMPLE} events) in {src}. Keep logging; nothing to fix blindly.", "source": src}
    dom, why = FIX.get(bn["key"], ("outreach", "Start with outreach."))
    return {"stage": bn["label"], "rate_pct": bn.get("rate_pct"), "domain": dom, "domain_label": DOMAINS[dom]["label"], "why": why, "source": src}

KIT = ["outreach", "ads", "funnels", "creatives", "webinars", "delivery"]
def launch_kit(brief, by):
    """One brief > the whole launch: outreach, ads, funnel pages, creatives, webinar, client report. Every asset reviewed and queued."""
    runs = [run(d, brief, by) for d in KIT]
    assets = sum(len(r["assets"]) for r in runs); held = sum(1 for r in runs for a in r["assets"] if a["queue_status"] == "blocked_guardrail")
    return {"runs": [{"id": r["id"], "domain": r["domain"], "assets": len(r["assets"]), "passed": sum(1 for a in r["assets"] if a["review"]["passed"])} for r in runs],
            "assets": assets, "held": held, "sent": 0, "note": f"{assets} drafts across {len(KIT)} lines of work are in the approval queue ({held} held until edited). Nothing was sent."}


def freeform(domain, brief, instruction, by):
    """Row 23 free-form generation: rules draft first, then one AI rewrite of each asset body when budget > 0.
    Still reviewed and queued; nothing is sent. Falls back to the rules draft if AI is off or fails."""
    if domain not in DOMAINS: raise KeyError(domain)
    from . import llm, tools
    demo = not _real()
    b = {**(DEMO_BRIEF if demo else {}), **(member_prefill(by)[0] if _member() else {}), **{k: v for k, v in (brief or {}).items() if isinstance(v, str) and v.strip()}}
    instr = (instruction or "").strip()[:800]
    ai_on = not llm.budget_zero() and llm.available()   # A1: one gate
    if not ai_on or not instr:
        base = run(domain, brief, by)
        note = ("Free-form rewrite skipped (AI budget off or unavailable)." if not ai_on
                else "Pass instruction= to rewrite with the model.")
        return {**base, "ai": "on" if ai_on else "off", "note": base["note"] + " " + note}
    sysmsg = tools.persona("copy") + (
        "\nRewrite the draft below for the owner's brief. Keep the same intent and any cited programme rules. "
        "Do not invent results, testimonials, income claims or named people. Prospect-facing copy: no income figures or promises at all; openers are one plain sentence with no questions. "
        "Return only the rewritten markdown body.")
    out = []
    for a in _assets(domain, b):
        user = f"DOMAIN: {domain}\nINSTRUCTION: {instr}\nTITLE: {a['title']}\nDRAFT:\n{a['body'][:3500]}"
        try:
            body, _ = llm.chat(sysmsg, user, max_tokens=900, temperature=0.3)
            body = (body or "").strip() or a["body"]   # copy is written AS the student ("my clients" is theirs), so no depersonalise here
        except llm.LLMError:
            body = a["body"]
        a2 = {**a, "body": body}
        r = review(a2)
        meta = {"studio": domain, "freeform": True, "prospect_facing": a2["prospect"], "client_asset": a2["client_asset"],
                "report": a2["report"], "review": {k: r[k] for k in ("score", "passed", "rubric")}}
        if a2["kind"] in ("outreach", "follow-up 1", "booking"):
            meta["opener"] = a2["kind"] == "outreach"
            meta["outreach_loop"] = True
            meta["channel"] = "instagram"
            meta["transport"] = "mock"
            meta["go_live"] = "needs a Meta/Instagram Graph API key + approval"
            if a2["kind"] != "outreach":
                meta["prior_contact"] = "studio follow-up / prior draft in same run"
        qid = db.enqueue(None, a2["agent"], a2["kind"], a2["channel"], a2["recipient"] or "-", a2["title"], a2["body"],
                         meta=meta, demo=demo)
        st = (db.q("SELECT status FROM queue WHERE id=?", (qid,), one=True) or {}).get("status") if qid else "not_queued"   # c87 E-15
        out.append({**{k: a2[k] for k in ("kind", "title", "body", "channel", "recipient", "prospect", "client_asset")},
                    "review": r, "queue_id": qid, "queue_status": st})
    rid = db.x("INSERT INTO studio_runs(domain,brief,assets,by,created,demo) VALUES(?,?,?,?,?,?)",
               (domain, json.dumps({**b, "freeform": instr}), json.dumps(out), by, time.time(), int(demo)))
    db.audit(by, "studio_freeform", f"studio:{rid}", f"{domain}: {len(out)} AI rewrites queued, nothing sent")
    return {"id": rid, "domain": domain, "steps": _steps(out), "assets": out, "sent": 0, "ai": "on",
            "note": "Free-form AI rewrite applied. Every asset is in the approval queue; nothing was sent."}
