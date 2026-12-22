"""S4 (sandbox wiring run, 1 Dec 2026): chat turns answered from the connected CRM.

With GoHighLevel connected and live, "what's in my pipeline", "what free slots do I have", "book Jane for a strategy call" and
"this week's pipeline report" made ZERO GoHighLevel requests: they answered from the in-app pipeline and the Google Calendar area.
route() runs before those routes. When a CRM is connected (crm.provider()), pipeline / contacts / calendar-slot / booking asks are
read from it and the reply names the source ("From GoHighLevel (MBang AI Sandbox): ..."); a booking becomes ONE approval card
(S3 wording) and creates nothing. When no CRM is connected it returns None and the in-app routes answer as before, unless the
member named GoHighLevel, in which case it says plainly that GoHighLevel isn't connected. It never invents a slot or a deal."""
import datetime as dt, re

GHL = re.compile(r"\b(?:ghl|go\s?high\s?level|high\s?level|crm)\b", re.I)
NAMED_GHL = re.compile(r"\b(?:ghl|go\s?high\s?level|high\s?level)\b", re.I)
ASK = re.compile(r"\b(?:summary|summari[sz]e|how(?:'s| is| are| many)|show|give|what(?:'s| is| are)|what\s+\w+\s+(?:do|have)\s+i|where|status|update|overview|report|look(?:ing)?|list|which)\b", re.I)
# a booking ask names who it is for (an email, a capitalised name after with/for), or asks for the next free slot, or names the CRM;
# "schedule a post about my discovery call offer" is content work, not a booking
CONTENT = re.compile(r"\b(?:posts?|emails?|newsletters?|content|reels?|videos?|webinars?|ads?|campaigns?|sequences?|scripts?|carousels?)\b", re.I)
WHO = re.compile(r"\b(?:with|for)\s+(?:[A-Z][\w'-]+)|\b(?:book|schedule)\s+(?:[A-Z][\w'-]+)")
NOT_READ = re.compile(r"\b(?:build|make|create|write|design|template|how (?:do|should|can) i|ways? to|ideas?|add|put|move|enrol|enroll|tag|draft|follow[- ]?ups?)\b", re.I)
R_PIPE = re.compile(r"\b(?:pipeline|deals?|opportunit(?:y|ies))\b", re.I)
R_REPORT = re.compile(r"\b(?:report|this week|weekly)\b", re.I)
R_SLOTS = re.compile(r"\b(?:free (?:slots?|times?)|open (?:slots?|times?)|availability|available|when am i free|what times?)\b", re.I)
R_CAL = re.compile(r"\b(?:calendar|slots?|appointments?)\b", re.I)
R_BOOK = re.compile(r"\b(?:book|schedule|arrange|set up)\b", re.I)
R_CONTACTS = re.compile(r"\b(?:contacts?|leads?)\b", re.I)
R_NEXT = re.compile(r"\b(?:next|first|earliest|soonest)\s+(?:free|available|open)?\s*(?:slot|time|opening)\b", re.I)
R_WEEK = re.compile(r"\b(?:week|weekly|recap|summary|summari[sz]e|bullets?)\b", re.I)   # N-9: "summarise my GoHighLevel week in three bullets"
R_FOCUS = re.compile(r"\bwhich\s+(?:deal|opportunit\w*)\b[^?]{0,60}\b(?:focus|prioriti[sz]e|work on|chase|close|first)\b"
                     r"|\b(?:focus|prioriti[sz]e)\b[^?]{0,30}\b(?:on\s+)?(?:which|what|one)\s+deal\b", re.I)   # N-8
EMAIL = re.compile(r"[\w.+'-]+@[\w-]+(?:\.[\w-]+)+")
NO_SEND = "Nothing was sent or booked."


def _money(v):
    try:
        from . import office
        return office._money(v)
    except Exception: return f"{float(v):,.2f}"


def _fmt_slot(s, tz):
    from zoneinfo import ZoneInfo
    d = dt.datetime.fromisoformat(str(s["start"]).replace("Z", "+00:00")).astimezone(ZoneInfo(tz))
    return d.strftime("%a %d %b %H:%M")


def pipeline_text(p, report=False):
    """'From GoHighLevel (MBang AI Sandbox): TEST Sales Pipeline: New Lead 1, Booked 1, Won 0, Lost 0. ...' Real counts only."""
    rows = p.by_stage(); lines = []
    for name in dict.fromkeys(r["pipeline"] for r in rows):
        mine = [r for r in rows if r["pipeline"] == name]
        lines.append(f"{name}: " + ", ".join(f"{r['stage']} {r['deals']}" for r in mine))
    total = sum(r["deals"] for r in rows); value = sum(r["value"] for r in rows)
    out = f"From {p.label}: " + ("; ".join(lines) if lines else "no pipelines found") + f". {total} open deal{'s' if total != 1 else ''} worth {_money(value)}."
    if report:
        from . import crm
        s, e = crm.week_bounds(); w = p.week(s, e)
        out += (f"\n\nThis week ({s.strftime('%d %b')} to {e.strftime('%d %b')}, {p.label}): {w['appointments']} appointment{'s' if w['appointments'] != 1 else ''} booked"
                + (" (" + ", ".join(f"{k} {v}" for k, v in w["by_calendar"].items()) + ")" if w["by_calendar"] else "")
                + f", {w['showed']} showed, {w['new_contacts']} new contact{'s' if w['new_contacts'] != 1 else ''}, {w['won']} deal{'s' if w['won'] != 1 else ''} won worth {_money(w['won_value'])}.")
    return out, rows


def _not_connected(turn, what):
    turn.step("crm", label="Your CRM isn't connected", tool="crm_status", status="done")
    turn.say(f"Your CRM isn't connected and live in this workspace, so I can't read your {what} from it and I won't guess. "
             "Connect it on the Connections page, then ask again. " + NO_SEND)
    return True


def t_pipeline(turn, p, text):
    report = bool(R_REPORT.search(text))
    turn.step("crm", label=f"Reading your pipeline from {p.label}", tool="crm_pipeline", status="running")
    out, rows = pipeline_text(p, report)
    from . import turn_evidence
    turn_evidence.record("crm_pipeline", "ok" if rows else "empty", rows)
    turn.step("crm", label=f"Pipeline from {p.label}: {sum(r['deals'] for r in rows)} open deals", status="done")
    turn.emit({"t": "card", "kind": "ex_table", "area": "ghl_full", "title": f"{p.label} pipeline · open deals", "mode": "live",
               "cols": [["pipeline", "Pipeline"], ["stage", "Stage"], ["deals", "Deals"], ["value", "Value"]], "rows": rows, "note": f"Source: {p.label}"})
    turn.say(out + " Nothing was changed.")
    return True


def t_slots(turn, p, text):
    from . import booking_notify as BN
    cal = p.calendar()
    if not cal:
        turn.step("crm", label="No CRM calendar found", tool="crm_slots", status="done")
        names = ", ".join(c.get("name") or "?" for c in p.calendars())
        turn.say(f"From {p.label}: " + (f"there are several calendars ({names}). Tell me which one." if names else "there is no calendar in this location yet.") + " " + NO_SEND)
        return True
    turn.step("crm", label=f"Reading free slots on {cal['name']}", tool="crm_slots", status="running")
    slots = p.free_slots(n=12, calendar_id=cal["id"], days=7); tz = BN.tz_name()
    turn.step("crm", label=f"{len(slots)} free slots on {cal['name']}", status="done")
    if not slots:
        turn.say(f"From {p.label}, calendar {cal['name']}: no free slots in the next 7 days. " + NO_SEND); return True
    turn.emit({"t": "card", "kind": "ex_table", "area": "ghl_full", "title": f"Free slots · {cal['name']}", "mode": "live", "cols": [["when", "When"], ["tz", "Timezone"]],
               "rows": [{"when": _fmt_slot(s, tz), "tz": tz} for s in slots], "note": f"Source: {p.label}"})
    turn.say(f"From {p.label}, calendar {cal['name']} (times in {tz}): " + ", ".join(_fmt_slot(s, tz) for s in slots)
             + ". Say who to book and which slot, and I'll prepare it for your approval. " + NO_SEND)
    return True


def _who(p, text):
    em = EMAIL.findall(text)
    if em:
        c = p.find(email=em[0])
        return c, em[0]
    m = re.search(r"\b(?:book|schedule|arrange|set up)\s+(?:a\s+\w+\s+(?:call|meeting)\s+(?:with|for)\s+)?((?:[A-Z][\w'-]+)(?:\s+[A-Z][\w'-]+){0,3})", text)
    name = m.group(1).strip() if m else None
    return (p.find(name=name) if name else None), name


def t_book(turn, p, text, user):
    from . import booking_notify as BN, exec_hub as hub
    turn.step("crm", label=f"Looking up the contact and a free slot in {p.label}", tool="crm_book", status="running")
    c, asked = _who(p, text)
    if not c:
        turn.step("crm", label="No matching contact", status="done")
        turn.say(f"From {p.label}: I couldn't find " + (f"a single contact matching '{asked}'" if asked else "who this booking is for")
                 + ". Give me their email as it is in your CRM and I'll prepare the booking. " + NO_SEND)
        return True
    cal = p.calendar()
    if not cal:
        turn.step("crm", label="No calendar to book on", status="done")
        turn.say(f"From {p.label}: there is no single calendar to book on. Tell me which calendar. " + NO_SEND); return True
    slots = p.free_slots(n=12, calendar_id=cal["id"], days=14); tz = BN.tz_name(); slot = None
    try:
        from .areas import booking as _bk
        when = _bk.parse_when(text)
    except Exception: when = None
    if when is not None:
        slot = next((s for s in slots if abs(dt.datetime.fromisoformat(s["start"]).timestamp() - when.timestamp()) < 60), None)
        if not slot:
            turn.step("crm", label="That time is not free", status="done")
            turn.say(f"From {p.label}, calendar {cal['name']}: that time isn't a free slot. Free: " + (", ".join(_fmt_slot(s, tz) for s in slots[:6]) or "none in the next 14 days")
                     + f" ({tz}). " + NO_SEND)
            return True
    else: slot = slots[0] if slots else None
    if not slot:
        turn.step("crm", label="No free slot", status="done")
        turn.say(f"From {p.label}, calendar {cal['name']}: there is no free slot in the next 14 days, so I haven't prepared a booking. " + NO_SEND); return True
    m = re.search(r"\b(discovery|strategy|sales|onboarding|intro|demo|consultation)\b", text, re.I)
    title = (m.group(1).title() + (" call" if m.group(1).lower() not in ("demo", "consultation") else "")) if m else "Call"
    name = p.display(c)
    named = re.search(r"\b(?:titled|called|named)\s+[\"'“‘]([^\"'”’]{2,80})[\"'”’]", text, re.I)   # P-3: an explicit title is used as given
    payload = {"calendar_id": cal["id"], "contact_id": c["id"], "start": BN.iso(slot["start"]), "title": named.group(1).strip() if named else f"{title} with {name}"}
    a = hub.propose("ghl_full", "book", payload, user, turn.tid)
    try:
        from . import agent_exec as X
        X.action_card(turn, a, user)
    except Exception: pass
    if a["status"] != "awaiting":
        turn.step("crm", label="Booking not prepared", status="blocked")
        turn.say(((a.get("error") or {}).get("message") if isinstance(a.get("error"), dict) else None) or "I couldn't prepare that booking. " + NO_SEND); return True
    note = BN.line(a["payload"].get("notify"))
    turn.step("crm", label=f"Booking prepared for approval: {name}, {_fmt_slot(slot, tz)}", status="done")
    turn.say(f"From {p.label}: I've prepared '{title} with {name}' ({c.get('email') or 'no email on file'}) on {cal['name']} for {_fmt_slot(slot, tz)} ({tz}), the next free slot. "
             f"It's waiting for your approval and nothing is booked until you tap Approve. {note}")
    return True


def t_contacts(turn, p, text):
    turn.step("crm", label=f"Reading contacts from {p.label}", tool="crm_contacts", status="running")
    em = EMAIL.findall(text)
    if em:
        c = p.find(email=em[0]); turn.step("crm", status="done")
        turn.say(f"From {p.label}: " + (f"{p.display(c)} <{c.get('email')}>, tags: {', '.join(c.get('tags') or []) or 'none'}." if c else f"no contact with the email {em[0]}.") + " Nothing was changed.")
        return True
    rows = p.contacts(limit=500)
    from . import turn_evidence
    turn_evidence.record("crm_contacts", "ok" if rows else "empty", {"count": len(rows)})
    real = [c for c in rows if not p.is_example(c)]
    turn.step("crm", label=f"{len(rows)} contacts in {p.label}", status="done")
    turn.say(f"From {p.label}: {len(rows)} contact{'s' if len(rows) != 1 else ''}" + (f" ({len(rows) - len(real)} are the CRM's own example contacts)" if len(real) != len(rows) else "")
             + ". " + ("Most recent: " + ", ".join(p.display(c) for c in real[:5]) + ". " if real else "") + "Nothing was changed.")
    return True


def _n(k, word):
    return f"{k} {word}{'' if k == 1 else 's'}"


def t_week(turn, p, text):
    """N-9: exactly three plain bullets built from this week's GoHighLevel reads: new contacts, appointments, deals."""
    from . import crm
    s, e = crm.week_bounds()
    turn.step("crm", label=f"Reading this week from {p.label}", tool="crm_week", status="running")
    w = p.week(s, e)
    turn.step("crm", label=f"Read contacts, calendar events and deals from {p.label}", status="done")
    cal = ", ".join(f"{k} {v}" for k, v in w["by_calendar"].items() if v)
    open_rows = [r for r in w["by_stage"] if r["deals"]]
    top = max(open_rows, key=lambda r: r["deals"]) if open_rows else None
    bullets = [
        f"New contacts: {_n(w['new_contacts'], 'person')} added this week." if w["new_contacts"] != 1 else "New contacts: 1 person added this week.",
        f"Calls: {_n(w['appointments'], 'appointment')} booked" + (f" ({cal})" if cal else "") + f", {w['showed']} showed up.",
        f"Deals: {_n(w['won'], 'deal')} won worth {_money(w['won_value'])}; {_n(sum(r['deals'] for r in w['by_stage']), 'open deal')}"
        + (f", most of them at {top['stage']} ({top['deals']})." if top else "."),
    ]
    bullets[0] = bullets[0].replace("persons", "people")
    turn.say(f"Your week in {p.label} ({s.strftime('%d %b')} to {e.strftime('%d %b')}):\n\n" + "\n".join("- " + b for b in bullets) + "\n\nNothing was changed.")
    return True


def t_focus(turn, p, text):
    """N-8: one deal to focus on, with 1-3 reasons taken from recorded facts (stage, value, last change). Nothing invented."""
    turn.step("crm", label=f"Reading open deals from {p.label}", tool="crm_pipeline", status="running")
    ops = p.opportunities(status="open"); names = p.stage_names()
    order = {s["id"]: i for pl in p.pipelines() for i, s in enumerate(pl.get("stages", []))}
    live = [o for o in ops if not p.stage_is(names.get(o.get("pipelineStageId"), ""), crm_closed())]
    turn.step("crm", label=f"{len(live)} open deal{'s' if len(live) != 1 else ''} in {p.label}", status="done")
    if not live:
        turn.say(f"From {p.label}: there are no open deals right now, so there's nothing to prioritise. Nothing was changed."); return True
    best = max(live, key=lambda o: (order.get(o.get("pipelineStageId"), 0), float(o.get("monetaryValue") or 0)))
    stage = names.get(best.get("pipelineStageId"), "an open stage"); val = float(best.get("monetaryValue") or 0)
    why = []
    furthest = max(order.get(o.get("pipelineStageId"), 0) for o in live)
    if order.get(best.get("pipelineStageId"), 0) == furthest and len(live) > 1: why.append(f"it's at {stage}, the furthest along of your {len(live)} open deals")
    else: why.append(f"it's at {stage}")
    if val > 0:
        top_val = max(float(o.get("monetaryValue") or 0) for o in live)
        why.append(f"it's worth {_money(val)}" + (" (your largest open deal)" if val == top_val and len(live) > 1 else ""))
    if best.get("lastChange"):
        try:
            from .adapters.ghl import _ts
            days = int((dt.datetime.now(dt.timezone.utc).timestamp() - _ts(best["lastChange"])) // 86400)
            why.append("it moved today" if days <= 0 else f"it last moved {days} day{'s' if days != 1 else ''} ago")
        except Exception: pass
    name = best.get("name") or GHLName(best)
    turn.say(f"From {p.label}: focus on **{name}**. Why: " + "; ".join(why[:3]) + ". Nothing was changed.")
    return True


def crm_closed():
    from . import crm
    return crm.CLOSED_WORDS


def GHLName(o):
    c = o.get("contact") or {}
    return " ".join(x for x in (c.get("firstName"), c.get("lastName")) if x).strip() or c.get("name") or "this deal"


def route(turn, text, user, tid=None):
    """True when the turn was answered from the connected CRM; None when it isn't a CRM read (the in-app routes take it)."""
    t = (text or "").strip()
    if not t or len(t) > 400: return None
    from . import auth
    if not auth.allowed(user, "office"): return None   # the workspace's CRM is for its owner / coach, never a student login
    named = bool(NAMED_GHL.search(t)); about_crm = named or bool(GHL.search(t))
    is_book = (bool(R_BOOK.search(t)) and bool(R_CAL.search(t) or re.search(r"\b(?:call|meeting|demo|consult)", t, re.I)) and not CONTENT.search(t)
               and bool(named or EMAIL.search(t) or R_NEXT.search(t) or WHO.search(t)))
    is_slots = bool(R_SLOTS.search(t)) and (bool(R_CAL.search(t)) or named) and not is_book
    is_pipe = bool(R_PIPE.search(t)) and bool(ASK.search(t)) and not NOT_READ.search(t)
    is_contacts = about_crm and bool(R_CONTACTS.search(t)) and bool(ASK.search(t)) and not NOT_READ.search(t) and not is_pipe
    is_focus = bool(R_FOCUS.search(t)) and not is_book
    is_week = about_crm and bool(R_WEEK.search(t)) and bool(ASK.search(t) or re.search(r"\bbullets?\b", t, re.I)) and not is_book and not is_slots and not is_focus and not R_PIPE.search(t) \
        and not re.search(r"\b(?:build|make|create|design|template|draft|post|email)\b", t, re.I)
    if is_week: is_pipe = is_contacts = False
    if not (is_book or is_slots or is_pipe or is_contacts or is_week or is_focus): return None
    from . import crm
    p = crm.provider()
    if p is None:
        if not named: return None   # no CRM connected and none named: the in-app pipeline / calendar area answers, as before
        if is_focus and not named: return None
        return _not_connected(turn, "bookings" if is_book else ("calendar" if is_slots else ("pipeline" if (is_pipe or is_focus) else ("week" if is_week else "contacts"))))
    if is_book and not named and p.calendar() is None: return None   # no single CRM calendar and the CRM was not named: the in-app calendar area takes it
    try:
        if is_week: return t_week(turn, p, t)
        if is_focus: return t_focus(turn, p, t)
        if is_book: return t_book(turn, p, t, user)
        if is_slots: return t_slots(turn, p, t)
        if is_pipe: return t_pipeline(turn, p, t)
        return t_contacts(turn, p, t)
    except Exception as e:
        try:
            from . import provider_errors
            msg = provider_errors.plain(e, "your CRM")
        except Exception: msg = "Your CRM didn't answer, so I have nothing to show from it."
        turn.step("crm", label="CRM read failed", status="blocked")
        turn.say(f"{msg} {NO_SEND}")
        return True
