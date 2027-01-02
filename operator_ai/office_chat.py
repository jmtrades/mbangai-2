"""Plain-English chat routes for the office features that used to need clicks (10/10 'agentic' pass):
credits/usage, what's waiting for approval, pipeline + revenue, board pack / investor update, team directory (who owns what,
who's off), saving the business profile from one message, and sign-in for a mini-app. Every answer comes from this workspace's
own data; missing data is said plainly, never invented. Nothing here sends anything to anyone."""
import json, re, time
from . import member_context   # P9 #13: the one member-context contract
from .config import brand as _brand
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from . import db, settings

TZ = ZoneInfo("Europe/London")

R_TOPUP = re.compile(r"\b(?:top[- ]?up|buy|purchase|get|add|more)\b[^.?!\n]{0,25}\bcredits?\b(?!\s*cards?)|\bcredits?\s+packs?\b|\b(?:running|run|ran|low|out)\s+(?:low\s+)?(?:on|of)\s+credits?\b|\btop[- ]?up\b", re.I)
R_CREDITS = re.compile(r"\b(?:how many|how much|what(?:'s| is| are)?|show|check|see|my|any)\b[^.?!\n]{0,40}\bcredits?\b(?!\s*cards?)|\b(?:my|show|check)\s+(?:my\s+)?usage\b|\bwhat\s+(?:have|did)\s+i\s+(?:spent|spend|used|use)\b[^.?!\n]{0,30}\b(?:credits?|on)\b", re.I)
R_WAITING = re.compile(r"\b(?:what(?:'s| is)?|anything|is there anything|show(?: me)?|list)\b[^.?!\n]{0,25}\b(?:waiting|pending|needs?\s+(?:my|me)|to approve|for (?:my )?approval|approvals?(?:\s+queue)?)\b|^\s*(?:my\s+)?approvals?(?:\s+queue)?\s*\??\s*$", re.I)
def _general_q(t):
    """15 Dec round: "what is a pipeline" / "what's a good deal size" asks about the thing; the member's own pipeline is not the answer."""
    try:
        from . import question_gate as _qg
        return _qg.general_question(t)
    except Exception: return False


R_PIPE = re.compile(r"\b(?:pipeline|deals?|revenue|finances?|financials|mrr|cash ?flow|sales numbers|money coming in)\b", re.I)
R_PIPE_ASK = re.compile(r"\b(?:summary|summari[sz]e|how(?:'s| is| are)|give|what(?:'s| is| are)|where|status|update|overview|report|look(?:ing)?)\b"
                        r"|(?:^|[.!?;,:\n]|\b(?:please|pls|can you|could you|will you|and|then|to|just|now)\b)\W*show\b(?!\s*[- ]?(?:up|rate)\b)", re.I)   # "show" as an order, never the "show" in "show rate"
def _own_figures(t):
    """The message brings its own counts and asks for a rate or a total: a sum to work out, not the stored pipeline."""
    from . import own_math
    tracked = re.search(r"\b(?:(?:my|our|tracked|connected) (?:pipeline|deals?|stripe)|revenue (?:did we|we) collect\w*)\b", t, re.I)
    if not tracked and re.search(r"\b(?:retainers?|rev(?:enue)?[- ]?shar\w*|added revenue|deal structure|pricing model|should (?:we|i) charge|pros\W+(?:and )?cons)\b", t, re.I):
        return True
    return own_math.asks(t) or bool(
        re.search(r"\b(?:roas|roi|cpl|cpa|conversion rate|cost per (?:lead|acquisition))\b", t, re.I)
        and re.search(r"\b(?:spent|spend|revenue|sales|leads?|clicks?|conversions?)\b", t, re.I)
        and len(re.findall(r"(?<![\d,.])\d[\d,.]*", t)) >= 2)
def _their_figures(t, user):
    """Item 12: an update or a question about a named client's figures belongs to the memory, not to this workspace's pipeline."""
    from . import memory_facts
    u = (user or {}).get("username")
    return bool(memory_facts.intent(t, u)) or memory_facts.names_other(t, u)
R_BOARD = re.compile(r"\b(?:board\s*pack|board\s+(?:report|update|deck|meeting\s+pack)|investor\s+(?:update|report|letter|memo)|shareholder\s+(?:update|letter)|monthly\s+update\s+for\s+(?:my\s+)?(?:investors|board|shareholders|partners))\b", re.I)
R_TEAM = re.compile(r"\b(?:who(?:'s| is| are)?\s+(?:on|in)\s+(?:my|the|our)\s+team|team\s+directory|my\s+team(?:\s+list)?\s*\??$|who(?:'s| is)\s+(?:off|out(?! of (?!office\b))|away|on holiday|on leave)|who\s+(?:handles|owns|looks after|does|is responsible for)\b)", re.I)
R_OFF = re.compile(r"^\s*(?:mark\s+|put\s+|log\s+|note\s+(?:that\s+)?|record\s+(?:that\s+)?)?([A-Z][\w'-]+(?:\s+[A-Z][\w'-]+)?)\s+(?:is|will be|'s|as)\s+(?:off|out(?! of (?!office\b))|away|on holiday|on leave|on annual leave|unavailable)\b(.*)$", re.I)
R_DIR_ADD = re.compile(r"\badd\s+(.+?)\s+to\s+(?:my\s+|the\s+)?(?:team\s+directory|team\s+list|directory)\b(.*)$", re.I)
R_BIZ = re.compile(r"\b(?:save|store|remember|set|use|update)\b[^.?!\n]{0,40}\b(?:as\s+)?(?:my\s+)?business\s+(?:profile|info|details)\b|^\s*my\s+business(?:\s+is)?\s*[:\-]|^\s*(?:here'?s|this is)\s+my\s+business\b|\bmy\s+offer\s+is\b[^.?!\n]{3,}\b(?:for|to)\b[^.?!\n]{3,}[£$€]\s?\d", re.I)
R_APP_LOGIN = re.compile(r"\b(?:add|put|turn on|switch on|enable|require|need|make|let|give)\b[^.?!\n]{0,60}\b(?:log ?ins?|sign[- ]?ins?|sign[- ]?ups?|passwords?|access codes?|private|log in|sign in|access)\b[^.?!\n]{0,60}\b(?:app|mini[- ]?app|tool|calculator|tracker|quiz|checklist|form|planner)\b|\b(?:app|mini[- ]?app|tool|calculator|tracker|quiz|checklist|form|planner)\b[^.?!\n]{0,40}\b(?:log ?ins?|sign[- ]?ins?|private|password)\b", re.I)

def _safe(fn, default=None):
    try: return fn()
    except Exception: return default

def _schedule_ask(t):
    try:
        from . import agent_schedules
        return bool(agent_schedules.parse(t))
    except Exception: return False

def _bigger_ask(t):
    """F-144: 'my goal is 10 calls… tell me what needs my approval' and 'give me this week's report: what you did, what's waiting
    for me…' are a goal plan and a report that MENTION approvals; they go to the planner, not the approvals readout."""
    try:
        from . import agent_ops as _ao
        if _ao.GOAL.search(t): return True
        return bool(_ao.REPORT.search(t) and re.search(r"\b(?:give|send|show|write|make|build|pull|run|create|draft|get)\b[^.?!\n]{0,30}\breport\b", t, re.I))
    except Exception: return False

def route(turn, text, user, tid=None):
    from . import intent_gate
    if intent_gate.inline(text, user): return None
    t = (text or "").strip()
    if not t or len(t) > 900 or "[Attached " in t: return None
    try:   # t988u live 300: a pasted VSL saying "stuck at the same revenue" is a review, never the pipeline / revenue readout
        from . import agent as _ag
        if _ag.call_route(t) or _ag.work_route(t): return None
    except Exception: pass
    try:   # capmap-v1: a request that clearly names a course capability is a build, not a dashboard readout
        from . import capmap
        if capmap.route(t, None): return None
    except Exception: pass
    if R_BIZ.search(t) and len(t) > 25: return business_turn(turn, t, user)
    if _schedule_ask(t): return None
    try:   # audit 596 items 2 + 4: "resume it" / "pause it" right after a schedule card means that schedule (thread_followups), not Autopilot
        from . import thread_followups as _tf
        if tid and _tf.is_followup(t) and (_tf.last_artefact(tid) or {}).get("type") in ("schedule", "booking"): return None
    except Exception: pass
    try:   # AUTOPILOT_TRAINING AP-07: "pause autopilot" / "resume autopilot" / "stop my ads job" (the member's own jobs only)
        from . import operator_brain
        if operator_brain.control_turn(turn, t, user): return True
    except Exception:
        import logging; logging.getLogger(__name__).exception("autopilot control failed")
    from . import auth
    if not auth.allowed(user, "office"): return None   # workspace numbers, queue, team and board pack are for the workspace's owner/coach, never a student login
    admin = auth.allowed(user, "office_admin")
    if R_APP_LOGIN.search(t) and admin: return app_login_turn(turn, t, user)
    if R_BOARD.search(t): return board_turn(turn, t, user)
    if len(t) > 300: return None
    if (R_OFF.match(t) or R_DIR_ADD.search(t)) and admin: return directory_edit_turn(turn, t, user)
    if R_TEAM.search(t) and not re.search(r"\b(?:hire|hiring|recruit|job (?:ad|description)|how (?:do|should|can) i)\b", t, re.I): return team_turn(turn, t, user)
    if R_PLAN_PRICE.match(t): return plan_price_turn(turn, user)
    if R_PLAN_MINE.match(t): return plan_mine_turn(turn, user)
    if R_REFUND.match(t): return refund_turn(turn, user)
    if R_TOPUP.search(t) and not re.search(r"\b(?:ads?|campaign|meta|facebook|budget)\b", t, re.I): return topup_turn(turn, user)
    if R_CREDITS.search(t): return credits_turn(turn, user)
    if R_WAITING.search(t) and not _bigger_ask(t): return waiting_turn(turn, user)
    from . import chat_capture
    if R_PIPE.search(t) and not chat_capture.memory_lookup(t) and R_PIPE_ASK.search(t) and not intent_gate.advisory_metric(t) and not re.search(r"\b(?:build|make|create|write|design|template|how (?:do|should|can) i|ways? to|ideas?)\b", t, re.I) and not _general_q(t) and not _own_figures(t) and not _their_figures(t, user): return pipeline_turn(turn, user)
    return None

# ------------------------------------------------------------------ credits
R_COST_OF = re.compile(r"\b(?:would|will|does|do|did|to|can)\b[^.?!\n]{0,40}\b(?:cost|costs|use|uses|take|takes|charge|burn)\b|\bcost(?:s)?\s+(?:me|us)\b|\bprice\s+(?:of|for)\b|\bhow much\b[^.?!\n]{0,30}\b(?:is|are|for)\b", re.I)
R_MEDIA = re.compile(r"\b(?:video|reel|clip|image|photo|picture|graphic|render)s?\b", re.I)

def cost_note(text):
    """t980u live: "how many credits would a video ad cost me" got only the balance. A question about what a THING costs now gets the real
    render price (from the price book) and the plain rule that anything pricier than a normal reply asks first. No invented per-build numbers."""
    t = text or ""
    if not R_COST_OF.search(t) or re.search(r"\b(?:i|have i)\s+(?:used|spent|use|spend)\b|\bleft\b|\bbalance\b|\bremaining\b", t, re.I): return ""
    out = []
    try:
        if R_MEDIA.search(t):
            from . import credits as C
            if C._charged() and C._v2():
                rc = float(C.cost("media_render", 1))
                if rc: out.append(f"A video or image render costs {rc:g} credits each, plus a few more for me to write its copy. I always show you the price and wait for your yes before rendering anything.")
    except Exception: pass
    out.append("Written work (emails, scripts, plans, replies) costs a small amount per reply, and each reply shows what it used. Anything bigger than that, like a render or deep research, asks for your yes with the price first, so nothing expensive runs by surprise.")
    return " ".join(out)

def credits_turn(turn, user):
    from . import office
    turn.step("cr", label="Reading your credit balance and usage", tool="usage", status="running")
    u = office.usage_breakdown(30); turn.step("cr", status="done")
    top = u["by_feature"][:4]
    spent = "; ".join(f"{f['label']} {f['credits']:,.0f} ({f['share']:.0f}%)" for f in top) or "nothing metered yet"
    if u["charged"]:
        fc = u["forecast"]
        renew = datetime.fromtimestamp(u["cycle_end"], TZ).strftime("%d %b").lstrip("0")
        lines = [f"You have **{u['balance']:,.0f} credits** left on {u.get('plan_label') or 'your plan'}: {u['allowance_left']:,.0f} monthly and {u['topup_left']:,.0f} top-up.",
                 f"Last 30 days you used {u['total']:,.0f}: {spent}.",
                 (f"At your current pace (~{fc['daily_rate']:,.0f}/day) that lasts about {fc['days_left']:.0f} days; your allowance refreshes on {renew}."
                  if fc.get("days_left") is not None else f"Your allowance refreshes on {renew}."),
                 u["policy"]["text"]]
        if fc.get("runs_out_before_renewal"): lines.append("Heads up: at this pace you'll run out before it refreshes. Top up on the Credits page or slow the heavy items (video and research use the most).")
    else:
        lines = ["This workspace isn't charged credits, so there's no balance to run down.",
                 f"For reference, the last 30 days of usage would have cost a member {u['total']:,.0f} credits: {spent}."]
    try:
        _cn = cost_note(getattr(turn, "user_text", "") or "")
        if _cn: lines = [_cn] + lines
    except Exception: pass
    turn.emit({"t": "card", "kind": "files", "title": "Usage and credits, last 30 days", "files": [{"fmt": f.upper(), "url": f"/api/office/export/usage.{f}"} for f in ("pdf", "xlsx", "csv")]})
    turn.say("\n\n".join(lines))
    turn.emit({"t": "suggest", "items": ["What's waiting for my approval?", "Plan my day", "Every Monday at 8am send me my credit usage"]}); return True

R_PLAN_PRICE = re.compile(r"^\W*(?:(?:hey|ok|okay|so|and)\W+)?(?:(?:how\s+much\s+(?:is|does|do)|what(?:'s|\s+is|s)\s+(?:the\s+)?(?:price|cost)\s+of)\s+(?:the\s+|my\s+|your\s+|this\s+|a\s+)?(?:(?:monthly|yearly|annual|month(?:ly)?[- ]to[- ]month)\s+)?"
                          r"(?:plan|membership|subscription|mbang(?:\s+ai)?|app)(?:\s+(?:cost|price))?(?:\s+(?:a|per|each)\s+(?:month|year)|\s+monthly|\s+yearly)?|"
                          r"how\s+much\s+(?:do\s+i|am\s+i|will\s+i)\s+(?:pay|paying)(?:\s+for)?(?:\s+(?:the|my|this))?(?:\s+(?:plan|membership|subscription|mbang(?:\s+ai)?|app))?(?:\s+(?:a|per|each)\s+(?:month|year)|\s+monthly|\s+yearly)?|"
                          r"what(?:'s|\s+is|s)\s+(?:the\s+)?(?:plan|membership|subscription)\s+(?:price|cost)|what\s+does\s+(?:the\s+|my\s+)?(?:plan|membership|subscription)\s+cost)\W*$", re.I)


R_REFUND = re.compile(r"^\W*(?:(?:hey|ok|so|hi)\W+)?(?:(?:can|could|do|how\s+(?:do|can))\s+i\s+(?:get|have|ask\s+for|request)\s+(?:a|my)\s+refund|i\s+(?:want|need)\s+(?:a|my)\s+refund|"
                      r"(?:what(?:'s|\s+is)\s+)?(?:the|your)\s+refund\s+policy)(?:\s+(?:please|pls|on\s+(?:my|the)\s+(?:plan|membership|subscription)))?\W*$", re.I)


def refund_turn(turn, user):
    """t984u: "can i get a refund" was answered by the model with the member's OWN offer policy ("No refunds on the 12-week programme")."""
    turn.say(f"Refunds and credits for your {_brand()} membership are set out on the [Refunds and Credits](/refunds) page, including what can be refunded "
             "and how unused credits are treated. I can't issue a refund or change a payment from chat, so nothing has been changed. "
             "If you meant a refund policy for your own clients, tell me and I'll help you write one. This cost nothing.")
    return True


R_PLAN_MINE = re.compile(r"^\W*(?:(?:hey|ok|okay|so|and)\W+)?(?:what|which)(?:'s|\s+is|s)?\s+(?:plan|membership|subscription|package|tier)\s+(?:am\s+i|are\s+we|do\s+i|have\s+i)\s+(?:on|have|got|paying\s+for)|"
                         r"^\W*what(?:'s|\s+is|s)\s+my\s+(?:plan|membership|subscription)|^\W*am\s+i\s+on\s+(?:the\s+)?(?:monthly|yearly|annual)(?:\s+(?:or\s+(?:the\s+)?(?:monthly|yearly|annual)\s*)?(?:plan)?)?", re.I)


def plan_mine_turn(turn, user):
    """Live 300: account facts are read from the account, never written by the model. The plan name and what is left come from the wallet."""
    from . import office, price_book
    u = office.usage_breakdown(30); m = price_book.MEMBERSHIP
    if u.get("charged"):
        renew = datetime.fromtimestamp(u["cycle_end"], TZ).strftime("%d %b").lstrip("0")
        turn.say(f"You're on {u.get('plan_label') or 'the ' + m['label']}. You have {u['balance']:,.0f} credits left ({u['allowance_left']:,.0f} monthly and {u['topup_left']:,.0f} top-up) "
                 f"and your allowance refreshes on {renew}. The {m['label']} is ${m['monthly']:,} a month or ${m['yearly']:,} a year. "
                 "Your plan and payments are on the Credits page. This cost nothing.")
    else:
        turn.say("This workspace isn't on a charged plan, so there's no membership or balance to show. This cost nothing.")
    return True


def plan_price_turn(turn, user):
    """t984u: "how much is the plan" opened a 120-credit web-research confirmation. The membership price is fixed and known: say it."""
    from . import price_book
    m = price_book.MEMBERSHIP
    turn.say(f"The {m['label']} is ${m['monthly']:,} a month or ${m['yearly']:,} a year. Both include {m['included_credits']:,} credits every month. "
             "You can see your plan and balance on the Credits page. This cost nothing.")
    return True


def topup_turn(turn, user):
    """'How do I buy more credits?': the real balance, the real packs and prices, and where to buy. Never invented numbers (launch QA, 1 Nov)."""
    from . import credits as C
    turn.step("tu", label="Reading your balance and the credit packs", tool="usage", status="running")
    try: b = C.balance()
    except Exception: b = {}
    packs = C.member_packs(); mode = C.stripe_mode()   # t984u: the packs as members see them (dollars, or price pending), never the internal pound list; turn.step("tu", status="done")
    sym = {"gbp": "£", "usd": "$", "eur": "€"}
    if not C._charged():
        turn.say("This workspace isn't charged credits, so there's nothing to top up."); return True
    lines = []
    if b.get("balance") is not None: lines.append(f"You have **{b['balance']:,.0f} credits** left right now.")
    if packs:
        rows = [(f"- **{p['credits']:,} credits**: price shown when card payments open" if p.get("price_pending") or p.get("price_minor") is None
                 else f"- **{p['credits']:,} credits** for {sym.get(p.get('currency'), '')}{p['price_minor'] / 100:,.2f}".replace(".00", ""))
                for k, p in sorted(packs.items(), key=lambda kv: kv[1]["credits"])]
        lines.append("Top-up packs (one-off, they don't expire with your monthly allowance):\n" + "\n".join(rows))
    lines.append("To buy one, open [Credits](#/credits), pick a pack and press **Buy**. Payment happens on Stripe's secure checkout page; your card never touches this app.")
    if mode in ("setup", "blocked"): lines.append("Card payments aren't switched on yet, so pressing Buy saves your order without charging anything, and the team will let you know when top-ups are live.")
    lines.append("If you do run out, AI work (builds, research, renders) pauses until you top up or your monthly allowance refreshes; nothing is lost. Builds and video use the most credits.")
    turn.say("\n\n".join(lines))
    turn.emit({"t": "suggest", "items": ["How many credits do I have left and what have I spent them on?", "Plan my day"]}); return True

# ------------------------------------------------------------------ approvals
def waiting_turn(turn, user):
    from . import office
    turn.step("wt", label="Checking your approval queue, paused goals and due follow-ups", tool="approvals", status="running")
    w = office.waiting(user)
    rows = _safe(lambda: db.q("SELECT id, kind, channel, recipient, subject, body, created FROM queue WHERE status='pending'" + office._real_only() + " ORDER BY created DESC LIMIT 6"), []) or []
    turn.step("wt", status="done")
    if not w:
        turn.say("Nothing is waiting on you right now: no drafts to approve, no goal runs paused, no follow-ups due. "
                 "Anything I draft for sending lands in Approvals first, and nothing goes out until you approve it there.")
        turn.emit({"t": "suggest", "items": ["Find me 10 prospects and draft openers", "Plan my day", "Show my business pulse"]}); return True
    lines = [f"**{sum(x['count'] for x in w)} thing{'s' if sum(x['count'] for x in w) != 1 else ''} waiting on you:**"] + [f"- [{x['label']}]({x['href']})" for x in w]
    if rows:
        lines.append("**Newest drafts in Approvals**")
        for r in rows:
            who = r["recipient"] or r["channel"] or r["kind"] or "draft"
            what = (r["subject"] or re.sub(r"\s+", " ", r["body"] or ""))[:90]
            lines.append(f"- {who}: {what}")
    lines.append("Open [Approvals](#/queue) to read, edit, approve or reject each one. Nothing is sent until you approve it there.")
    turn.say("\n".join(lines))
    turn.emit({"t": "suggest", "items": ["Plan my day", "Show my business pulse", "Give me a summary of my pipeline"]}); return True

# ------------------------------------------------------------------ pipeline + revenue
def pipeline_turn(turn, user):
    from . import office
    turn.step("pp", label="Reading your pipeline and revenue", tool="pipeline", status="running")
    ps = office._pipeline_section(user); fin = office.finance(); turn.step("pp", status="done")
    lines = []
    if ps["status"] == "ok":
        stages = ", ".join(f"{office.STAGE_LABEL[s]} {n}" for s, n in ps["by_stage"].items() if n)
        lines.append(f"**Pipeline:** {ps['open']} open deal{'s' if ps['open'] != 1 else ''} worth {office._money(ps['open_value'])}. "
                     f"Won in the last 30 days: {ps['won_30d']} ({office._money(ps['won_value_30d'])}). By stage: {stages}.")
        lines += [f"- {m}" for m in ps["moved"]]
        due = [d for d in office.deals(user) if d["stage"] not in ("won", "lost") and d.get("due") and d["due"] <= datetime.now(TZ).strftime("%Y-%m-%d")]
        if due: lines.append("**Follow-ups due:** " + "; ".join(f"{d['name']} ({d.get('next_step') or 'next step not set'})" for d in due[:5]))
    else:
        lines.append("**Pipeline:** no deals tracked here yet. Tell me \"add Sarah Jones to my pipeline, £2,000, call booked\" or add them on the [Pipeline](#/pipeline) page and I'll track the stages and follow-ups.")
    if fin.get("status") == "ok":
        lines.append(f"**Revenue (Stripe{'' if fin.get('livemode') else ', test mode'}):** {fin.get('revenue_30d_label', 'n/a')} in the last 30 days"
                     + (f", MRR {fin['mrr_label']}" if fin.get("mrr_label") else "") + (f", {fin['active_subscriptions']} active subscriptions" if fin.get("active_subscriptions") is not None else "") + ".")
        lines += [f"- {m}" for m in fin.get("moved") or []]
    else:
        lines.append(f"**Revenue:** {fin.get('note') or 'Stripe is not connected, so there are no revenue figures.'}")
    turn.emit({"t": "card", "kind": "files", "title": "Your pipeline", "files": [{"fmt": f.upper(), "url": f"/api/office/export/pipeline.{f}"} for f in ("pdf", "xlsx", "csv")]})
    turn.say("\n\n".join(lines))
    turn.emit({"t": "suggest", "items": ["Draft follow-ups for my stale deals", "Write my monthly investor update", "Plan my day"]}); return True

# ------------------------------------------------------------------ board pack / investor update
BOARD_SYS = ("You write a concise monthly board pack / investor update for a small coaching or service business, from the FACTS JSON only. "
             "Sections (markdown H3): Headline (2 sentences), Key numbers (bullets, only numbers present in FACTS), Wins, Challenges, What we're doing about it, "
             "Asks (help wanted from the reader), Next month's priorities (3 bullets). Rules: never invent a number, customer, name, quote or result; where a figure is missing "
             "write '[add: ...]' so the owner fills it in; no hype, no income claims, no guarantees; British spelling; under 380 words. "
             "Return JSON {\"markdown\": \"...\", \"subject\": \"short email subject line\"}.")

def board_facts(user):
    from . import office
    p = office.pulse(user)
    g = _safe(lambda: [dict(r) for r in db.q("SELECT goal, status FROM goal_runs WHERE username=? AND COALESCE(test,0)=0 ORDER BY updated DESC LIMIT 5", (user["username"],))], []) or []
    biz = settings.get("business", {}) or {}
    won = [d for d in office.deals(user) if d["stage"] == "won" and (d.get("closed") or 0) >= time.time() - 31 * 86400]
    return {"month": datetime.now(TZ).strftime("%B %Y"), "business": {k: biz.get(k) for k in ("name", "offer", "price", "goal") if biz.get(k)},
            "tiles": [{"label": t["label"], "value": t["value"], "note": t.get("hint")} for t in p["tiles"]], "what_moved": p["moved"], "watch": p["why"],
            "pipeline": p["pipeline"], "revenue": {k: v for k, v in (p["finance"] or {}).items() if k in ("status", "revenue_30d_label", "mrr_label", "active_subscriptions", "note", "moved")},
            "ads": {k: v for k, v in (p["ads"] or {}).items() if k in ("status", "spend", "cpa", "range", "note")}, "goals": g,
            "deals_won_30d": [{"name": d["name"], "value": d.get("value")} for d in won[:10]], "demo": p["demo"]}

NO_FIGURES = "No figures recorded yet."
BOARD_SECTIONS = ("Headline", "Key numbers", "Wins", "Challenges", "Asks", "Next month's priorities")

def _board_section(name, f):
    if name == "Headline": return f"{f['business'].get('name') or 'The business'}: {f['month']} update. [add: one-line summary of the month]"
    if name == "Key numbers":
        return "\n".join(f"- {t['label']}: {t['value']}" + (f" ({t['note']})" if t.get("note") else "") for t in f["tiles"]) or f"- {NO_FIGURES}"
    if name == "Wins": return "\n".join(f"- {m}" for m in f["what_moved"]) or f"- {NO_FIGURES}"
    if name == "Challenges": return "\n".join(f"- {w}" for w in f["watch"]) or f"- {NO_FIGURES}"
    if name == "Asks": return "- [add: introductions or help you want]"
    return "- [add]\n- [add]\n- [add]"

def _ensure_sections(md, f):
    """The model's pack (or nothing) -> a pack with all six sections. Sections the model wrote stay as written; missing ones are
    filled from the workspace's own facts, or say "No figures recorded yet"."""
    md = (md or "").strip()
    have = {re.sub(r"[^a-z]", "", h.lower()) for k, h in _md_lines(md) if k == "h"}
    add = [f"### {n}\n{_board_section(n, f)}" for n in BOARD_SECTIONS if re.sub(r"[^a-z]", "", n.lower()) not in have]
    return "\n\n".join([x for x in [md] + add if x])

def board_pack(user):
    from . import llm, guardrails
    f = board_facts(user); md, subj = "", ""
    try:
        out, _ = llm.chat(BOARD_SYS, "FACTS:\n" + json.dumps(f, default=str)[:9000], json_mode=True, max_tokens=900, temperature=0.2)
        md, subj = str(out.get("markdown") or "").strip(), str(out.get("subject") or "").strip()
        md, _ = guardrails.redact_deceptive(md)
    except Exception: md = ""
    ai = bool(md)
    md = _ensure_sections(md, f)   # c87 P2-6: every section is always there; an empty one says so, never a blank pack
    if f["demo"]: md = "_DEMO workspace: fictional figures._\n\n" + md
    return {"month": f["month"], "subject": subj or f"{f['business'].get('name') or 'Monthly'} update, {f['month']}", "markdown": md, "facts": f, "ai": ai}

# FULL_AUTONOMY A-02 (NEW-13): opening the board pack is free and instant. GET returns the last saved pack (or an empty state with a
# priced button); writing one is a POST that shows its price first and charges exactly that, once per idempotency key.
def _bp_init():
    db.x("CREATE TABLE IF NOT EXISTS board_packs(username TEXT PRIMARY KEY, pack TEXT, at REAL)")
    db.x("CREATE TABLE IF NOT EXISTS board_pack_keys(k TEXT PRIMARY KEY, username TEXT, at REAL)")

def board_price():
    from . import price_book
    try: n = price_book.action_credits("board_pack")
    except Exception: n = 45
    return {"credits": n, "label": f"Generate board pack ({n} credits)" if n else "Generate board pack (free)"}

def saved_board(user):
    _bp_init(); r = db.q("SELECT pack, at FROM board_packs WHERE username=?", (user["username"],), one=True)
    if not r: return None
    try: b = json.loads(r["pack"])
    except ValueError: return None
    b["generated_at"] = r["at"]; return b

def save_board(user, b):
    _bp_init(); db.x("INSERT OR REPLACE INTO board_packs(username, pack, at) VALUES(?,?,?)", (user["username"], json.dumps(b, default=str), time.time()))

def generate_board(user, key=""):
    """Returns (pack, charged_credits, replayed). At 0 credits credits.require raises OutOfCredits (402 with the top-up message)
    before anything runs. The price shown on the button is what's charged; a pack written without the AI (it's down) costs nothing."""
    _bp_init(); key = str(key or "")[:80]
    if key:
        r = db.q("SELECT 1 FROM board_pack_keys WHERE k=? AND username=?", (key, user["username"]), one=True)
        if r: return saved_board(user), 0, True
    # C-07: single flight per member. With no key, a second request while one runs (or within BOARD_WINDOW_S of it) gets that pack, 0 charged.
    started = time.time()
    with _board_lock(user):
        if key:
            r = db.q("SELECT 1 FROM board_pack_keys WHERE k=? AND username=?", (key, user["username"]), one=True)
            if r: return saved_board(user), 0, True
        else:
            last = saved_board(user)
            if last and (last.get("generated_at") or 0) >= started - BOARD_WINDOW_S: return last, 0, True
        return _generate_board(user, key)

BOARD_WINDOW_S = 30
_BOARD_LOCKS = {}
_BOARD_LOCKS_GUARD = __import__("threading").Lock()
def _board_lock(user):
    from . import tenancy
    k = ((tenancy.current() or {}).get("id") or "main", user["username"])
    with _BOARD_LOCKS_GUARD:
        return _BOARD_LOCKS.setdefault(k, __import__("threading").Lock())

def _generate_board(user, key):
    from . import credits, usage
    credits.require("board_pack")
    before = credits.balance()["balance"] if credits._charged() else 0
    with usage.billed("board_pack", detail="Board pack"):
        b = board_pack(user)
        if not b.get("ai"):
            from . import fallback; fallback.void_charge()
    save_board(user, b)
    if key: db.x("INSERT OR IGNORE INTO board_pack_keys(k, username, at) VALUES(?,?,?)", (key, user["username"], time.time()))
    if not b.get("ai"): credits.no_charge("Board pack: written from your numbers without AI, so nothing was charged", user["username"])
    after = credits.balance()["balance"] if credits._charged() else 0
    return saved_board(user), round(max(0.0, before - after), 2), False

def _md_lines(md):
    for ln in (md or "").splitlines():
        s = ln.strip()
        if not s: continue
        if s.startswith("#"): yield "h", s.lstrip("#").strip()
        elif s[:2] in ("- ", "* "): yield "b", re.sub(r"\*\*|__", "", s[2:])
        else: yield "p", re.sub(r"\*\*|__|^_|_$", "", s)

def board_pdf(user):
    from . import pdfout, office
    b = _cached_board(user)
    d = pdfout.Doc(f"Board pack: {b['month']}", f"{office._label()}" + ("  ·  DEMO data" if b["facts"]["demo"] else ""), _brand())
    tiles = [(t["label"], t["value"], t.get("note") or "") for t in b["facts"]["tiles"]][:8]
    if tiles: d.tiles(tiles)
    buf = []
    for k, s in _md_lines(b["markdown"]):
        if k != "b" and buf: d.bullets(buf); buf = []
        if k == "h": d.h(s, 13)
        elif k == "b": buf.append(s)
        else: d.p(s)
    if buf: d.bullets(buf)
    d.note("Figures come only from this workspace's own data and connected tools. Items marked [add] are for you to fill in. Drafted with AI; check before sending.")
    return d.bytes()

_BOARD = {}
def _cached_board(user):
    """The saved pack (A-02: reading it never writes a new one). Raises LookupError when none has been made yet."""
    b = saved_board(user)
    if not b: raise LookupError("There's no board pack yet. Generate one on the Board pack page first.")
    return b

def board_turn(turn, text, user):
    turn.step("bp", label="Pulling this month's numbers, pipeline, revenue, ads and goals", tool="board_pack", status="running")
    b = board_pack(user); save_board(user, b); turn.step("bp", status="done")   # asked for in chat: written now (chat turn pricing) and saved
    turn.step("bp2", label="Writing the board pack from those facts only", tool="board_pack", status="done")
    turn.emit({"t": "card", "kind": "files", "title": f"Board pack, {b['month']}", "files": [{"fmt": f.upper(), "url": f"/api/office/export/board.{f}"} for f in ("pdf", "xlsx", "csv")]})
    missing = b["markdown"].count("[add")
    turn.say(f"**Subject:** {b['subject']}\n\n{b['markdown']}\n\n" + (f"I left {missing} '[add]' gap{'s' if missing != 1 else ''} where your data doesn't have the figure; fill those in before you send. " if missing else "")
             + "It's ready as a PDF above. I don't send it anywhere; forward it yourself when you're happy.")
    turn.emit({"t": "suggest", "items": ["Make it shorter and punchier", "Every 1st of the month at 9am write my investor update", "Give me a summary of my pipeline"]}); return True

# ------------------------------------------------------------------ team directory
def _dir_load(): return dict(settings.get("team_directory", {}) or {"people": []})
def _dir_save(d, by): settings.put("team_directory", d, by=by)

def directory(user):
    """Workspace logins + people added by hand, each with role, what they own and time off. Today/this-week status included."""
    d = _dir_load(); people = {p["name"].lower(): dict(p) for p in d.get("people") or []}
    for r in _safe(lambda: db.q("SELECT username, role, display FROM users WHERE COALESCE(demo,0)=0 AND COALESCE(role,'') NOT IN ('student','member','client') ORDER BY role, username"), []) or []:
        nm = (r["display"] or r["username"]).strip(); key = nm.lower()
        base = people.get(key) or next((p for p in people.values() if p.get("username") == r["username"]), None)
        if base: base.update({"username": r["username"], "app_role": r["role"]})
        else: people[key] = {"name": nm, "username": r["username"], "app_role": r["role"], "title": "", "owns": "", "off": []}
    today = datetime.now(TZ).date(); wk_end = today + timedelta(days=6 - today.weekday())
    out = []
    for p in people.values():
        offs = [o for o in p.get("off") or [] if o.get("to", "") >= today.isoformat()]
        p["off"] = offs
        p["off_today"] = any(o["from"] <= today.isoformat() <= o["to"] for o in offs)
        p["off_this_week"] = [o for o in offs if o["from"] <= wk_end.isoformat()]
        out.append(p)
    return sorted(out, key=lambda p: (not p.get("username"), p["name"].lower()))

def upsert_person(by, name, title=None, owns=None, email=None):
    name = re.sub(r"\s+", " ", str(name or "")).strip()[:60]
    if len(name) < 2: raise ValueError("Give the person a name.")
    d = _dir_load(); ps = d.setdefault("people", [])
    p = next((x for x in ps if x["name"].lower() == name.lower()), None)
    if not p:
        if len(ps) >= 300: raise ValueError("The directory is full (300 people).")
        p = {"name": name, "title": "", "owns": "", "email": "", "off": []}; ps.append(p)
    for k, v in (("title", title), ("owns", owns), ("email", email)):
        if v is not None: p[k] = str(v).strip()[:200]
    _dir_save(d, by); return p

def add_off(by, name, start, end, note=""):
    for v in (start, end):
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", v or ""): raise ValueError("Dates must be YYYY-MM-DD.")
    if end < start: start, end = end, start
    upsert_person(by, name)
    d = _dir_load(); p = next(x for x in d["people"] if x["name"].lower() == name.strip().lower())
    p.setdefault("off", []).append({"from": start, "to": end, "note": str(note or "")[:120]}); p["off"] = p["off"][-30:]
    _dir_save(d, by); return p

def remove_person(by, name):
    d = _dir_load(); before = len(d.get("people") or [])
    d["people"] = [x for x in d.get("people") or [] if x["name"].lower() != str(name).strip().lower()]
    if len(d["people"]) == before: raise KeyError("Not in the directory.")
    _dir_save(d, by); return {"removed": name}

def _fmt_range(o):
    a, b = datetime.fromisoformat(o["from"]), datetime.fromisoformat(o["to"])
    return f"{a:%a} {a.day} {a:%b}" + ("" if a == b else f" to {b:%a} {b.day} {b:%b}")

def assigned(people, task):
    return [p for p in people if task.strip().casefold() in {
        area.strip().casefold() for area in re.split(r"[,;\n]", p.get("owns") or "") if area.strip()
    }]


def team_turn(turn, text, user):
    turn.step("td", label="Reading your team directory", tool="team_directory", status="running")
    ppl = directory(user); turn.step("td", status="done")
    if not ppl:
        turn.say("Your team directory is empty. Add people from chat, e.g. \"add Sam Patel to my team directory as setter, handles Instagram DMs\", "
                 "and log time off with \"Sam is off 10 to 14 Nov\". Invite people to log in on the Team page.")
        return True
    m = re.search(r"who\s+(?:handles|owns|looks after|does|is responsible for)\s+(.+?)[?.!]*$", text, re.I)
    if m:
        q = m.group(1).lower(); hits = assigned(ppl, q) or [p for p in ppl if q.split()[0] in (p.get("owns", "") + " " + p.get("title", "")).lower()]
        turn.say(("\n".join(f"- **{p['name']}**{' (' + p['title'] + ')' if p.get('title') else ''}: {p.get('owns') or 'no area set'}" + (" · off today" if p["off_today"] else "") for p in hits))
                 if hits else f"No one in the directory is down as owning \"{m.group(1)}\". Say \"add <name> to my team directory as <role>, handles {m.group(1)}\" to set it.")
        return True
    off = [p for p in ppl if p["off_this_week"]]
    turn.emit({"t": "card", "kind": "ex_table", "title": "Team directory", "columns": ["Name", "Role", "Owns", "This week"],
               "rows": [[p["name"], p.get("title") or p.get("app_role") or "", p.get("owns") or "", ("Off today" if p["off_today"] else "; ".join("Off " + _fmt_range(o) for o in p["off_this_week"])) or "In"] for p in ppl]})
    lines = [f"**{len(ppl)} {'person' if len(ppl) == 1 else 'people'} on your team.**"]
    lines += [f"- **{p['name']}**" + (f", {p['title']}" if p.get("title") else (f", {p['app_role']} login" if p.get("app_role") else "")) + (f": {p['owns']}" if p.get("owns") else "") for p in ppl[:20]]
    lines.append("**Off this week:** " + ("; ".join(f"{p['name']} ({', '.join(_fmt_range(o) for o in p['off_this_week'])})" for p in off) if off else "nobody."))
    turn.say("\n".join(lines))
    turn.emit({"t": "suggest", "items": ["Who handles Instagram DMs?", "Sam is off next Friday", "Plan my day"]}); return True

DIR_SYS = ("Extract a team-directory edit from the message. Today is {today} (Europe/London). Return JSON {{\"name\": str, \"title\": str|null, \"owns\": str|null, "
           "\"off_from\": \"YYYY-MM-DD\"|null, \"off_to\": \"YYYY-MM-DD\"|null, \"note\": str|null}}. Resolve relative dates (next Friday, 3-5 Nov, this week) to dates; "
           "a single day means off_from = off_to. Only fill what the message says.")

def directory_edit_turn(turn, text, user):
    from . import llm
    today = datetime.now(TZ).date()
    try:
        out, _ = llm.chat(DIR_SYS.format(today=today.isoformat() + " " + today.strftime("%A")), text, json_mode=True, max_tokens=200, temperature=0)
    except Exception: out = {}
    name = (out.get("name") or (R_OFF.match(text) or R_DIR_ADD.search(text) or [None, ""])[1] or "").strip()
    try:
        if out.get("off_from"):
            p = add_off(user["username"], name, out["off_from"], out.get("off_to") or out["off_from"], out.get("note") or "")
            o = p["off"][-1]
            turn.say(f"Logged: **{p['name']}** is off {_fmt_range(o)}. It shows on the Team directory and in \"who's off this week\". I haven't told anyone.")
        else:
            if R_OFF.match(text):
                turn.say("When are they off? Say it like \"Sam is off 10 to 14 Nov\" or \"Sam is off next Friday\"."); return True
            p = upsert_person(user["username"], name, out.get("title"), out.get("owns"))
            turn.say(f"Added **{p['name']}** to your team directory" + (f" as {p['title']}" if p.get("title") else "") + (f", owning {p['owns']}" if p.get("owns") else "")
                     + ". This is a directory entry only; to give them a login, invite them on the Team page.")
    except ValueError as e:
        turn.say(str(e)); return True
    turn.emit({"t": "suggest", "items": ["Who's on my team and who's off this week?"]}); return True

# ------------------------------------------------------------------ business profile from one message
BIZ_SYS = ("Extract the user's business profile from their message. Return JSON {\"name\": str, \"offer\": str, \"icp\": str, \"price\": str, \"goal\": str}. "
           "name = business or brand name if given, else a short plain descriptor of the business (e.g. 'Busy Dad Fitness Coaching'); offer = what they sell and the result, one sentence; "
           "icp = who it's for; price = the price as written (e.g. '£497'), '' if none; goal = their stated goal, '' if none. Use only what the message says.")

_BIZ_RULE = re.compile(r"(?:my business\s*:\s*)?(?:(?P<name>[^.\n]{2,80})\.\s+)?(?:i|we)\s+(?:sell|offer|coach|run|do|provide)\s+(?!(?:not|n't|most|all|this|that|it|everything|nothing)\b)(?P<offer>.{3,300}?)\s+(?:to|for)\s+(?P<icp>.{3,200}?)(?:\s+(?:at|for|priced at)\s+(?P<price>[£$€]\s?\d[\d,]*(?:\.\d+)?(?!\d|[,.]\d|\s?[km]\b)(?:\s*/\s*\w+)?))?\s*(?:[.,;]|$)", re.I)

_PRICE_AS_WRITTEN = re.compile(r"[£$€]\s?\d[\d,]*(?:\.\d+)?(?!\d|[,.]\d|\s?[km]\b)", re.I)   # "£497"; never the "£10" of "£10k a month"


_NOT_A_PRICE = re.compile(r"\b(?:earn\w*|ma[dk]e|makes|making|guarantee\w*|revenue|income|turnover|profit\w*|generat\w+|worth|sav(?:e|ed|ing)|bank\w*|budget|spend\w*|spent)\b[^.;,\n]{0,25}$", re.I)
_IS_A_PRICE = re.compile(r"(?:\bat|\bcosts?|\bpriced\s+at|\bprice\s*(?:is|:)?|\bfor|\bcharg\w+|,)\s*$", re.I)


def _price_in(t):
    """The price the member wrote ("at £497", "costs £120", ", £180"). An amount inside an earnings line ("earn you $10,000 a month",
    "made £120k last year") is never taken as their price. -> the amount as written, or ''."""
    best = ""
    for m in _PRICE_AS_WRITTEN.finditer(t or ""):
        before = (t or "")[max(0, m.start() - 60):m.start()]
        if _NOT_A_PRICE.search(before): continue
        amt = m.group(0).replace(" ", "").rstrip(",")
        if _IS_A_PRICE.search(before): return amt
        best = best or amt
    return best


_ANY_AMOUNT = re.compile(r"[£$€]\s?(\d[\d,]*(?:\.\d+)?)\s?([km])?\b", re.I)


def _num(digits, suffix=""):
    try: return float(str(digits).replace(",", "")) * {"k": 1000, "m": 1000000}.get((suffix or "").lower(), 1)
    except ValueError: return None


def _member_price(text, model_price):
    """The price to save. What the member wrote as a price wins ("at £497", ", £180"). The AI's reading is used only when the member's
    message has no such amount, and never when that amount sits in an earnings line of theirs ("made £120k last year" is not a price)."""
    own = _price_in(text)
    if own: return own
    mp = str(model_price or "").strip()
    mm = _ANY_AMOUNT.search(mp) or re.search(r"(\d[\d,]*(?:\.\d+)?)\s?([km])?\b", mp, re.I)
    if not mm: return ""
    want = _num(mm.group(1), mm.group(2))
    for m in _ANY_AMOUNT.finditer(text or ""):
        if _num(m.group(1), m.group(2)) == want and _NOT_A_PRICE.search((text or "")[max(0, m.start() - 60):m.start()]): return ""
    return mp


def _show(v):
    """15 Dec round: the saved-profile reply showed "** for ****" when the offer text held an earnings promise: the reply guard cut the
    promise out and left the empty bold marks. A value is put in the reply only when it is one short line the guard leaves untouched;
    otherwise the caller writes the plain words ("your offer") instead. -> the value to show, or None."""
    s = re.sub(r"\s+", " ", str(v or "")).strip().strip("*").strip()
    if not s or len(s) > 140 or re.search(r"[.!?]\s+\S", s) or "**" in s: return None
    try:
        from . import agent as _ag
        g = re.sub(r"\s+", " ", str(_ag.safe(s) or "")).strip(" *,;:-")
    except Exception: return None
    if g == s: return s
    # the guard trimmed the end ("Coaching busy dads to get fit in 6 weeks" -> "... to get fit"): show what it kept when that still reads as a phrase
    if g and len(g.split()) >= 2 and s.startswith(g) and not _DANGLING.search(g): return g
    return None


_DANGLING = re.compile(r"\b(?:a|an|the|to|of|in|on|at|for|with|and|or|that|is|are|who|which|by|from|you|your|their|them|will|can)$", re.I)


def _biz_rules(text):
    """No-AI parse of 'My business: Name. I sell X to Y at £P.' (the first-win form's exact shape) and plain 'I sell X to Y'."""
    t = re.sub(r"\s+", " ", text or "").strip()
    c = re.search(r"(?i)\b(?:i|we)\s+coach\s+(?P<who>[^,.;]{3,120}?)\s+to\s+(?P<res>[^,.;]{3,160})", t)
    if c:
        out = {"offer": f"Coaching {c.group('who').strip()} to {c.group('res').strip()}", "icp": c.group("who").strip()}
        f = re.search(r"(?i)\bfor\s+([^,.;]{3,160})", t[c.end():])
        if f: out["icp"] = f.group(1).strip()
        pm = _price_in(t)
        if pm: out["price"] = pm
        return out
    m = _BIZ_RULE.search(t)
    if not m: return {}
    name = (m.group("name") or "").strip()
    if re.match(r"(?i)(?:my business\s*:?\s*)$", name): name = ""
    name = re.sub(r"(?i)^my business\s*:\s*", "", name).strip()
    if re.search(r"(?i)\b(?:i|we)\s+(?:sell|offer|coach)\b", name) or len(name.split()) > 8: name = ""
    out = {"offer": m.group("offer").strip(" ."), "icp": m.group("icp").strip(" ."), "price": (m.group("price") or "").replace(" ", "").rstrip(",")}
    if not out["price"]:
        pm = _price_in(t)
        if pm: out["price"] = pm
    if name: out["name"] = name
    return {k: v for k, v in out.items() if v}

def _row(v):
    """A saved value for the profile card: the text the reply guard allows, on one line, or "-"."""
    s = re.sub(r"\s+", " ", str(v or "")).strip()
    if not s: return "-"
    try:
        from . import agent as _ag
        s = re.sub(r"\s+", " ", str(_ag.safe(s) or "")).strip(" *")
    except Exception: pass
    return s or "-"


def business_turn(turn, text, user):
    from . import llm, tenancy
    if (tenancy.current() or {}).get("sample"):
        turn.say("This is a shared sample workspace, so I can't save a business profile here. Create your own workspace and say this again."); return True
    turn.step("bz", label="Saving your business profile", tool="business_profile", status="running")
    try: out, _ = llm.chat(BIZ_SYS, text[:1500], json_mode=True, max_tokens=300, temperature=0)
    except Exception: out = {}
    if not isinstance(out, dict): out = {}
    rb = _biz_rules(text)   # perfect-v1: the first-win form's own sentence must save even when the AI is busy or returns nothing usable
    out = {**rb, **{k: v for k, v in out.items() if isinstance(v, str) and v.strip()}}
    out["price"] = _member_price(text, out.get("price"))   # 15 Dec: the AI read "made £120k last year" as the price
    from . import workers
    from .runtime import scrub
    prof = member_context.profile(user["username"])
    tenant_wide = tenancy.is_client() and user.get("role") in ("owner", "admin")   # only a buyer workspace's owner sets the workspace profile; members save their own
    cur = dict(settings.get("business", {}) or {}) if tenant_wide else {"name": prof.get("business_name"), "offer": prof.get("offer"), "icp": prof.get("avatar"), "price": prof.get("price"), "goal": prof.get("goal")}
    cur = {k: v for k, v in cur.items() if v not in (None, "")}
    new = {k: scrub(str(out.get(k) or "").strip()[:600 if k in ("offer", "icp") else 120]) for k in ("name", "offer", "icp", "price", "goal")}
    biz = {**cur, **{k: v for k, v in new.items() if v}}
    if biz.get("offer") and len(str(biz.get("name") or "")) < 2: biz["name"] = "My business"   # a name can come later; the offer is what matters
    if len(str(biz.get("name") or "")) < 2 or not biz.get("offer"):
        turn.step("bz", status="error")
        turn.say("Tell me in one line what you sell, who it's for and the price, e.g. \"My business: I coach busy dads to get fit in 6 weeks, £497, for dads 35-50 with desk jobs.\""); return True
    pnum = re.sub(r"[^\d.]", "", str(biz.get("price") or "").split("/")[0])
    try: pnum = float(pnum) if pnum else None
    except ValueError: pnum = None
    _safe(lambda: workers.put_profile(user["username"], {"business_name": biz["name"], "offer": biz["offer"], **({"avatar": biz["icp"]} if biz.get("icp") else {}),
                                                         **({"price": int(pnum) if pnum == int(pnum) else pnum} if pnum else {})}, by=user["username"]))
    if tenant_wide:
        settings.put("business", biz, by=user["username"])
        if not settings.get("brand"): settings.put("brand", biz["name"], by=user["username"])
        prog = dict(settings.get("setup_progress", {}) or {}); prog["business"] = time.time(); settings.put("setup_progress", prog, by=user["username"])
    _safe(lambda: db.audit(user["username"], "setup_step", "setup:business", "from chat" + (" (workspace)" if tenant_wide else " (own profile)")))
    turn.step("bz", status="done", detail=biz["name"])
    turn.emit({"t": "card", "kind": "ex_table", "title": "Your business profile (saved)", "columns": ["Field", "Saved as"],
               "rows": [[l, _row(biz.get(k))] for k, l in (("name", "Business"), ("offer", "Offer"), ("icp", "Who it's for"), ("price", "Price"), ("goal", "Goal"))]})
    win = first_win(turn, biz)
    _o, _i, _p = _show(biz.get("offer")), _show(biz.get("icp")), _show(biz.get("price"))
    _held = any(str(biz.get(k) or "").strip() and len(str(biz.get(k))) <= 600 and _show(str(biz.get(k))[:140]) is None and _row(biz.get(k)) != re.sub(r"\s+", " ", str(biz.get(k))).strip() for k in ("offer", "icp"))
    turn.say("Saved. Every answer, page and ad from now on is built around " + (f"**{_o}**" if _o else "your offer") + " for " + (f"**{_i}**" if _i else "your client")
             + ((" at " + (f"**{_p}**" if _p else "your price")) if (_p or not biz.get("price")) else "") + ". You can change it any time in Settings.\n\n"
             + ("One thing: part of what you wrote reads as a promised outcome. I leave lines like that out of everything I write for you.\n\n" if _held else "")
             + (win + "\n\n" if win else "") +
             "**Your next move:** get your offer in front of people today. Tap **Build my opt-in page** and I'll write and publish a live page for this offer in about a minute, "
             "then **Make my first ad** to send people to it. If you'd rather start with conversations, tap **Plan my first 3 clients**.")
    turn.emit({"t": "suggest", "items": ["Build my opt-in page and publish it", "Make my first ad", "Plan how I get my first 3 clients this month"]}); return True

WIN_SYS = ("You write direct-response marketing for a small business owner. From the business JSON, write a ready-to-use first win in markdown, no preamble:\n"
           "**Your first win, ready to post today**\n1) Three scroll-stopping hooks (one line each, specific to the audience's pain or desire, no hype words, no income or results claims).\n"
           "2) One short post (60-90 words) using the best hook, ending with a soft call to action to DM a keyword.\n3) One DM opener to send to a warm contact (2 sentences, not salesy).\n"
           "Plain British English. Never invent testimonials, numbers, or results. Never mention AI.")

def first_win(turn, biz):
    """The immediate payoff after onboarding: hooks + a post + a DM opener the member can use in the next five minutes."""
    from . import llm, guardrails
    turn.step("win", label="Writing your first post and hooks", tool="copywriter", status="running")
    try:
        out, _ = llm.chat(WIN_SYS, json.dumps({k: biz.get(k) for k in ("name", "offer", "icp", "price", "goal")}), max_tokens=650, temperature=0.6)
        md, _ = guardrails.redact_deceptive(str(out or "").strip())
    except Exception: md = ""
    turn.step("win", status="done" if md else "error")
    return md[:3000]

# ------------------------------------------------------------------ mini-app sign-in
def app_login_turn(turn, text, user):
    from . import sites, app_logins
    tools = [s for s in sites.mine(user) if s.get("kind") == "tool"]
    if not tools:
        turn.say("You don't have a mini-app yet. Say something like \"build me a weekly KPI tracker my clients can log into\" and I'll build it, then switch on sign-in."); return True
    low = text.lower()
    pick = next((s for s in tools if s["title"].lower() in low), None) or next((s for s in tools if any(w in s["title"].lower() for w in re.findall(r"calculator|tracker|quiz|checklist|form|planner", low))), None) or tools[0]
    m = sites._meta(pick["slug"])
    mode = "open" if re.search(r"\b(?:anyone|sign[- ]?ups?|create (?:their|a) (?:own )?login|self)\b", low) else "invite"
    app_logins.set_mode(m, mode)
    names = [n.strip() for n in re.findall(r"\b(?:for|give|add|invite)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)(?=\s+(?:access|a login|to|and|$)|[,.]|$)", text)][:10]
    names = [n for n in names if n.lower() not in ("me", "my", "the", "a", "an", "login", "logins")]
    codes = []
    for n in names:
        try: codes.append((n, app_logins.add_user(sites._meta(pick["slug"]), n)))
        except ValueError as e: codes.append((n, str(e)))
    _safe(lambda: db.audit(user["username"], "miniapp_access", f"site:{pick['slug']}", json.dumps({"mode": mode, "added": names})))
    msg = (f"Sign-in is on for **{pick['title']}**: " + ("anyone can create their own login; " if mode == "open" else "only people you add can get in; ")
           + f"each person sees only their own entries and you see all of them. Sign-in page: /s/{pick['slug']}/login.")
    if codes:
        msg += "\n\n" + "\n".join(f"- **{n}**: access code `{c}`" if re.fullmatch(r"[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}", c) else f"- {n}: {c}" for n, c in codes)
        msg += "\n\nShare each code with that person yourself; I don't send anything. Manage people on the Tools page."
    elif mode == "invite":
        msg += " Add people on the Tools page (each gets a code shown once), or tell me \"give Sam Patel access to my tracker\"."
    turn.say(msg); return True
