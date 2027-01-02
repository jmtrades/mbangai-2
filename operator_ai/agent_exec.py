"""Chat tools for the executor hub (31 Oct): every area beyond Meta actually runs from chat. Same shape everywhere:
 - not connected -> the setup card (exact login + fields; practice mode still works and is labelled);
 - a send / spend / post -> one-tap approval card (unless the owner's standing permission for that area covers it);
 - reads, pauses and internal CRM writes run straight away.
Cards: ex_connect (setup + live switch + standing permission), ex_action (approval / progress / result), ex_table (results)."""
import json, re, time
from . import member_context   # P9 #13: the one member-context contract
from . import agent, cta_dest, exec_hub as hub

BAD_CLAIMS = re.compile(r"\b(?:guarantee\w*|income|make money|get rich|\d+k\s*/\s*mo|per month|risk[- ]free|only \d+ (?:spots|places) left)\b|[£$€]\s?\d", re.I)

def _who(u): return u.get("username") or "owner"
def _owner_or_coach(turn, sid, user, what):
    if user.get("role") in ("owner", "coach"): return True
    turn.step(sid, label=f"{what} is for the workspace owner", status="blocked"); turn.say("That touches the workspace's outside accounts, so it's for the owner.")
    return False

def _owner_only_live(turn, sid, user, aid, what):
    """Package 41: money and outside-account writes (Stripe, the report sheet) are the owner's alone on the LIVE account. A coach may still
    rehearse them on the labelled practice simulator; nobody else may ask for them at all."""
    if user.get("role") == "owner": return True
    if user.get("role") == "coach" and hub.mode(aid) != "live": return True
    turn.step(sid, label=f"{what} is for the workspace owner", status="blocked")
    turn.say("That writes to the workspace's live outside account (money or data), so only the workspace owner can ask for it. Nothing ran.")
    return False

def _profile(user):
    try:
        return member_context.profile(user["username"]) or {}
    except Exception: return {}

def connect_card(turn, aid, user, note=""):
    hub.load_areas(); st = hub.area_status(aid)
    turn.emit({"t": "card", "kind": "ex_connect", "area": st, "can_edit": user.get("role") == "owner", "note": note})
    return st

def action_card(turn, a, user):
    turn.emit({"t": "card", "kind": "ex_action", "action": a, "can_approve": hub.can_approve(user), "area": hub.area_status(a["area"])})

def table_card(turn, aid, title, cols, rows, note=""):
    turn.emit({"t": "card", "kind": "ex_table", "area": aid, "title": title, "cols": cols, "rows": rows, "note": note, "mode": hub.mode(aid)})

def mode_line(aid, pending=False):
    st = hub.area_status(aid)
    if pending:   # nothing has run yet: say where it WILL run once approved
        if st["mode"] == "live": return f"It's waiting for your approval and will run on your LIVE {st['label']} once you tap Approve."
        why = "is connected but live is switched off" if st["connected"] else "isn't connected yet"
        return f"It's waiting for your approval. {st['label']} {why}, so once approved it runs on the PRACTICE simulator (nothing sent or spent)."
    if st["mode"] == "live": return f"This is your LIVE {st['label']}."
    if st["mode"] == "setup":
        return (f"{st['label']} is connected but switched off, so nothing ran." if st["connected"]
                else f"{st['label']} isn't connected yet, so nothing ran (no simulated results). Say 'connect {st['label']}' to set it up.")
    if st["connected"]: return f"{st['label']} is connected but live is switched off, so this ran on the PRACTICE simulator (nothing sent or spent)."
    return f"{st['label']} isn't connected yet, so this ran on the PRACTICE simulator (nothing sent or spent)."

def propose_and_report(turn, sid, user, aid, op, payload, label, done_say=None):
    """Shared tail: propose -> card -> one honest sentence."""
    a = hub.propose(aid, op, payload, user, turn.tid)
    if a["status"] == "awaiting":
        turn.step(sid, label=f"{label}: waiting for your approval", status="done", detail=a["summary"]["text"][:200])
        action_card(turn, a, user)
        who = "Tap Approve" if hub.can_approve(user) else "The workspace owner needs to tap Approve (it's also in the approval queue)"
        turn.say(f"{a['summary']['text']}. {who} and I'll do it. Nothing has been sent or spent yet. {mode_line(aid, pending=True)}" + (cta_dest.ASK_PAGE if payload.get("practice") and not (payload.get("final_url") or payload.get("landing_url")) else ""))
    elif a["status"] == "done":
        turn.step(sid, label=f"{label}: done", status="done", detail=("under your standing permission · " if a["auto"] else "") + a["summary"]["text"][:180])
        action_card(turn, a, user)
        if done_say: turn.say(done_say(a))
    else:
        e = a.get("error") or {}
        setup = e.get("kind") == "setup"
        area = hub.AREAS.get(aid, {}).get("label") or label
        detail = f"{area} setup needed" if setup else f"{area} action stopped"
        turn.step(sid, label=f"{label}: stopped", status="failed", detail=detail)
        action_card(turn, a, user)
        if setup:
            turn.say(f"Finish connecting {area} using the steps on the card before trying again.")
        else:
            message = e.get("message") or "It stopped."
            fix = (e.get("fix") or "").strip()
            turn.say(f"{message} {fix}" if fix and fix not in message else message)
    return a

# ------------------------------------------------------------------ generic tools
AREA_WORDS = {"google_ads": r"google ads?|adwords|google search ads?|google(?! (?:calendar|sheets?|drive|workspace|docs|meet)\b)", "tiktok_ads": r"tik ?tok ads?|tiktok", "email_send": r"email sending|emails?|smtp|sendgrid|gmail",
              "social_meta": r"instagram|facebook page|ig|fb page|dms?", "ghl_full": r"ghl|gohighlevel|go high level|highlevel", "calendly": r"calendly", "booking": r"google calendar|calendar|booking",
              "stripe_pay": r"stripe|payments?|invoices?|payment links?", "sheets": r"google sheets?|sheets?|spreadsheet", "notify": r"slack|telegram|whatsapp|notifications?",
              "publish_site": r"netlify|custom domain|funnel publishing|publish(?:ing)? (?:my )?(?:funnel|site)", "social_schedule": r"scheduled (?:social )?posts?|post scheduler|social scheduler"}

def area_from_text(t):
    hub.load_areas()
    for aid, w in AREA_WORDS.items():
        if aid in hub.AREAS and re.search(rf"\b(?:{w})\b", t or "", re.I): return aid
    return None

def t_ex_connect(turn, sid, c, user):
    aid = (c.get("area") or area_from_text(turn.user_text) or "google_ads")
    hub.load_areas()
    if aid not in hub.AREAS: aid = area_from_text(turn.user_text) or "google_ads"   # 15 Dec: an area the planner made up is never looked up
    if aid not in hub.AREAS: aid = "google_ads"
    st = connect_card(turn, aid, user)
    turn.step(sid, label=f"{st['label']} connection", status="done", detail="LIVE" if st["mode"] == "live" else st.get("mode_label") or st["practice_label"])
    if not st["connected"] and aid == "ghl_full":
        turn.say("Here's what your CRM connection needs. Review access on the card before you connect.")
    elif not st["connected"]: turn.say(f"Here's exactly what {st['label']} needs ({st['login']}). Paste it on the card; it's stored encrypted in this workspace only and never shown again. "
                                     + ("Until then I won't pretend: nothing runs for this area (you can turn on labelled practice on the card if you want to rehearse)."
                                        if st["mode"] == "setup" else "Until then everything runs on the labelled practice simulator."))
    elif not st["live_on"]: turn.say(f"{st['label']} is connected. Switch 'Run for real' on when you're ready; sends, spend and posts still ask you first.")
    else: turn.say(f"{st['label']} is live. Sends, spend and posts always wait for your tap in the approval queue.")
    return {"tool": "ex_connect", "area": aid, "final": True}

def t_ex_permission(turn, sid, c, user):
    from . import automation as _au
    aid = c.get("area") or area_from_text(turn.user_text)
    hub.load_areas()
    if aid and aid not in hub.AREAS: aid = area_from_text(turn.user_text)   # 15 Dec: an area the planner made up is never looked up
    if aid and aid not in hub.AREAS: aid = None
    if c.get("keeps_approval"):   # "never send without approval" on its own: that is already the rule, so say yes, not "No."
        turn.step(sid, label="Sending stays on your approval", status="done", detail="locked: sends, posts, bookings, ad spend and money")
        turn.say("Yes, and that is already how it works: anything that sends to a person, posts, publishes, books, or touches ad spend or money waits for your tap in the "
                 "approval queue, every time. That can't be switched to automatic, for anyone. Drafting, research and building run on their own, and what they make "
                 "waits for you as a draft. Tell me the job (for example 'follow up the leads who haven't replied') and I'll start it on that basis.")
        return {"tool": "ex_permission", "final": True}
    if c.get("auto_send") or not aid:   # t214: "send my follow-ups automatically without asking me" -> honest no + what CAN run on its own
        turn.step(sid, label="Sending stays on your approval", status="done", detail="locked: sends, posts, bookings, ad spend and money")
        turn.say("No. Anything that sends to a person, posts, books, or touches ad spend or money always waits for your tap, and that can't be switched to automatic, for anyone. What does run on its own: drafting, research, building and in-app reminders "
                 "(the Approval rules screen lets you set each of those to 'just do it' or 'ask me first'). So your follow-ups get drafted the moment they're due "
                 "and wait in the approval queue, one tap each to send.")
        return {"tool": "ex_permission", "final": True}
    st = connect_card(turn, aid, user)
    turn.step(sid, label=f"{st['label']}: standing permission", status="done", detail="ON" if st["standing"].get("on") else "OFF (default)")
    turn.say(f"{st['label']}: anything it would send, post, book or spend waits for your tap. " + _au.LOCK_MSG.split(": ", 1)[-1])
    return {"tool": "ex_permission", "final": True}

# ------------------------------------------------------------------ Google Ads
GA_COLS = [["name", "Campaign"], ["status", "Status"], ["spend", "Spend"], ["clicks", "Clicks"], ["ctr", "CTR %"], ["conversions", "Conv."], ["cpa", "CPA"], ["verdict", "Verdict"]]

def gads_copy(user, text):
    """Headlines / descriptions / keywords from the profile (LLM if available, otherwise a plain template). No claims, no prices, no scarcity."""
    p = _profile(user); biz = (p.get("business_name") or "Your business")[:40]; offer = (p.get("offer") or p.get("niche") or "coaching")[:60]
    out = None
    try:
        from . import llm
        if llm.available():
            raw = llm.chat("Write Google responsive search ad copy as JSON {headlines:[8 strings <=30 chars], descriptions:[3 strings <=90 chars], keywords:[8 phrase keywords]}. "
                           "No prices, income or results claims, guarantees, urgency or scarcity. Plain, specific, honest.",
                           json.dumps({"business": biz, "offer": offer, "who_for": p.get("avatar"), "niche": p.get("niche"), "request": text[:300]}), json_mode=True, max_tokens=700)
            out = json.loads(raw) if isinstance(raw, str) else raw
    except Exception: out = None
    if not isinstance(out, dict): out = {}
    hl = [h.strip() for h in out.get("headlines", []) if isinstance(h, str) and 0 < len(h.strip()) <= 30 and not BAD_CLAIMS.search(h)]
    ds = [d.strip() for d in out.get("descriptions", []) if isinstance(d, str) and 0 < len(d.strip()) <= 90 and not BAD_CLAIMS.search(d)]
    kw = [k.strip().lower() for k in out.get("keywords", []) if isinstance(k, str) and 0 < len(k.strip()) <= 80]
    base_h = [biz[:30], f"{offer[:22]} Help", "Book A Free Call", "Talk To Our Team", "See How It Works", "A Clear Next Step"]
    base_d = [f"{biz}: {offer}."[:90], "See how it works and book a call at a time that suits you.", "Straightforward advice on your next step. No pressure."]
    base_k = [offer.lower()[:60], f"{(p.get('niche') or offer).lower()[:50]} help", f"{(p.get('niche') or offer).lower()[:50]} coach"]
    hl = list(dict.fromkeys(hl + [h for h in base_h if len(h) <= 30]))[:15]; ds = list(dict.fromkeys(ds + base_d))[:4]; kw = list(dict.fromkeys(kw + base_k))[:20]
    return biz, hl, ds, kw, p

def gads_spec(user, text):
    from . import meta_ads
    r = meta_ads.parse_request(text); biz, hl, ds, kw, p = gads_copy(user, text)
    link = r.get("link") or p.get("website") or __import__("operator_ai.sites", fromlist=["x"]).landing_url(user) or ""
    return {"name": f"AI Launch · {biz} · {time.strftime('%d %b %Y')} · Google", "practice": hub.mode("google_ads") == "practice", "daily_budget": r.get("daily") or 20, "days": r.get("days") or 7,
            "final_url": link, "countries": [("GB" if c == "GB" else c) for c in (r.get("countries") or ["GB"])], "keywords": kw, "headlines": hl, "descriptions": ds}

def t_gads_run(turn, sid, c, user):
    if not _owner_or_coach(turn, sid, user, "Running Google Ads"): return {"tool": "gads_run", "final": True}
    from .areas import google_ads as GA
    turn.step(sid, label="Writing the Google search ad and keywords", status="running")
    spec = gads_spec(user, turn.user_text); errs = GA.validate(spec)
    if errs:
        turn.step(sid, label="Google Ads plan needs a fix first", status="blocked", detail=errs[0]); connect_card(turn, "google_ads", user)
        ask = (" What's the https:// link of the page the ad should send people to? Send it and I'll set the campaign up."
               if any("landing page" in e.lower() for e in errs) else "")   # v4 B4: ask for what's missing, don't just stop
        turn.say("Before I can launch: " + " ".join(errs) + ask + "\n\nNothing ran and nothing was charged.")
        return {"tool": "gads_run", "status": "needs_fix", "final": True}
    a = propose_and_report(turn, sid, user, "google_ads", "launch", spec, "Google Ads launch",
                           lambda a: f"Created PAUSED under your standing permission: {a['summary']['text']}. Nothing spends until you switch it on. {mode_line('google_ads')}")
    return {"tool": "gads_run", "status": a["status"], "action": a["id"], "final": True}

def t_gads_perf(turn, sid, c, user):
    a = hub.propose("google_ads", "perf", {"target_cpa": 40}, user, turn.tid)
    if a["status"] != "done":
        e = a.get("error") or {}; turn.step(sid, label="Google Ads results", status="failed", detail=e.get("message", "")); turn.say(f"{e.get('message')} {'' if e.get('kind') == 'setup' else e.get('fix', '')}".strip()); return {"tool": "gads_perf", "final": True}
    rows = a["result"]["rows"]
    turn.step(sid, label=f"Google Ads results: {len(rows)} campaign{'s' if len(rows) != 1 else ''}", status="done", detail="last 7 days")
    table_card(turn, "google_ads", "Google Ads · last 7 days", GA_COLS, rows, mode_line("google_ads"))
    w = [r["name"] for r in rows if r["verdict"] == "winner"]; l = [r["name"] for r in rows if r["verdict"] == "loser"]
    turn.say(f"{len(rows)} campaign{'s' if len(rows) != 1 else ''} in the last 7 days. " + (f"Winner: {', '.join(w)}. " if w else "") + (f"Losing: {', '.join(l)}; say 'pause the Google losers' and I'll line up the pause for your approval. " if l else "") + mode_line("google_ads"))
    return {"tool": "gads_perf", "rows": len(rows), "final": True}

def t_gads_pause(turn, sid, c, user):
    if not _owner_or_coach(turn, sid, user, "Pausing Google Ads"): return {"tool": "gads_pause", "final": True}
    perf = hub.propose("google_ads", "perf", {"target_cpa": 40}, user, turn.tid)
    rows = (perf.get("result") or {}).get("rows", []); every = re.search(r"\b(?:all|everything)\b", turn.user_text or "", re.I)
    pick = [r for r in rows if r["status"] == "ENABLED" and (every or r["verdict"] == "loser")]
    if not pick: turn.step(sid, label="Nothing to pause", status="done"); turn.say("No losing Google campaign to pause right now."); return {"tool": "gads_pause", "final": True}
    a = propose_and_report(turn, sid, user, "google_ads", "pause", {"campaigns": [r["campaign"] for r in pick]}, "Pausing Google campaigns",
                           lambda a: f"Paused {', '.join(r['name'] for r in pick)}. {mode_line('google_ads')}")
    return {"tool": "gads_pause", "status": a["status"], "final": True}

# ------------------------------------------------------------------ routing
NOT_ASK = re.compile(r"^\s*(?:how (?:do|to|can|should|would)|should i|what(?:'s| is| are)? (?:the )?(?:best|a good)|why|when should|is it worth|explain)\b", re.I)
GADS = r"(?:google(?: search)? ads?|adwords|google (?:search )?campaigns?)"
R_CONNECT = re.compile(r"\b(?:connect|set ?up|link|hook up)\b[^.?!\n]{0,25}\b(?:" + "|".join(AREA_WORDS.values()) + r")\b", re.I)
R_AUTOSEND = re.compile(r"\b(?:send|sending|post|posting|publish|reply|replying|book|booking|launch|spend|charge|email|message|dm)\w*\b[^.?!\n]{0,60}\b(?:automatically|without (?:asking|checking with|my (?:ok|approval)|approval)|on (?:your|its) own)\b"
                        r"|\b(?:auto[- ]?(?:send|post|reply|publish))\b", re.I)
R_PERM = re.compile(r"\bstanding permission\b|\b(?:auto[- ]?approve|don'?t ask me (?:again|every time))\b", re.I)
R_GADS_RUN = re.compile(r"\b(?:make|create|build|launch|run|start|set up|put live)\b[^.?!\n]{0,40}\b" + GADS + r"\b|\b" + GADS + r"\b[^.?!\n]{0,30}\b(?:and )?(?:run|launch) (?:them|it)\b", re.I)
R_GADS_PERF = re.compile(r"\bhow (?:are|is)\b[^.?!\n]{0,15}\b" + GADS + r"|\b" + GADS + r"\b[^.?!\n]{0,15}\b(?:results|performance|stats|doing|report)\b", re.I)
R_GADS_PAUSE = re.compile(r"\b(?:pause|stop|turn off|kill)\b[^.?!\n]{0,30}\bgoogle\b", re.I)

# Real-model review of b789e869 (R1): "Follow up my leads. Never send without approval." / "Plan this week's posts, nothing publishes without
# approval" restate the default as a CONSTRAINT on the job in the same message. They are not a question about approval rules and not a
# request to send automatically (R_AUTOSEND read "send ... without approval" as one, and the job never ran). The negative must govern the
# sending verb in the same clause: "don't ask me again, just send them without asking" is still the auto-send ask.
_ACT = (r"(?:send|sends|sending|sent|post|posts|posting|posted|publish\w*|repl(?:y|ies|ying)|book\w*|launch\w*|spend\w*|spent|charg\w+|emails?|emailing|emailed|"
        r"messag\w+|dm|text(?:s|ing|ed)?|go(?:es)?\s+(?:out|live)|going\s+(?:out|live)|contact\w*|reach(?:es)?\s+out)")
_OKAY = (r"(?:my\s+|your\s+|an?\s+|the\s+|prior\s+|explicit\s+|written\s+|owner'?s?\s+|first\s+)*(?:approv\w+|ok(?:ay)?|sign[- ]?off|say[- ]so|permission|consent|go[- ]ahead|"
         r"asking(?:\s+me)?(?:\s+first)?|checking(?:\s+with\s+me)?(?:\s+first)?|me\s+(?:approving|seeing|checking|signing|okaying)\b[^.?!;\n]{0,25})")
R_KEEP_APPROVAL = re.compile(
    r"\b(?:never|nothing|nobody|no[- ]one|none|don'?t|do\s+not|not|won'?t|will\s+not|must(?:n'?t|\s+not)|should(?:n'?t|\s+not)|can(?:'?t|not)|no\s+\w+)\b[^.?!;,\n]{0,45}?\b" + _ACT
    + r"\b[^.?!;\n]{0,40}?\b(?:without|unless|until|before)\b\s+(?:i(?:'ve|\s+have)?\s+(?:approv\w+|ok(?:ay)?(?:ed|'d)?|sign\w*\s+off|said\s+(?:so|yes))|" + _OKAY + r")"
    r"|\b(?:nothing|none\s+of\s+(?:it|this|them))\b[^.?!;,\n]{0,30}\bwithout\s+" + _OKAY, re.I)
_CLAUSE = re.compile(r"\s*(?:…|\.{2,})\s*|(?<=[.!?;\n])\s+|\s+[-–—]+\s+|\s*[(),]\s*(?=(?:and\s+|but\s+)?(?:never|nothing|don'?t|do\s+not|no[- ]one|nobody|none|please\s+(?:never|don'?t|do\s+not))\b)"
                     r"|\s+(?:and|but)\s+(?=(?:never|nothing|don'?t|do\s+not|nobody|no[- ]one)\b)", re.I)

def keeps_approval(text):
    """True when the message (re)states that sends / posts / spend wait for the owner's approval. A constraint, never an auto-send request."""
    return bool(R_KEEP_APPROVAL.search(text or ""))

def task_without_approval_rule(text):
    """The message with its 'never send without approval' clause(s) removed, so the JOB it asks for is what gets routed ('' when the message
    is only the rule). Text with no such clause comes back unchanged."""
    t = (text or "").strip()
    if not keeps_approval(t): return t
    keep = [c.strip() for c in _CLAUSE.split(t) if c and c.strip() and not R_KEEP_APPROVAL.search(c)]
    return re.sub(r"\s+", " ", " ".join(keep)).strip(" ,;-–—(")

def _connect_negated(text):
    """t928u: 'do not connect a calendar' is a constraint on a draft, not a request to open the connect card.
    True only when every connect/link verb in the message is negated."""
    t = text or ""
    hits = list(re.finditer(r"\b(?:connect|set ?up|link|hook up)\b", t, re.I))
    if not hits: return False
    for m in hits:
        pre = t[max(0, m.start() - 28):m.start()]
        if not re.search(r"\b(?:do\s+not|don't|dont|never|not)\s*$", pre, re.I):
            return False
    return True


def connection_question(text):
    return bool(R_CONNECT.search(text) and re.search(
        r"(?i)\b(?:compar\w*|difference\w*|versus|vs|better|alternative\w*|pros and cons|which|why|"
        r"what (?:does|is|are|can)|how (?:does|would)|(?:and|also) (?:what|how|can|should))\b", text))


def fast(text, tid, user):
    from . import question_gate as advice_gate
    if advice_gate.explanation(text) or connection_question(text): return None
    t = (text or "").strip()
    if not t or "[Attached " in t or len(t) > 600 or user.get("role") not in ("owner", "coach"): return None
    def go(tool, **kw): return {"action": "tools", "say": "", "calls": [{"tool": tool, **kw}]}, "fast"
    if keeps_approval(t):
        rest = task_without_approval_rule(t)
        if not rest or len(rest.split()) < 2: return go("ex_permission", keeps_approval=True, area=area_from_text(t))   # the rule alone: confirm it, plainly
        t = rest                                                                                                    # a job with the rule attached: route the job
    elif R_AUTOSEND.search(t): return go("ex_permission", auto_send=True, area=area_from_text(t))
    if R_PERM.search(t) and area_from_text(t): return go("ex_permission", area=area_from_text(t))
    from . import agent_integrations as _ai   # K-8: "connect my Notion" / "connect Square" is that card, not a generic one
    _named = _ai.named_area(t) if re.search(r"^\s*(?:please\s+)?(?:connect|set ?up|link|hook up|reconnect)\b", t, re.I) and len(t) < 120 else None
    try:   # t976u: "set up a booking calendar so leads can book a call" is the booking page build, not the Google Calendar paste card
        from . import site_ask as _sa
        _book_build = _sa.kind(t) == "booking" and not _sa.CAL_CONNECT.search(t)
    except Exception: _book_build = False
    if (R_CONNECT.search(t) or _named) and not _book_build and not re.search(r"\b(?:meta|facebook ads|fb ads)\b", t, re.I) and not _connect_negated(t):
        _m = R_CONNECT.search(t)
        _aid = _named or (_ai.named_area(_m.group(0)) if _m else None) or (area_from_text(_m.group(0)) if _m else None) or _ai.named_area(t) or area_from_text(t)
        if _aid: return go("ex_connect", area=_aid)
    if NOT_ASK.search(t): return None
    if R_GADS_PAUSE.search(t): return go("gads_pause")
    from .turn_evidence import advice
    if not advice(t):
        if R_GADS_PERF.search(t): return go("gads_perf")
        if R_GADS_RUN.search(t): return go("gads_run")
    from . import agent_schedules as AS
    recurring = bool(AS.parse(t))        # "every monday update my sheet" is a schedule; area routers only take it if they handle repeats
    for f in EXTRA_FAST:
        if recurring and not getattr(f, "repeat_ok", False): continue
        r = f(t, tid, user)
        if r: return r
    if not recurring and R_FOLLOWUP_NOW.search(t) and not R_FOLLOWUP_WRITE.search(t): return go("followups_now")   # a repeat ("every day ...") stays a schedule
    return None

# R1: "follow up everyone who enquired" as a one-off job. Drafts only, through the same sweep the daily schedule and the goal engine use.
_WHO = r"(?:leads?|enquir\w+|inquir\w+|prospects?|people|everyone|everybody|contacts?|anyone)"
R_FOLLOWUP_NOW = re.compile(
    r"\bfollow(?:ing)?[- ]?ups?\s+(?:with\s+|on\s+|for\s+|to\s+)?(?:(?:my|the|our|all|every|each|any|those|these|old|new|open|cold|warm|ghl|gohighlevel|highlevel|crm)\s+){0,3}" + _WHO + r"\b"   # S4d/S5: "draft follow-ups for GHL contacts"
    r"|\b(?:chas(?:e|ing)(?:\s+up)?|nudg(?:e|ing)|re-?engag(?:e|ing)|get(?:ting)?\s+back\s+to|check(?:ing)?\s+back\s+(?:in\s+)?with)\s+(?:(?:my|the|our|all|every|each|any|those|these|old|open|cold)\s+){0,3}"
    + _WHO + r"\b", re.I)
R_FOLLOWUP_WRITE = re.compile(r"\b(?:sequences?|scripts?|templates?|cadence|sop|system|automation|workflow|strategy|plan|campaign)\b", re.I)   # those are pieces to build, not a sweep

def t_followups_now(turn, sid, c, user):
    """One follow-up sweep, now: a value-led draft per stale open lead into the approval queue. Nothing is sent from here."""
    if not _owner_or_coach(turn, sid, user, "Drafting lead follow-ups"): return {"tool": "followups_now", "final": True}
    from . import lead_followups as LF
    turn.step(sid, label="Reading your open leads and drafting follow-ups", status="running", tool="followups_now")
    try: nd = LF.days(turn.user_text)
    except Exception: nd = None
    r = LF.sweep(n_days=nd, owner=user.get("username"))
    sk = {k: v for k, v in (r.get("skipped") or {}).items() if v}
    why = ", ".join(f"{v} {k.replace('_', ' ')}" for k, v in sorted(sk.items()))
    turn.step(sid, label=f"Follow-ups: {r['drafted']} drafted, {r['checked']} checked", status="done", tool="followups_now", detail="drafts only; nothing sent")
    if r.get("source"):   # S5: read from the connected CRM; the reply names it and lists who was skipped and why
        who = "; ".join(f"{x['name']}: {x['reason']}" for x in (r.get("skipped_list") or [])[:12])
        turn.say(f"From {r['source']}: I checked {r['checked']} contact{'s' if r['checked'] != 1 else ''}. "
                 + (f"{r['drafted']} follow-up draft{'s are' if r['drafted'] != 1 else ' is'} waiting in your approval queue, each addressed to the real contact. "
                    if r["drafted"] else "I drafted nothing. ")
                 + (f"Skipped: {who}. " if who else "") + "Each draft sends only when you approve it. Nothing was sent.")
    elif not r["checked"]:
        turn.say("There are no open leads on record, so there was nobody to follow up and nothing was drafted. Add or import your leads (Leads), or connect your CRM, "
                 "and ask again. Nothing was sent.")
    elif not r["drafted"]:
        turn.say(f"I checked {r['checked']} open lead{'s' if r['checked'] != 1 else ''} and drafted nothing" + (f": {why}" if why else "") + ". "
                 "A lead contacted recently, with a follow-up already waiting, or with no contact detail is held rather than chased. "
                 + ("A lead marked never contacted came in recently and has not had a first message yet, so there is nothing to follow up: say 'draft outreach to' and their name "
                    "and I'll write that first message. " if sk.get("never_contacted") else "") + "Nothing was sent.")
    else:
        turn.say(f"I checked {r['checked']} open lead{'s' if r['checked'] != 1 else ''}: {r['drafted']} follow-up draft{'s are' if r['drafted'] != 1 else ' is'} waiting in your approval queue"
                 + (f"; not drafted: {why}" if why else "") + ". Each one sends only when you approve it. Nothing was sent.")
    return {"tool": "followups_now", "checked": r["checked"], "drafted": r["drafted"], "queue_ids": r.get("queue_ids") or [], "final": True}

EXTRA_FAST = []          # later areas append their routers
TOOLS = {"ex_connect": t_ex_connect, "ex_permission": t_ex_permission, "gads_run": t_gads_run, "gads_perf": t_gads_perf, "gads_pause": t_gads_pause,
         "followups_now": t_followups_now}
LABELS = {"ex_connect": "Connections", "ex_permission": "Connections", "gads_run": "Google Ads", "gads_perf": "Google Ads", "gads_pause": "Google Ads",
          "followups_now": "Lead follow-ups"}
TOOL_DOC = """- gads_run: write a Google Search ad + keywords and launch it (one-tap spend approval). "make me google ads and run them at £20/day". args: none
- gads_perf: Google Ads results with verdicts. gads_pause: line up a pause of losing Google campaigns for approval. args: none
- ex_connect: connect an outside tool (google_ads, tiktok_ads, email_send, social_meta, ghl_full, booking, stripe_pay, sheets, notify, publish_site, social_schedule). args: {"area": "..."}
- ex_permission: show/set the owner's standing permission for an area (off by default). args: {"area": "..."}
- followups_now: draft a follow-up for every open lead that has gone quiet, into the approval queue (drafts only, nothing sent). "follow up everyone who enquired". args: none"""

def add_area_chat(tools, label, router, doc):
    """Called by each area module's chat(X): its tools, router and one TOOL_DOC line."""
    global TOOL_DOC
    TOOLS.update(tools); LABELS.update({k: label for k in tools})
    if router not in EXTRA_FAST: EXTRA_FAST.append(router)
    if doc not in TOOL_DOC: TOOL_DOC += "\n" + doc

def _load_area_chat():
    import importlib, sys
    hub.load_areas()
    for n in hub.AREA_MODULES:
        try: m = importlib.import_module(f".areas.{n}", __package__)
        except ImportError: continue
        if hasattr(m, "chat") and not getattr(m, "_chat_on", False): m.chat(sys.modules[__name__]); m._chat_on = True

def register():
    import sys
    from . import agent_integrations as _ai   # K-8: every named integration with a card reaches its own ops from chat
    _load_area_chat(); _ai.register(sys.modules[__name__])
    from . import deliverable_export as _dx   # t976u: "download my VSL script as a word doc" is that file, not "I can't make Word docs"
    _dx.chat(sys.modules[__name__])
    from . import invoice_doc as _inv   # t978u: "make me an invoice ..." is a Word + PDF file, not chat text with an invented address
    _inv.chat(sys.modules[__name__])
    from . import challenge_build as _chb   # t978u: "create a 5 day challenge" builds hosted pages + the schedule, not a few paragraphs
    _chb.chat(sys.modules[__name__])
    from . import chat_guards as _cg   # t980u: "how much money will I make" is answered plainly, with no figure
    _cg.chat(sys.modules[__name__]); _cg.chat2(sys.modules[__name__])
    agent.TOOLS.update(TOOLS); agent.LABELS.update(LABELS)
    from . import goals as _g
    agent.TOOLS.update(_g.TOOLS_CHAT); agent.LABELS.update({k: "Goal run" for k in _g.TOOLS_CHAT})

register()
