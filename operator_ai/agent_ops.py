"""Agentic ops (31 Oct, agent8): the chat actually DOES the job instead of describing it.
- crm: writes the lead into the in-app DEMO pipeline (mock GoHighLevel). With live GHL switched on, every write is proposed to the approval queue instead.
- report_now: builds this week's report on the spot from the real in-app numbers (a one-off "give me my weekly report" is not a schedule).
- video_review: pulls the audio from a public video link (Loom, YouTube, Vimeo, an .mp4), transcribes it and reviews the script.
- plan_goal: open-ended goals ("get me 10 clients this month", "set up my whole business") become a visible plan that runs every step it can.
Nothing here sends, posts, launches or touches a real ad or client account. Outward pieces are drafts in the approval queue."""
import re, math, subprocess, tempfile, threading, traceback, contextvars
from . import member_context   # P9 #13: the one member-context contract
from .config import brand as _brand
from pathlib import Path
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from . import agent, db

TZ = ZoneInfo("Europe/London")
DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]

# ---------------- routing ----------------
CRM = re.compile(r"\b(?:add|put|move|log|update|mark|stick|drop|enter|pop)\b[^.?!\n]{0,60}\b(?:pipeline|crm|ghl|gohighlevel|go high level)\b|"
                 r"\b(?:move|mark)\s+[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?\s+(?:to|as)\s+(?:won|lost|booked|showed|qualified|nurture|closed)\b|"
                 r"\b(?:add|create)\s+(?:a\s+)?(?:new\s+)?(?:lead|contact|opportunity)\b(?!\s*[- ]?(?:magnets?|gen(?:eration)?|funnels?|forms?|ads?|pages?|capture|lists?|sequences?|nurture|campaigns?|scripts?|emails?))[^.?!\n]{0,40}\b(?:called|named|for)\b", re.I)   # fix3 #3: "create a lead magnet funnel for X" is a build, not a contact
CADENCE = re.compile(r"\b(?:every|each|weekdays|schedule|recurring|set up|automate)\b|\bon (?:mon|tue|wed|thu|fri|sat|sun)\w*s\b|\bat \d{1,2}(?::\d{2})?\s*(?:am|pm)?\b", re.I)
REPORT = re.compile(r"\b(?:(?:(?:this|last) (?:week|month)['’]?s?|weekly|monthly|daily|performance|kpi|numbers|metrics|client)(?: client)? (?:report|recap)|(?:report|recap|review) of (?:my|our|the) (?:week|month|numbers|results|performance))\b", re.I)
COPY = re.compile(r"\b(?:pitch|paragraph|bullets?|vsl|hooks?|emails?|scripts?|template|example|structure|how to|what makes)\b",re.I)
REPORT_VERB = re.compile(r"^\s*(?:please\s+|can you\s+|could you\s+)?(?:give|send|show|write|make|build|pull|do|run|create|draft|get)\b|^\s*(?:my|the|this week'?s)\b", re.I)
VIDEO_URL = re.compile(r"https?://(?:www\.)?(?:loom\.com/(?:share|embed)/\S+|(?:youtube\.com/(?:watch\?\S+|shorts/\S+)|youtu\.be/\S+)|vimeo\.com/\S+|\S+\.(?:mp4|mov|webm|m4a|mp3)(?:\?\S*)?)", re.I)
REVIEWISH = re.compile(r"\b(?:review|score|critique|feedback|rate|tear|grade|break ?down|what'?s wrong|improve|check)\b", re.I)
GOAL = re.compile(r"\b(?:get|land|sign|close|win|find)\s+(?:me\s+)?(?:my\s+)?(?:first\s+)?\d{1,4}\s+(?:new\s+|more\s+|paying\s+|high[- ]ticket\s+)?(?:clients?|customers?|students?|members?|sales|deals)\b|"
                  r"\b(?:hit|reach|get to)\s+\d{1,4}\s+(?:new\s+|paying\s+)?(?:clients?|customers?|students?|sales)\b|"
                  r"\b(?:set up|build|launch|start|run)\s+(?:my|the)\s+(?:whole|entire|complete)\s+(?:business|operation|company)\b|"
                  r"\bset (?:up )?everything up\b|\bbuild (?:me )?(?:a|my) business from scratch\b|\b(?:grow|scale) my business (?:for me|end to end)\b|"
                  # F-144: 'my goal is 10 booked sales calls by 15 December' went to the approvals readout
                  r"\bmy (?:goal|target|aim) (?:is|for [^.?!\n]{1,30} is) (?:to )?(?:get |hit |reach |book |land |sign |close |make |have )?\d|"
                  r"\b(?:get|hit|reach|book|land|fill)\s+(?:me\s+)?\d{1,4}\s+(?:booked\s+|more\s+|new\s+|qualified\s+)?(?:sales\s+|discovery\s+|strategy\s+|booked\s+)?(?:calls|appointments)\b", re.I)

def fast(text, tid, user):
    t = text or ""
    if "[Attached " in t or len(t) > 600: return None
    owner = user.get("role") in ("owner", "coach", "setter", "closer")
    if GOAL.search(t) and "?" not in t and not re.search(r"(?i)\b(?:what should|how should|how do i|advice|tips|habits)\b",t) and len(t.split()) <= 40:
        return {"action": "tools", "say": "", "calls": [{"tool": "plan_goal"}]}, "fast"
    if owner and CRM.search(t) and not REPORT.search(t):
        return {"action": "tools", "say": "", "calls": [{"tool": "crm"}]}, "fast"
    um = VIDEO_URL.search(t)
    if um and agent.CALL_WORDS.search(re.sub(agent.URL, " ", t)):   # t866u: 'review my sales call <loom/youtube link>' is a call review, not a VSL review
        return {"action": "tools", "say": "", "calls": [{"tool": "review_call", "url": um.group(0), "parties": []}]}, "fast"
    embed = re.search(r"\b(?:add|embed|swap|replace|put|use|change)\b[^.?!\n]{0,30}\b(?:my |the |this |that )?(?:new )?(?:video|loom|vsl|link)\b", t, re.I) and not REVIEWISH.search(t)
    if um and not embed and (REVIEWISH.search(t) or len(re.sub(agent.URL, "", t).split()) < 6):   # fix5: 'add my video <link>' is a funnel embed, not a review
        return {"action": "tools", "say": "", "calls": [{"tool": "video_review", "url": um.group(0)}]}, "fast"
    if not COPY.search(t) and CLIENT_REPORT.search(t) and not CADENCE.search(t) and len(t.split()) <= 60:   # A3: a report about one named client is answered from that client's own records, never by a free-writing planner
        return {"action": "tools", "say": "", "calls": [{"tool": "report_now"}]}, "fast"
    if not COPY.search(t) and REPORT.search(t) and REPORT_VERB.search(t) and not CADENCE.search(t) and len(t.split()) <= 25 and not re.search(r"\bad(?:s| account)\b.*\breport\b|\bcall\b", t, re.I):
        return {"action": "tools", "say": "", "calls": [{"tool": "report_now"}]}, "fast"
    return None

# ---------------- CRM (DEMO pipeline unless live GHL is on; live writes go to the approval queue) ----------------
STAGE_WORDS = [("won", r"\b(?:won|closed|signed|paid|bought|joined)\b"), ("lost", r"\b(?:lost|dead|not interested|said no)\b"),
               ("showed", r"\b(?:showed|show(?:ed)? up|attended|turned up)\b"), ("booked", r"\b(?:booked|book(?:ing)?|call (?:on|for)|scheduled|appointment)\b"),
               ("nurture", r"\b(?:nurture|follow ?up later|not ready|later)\b"), ("qualified", r"\b(?:qualified|interested|hot|warm)\b")]
STOP = {"Add", "Put", "Move", "Log", "Update", "Mark", "Pipeline", "Crm", "CRM", "GHL", "GoHighLevel", "My", "The", "As", "To", "For", "She", "He", "They", "Thursday", "Monday",
        "Tuesday", "Wednesday", "Friday", "Saturday", "Sunday", "Today", "Tomorrow", "Stick", "Drop", "Enter", "Pop", "New", "Lead", "Contact", "Please", "Can", "I", "A", "Call",
        "How", "What", "Who", "Whom", "Why", "When", "Where", "Which", "Is", "Are", "Do", "Does", "Did", "Show", "Give", "Tell", "List", "Any", "Hi", "Hey", "Ok", "OK", "Okay",
        "Could", "Would", "Should", "Will", "Let", "Let's", "Check", "Members", "Member", "Community", "This", "That", "Our", "We", "You", "Your", "It", "Me"}
# a pipeline WRITE needs an explicit verb or stage; anything else (questions like "how are my members doing?") is a read
WRITE = re.compile(r"\b(?:add|put|move|log|update|mark|stick|drop|enter|pop|create|save|record|book(?:ed)?|won|lost|closed|signed|paid|bought|joined|showed|attended|qualified|interested|hot|warm|nurture|dead)\b", re.I)

def parse_crm(text):
    t = text or ""
    name, run = "", []
    for w in re.findall(r"[A-Za-z'’-]+|[^A-Za-z'’\s-]+", t) + ["."]:
        if w[:1].isupper() and w not in STOP and w[:1].isalpha(): run.append(w); continue
        if run: name = " ".join(run[:3]); break
    em = re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", t); ph = re.search(r"\+?\d[\d \-]{8,}\d", t)
    stage = next((k for k, rx in STAGE_WORDS if re.search(rx, t, re.I)), "new")
    when = None
    low = t.lower()
    d = re.search(r"\b(today|tomorrow|" + "|".join(DAYS) + r")\b", low)
    if d and stage in ("booked", "new", "qualified"):
        now = datetime.now(TZ); hh, mm = 10, 0
        tm = re.search(r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b", low) or re.search(r"\bat\s+(\d{1,2})(?::(\d{2}))?\b()", low)
        if tm:
            hh = int(tm.group(1)) % 24; mm = int(tm.group(2) or 0)
            if tm.group(3) == "pm" and hh < 12: hh += 12
        if d.group(1) == "today": day = now
        elif d.group(1) == "tomorrow": day = now + timedelta(days=1)
        else:
            k = DAYS.index(d.group(1)); day = now + timedelta(days=(k - now.weekday()) % 7 or 7)
        when = day.replace(hour=hh, minute=mm, second=0, microsecond=0)
        if stage == "new": stage = "booked"
    note = re.split(r"(?:,(?!\d{3}(?!\d))|[;:])\s*|\s+-\s+", t, maxsplit=1)
    note = note[1].strip() if len(note) > 1 else ""
    return {"name": name, "email": em.group(0) if em else "", "phone": ph.group(0).strip() if ph else "", "stage": stage, "when": when, "note": note[:400]}

def crm_write(user, name, stage="new", note="", when=None, email="", phone="", source="chat", by=None):
    """One pipeline write. Mock (DEMO) applies straight away inside the app; live GHL is proposed to the approval queue, never written directly."""
    from .adapters import ghl
    a = ghl.adapter()
    first, _, last = (name or "").partition(" ")
    stage_id = f"stg_{stage}"; names = {s["id"]: s["name"] for s in ghl.PIPE["stages"]}
    if a.mode != "mock":
        qid = ghl.propose("create_contact", {"first": first, "last": last, "email": email, "phone": phone}, by or user["username"], why=f"From chat: {note}"[:300])["queue_id"]
        return {"mode": "live", "queued": True, "queue_id": qid, "name": name, "stage": names.get(stage_id, stage)}
    found = next((c for c in a.contacts(name, 5) if f"{c['firstName']} {c['lastName']}".strip().lower() == name.lower()), None)
    real_local = getattr(a, "real", False)
    cid = found["id"] if found else a.create_contact(first, last, email, phone, ["added in chat"] if real_local else ["DEMO", "added in chat"])["id"]
    opp = db.q("SELECT id FROM ghl_opps WHERE contact_id=? ORDER BY updated DESC LIMIT 1", (cid,), one=True)
    appt = None
    if when is not None:
        end = when + timedelta(minutes=30)
        appt = a.book(ghl.CAL["id"], cid, when.isoformat(), end.isoformat(), f"Strategy call: {name}" + ("" if real_local else " (DEMO)"))
    if opp: a.move_stage(opp["id"], stage_id)
    if note: a.add_note(cid, note)
    try: db.audit(by or user["username"], "crm_chat_write", cid, f"{stage} ({'local' if real_local else 'mock'})")
    except Exception: pass
    return {"mode": "local" if real_local else "mock", "queued": False, "contact_id": cid, "existing": bool(found), "name": name, "stage": names.get(stage_id, stage),
            "when": when.strftime("%a %d %b, %H:%M") if when else None, "appt": (appt or {}).get("id"), "note": note}

def t_crm(turn, sid, c, user):
    if user.get("role") not in ("owner", "coach", "setter", "closer"):
        turn.step(sid, label="CRM is for the team", status="blocked"); turn.say("The pipeline is only open to the owner and the sales team, so I can't change it from this account.")
        return {"tool": "crm", "final": True}
    p = parse_crm(turn.user_text)
    if not WRITE.search(turn.user_text or "") or (turn.user_text or "").strip().endswith("?") and not CRM.search(turn.user_text or ""):
        if "ghl_pipeline" in agent.TOOLS:              # a question about the pipeline/members: show it, never write a contact
            return agent.TOOLS["ghl_pipeline"](turn, sid, c, user)
        p["name"] = ""
    if not p["name"]:
        turn.question("Who should I add? Give me their name, and the stage if you know it (new, booked, showed, won).", ["Add a new lead", "Show my pipeline"])
        return {"tool": "crm", "needs": "name", "final": True}
    turn.step(sid, label=f"Writing {p['name']} into your pipeline", status="running")
    r = crm_write(user, p["name"], p["stage"], p["note"], p["when"], p["email"], p["phone"])
    if r["queued"]:
        turn.step(sid, label="Proposed to your CRM: waiting for approval", status="done")
        turn.emit({"t": "card", "kind": "crm", **r, "label": "Your live CRM: nothing is written until you approve it in the queue."})
        turn.say(f"{p['name']} is ready to go into your CRM as **{r['stage']}**. It's in your approval queue; nothing changes in your CRM until you approve it.")
        return {"tool": "crm", "final": True}
    local = r["mode"] == "local"
    where = "your local pipeline in this app" if local else "the DEMO pipeline"
    turn.step(sid, label=f"{p['name']}: {r['stage']}" + (f", call {r['when']}" if r.get("when") else ""), status="done",
              detail="Local pipeline inside the app (no CRM connected)" if local else "DEMO pipeline inside the app")
    turn.emit({"t": "card", "kind": "crm", **r, "label": (f"Local pipeline inside {_brand()} (your real lead, stored here). No CRM is connected, so nothing outside the app changed."
                                                          if local else "DEMO pipeline (in-app practice CRM). Nothing outside the app changed."),
               "switch_on": "To write to your real CRM: connect it in Connections and switch on live CRM writes in Settings. Every live change then waits for your approval."})
    turn.say(f"Done. **{p['name']}** is {'updated' if r['existing'] else 'added'} in {where} as **{r['stage']}**"
             + (f", with a 30-minute strategy call on {r['when']} (UK time) on the {'local' if local else 'practice'} calendar" if r.get("when") else "")
             + (". I saved your note on the contact." if r.get("note") else ".")
             + (" No CRM is connected yet, so it's stored in the app only; nothing outside the app changed and no invite was sent." if local
                else " This is the app's practice CRM. Your real CRM isn't connected, so nothing outside the app changed and no invite was sent."))
    turn.emit({"t": "suggest", "items": ["Show my pipeline", f"Write a confirmation message for {p['name'].split()[0]}", "Write the call prep for this lead"]})
    return {"tool": "crm", "final": True}

# ---------------- report now ----------------
CLIENT_REPORT = re.compile(r"\b(?:client|customer)(?:'s)?\s+(?:performance\s+|weekly\s+|monthly\s+|results\s+|progress\s+)?(?:report|recap)\b"
                           r"|\b(?:report|recap)\b[^.?!\n]{0,80}\bfor\s+(?:my\s+|our\s+)?(?:new\s+)?client\b", re.I)
_CLIENT_NAME = re.compile(r"\bfor\s+(?:my\s+|our\s+)?(?:new\s+)?client[,:]?\s+((?:[A-Z0-9][\w&'\u2019.-]*)(?:\s+(?:[A-Z0-9][\w&'\u2019.-]*|&|of|the)){0,4})")
_METRIC_WORDS = (("Meta Ads CPL", r"\bcpl\b|cost\s+per\s+lead"), ("ad spend", r"\bad\s*spend\b"), ("ROAS", r"\broas\b"), ("booked calls", r"\bbooked\s+calls?\b|\bcalls?\s+booked\b"),
                 ("call show rate", r"\bshow(?:[- ]?up)?\s+rate\b"), ("close rate", r"\bclos(?:e|ing)\s+rate\b"), ("leads", r"\bleads\b"),
                 ("cash collected", r"\bcash(?:\s+collected)?\b|\brevenue\b"))

def report_client(user, text):
    """-> (client row or None, name) when the report is about one of the member's clients, else (None, '')."""
    t = text or ""
    try:
        from . import client_memory as CM
        hit = CM.match_in_text(user, t)
        if hit: return hit, hit["name"]
        cid = member_context.FOR_CLIENT.get()
        if cid:
            c = CM.get(user, str(cid))
            if c and c.get("name"): return {"id": c["id"], "name": c["name"]}, c["name"]
    except Exception: pass
    m = _CLIENT_NAME.search(t)
    return None, (m.group(1).strip(" .,'") if m else "")

def client_records(user, client, name, days=7):
    """What is on file for ONE client: finished pieces tagged to them in the window, and drafts for them still waiting for approval.
    Workspace totals are never used here."""
    import json as _j, time as _t
    since = _t.time() - days * 86400; built, waiting = [], []
    if client:
        try:
            from . import mbang
            built = [d for d in mbang.deliverables(user.get("username"), None, 200, for_client=client["id"]) if (d.get("created") or 0) >= since]
        except Exception: built = []
    try:
        for r in db.q("SELECT id, meta FROM queue WHERE status='pending'"):
            try: m = _j.loads(r["meta"] or "{}")
            except Exception: continue
            if not isinstance(m, dict): continue
            if (client and str(m.get("client_id") or "") == str(client["id"])) or (name and str(m.get("client") or "").strip().lower() == name.lower()): waiting.append(r["id"])
    except Exception: pass
    return {"built": built, "waiting": waiting}

def _typed_figures(text):
    """Metric figures the member typed in this message ("CPL $22", "show rate 61%")."""
    return re.findall(r"(?:[$\u00a3\u20ac]\s?\d[\d,.]*[kKmM]?|\b\d[\d,.]*\s?%|\b\d[\d,.]*\s?x\b)", text or "")

def _client_report(turn, sid, user, client, name):
    """A3: a report about one named client. With none of that client's numbers typed in, the answer is exactly what is on file for
    them. No model writes it, so no goal, total or 'cleared' draft can be invented."""
    turn.step(sid, label=f"Checking what is on file for {name}", status="running")
    rec = client_records(user, client, name)
    asked = [lab for lab, rx in _METRIC_WORDS if re.search(rx, turn.user_text or "", re.I)] or ["Meta Ads CPL", "call show rate", "close rate", "cash collected"]
    nb, nw = len(rec["built"]), len(rec["waiting"])
    turn.step(sid, label=f"{name}: {nb} finished piece{'' if nb == 1 else 's'} this week, {nw} draft{'' if nw == 1 else 's'} waiting", status="done")
    lines = []
    if not client:
        lines.append(f"I don't have any connected data or logged work for **{name}** yet, so there is no performance report to build. {name} isn't set up as a client in this workspace.")
    elif not nb and not nw:
        lines.append(f"I don't have any connected data or logged work for **{name}** this week, so there is no performance report to build. Nothing has been built for them or queued for them in the last 7 days.")
    else:
        lines.append(f"Here is everything on file for **{name}** in the last 7 days. It only counts work tagged to {name}, not the rest of your workspace.")
        if nb: lines.append(f"- Finished pieces built for {name}: {nb}" + (" (" + "; ".join(str(d.get('title') or 'Untitled')[:70] for d in rec["built"][:5]) + ")" if rec["built"] else ""))
        else: lines.append(f"- Finished pieces built for {name}: none this week")
        lines.append(f"- Drafts for {name} waiting for your approval: {nw}" + (". They are still waiting; nothing has been approved or sent." if nw else ""))
    lines.append("Not on file for " + name + ": " + ", ".join(asked) + ". No ad account or CRM is connected for them and no results have been logged, so I won't estimate these.")
    lines.append(f"To get the real report, paste this week's numbers for {name} here and I'll build it from exactly those"
                 + ("" if client else f", or add {name} as a client so their work is tracked") + ".")
    turn.say("\n\n".join(p for p in (lines[0], "\n".join(lines[1:-2]), lines[-2], lines[-1]) if p))
    turn.emit({"t": "suggest", "items": ([] if client else [f"Add {name} as a client"]) + ["Connect my ad account", "Show my approval queue"]})
    return {"tool": "report_now", "final": True, "client": name, "client_records": {"built": nb, "waiting": nw}, "credits": 0}

def t_report_now(turn, sid, c, user):
    from . import agent_plus
    _client, _cname = report_client(user, turn.user_text)
    if _cname and len(_typed_figures(turn.user_text)) < 2: return _client_report(turn, sid, user, _client, _cname)
    turn.step(sid, label="Pulling this week's numbers from the app", status="running")
    if _cname:   # the member typed this client's numbers: the report is built from those and that client's own records, never workspace totals
        _rec = client_records(user, _client, _cname)
        facts = (f"This report is for the client {_cname} ONLY. On file for {_cname} in the last 7 days: {len(_rec['built'])} finished pieces built for them, "
                 f"{len(_rec['waiting'])} drafts for them still waiting for approval (not approved, not sent, not cleared). Use the figures the owner typed below and nothing else. "
                 f"Do not use workspace totals. Do not state a goal, target or revenue aim for {_cname} unless the owner typed it; the owner's own goals are not the client's.")
        turn.step(sid, label="Numbers pulled", status="done", detail=facts[:200])
        req = ("Client performance report. Use ONLY the numbers below, and list every business number you don't have as a blank to fill, never invent one. "
               + facts + "\n\nThe owner asked: " + turn.user_text)
        r = agent.t_build(turn, f"{sid}b", {"skill": "report", "request": req}, user)
        turn.say(f"Here's the report for {_cname}, built from the numbers you gave me. Anything you didn't give me is a blank to fill rather than a guess.")
        return {**r, "tool": "report_now", "final": True}
    n = agent_plus.numbers(user)
    facts = (f"Real in-app numbers for the last 7 days: {n['chats']} working chats, {n['built']} finished pieces built, {n['creatives']} ad creatives made, "
             f"{n['answered']} coaching answers given, {n['pending']} drafts still waiting in the approval queue (waiting means not approved, not sent and not cleared)."
             + (f" 90-day plan: week {n['week']}, constraint {n['constraint']}, this week's target {n['kpi']['target']} {n['kpi']['kpi']}." if n.get("kpi") else " No 90-day plan set yet.")
             + (" This is a DEMO workspace." if n.get("demo") else ""))
    turn.step(sid, label="Numbers pulled", status="done", detail=facts[:200])
    req = ("Weekly performance report. Use ONLY these real numbers, and list every business number you don't have (leads, calls, show rate, close rate, cash) "
           "as a blank to fill, never invent one. " + facts + "\n\nThe owner asked: " + turn.user_text)
    r = agent.t_build(turn, f"{sid}b", {"skill": "report", "request": req}, user)
    turn.say("Here's your report for this week, built from the real numbers in the app. Anything I can't see (ad spend, calls, cash) is a blank to fill rather than a guess."
             " Want it every Monday? Tap the first suggestion and it'll land here automatically.")
    turn.emit({"t": "suggest", "items": ["Every Monday at 9am give me my weekly report", "Build my 90-day scaling plan", "Find my bottleneck"]})
    return {**r, "tool": "report_now", "final": True}

# ---------------- video review (Loom / YouTube / Vimeo / mp4) ----------------
def ytdlp_path():
    """G15: the video downloader from OPERATOR_YTDLP or PATH (never a dev-box path). None until it is installed on the server
    (Junior decision: approve yt-dlp for public Loom/Vimeo links, or uploads only)."""
    from . import video_links   # JI-07 (NJ-17): only when OPERATOR_YTDLP is set; PATH is never searched otherwise
    return video_links.exe()

def video_link_ready():
    """True only when a video link can really be opened here: the downloader and ffmpeg are both on the server."""
    import shutil
    return bool(ytdlp_path() and shutil.which("ffmpeg"))

class VideoLinkOff(ValueError):
    """No video downloader on this server: the honest answer is 'upload the file', never a broken link review."""

def _video_url_ok(url, resolve=True):
    """launch48 security: the link may come from the planner (prompt-injectable), so it must be a plain public http(s) video link:
    never an option for yt-dlp ('--exec=...'), never a file:/internal/loopback/metadata address (SSRF to this box's own app ports)."""
    from . import browse
    u = str(url or "").strip()
    if not re.fullmatch(r"https?://[^\s\x00-\x1f]{4,2000}", u) or not VIDEO_URL.fullmatch(u):
        raise ValueError("That doesn't look like a public video link. Share a Loom, YouTube, Vimeo or direct .mp4 link, or upload the file here.")
    try:
        if resolve: browse.check(u)
        else:
            from . import workspace
            workspace.check_url(u, resolve=False)   # scheme, port, credentials, raw IPs and internal names: no DNS lookup
    except ValueError:
        raise ValueError("I can only open public video links (not internal or private addresses). Share a public link, or upload the file here.")
    return u

class LinkUnreadable(ValueError):
    """The recording link is private / has no transcript yet: str(e) is the one honest message (make it shareable, paste the transcript)."""

def _published_transcript(url):
    """t865u: Fathom, Loom and YouTube publish the words of a shared recording, so read those first (free: no downloader, no speech-to-text)."""
    from . import link_reader as LR
    if LR.kind_of(url) not in ("fathom", "loom", "youtube"): return None
    try: got = LR.read(url)
    except LR.LinkError as e:
        if e.reason in ("fathom_private", "fathom_not_share_link", "loom_private", "fathom_no_transcript", "blocked_address"): raise LinkUnreadable(e.msg) from None
        return None   # no captions / blocked: the downloader path (when it is on) can still transcribe the audio
    text = LR.transcript_text(got)
    return {"text": text, "duration": float(got.get("duration_s") or (got.get("segments") or [{}])[-1].get("t") or 0), "source": got.get("source"),
            "segments": got.get("segments") or [], "title": got.get("title") or ""} if text.strip() else None

def fetch_transcript(url, max_secs=600):
    from . import voice
    pub = _published_transcript(str(url or "").strip())
    if pub: return pub
    url = _video_url_ok(url, resolve=False)
    from . import video_links   # JI-07: one gate (env on, Loom / Vimeo only, consent, audio only, temp files removed)
    if not video_link_ready(): raise VideoLinkOff(video_links.OFF_MSG)
    # The switched-off message and the one-time consent ask need no network, so they come before the DNS lookup: with the name
    # service down the member was told "I couldn't open this" instead of being asked for consent (Linux review of b789e869, item 5).
    if video_links.allowed(url) and not video_links.consent(): raise video_links.NeedsConsent(video_links.CONSENT_MSG)
    url = _video_url_ok(url)   # public-address check (SSRF), always before anything is downloaded
    raw = video_links.download_audio(url, max_secs=max_secs)
    with tempfile.TemporaryDirectory() as d:
        src = Path(d) / "a.src"; src.write_bytes(raw)
        out = Path(d) / "a.mp3"
        subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-i", str(src), "-vn", "-ac", "1", "-ar", "16000", "-b:a", "48k", "-t", str(max_secs), str(out)], check=True, timeout=180)
        return voice.stt(out.read_bytes(), "audio/mpeg")

def t_video_review(turn, sid, c, user):
    from . import voice
    url = str(c.get("url") or (VIDEO_URL.search(turn.user_text) or [""])[0])
    turn.step(sid, label="Pulling the audio from the video", status="running", detail=url[:120])
    try:   # JI-07: the one-time consent can come in the same message ("I own this video or have permission to use it")
        from . import video_links as _vl
        _vl.record_consent_from(turn.user_text, (user or {}).get("username", "member") if isinstance(user, dict) else user)
    except Exception: pass
    try: tr = fetch_transcript(url)
    except (ValueError, subprocess.SubprocessError, OSError) as e:
        from . import review_input as _ri, fallback as _fb
        _fb.void_charge()   # retest 29b01706 #4: a video that couldn't be opened is never scored or charged
        turn.step(sid, label="Couldn't open the video", status="blocked", detail=str(e)[:160])
        from . import video_links as _vl
        turn.say(_ri.UPLOAD_MSG if isinstance(e, VideoLinkOff) else str(e) if isinstance(e, (_vl.NeedsConsent, LinkUnreadable)) else _ri.VIDEO_MSG)   # G15: no downloader here -> upload the file instead
        if re.search(r"\b(?:funnel|page|site|landing|vsl|webinar|ad)\b", re.sub(agent.URL, " ", turn.user_text or ""), re.I):   # fix5: never a dead end
            turn.emit({"t": "suggest", "items": ["Review my funnel", "Here's the script: ", "Build me a VSL funnel"]})
        return {"tool": "video_review", "blocked": "link", "unfetchable": True, "credits": 0, "final": True}
    except voice.VoiceError as e:
        from . import review_input as _ri, fallback as _fb
        _fb.void_charge()
        turn.step(sid, label="Transcription is off", status="blocked", detail=str(e)[:160])
        turn.say(_ri.VIDEO_MSG)
        return {"tool": "video_review", "blocked": "stt", "unfetchable": True, "credits": 0, "final": True}
    words = len((tr.get("text") or "").split())
    turn.step(sid, label=f"Transcribed {round(float(tr.get('duration') or 0))} s of video ({words} words)", status="done")
    if words < 15:
        from . import fallback as _fb
        _fb.void_charge()
        turn.say("The video has almost no speech in it, so there's no script to review. Nothing was scored and no credits were used. Paste the script and I'll review it.")
        return {"tool": "video_review", "credits": 0, "final": True}
    turn.emit({"t": "card", "kind": "transcript", "title": "Video transcript", "url": url, "text": tr["text"][:6000], "duration": tr.get("duration")})
    ask = re.sub(agent.URL, "", turn.user_text).strip()
    kind = "vsl" if re.search(r"\bvsl|sales video|sales letter\b", ask, re.I) else "webinar" if re.search(r"webinar", ask, re.I) else "ad" if re.search(r"\bad\b", ask, re.I) else "vsl"
    orig = turn.user_text
    turn.user_text = f"[Transcript of the video you linked]\n{tr['text']}"   # c87 AJ-7: no URL here, or review_work fetches + transcribes it again
    try: r = agent.TOOLS["review_work"](turn, f"{sid}r", {"kind": kind}, user)
    finally: turn.user_text = orig
    return {**(r or {}), "tool": "video_review"}

# ---------------- planner ----------------
def _profile(user):
    try:
        return member_context.profile(user["username"]) or {}
    except Exception: return {}

def horizon(text):
    """fix5: '20 clients in 90 days' is a 90-day goal, not 'this month'. -> (calendar days, label)."""
    t = text or ""
    m = re.search(r"\b(?:in|within|over|next|by the end of|in the next)\s+(?:the\s+)?(?:next\s+)?(\d{1,3}|one|two|three|six|twelve)\s*(days?|weeks?|months?)\b|\b(\d{1,3})[- ]day\b", t, re.I)
    if m:
        if m.group(3): n, u = int(m.group(3)), "day"
        else:
            w = {"one": 1, "two": 2, "three": 3, "six": 6, "twelve": 12}; n = int(m.group(1)) if m.group(1).isdigit() else w[m.group(1).lower()]; u = m.group(2).lower().rstrip("s")
        days = n * {"day": 1, "week": 7, "month": 30}[u]
        if 7 <= days <= 400: return days, (f"in {n} {u}{'s' if n != 1 else ''}")
    if re.search(r"\bthis quarter\b|\bnext quarter\b", t, re.I): return 90, "this quarter"
    return 30, "this month"

def _wd(days): return max(5, round(days * 22 / 30))

def _maths(n, close=25.0, show=70.0, reply=10.0, days=30):
    calls = math.ceil(n / (close / 100)); booked = math.ceil(calls / (show / 100)); convos = math.ceil(booked / (reply / 100))
    return {"clients": n, "close": close, "show": show, "reply": reply, "calls": calls, "booked": booked, "convos": convos, "per_day": math.ceil(convos / _wd(days)), "days": days}

def _maths_calls(n, close=25.0, show=70.0, reply=10.0, days=30):
    """Goal stated as booked calls ("book 10 sales calls"): work forward from the calls, not backwards from clients."""
    held = math.ceil(n * show / 100); convos = math.ceil(n / (reply / 100))
    return {"mode": "calls", "booked": n, "calls": held, "clients": max(0, round(held * close / 100)), "close": close, "show": show, "reply": reply,
            "convos": convos, "per_day": math.ceil(convos / _wd(days)), "days": days}

R_CALLS_GOAL = re.compile(r"\b(\d{1,4})\s+(?:more\s+|new\s+|booked\s+|qualified\s+)?(?:sales\s+|strategy\s+|discovery\s+|intro\s+|booked\s+)?(?:calls?|appointments?|meetings?)\b", re.I)

def build_plan(text, user):
    mc = R_CALLS_GOAL.search(text)
    m = None if mc else re.search(r"\b(\d{1,4})\s+(?:new\s+|more\s+|paying\s+|high[- ]ticket\s+)?(?:clients?|customers?|students?|members?|sales(?!\s+calls?)|deals)\b", text, re.I)
    # t214 round 4: "I'm at 3 clients a month, get me to 10" is a target of 10, not 3 (the first number is where they are now)
    mt = None if mc else re.search(r"\b(?:to|reach|hit|get to|grow to|scale to|up to)\s+(\d{1,4})\b(?!\s*(?:%|days?|weeks?|months?|years?|calls?|k\b))", text, re.I)
    if mt and (not m or int(mt.group(1)) > int(m.group(1))): m = mt
    prof = _profile(user)
    try:   # the member's own offer / audience from Get started and chat memory when the worker profile is empty
        from .roles import core as _c; f = _c.facts(user["username"])
        prof = {**{"niche": None if f["niche"] == "business owners" else f["niche"], "offer": None if f["offer"] == "your programme" else f["offer"]}, **{k: v for k, v in prof.items() if v}}
    except Exception: pass
    niche = str(prof.get("niche") or "my niche"); offer = str(prof.get("offer") or "my offer")
    days, when = horizon(text)
    if mc:
        n = max(1, min(500, int(mc.group(1)))); mx = _maths_calls(n, days=days)
        steps = [
            {"key": "maths", "label": f"Do the maths for {n} booked calls", "tool": "maths"},
            {"key": "page", "label": "Build the booking page", "tool": "build", "skill": "copy", "request": f"Landing page for a free strategy call for {offer} aimed at {niche}. Goal: book {n} calls {when}."},
            {"key": "outreach", "label": "Draft the DMs and follow-ups", "tool": "build", "skill": "outreach", "request": f"Cold DM and follow-up sequence to book strategy calls for {offer}, aimed at {niche}. Target {mx['per_day']} conversations a day. {text}"},
            {"key": "ads", "label": "Write the ads", "tool": "build", "skill": "ads", "request": f"Ads that book strategy calls for {offer}, aimed at {niche}."},
            {"key": "image", "label": "Make the ad image", "tool": "creative", "kind": "image", "prompt": f"Ad image that books strategy calls for {offer}, aimed at {niche}"},
            {"key": "leads", "label": "Pull a lead list", "tool": "find_leads", "query": niche},
            {"key": "crm", "label": "Load the top leads into the pipeline", "tool": "crm_load"},
            {"key": "sched", "label": "Set the daily and weekly rhythm", "tool": "schedules",
             "items": [("weekdays", 0, 9, 0, "reminder", f"Reminder: {mx['per_day']} outreach conversations today", f"{mx['per_day']} outreach conversations today: send the approved DMs and follow up yesterday's replies"),
                       ("weekly", 0, 9, 0, "numbers", "Numbers summary", "My numbers summary")]},
            {"key": "approve", "label": "Hand you what needs your OK", "tool": "approvals"}]
        return {"goal": f"{n} booked sales calls {when}", "kind": "clients", "maths": mx, "steps": steps}
    if m:
        n = max(1, min(500, int(m.group(1)))); mx = _maths(n, days=days)
        steps = [
            {"key": "maths", "label": f"Do the maths for {n} clients", "tool": "maths"},
            {"key": "offer", "label": "Tighten the offer", "tool": "build", "skill": "offer", "request": f"Sharpen the offer so it converts on calls. Goal: {n} new clients {when}. {text}"},
            {"key": "page", "label": "Build the booking page", "tool": "build", "skill": "copy", "request": f"Landing page for a free strategy call for {offer} aimed at {niche}. Goal: book {mx['booked']} calls {when}."},
            {"key": "outreach", "label": "Draft the DMs and follow-ups", "tool": "build", "skill": "outreach", "request": f"Cold DM and follow-up sequence to book strategy calls for {offer}, aimed at {niche}. Target {mx['per_day']} conversations a day."},
            {"key": "ads", "label": "Write the ads", "tool": "build", "skill": "ads", "request": f"Ads that book strategy calls for {offer}, aimed at {niche}."},
            {"key": "image", "label": "Make the ad image", "tool": "creative", "kind": "image", "prompt": f"Ad image that books strategy calls for {offer}, aimed at {niche}"},
            {"key": "leads", "label": "Pull a lead list", "tool": "find_leads", "query": niche},
            {"key": "crm", "label": "Load the top leads into the pipeline", "tool": "crm_load"},
            {"key": "sched", "label": "Set the daily and weekly rhythm", "tool": "schedules",
             "items": [("weekdays", 0, 9, 0, "reminder", f"Reminder: {mx['per_day']} outreach conversations today", f"{mx['per_day']} outreach conversations today: send the approved DMs and follow up yesterday's replies"),
                       ("weekly", 0, 9, 0, "numbers", "Numbers summary", "My numbers summary")]},
            {"key": "approve", "label": "Hand you what needs your OK", "tool": "approvals"}]
        return {"goal": f"{n} new clients {when}", "kind": "clients", "maths": mx, "steps": steps}
    steps = [
        {"key": "icp", "label": "Define the ideal client", "tool": "build", "skill": "icp", "request": f"Ideal client profile. {text}"},
        {"key": "offer", "label": "Build the offer", "tool": "build", "skill": "offer", "request": f"The core offer. {text}"},
        {"key": "funnel", "label": "Build the funnel pages", "tool": "build", "skill": "funnel", "request": f"Full funnel to book strategy calls for {offer}, aimed at {niche}: opt-in, thank-you and booking pages."},
        {"key": "ads", "label": "Write the ads", "tool": "build", "skill": "ads", "request": f"Ads to fill the funnel for {offer}, aimed at {niche}."},
        {"key": "outreach", "label": "Draft the outreach", "tool": "build", "skill": "outreach", "request": f"Cold DM and email outreach to book calls for {offer}, aimed at {niche}."},
        {"key": "onboarding", "label": "Build client onboarding", "tool": "build", "skill": "onboarding", "request": f"Client onboarding checklist and welcome pack for {offer}."},
        {"key": "kpis", "label": "Set the KPI scorecard", "tool": "build", "skill": "kpis", "request": f"Weekly KPI scorecard for {offer}: leads, calls, show rate, close rate, cash, delivery. Label every rate's denominator (per lead, per booked call, per held call, per client), keep collected cash separate from contracted value, and show a missing number as 'no record', never 0."},
        {"key": "image", "label": "Make the ad image", "tool": "creative", "kind": "image", "prompt": f"Ad image for {offer}, aimed at {niche}"},
        {"key": "sched", "label": "Set the weekly rhythm", "tool": "schedules",
         "items": [("weekly", 0, 9, 0, "numbers", "Numbers summary", "My numbers summary"),
                   ("weekly", 4, 17, 0, "prompt", "Weekly accountability check-in", "Run my weekly accountability check-in: what got done, the numbers, what's stuck, and the one action for next week")]},
        {"key": "approve", "label": "Hand you what needs your OK", "tool": "approvals"}]
    return {"goal": "Set up the whole business", "kind": "business", "steps": steps}

def t_plan_goal(turn, sid, c, user):
    plan = build_plan(turn.user_text, user)
    if not getattr(turn, "confirmed", False) and getattr(turn, "tid", None):
        # C-02 / B-2: several builds in one go: quote the total first and wait for a yes (live: 90 credits charged with no quote)
        from . import automation, chat_quote
        total = chat_quote.plan_total(plan)
        if total > 0:
            automation.hold(turn.tid, {"action": "tools", "say": "", "calls": [{"tool": "plan_goal"}]}, "fast", turn.user_text, ["build"])
            names = ", ".join(s["label"].lower() for s in plan["steps"] if s.get("tool") in ("build", "creative"))
            turn.question(f"That's a {len(plan['steps'])}-step plan for {plan['goal'].lower()}: {names}. It costs up to {total:g} credits in "
                          "total, never more, and a step that doesn't finish costs nothing. Nothing has run yet. Shall I run it?", ["Run it", "Not now"])
            return {"tool": "plan_goal", "held": True, "quote": total, "final": True}
    pid = f"plan{turn.mid}"
    for s in plan["steps"]: s["status"] = "todo"; s["detail"] = ""
    L = threading.Lock()
    def card():
        with L: turn.emit({"t": "card", "kind": "plan", "id": pid, "goal": plan["goal"], "maths": plan.get("maths"),
                           "steps": [{k: s.get(k) for k in ("key", "label", "status", "detail")} for s in plan["steps"]]})
    def mark(s, status, detail=""):
        s["status"] = status; s["detail"] = detail[:160]; card()
    turn.step(sid, label=f"Plan: {len(plan['steps'])} steps for {plan['goal'].lower()}", status="running")
    turn.say(f"Here's the plan for **{plan['goal'].lower()}**. I'm running every step I can right now; each one ticks off on the card and its work lands below. "
             "Anything that would go outside the app (sending, posting, spending) waits for your OK.")
    card()
    res = {}; lock = {}
    def run(s, i):
        mark(s, "running")
        sub = f"{sid}.{i}"
        try:
            if s["tool"] == "maths":
                mx = plan["maths"]
                lbl = (f"{mx['booked']} booked calls = ~{mx['convos']} conversations ({mx['per_day']} a working day) = ~{mx['calls']} held = ~{mx['clients']} clients" if mx.get("mode") == "calls"
                       else f"{mx['clients']} clients = {mx['calls']} sales calls = {mx['booked']} booked = ~{mx['convos']} conversations ({mx['per_day']} a working day)")
                turn.step(sub, label=lbl, status="done",
                          detail=f"Planning targets: {mx['close']:g}% close, {mx['show']:g}% show-up, {mx['reply']:g}% of conversations book. Edit them with your real rates.", tool="plan_goal")
                return mark(s, "done", f"{mx['per_day']} conversations a working day")
            if s["tool"] == "build":
                r = agent.t_build(turn, sub, {"skill": s["skill"], "request": s["request"], "locked": lock}, user); res[s["key"]] = r
                if s["key"] == "offer" and r.get("ids"):
                    try: lock.update(agent._names_from(agent.mbang.deliverable(r["ids"][0]).get("markdown") or "") or {})
                    except Exception: pass
                bits = [d["title"] for d in r.get("deliverables") or []][:2]
                if r.get("site_url") or r.get("site"): bits.append("page live in preview")
                if r.get("queued"): bits.append(f"{r['queued']} draft{'s' if r['queued'] != 1 else ''} in the approval queue")
                return mark(s, "done" if r.get("deliverables") else "blocked", ", ".join(bits) or "nothing came back")
            if s["tool"] == "creative":
                turn.step(sub, label="Ad studio", tool="creative", status="running")
                r = agent.TOOLS["creative"](turn, sub, {"kind": s["kind"], "prompt": s["prompt"]}, user); res[s["key"]] = r
                return mark(s, "done" if r.get("status") in ("done", "rendering") else "blocked", "ad image made" + (" in-house" if r.get("source") == "inhouse" else ""))
            if s["tool"] == "find_leads":
                r = agent.TOOLS["find_leads"](turn, sub, {"query": s["query"]}, user); res["leads"] = r
                if "connected" in r:   # G23: live lead search (saved to Leads) or plainly not connected
                    return mark(s, "done" if r.get("count") else "blocked", r.get("message") or "lead search")
                return mark(s, "done" if r.get("count") else "blocked", f"{r.get('count', 0)} verified public prospects (never contacted)")
            if s["tool"] == "crm_load":
                if user.get("role") not in ("owner", "coach", "setter", "closer"): return mark(s, "skipped", "the pipeline is for the owner and sales team")
                lr = res.get("leads") or {}
                if "connected" in lr:   # G23: the live search already saved its finds to Leads; without it there is nothing real to load
                    return mark(s, "done" if lr.get("saved_lead_ids") else "skipped",
                                f"{len(lr.get('saved_lead_ids') or [])} saved to your Leads by the search" if lr.get("connected") else "lead search isn't connected, so nothing was loaded")
                from . import tenancy as _tn
                if _tn.is_client(): return mark(s, "skipped", "no lead search ran, so nothing was loaded")   # never the DEMO list in a member workspace
                from . import prospect_scan
                if prospect_scan.stale(): return mark(s, "skipped", "no up-to-date lead list, so nothing was loaded")
                rows, _ = prospect_scan.match(plan.get("niche_q") or _profile(user).get("niche") or turn.user_text, n=5)
                done = []
                turn.step(sub, label="Loading the top 5 into the DEMO pipeline", status="running", tool="crm")
                for r in rows[:5]:
                    nm = str(r.get("name") or r.get("handle") or "").strip()
                    if nm: done.append(crm_write(user, nm[:60], "new", f"From the lead list ({r.get('platform') or 'public'}). Not contacted yet.")["name"])
                turn.step(sub, label=f"{len(done)} leads in the DEMO pipeline as New lead", status="done", detail=", ".join(done)[:160])
                if done: turn.emit({"t": "card", "kind": "crm", "mode": "mock", "bulk": done, "stage": "New lead", "label": "DEMO pipeline (in-app practice CRM). Nobody was contacted."})
                return mark(s, "done" if done else "blocked", f"{len(done)} added as New lead" if done else "no leads to load")
            if s["tool"] == "schedules":
                from . import agent_schedules as AS
                made = []
                for freq, dow, hh, mm, kind, title, prompt in s["items"]:
                    if any(x.get("title") == title and x.get("active") for x in AS.items(user["username"])): made.append(title + " (already on)"); continue
                    x = AS.create(user, {"freq": freq, "dow": dow, "dom": 1, "hour": hh, "minute": mm, "kind": kind, "title": title, "prompt": prompt}, turn.tid)
                    turn.emit({"t": "card", "kind": "schedule", "schedule": AS.public(x)}); made.append(title)
                turn.step(sub, label=f"{len(made)} schedules on (in-app only)", status="done", tool="schedule", detail="; ".join(made)[:160])
                return mark(s, "done", "; ".join(made))
            if s["tool"] == "approvals":
                q = sum(int(r.get("queued") or 0) for r in res.values() if isinstance(r, dict))
                items = [{"what": f"{q} outreach draft{'s' if q != 1 else ''}" if q else "Outreach drafts", "state": "Ready in your approval queue",
                          "needs": "Approve each one in the queue. Sending channels are off, so approved drafts are yours to copy and send.", "href": "#/queue"},
                         {"what": "Ads and the ad image", "state": "Ready to upload",
                          "needs": "Download them and upload to your own Ads Manager. I never log in to or spend on a real ad account.", "href": None}]
                if plan["kind"] == "clients":
                    items.append({"what": "Pipeline entries", "state": "In the DEMO pipeline", "needs": "To write to your real CRM: connect it in Connections and switch on live CRM writes in Settings; each change then waits for approval.", "href": "#/crm"})
                if any((r or {}).get("site_url") or (r or {}).get("site") for r in res.values() if isinstance(r, dict)):
                    items.append({"what": "Pages", "state": "Live in preview", "needs": "Point your own domain at them when you're happy with the copy.", "href": None})
                turn.emit({"t": "card", "kind": "approvals", "items": items})
                return mark(s, "done", f"{len(items)} things waiting on you")
        except agent.Stopped: raise
        except Exception:
            traceback.print_exc(); return mark(s, "blocked", "didn't finish; ask again to rerun this step")
    steps = plan["steps"]
    first = [s for s in steps if s["key"] in ("maths", "icp", "offer")]
    mid = [s for s in steps if s["tool"] in ("build", "creative", "find_leads") and s not in first]
    last = [s for s in steps if s not in first and s not in mid]
    idx = {s["key"]: i + 1 for i, s in enumerate(steps)}
    for s in first: run(s, idx[s["key"]])
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=3) as ex:
        futs = [ex.submit(contextvars.copy_context().run, run, s, idx[s["key"]]) for s in mid]
        for f in futs: f.result()
    for s in last: run(s, idx[s["key"]])
    ok = sum(1 for s in steps if s["status"] == "done")
    turn.step(sid, label=f"Plan done: {ok} of {len(steps)} steps finished", status="done")
    built = [d for r in res.values() if isinstance(r, dict) for d in (r.get("deliverables") or [])]
    turn.say(f"Done: {ok} of {len(steps)} steps finished, {len(built)} pieces built, all below. "
             + "Nothing was sent, posted or spent. "
             + "What's waiting on you is on the last card: approve the drafts, upload the ads yourself, and switch on the connections you want me to use."
             + (("\n\nThe maths: " + (f"{plan['maths']['booked']} booked calls" + (f" in {plan['maths']['days']} days" if plan['maths'].get('days', 30) != 30 else "") + f" needs about {plan['maths']['convos']} real conversations, so about {plan['maths']['per_day']} every working day; at {plan['maths']['show']:.0f}% show-up and {plan['maths']['close']:.0f}% close that's roughly {plan['maths']['clients']} new clients. "
                   if plan["maths"].get("mode") == "calls" else f"{plan['maths']['clients']} clients" + (f" in {plan['maths']['days']} days" if plan['maths'].get('days', 30) != 30 else "") + f" needs about {plan['maths']['calls']} sales calls, so about {plan['maths']['per_day']} real conversations every working day. ")
                + "Those rates are planning targets, not promises; give me your real close and show-up rates and I'll redo it.") if plan.get("maths") else ""))
    turn.emit({"t": "suggest", "items": ["Show my approval queue", "Build my 90-day scaling plan", "Make me a video ad"]})
    return {"tool": "plan_goal", "steps": len(steps), "done": ok, "final": True}

TOOL_DOC = """- plan_goal: an open-ended GOAL, not one asset ("get me 10 clients this month", "set up my whole business", "get my first 5 students"). Builds a visible multi-step plan and runs every step. args: none
- crm: add/move/update a lead in the pipeline ("add Sarah to my pipeline as booked for Thursday", "move Tom to won"). args: none
- report_now: a one-off "give me my weekly/monthly report" built now from the real in-app numbers. args: none
- video_review: review a video from a link (Loom, YouTube, Vimeo, .mp4): transcribes it, then scores the script. args: url"""

def register():
    agent.TOOLS.update({"crm": t_crm, "report_now": t_report_now, "video_review": t_video_review, "plan_goal": t_plan_goal})
    agent.LABELS.update({"crm": "CRM", "report_now": "Weekly report", "video_review": "Video review", "plan_goal": "Planner"})

register()
