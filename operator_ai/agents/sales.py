"""Sales Agent: qualifies + scores an inbound lead (transparent rules), drafts reply / setter script / pre-call brief / follow-ups grounded
in the course's sales SOPs, proposes a call slot (calendar placeholder). Everything outgoing goes to the approval queue."""
import json, re
from .. import llm, tools, db
from ..runtime import Run
from .common import next_slots

QUESTIONS = [
    {"key": "business", "q": "What do you sell and to whom?"},
    {"key": "revenue", "q": "Roughly what's your monthly revenue right now?", "type": "number"},
    {"key": "capital", "q": "Do you have capital set aside to invest in growing this (ads, team, programme)?", "options": ["yes", "some", "no"]},
    {"key": "timeline", "q": "How soon do you want to start?", "options": ["now", "1-3 months", "later"]},
    {"key": "decision", "q": "Are you the decision-maker?", "options": ["yes", "shared", "no"]},
    {"key": "bottleneck", "q": "What's the single biggest thing holding growth back?"},
]

def money(v):
    """Monthly revenue as typed by a person: 15000, '£15k a month', '$20,000/mo', '10-20k', '1.5m a year' (yearly figures become monthly)."""
    if isinstance(v, (int, float)): return float(v)
    t = str(v or "").lower().replace(",", "")
    m = re.search(r"(\d+(?:\.\d+)?)\s*(k|m)?", t)
    if not m: return 0.0
    n = float(m.group(1)) * {"k": 1e3, "m": 1e6}.get(m.group(2) or "", 1)
    if not m.group(2) and re.match(r"\d+(?:\.\d+)?\s*-\s*\d+(?:\.\d+)?\s*k", t[m.start():]): n *= 1e3   # '10-20k'
    if re.search(r"\b(?:a|per|/)\s*(?:year|yr|annum)\b|\bannual|\byearly", t): n /= 12
    return n
def _opt(v, opts):
    """Map a typed answer onto one of the option values ('yes, just me' -> 'yes', 'in 2 months' stays unknown)."""
    t = str(v or "").strip().lower()
    return next((o for o in opts if t == o or t.startswith(o + " ") or t.startswith(o + ",")), t)
def score_lead(a):
    from .. import settings
    a = {**a, "capital": _opt(a.get("capital"), ("yes", "some", "no")), "timeline": _opt(a.get("timeline"), ("now", "1-3 months", "later")),
         "decision": _opt(a.get("decision"), ("yes", "shared", "no"))}
    W = settings.get("lead_weights"); hot, warm = settings.get("hot_threshold"), settings.get("warm_threshold")
    pts, why = 0, []
    def add(n, reason): nonlocal pts; pts += n; why.append(f"{'+' if n >= 0 else ''}{n} {reason}")
    rev = money(a.get("revenue"))
    add(round(W["revenue"] * (1 if rev >= 10000 else .6 if rev >= 3000 else .2 if rev > 0 else 0)), f"monthly revenue {rev:,.0f}")
    add(round(W["capital"] * {"yes": 1, "some": .5}.get(a.get("capital"), 0)), f"capital to invest: {a.get('capital') or 'unknown'}")
    add(round(W["timeline"] * {"now": 1, "1-3 months": .5}.get(a.get("timeline"), 0)), f"timeline: {a.get('timeline') or 'unknown'}")
    add(round(W["decision"] * {"yes": 1, "shared": .5}.get(a.get("decision"), 0)), f"decision-maker: {a.get('decision') or 'unknown'}")
    clear = len((a.get("bottleneck") or "").split()) >= 4
    add(W["bottleneck"] if clear else 0, "clear bottleneck stated" if clear else "bottleneck vague")
    tier = "hot" if pts >= hot else "warm" if pts >= warm else "cold"
    return {"score": pts, "tier": tier, "breakdown": why}

# Outreach playbook (Junior 18 Oct): line 1 = 'Let me make [Brand] $50k-$100k a month through ads/webinars, starting with [specific].'
# One row per bottleneck (first keyword match wins): channel, the specific starting point (noun phrase, no $), then two lines in an
# operator's voice: the diagnosis (ties back to what THEY said) and the mechanism. No $, no promises, no past results.
PLAYBOOK = [
    ("no-show", "webinars", "the booked calls that never show up",
     "The no-shows you mentioned are usually a trust gap before the call, not a lead problem.",
     "A short pre-call video and a tighter reminder sequence usually close most of it."),
    ("attendance", "webinars", "the registrants who never turn up live",
     "Low live attendance is usually the first 24 hours after sign-up, not the ads.",
     "Fix the confirmation page and reminders, and show-up follows."),
    ("close", "webinars", "the sales calls you're already taking but not closing",
     "When calls don't close, the call is usually doing the selling the webinar should have done.",
     "A webinar that pre-sells the offer sends buyers to the calendar, not browsers."),
    ("cold", "ads", "the leads that go cold after they fill in the form",
     "Leads go cold in the first five minutes, not the first five days.",
     "Speed to lead plus a value-first first message keeps them warm."),
    ("stopped working", "ads", "the campaigns that stalled after the update",
     "After the update, broad targeting with strong creative usually beats tight audiences.",
     "The fix is usually creative volume and a cleaner conversion signal."),
    ("not enough booked", "ads", "the ad traffic that isn't turning into booked calls",
     "When clicks don't book, the page usually asks for the call too early.",
     "One short qualifying step before the calendar lifts both bookings and quality."),
    ("booked calls from ads", "ads", "the ad traffic that isn't turning into booked calls",
     "When ads don't produce steady booked calls, the page usually asks for the call too early.",
     "One short qualifying step before the calendar lifts both bookings and quality."),
    ("unqualified", "ads", "the unqualified leads clogging your calendar",
     "Unqualified calls usually mean the ad and the form aren't doing the filtering.",
     "Two honest questions on the form fix most of it."),
    ("find clients", "ads", "one clear offer that books qualified calls",
     "Not finding clients is usually an offer problem dressed up as a traffic problem.",
     "One clear offer to one audience, then scale what books."),
    ("show", "webinars", "the booked calls that never show up",
     "The no-shows you mentioned are usually a trust gap before the call, not a lead problem.",
     "A short pre-call video and a tighter reminder sequence usually close most of it."),
]
DEFAULT_PLAY = ("", "ads", "the leads already sitting in your pipeline",
                "Going on what you shared on the form, the quickest win is in leads you already have.",
                "We start there, before adding any more traffic.")
def play(a):
    b = (a.get("bottleneck") or "").lower()
    return next((p for p in PLAYBOOK if p[0] in b), DEFAULT_PLAY)
TOPIC = {"no-show": "no-shows", "show": "no-shows", "attendance": "live attendance", "close": "close rates", "cold": "leads going cold",
         "stopped working": "post-update ad accounts", "not enough booked": "ads that don't book calls", "booked calls from ads": "ads that don't book calls",
         "unqualified": "unqualified calls", "find clients": "offers that don't book", "": "existing pipelines"}
def followups(a, l1):
    """Value-only follow-ups (house style): same line 1, ONE new offer each, statements only, nothing claimed as attached."""
    t = TOPIC.get(play(a)[0], "existing pipelines")
    return [f"{l1}\nI mapped where {t} usually break for programmes like yours: three fixes, in order.\nReply 'map' and it's yours.",
            f"{l1}\nI can run the model on your own numbers, kept conservative.\nReply 'model' and I'll send it.",
            f"{l1}\nLast note from me on this.\nIf it becomes a priority, reply 'clip' for a two-minute walkthrough on demo data."]

def ask_line(slots, tier):
    """Small ask as a statement. Same-day slots read 'Mon 19 Oct at 10:00 or 14:00 UK'."""
    if tier == "cold" or len(slots) < 2: return "Reply 'breakdown' and I'll send the short version."
    a, b = slots[0].replace(" UK", ""), slots[1].replace(" UK", "")
    da, ta = a.rsplit(" ", 1); db_, tb = b.rsplit(" ", 1)
    when = f"{da} at {ta} or {tb} UK" if da == db_ else f"{a} or {b} UK"
    return f"{when} both work for a 15-minute look."

def shape_reply(a, tg, tier, slots, ai_body=None):
    """Final reply structure, always: line 1 (target), line 2 (diagnosis), ONE mechanism line, one selective line, the ask.
    The AI may supply the mechanism line (grounded in the course); it is kept only if it is short, clean and a statement."""
    from ..guardrails import scan as _scan
    _, channel, _, diag, mech = play(a)
    for x in (ai_body or []):
        x = x.strip()
        low = x.lower()
        if not x or x == diag or "ignore this" in low or "15-minute" in low or "breakdown" in low or "$" in x or "?" in x: continue
        if 6 <= len(x.split()) <= 20 and not _scan(x) and not low.startswith(("it comes from", "you mentioned")):
            mech = x if x.endswith(".") else x + "."
        break
    return polish("\n".join([target_line(tg), diag, mech, f"If {channel} aren't the focus this quarter, ignore this.", ask_line(slots, tier)]))

def brand(a):
    return (a.get("brand") or "").strip() or "your programme"
def source_line(a):
    """Line 2: the diagnosis, tied to what the lead told us."""
    return play(a)[3]

BAD_PATTERNS = [r"\bthe\s+(?:lots of|a lot of|loads of|too many|not enough|can't|cannot|my|our|their|your|a|an|the)\b", r"\bthe\s+no\b(?!-)",
                r"\b(\w{2,})\s+\1\b", r"\byou mentioned\b.*\byou mentioned\b", r"\s[,.!?]", r"[.]{2,}(?!\.)", r"  +"]
def polish(msg):
    """Deterministic post-edit pass for obvious grammar slips in drafts (runs on AI and rules-only drafts)."""
    out = []
    for line in (msg or "").splitlines():
        l = re.sub(r"\bthe\s+(lots of|a lot of|loads of|too many|not enough|can't|cannot|my|our|their|your|a|an|the)\b", r"\1", line, flags=re.I)
        l = re.sub(r"\bthe\s+no\b(?!-)", "no", l, flags=re.I)
        l = re.sub(r"\b(\w{2,})\s+\1\b", r"\1", l, flags=re.I)
        l = re.sub(r"\s+([,.!?])", r"\1", l); l = re.sub(r"\.{2,}", ".", l); l = re.sub(r" {2,}", " ", l).strip()
        if l.count("you mentioned") > 1: l = l.replace(" you mentioned", "", l.count("you mentioned") - 1)
        if l and l[0].isalpha() and l[0].islower(): l = l[0].upper() + l[1:]
        out.append(l)
    return "\n".join(x for x in out if x)


from ..guardrails import RANGE_TEXT
def target(a, tier="hot"):
    """Line-1 TARGET (house rule, Junior 18 Oct): the only dollar figure in prospect copy is the fixed income-added range
    '$50k-$100k a month'. It is the programme's target band, not computed per lead, and never a guarantee.
    Decision: the range goes to QUALIFIED leads (hot/warm, i.e. booked toward a call). Cold leads (nurture, no booking) get a
    no-figure line, because nothing they told us qualifies them yet and a money line to an unqualified lead reads as hype."""
    _, channel, lever, _, _ = play(a)
    qualified = tier in ("hot", "warm")
    return {"figure": RANGE_TEXT if qualified else None, "lever": lever, "channel": channel, "brand": brand(a), "qualified": qualified,
            "internal_math": ("Fixed house range $50k-$100k/month (not per lead): lead is qualified (" + tier + ")." if qualified
                              else "Lead not qualified (cold): no-figure line 1, no $ in the message.")}

def target_line(tg):
    """Line 1: one statement, no questions or pleasantries. Qualified: the fixed range is the only $. Cold: no $ at all."""
    b, ch = tg.get("brand") or "your programme", tg.get("channel") or "ads"
    if not tg.get("figure"): return f"Let me help {b} grow through {ch}, starting with {tg['lever']}."
    return f"Let me make {b} {RANGE_TEXT} through {ch}, starting with {tg['lever']}."

LINE1 = re.compile(r"^Let me make [^$?\n]+ \$50k-\$100k a month through (?:ads|webinars), starting with [^$?\n]+\.$")
LINE1_NOFIG = re.compile(r"^Let me help [^$?\n]+ grow through (?:ads|webinars), starting with [^$?\n]+\.$")

def run(lead, _started=None, burst=None):
    a = lead.get("answers", {})
    r = Run("sales", f"Lead: {lead.get('name','?')}", lead, subject=lead.get("name", ""))
    if _started: _started(r.id)
    r.plan(["Score the lead against qualification rules", "Work out a conservative outcome target (internal maths)", "Retrieve the course's setter / show-rate / follow-up guidance",
            "Draft reply, setter script, pre-call brief and follow-ups", "Propose call slots (calendar placeholder)", "Queue every outgoing item for owner approval"])
    sc = r.tool("score_lead", {"answers": a}, lambda: score_lead(a), plan_idx=0)
    lid = lead.get("id") or db.x("INSERT INTO leads(name,email,source,message,answers,score,tier,status,created,demo) VALUES(?,?,?,?,?,?,?,?,strftime('%s','now'),?)",
        (lead.get("name"), lead.get("email"), lead.get("source"), lead.get("message"), json.dumps(a), sc["score"], sc["tier"], "qualified", int(lead.get("demo", 0))))
    db.x("UPDATE leads SET score=?, tier=?, status='qualified' WHERE id=?", (sc["score"], sc["tier"], lid))
    tg = r.tool("outcome_target", {"revenue": a.get("revenue"), "bottleneck": a.get("bottleneck")}, lambda: target(a, sc["tier"]), plan_idx=1)
    res = r.tool("search_corpus", {"queries": 3}, lambda: tools.search(["setter opener value first micro yes qualify form answers",
              "speed to lead follow up earn the call show rate", f"sales call {a.get('bottleneck','')} objection"], k=8), plan_idx=2,
              summarize=lambda rs: [x["chunk"].id for x in rs])
    ev = tools.evidence_from(res, prefix="E")
    from .. import external
    ext = external.snippets("sales,setter")[:3]
    slots = next_slots(3)
    drafts = None
    try:
        if burst and not burst.get("use_ai", True): raise llm.LLMError("AI disabled for this burst (rules-only drafts)")
        out, _ = r.tool("llm.draft_sales_assets", {"tier": sc["tier"]}, lambda: llm.chat(tools.persona("copy") + (
            "\nYou are the Sales Agent for the programme. Write drafts for the OWNER to approve; nothing is sent automatically. Ground tactics in EVIDENCE with [E#]. "
            "In setter_script and pre_call_brief ONLY you may also cite EXTERNAL [X#] items, always prefixed 'external best practice:'; course [E#] comes first. "
            "HOUSE STYLE for 'reply' and 'followups' (these go to the lead; write the finished message, never instructions or notes to yourself; no [E#] refs in them): "
            "line 1 is EXACTLY the TARGET line given, copied verbatim; line 2 is EXACTLY the SOURCE line given; NO question marks anywhere in reply/followups (asks are statements); "
            "MONEY RULE: the TARGET line is the ONLY dollar figure allowed in reply/followups (if it has none, write no $ at all), and the message must START with it. Never use definitive outcome wording (we're going to add, will add, adds, you'll make); keep it hedged (could, likely, is sitting in). Never write any other $ amount, 'k' money figure or 'dollars' anywhere in them. "
            "then ONE short line on the mechanism, drawn from the EVIDENCE and applied to their situation, written like a senior operator talking to a peer (specific, plain, confident, no hype); then one selective/no-pressure line; then a small ask as a statement. One idea per line, 5-15 words per line (line 1 excepted), under 90 words, "
            "no greeting, no 'hey', no emoji. Hot/warm ask = '<slot A> or <slot B> both work for a 15-minute look.' with two times copied verbatim from PROPOSED SLOTS. Cold ask = 'Reply \\'breakdown\\' and I\\'ll send the short version.' "
            "Banned words (never write them, in any form): proven, price, pricing, cost/costs/costing (except 'cost per call'), fee, setup, retainer, rev share, investment, discount, guarantee, 'you will make', 'proven to', past results or case studies, "
            "'reaching out because', 'just checking in', 'let me know your thoughts', 'hope you're well'. "
            "Follow-ups: each starts with the same TARGET line, then offers ONE new asset chosen only from: a breakdown of their funnel numbers, the money model with their numbers, "
            "a short clip of the agent working on clearly fictional demo data. Never invent videos, guides, results or content that doesn't exist. "
            "EXAMPLE reply shape:\nLet me make Brightforge Coaching $50k-$100k a month through webinars, starting with the booked calls that never show up.\nThe no-shows you mentioned are usually a trust gap before the call, not a lead problem.\nA short pre-call video and a tighter reminder sequence usually close most of it.\nIf calls aren't the focus this quarter, ignore this.\n<slot A> or <slot B> both work for a 15-minute look.\n(<slot A>/<slot B> = two of PROPOSED SLOTS, copied verbatim)\n"
            "Return JSON: {\"reply\":\"email/DM reply to the lead (under 120 words, no [E#] refs inside)\",\"setter_script\":\"bulleted call opener + 5 questions, with [E#]\","
            "\"pre_call_brief\":\"bullets for the closer: situation, likely objections, angle, with [E#]\",\"followups\":[]}"),
            f"LEAD: {json.dumps(lead)}\nSCORE: {sc}\nTARGET: {json.dumps(target_line(tg))}\nSOURCE: {json.dumps(source_line(a))} (lever: {tg['lever']})\nPROPOSED SLOTS: {slots if sc['tier']!='cold' else 'none (cold lead: nurture, no booking)'}\n\nEVIDENCE:\n{tools.fmt_evidence(ev, 600)}\n\n{external.fmt(ext)}",
            json_mode=True, max_tokens=1500), plan_idx=3, summarize=lambda o: list(o[0].keys()))
        r.llm_used.append("drafts"); drafts = out
    except llm.LLMError:
        l1 = target_line(tg); _, _, _, diag, mech = play(a)
        drafts = {"reply": shape_reply(a, tg, sc["tier"], slots),
                  "setter_script": f"- Open on their form answer: \"{a.get('bottleneck') or 'growth'}\". Ask what it looks like week to week\n- What have you tried so far, and what happened?\n- If this were fixed in 90 days, what changes for you?\n- Who else weighs in on a decision like this?\n- When would you want this running?\n- Offer two times; confirm the one they pick",
                  "pre_call_brief": f"- Score {sc['score']} ({sc['tier']}): {'; '.join(sc['breakdown'][:3])}\n- Bottleneck in their words: {a.get('bottleneck') or 'not stated'}\n- Likely angle: {tg['lever']} via {tg['channel']}\n- Likely objection: timing / 'tried this before'. Ask what was different last time",
                  "followups": followups(a, l1)}
    r.tool("propose_slots", {"calendar": "placeholder"}, lambda: slots if sc["tier"] != "cold" else [], plan_idx=4)
    def force_line1(msg):
        """Line 1 is always the computed, hedged target line (never the model's own figure). Any other line carrying a $ amount is dropped."""
        l1 = target_line(tg)
        lines = [x for x in tools.XREF.sub("", tools.REF.sub("", msg or "")).splitlines() if x.strip()]
        if lines and (lines[0].strip() == l1 or "$" in lines[0] or "TARGET" in lines[0] or lines[0].startswith(("Let me make", "Let me help"))): lines = lines[1:]
        from ..guardrails import scan as _scan
        body = [x for x in lines if "$" not in x]
        body = [x for i, x in enumerate(body) if i < 1 or not _scan(x)]   # drop AI insight lines that trip a guardrail (e.g. 'proven', 'cost'); keep the ask
        body = [x.replace("?", ".") if x.rstrip().endswith("?") else x for x in body]   # asks are statements
        return polish("\n".join([l1] + body))
    def force_line2(msg):
        lines = msg.splitlines(); l2 = source_line(a)
        if len(lines) > 1 and (lines[1].lower().startswith("it comes from") or lines[1] == l2): lines[1] = l2
        else: lines.insert(1, l2)
        return "\n".join(lines)
    _ai_lines = [x for x in tools.XREF.sub("", tools.REF.sub("", drafts.get("reply", ""))).splitlines() if x.strip()]
    from .. import guardrails as _g
    _ai_body = [x for x in _ai_lines if not (x.startswith(("Let me make", "Let me help")) or "$" in x or x.strip() == source_line(a) or x.lower().startswith("it comes from")
                                             or _g.money_flags(x) or _g.scan(x))]   # '£15k' from the lead's own form is still a figure in prospect copy: drop the line
    drafts["reply"] = shape_reply(a, tg, sc["tier"], slots, _ai_body if "drafts" in r.llm_used else None)
    drafts["followups"] = followups(a, target_line(tg))   # deterministic, value-only (AI follow-ups drifted into repeats / 'here is' claims)
    def queue():
        ids = []
        demo = bool(lead.get("demo"))
        ids.append(db.enqueue(r.id, "sales", "reply", "email", lead.get("email") or lead.get("name"), "Re: your application", drafts["reply"], {"lead_id": lid, "prior_contact": "lead application"}, demo))
        if sc["tier"] != "cold":
            ids.append(db.enqueue(r.id, "sales", "booking", "calendar (placeholder)", lead.get("email") or lead.get("name"), f"Strategy call: {lead.get('name')}",
                                  f"Proposed slots: {', '.join(slots)}\n(Calendar not connected in v0; on approval, book manually.)", {"lead_id": lid, "slots": slots}, demo))
        for i, f in enumerate([] if burst else drafts.get("followups", [])[:3]):
            ids.append(db.enqueue(r.id, "sales", f"follow-up {i+1}", "email", lead.get("email") or lead.get("name"), "Following up", f, {"lead_id": lid, "day": [4, 11, 18][i], "prior_contact": "lead application"}, demo))   # they applied: a real prior contact
        return ids
    qids = r.tool("queue_for_approval", {"items": "reply, booking, follow-ups (guardrail-checked)"}, queue, plan_idx=5)
    for k in ("reply",):
        drafts[k] = tools.REF.sub("", drafts.get(k, "")).replace("  ", " ")
    drafts["followups"] = [tools.REF.sub("", f).replace("  ", " ") for f in drafts.get("followups", [])]
    def route():
        from .. import actions
        role = "closer" if sc["tier"] == "hot" else "setter" if sc["tier"] == "warm" else None
        users = [u["username"] for u in db.q("SELECT username FROM users WHERE role=? ORDER BY id", (role,))] if role and db.q("SELECT name FROM sqlite_master WHERE name='users'") else []
        owner = users[lid % len(users)] if users else ("nurture-list" if not role else f"{role}-pool")
        c = actions.propose("crm", "upsert_contact", {"name": lead.get("name"), "email": lead.get("email") or f"lead{lid}@example.invalid",
                            "stage": {"hot": "qualified", "warm": "qualified", "cold": "nurture"}[sc["tier"]], "owner": owner, "heat": sc["score"]},
                            f"Lead scored {sc['score']} ({sc['tier']})", account="crm", run_id=r.id, demo=bool(lead.get("demo")))
        db.x("UPDATE leads SET status=? WHERE id=?", (f"routed:{owner}", lid))
        return {"assigned_to": owner, "role": role or "nurture", "crm_contact": (c.get("result") or {}).get("id")}
    routing = r.tool("route_lead (mock CRM)", {"tier": sc["tier"]}, route)
    setter, _, _ = tools.verify_citations(tools.verify_external(drafts.get("setter_script", ""), ext), ev)
    brief, used, _ = tools.verify_citations(tools.verify_external(drafts.get("pre_call_brief", ""), ext), ev)
    _, u2, _ = tools.verify_citations(setter, ev)
    return r.finish({"external": ext, "lead_id": lid, "score": sc, "routing": routing, "target_internal": tg, "drafts": {**drafts, "setter_script": setter, "pre_call_brief": brief}, "slots": slots if sc["tier"] != "cold" else [],
                     "queued": qids, "evidence": [e for e in ev if e["ref"] in set(used) | set(u2)] or ev[:4]})
