"""OAB-57 P1 (t932u): webinar attendee tracking, leaver and no-show triage, rebook drafts, through chat.

Reads the two webinar systems that already record people:
  webinar_system.py  the light / evergreen webinar: people.json per event (registered, attended, watch_s, last_seen, bought, opted_out)
  webinarrun.py      the hosted done-for-you webinar: web_regs rows (attended, live_s, last_seen, consent, applied/booked)

What it adds:
  * report(user)          every webinar with registered / attended / show rate / no-shows / left early / still-live leavers, per person.
  * triage(...)           for each real no-show or leaver: ONE rebook (or rejoin, while the webinar is still live) draft, held in the approval
                          queue. Idempotent per person, event and kind (webinar_system.claim_task). Buyers and opted-out people are skipped.
                          A live leaver also gets a "call them back now" task for the member: the app does not place phone calls yet
                          (OAB-57 P3), so the task is for a human, with a calling-hours check on the registrant's (or event's) time zone.
  * leaver_tick(now)      scheduler tick: while a light webinar is live and has auto_rejoin on, queues the rejoin draft + call-back task once
                          per person who left (no ping for LEFT_AFTER_S).
  * chat_turn(...)        "how many registered / attended", "who left my webinar", "triage / follow up / rebook my no-shows".

Nothing here sends, calls, texts or books. DEMO registrants are reported and get a practice draft shown in chat, never queued."""
from __future__ import annotations

import datetime as dt
import re
import time
from zoneinfo import ZoneInfo

LEFT_AFTER_S = 75            # no room ping (the room pings every 15 s while playing) for this long while live = they left
LEFT_EARLY_SHARE = 0.5       # after the end: attended for less than half the run time = left early
CALL_HOURS = (8, 21)         # local hours a call-back may be made (TCPA 8am-9pm; used for the UK too as a conservative default)

STATS_Q = re.compile(
    r"\b(?:how\s+many|who|which\s+people|show\s+me|list|track|tracking|report|numbers?|stats?|statistics|attendance|show[- ]?rate)\b"
    r"[^.?!\n]{0,60}\b(?:regist\w*|sign(?:ed)?[- ]?ups?|signed\s+up|attend\w*|showed\s+up|turned\s+up|show[- ]?rate|no[- ]?shows?|left|leavers?|webinar)\b", re.I)
TRIAGE_Q = re.compile(
    r"\b(?:triage|follow[- ]?up|chase|rebook|re-book|re-?engage|call\s+back|win\s+back|draft\w*|handle|sort\s+out)\b[^.?!\n]{0,60}"
    r"\b(?:no[- ]?shows?|missed\s+(?:it|the\s+webinar)|didn'?t\s+(?:show|attend|turn\s+up)|left\s+(?:early|the\s+webinar)|leavers?|who\s+left)\b"
    r"|\b(?:no[- ]?shows?|leavers?)\b[^.?!\n]{0,40}\b(?:triage|follow[- ]?up|rebook|re-book|chase|call\s+back)\b", re.I)
WEBINARISH = re.compile(r"\b(?:webinar|workshop|training|masterclass|no[- ]?shows?|registrants?|attendees?|leavers?|show[- ]?rate)\b", re.I)
BUILDISH = re.compile(r"\b(?:build|create|make|plan|write|set\s?up|run\s+a|host|launch|schedule)\b[^.?!\n]{0,30}\bwebinar\b", re.I)
NAMED = re.compile(r"\b(?:called|named|for)\s+((?:DEMO\s+)?[A-Z][\w'’-]+(?:\s+[A-Z][\w'’-]+){0,2})")


def wants_stats(text):
    from . import intent_gate
    if intent_gate.inline(text): return False
    t = text or ""
    return bool(WEBINARISH.search(t) and STATS_Q.search(t) and not BUILDISH.search(t) and not TRIAGE_Q.search(t))


# t984u: "write a 5 email follow-up sequence for people who booked a call but didn't show" is a deliverable ask (written copy),
# not a request to triage the webinar registrant list; with no webinar word in it, leave it to the normal build pipeline.
WRITE_COPY = re.compile(r"\b(?:sequence|series|template|script|campaign|cadence|\d+[- ]?(?:e-?mails?|texts?|messages?|steps?|touches))\b", re.I)
WRITE_ONE = re.compile(r"^\W*(?:(?:hey|hiya|hi|yo|bro|ok|okay|so|right|mate|quick\s+one|need\s+help|urgent)\W+){0,3}(?:(?:can|could)\s+(?:you|u)\s+|pls\s+|please\s+)?(?:write|draft|make|create|give\s+me)\b[^.?!\n]{0,40}\b(?:texts?|sms|messages?|msgs?|e-?mails?|dms?|scripts?|voicemails?|copy)\b", re.I)
WEBINAR_WORD = re.compile(r"\b(?:webinar|registrants?|attendees?|leavers?|masterclass|workshop)\b", re.I)


def wants_triage(text):
    t = text or ""
    if WRITE_COPY.search(t) and not WEBINAR_WORD.search(t): return False
    if WRITE_ONE.search(t) and not WEBINAR_WORD.search(t): return False   # t988u: "write a follow up text for no shows" is copy to write, not webinar triage
    return bool(TRIAGE_Q.search(t) and not BUILDISH.search(t))


# ------------------------------------------------------------------ calling hours
def calling_hours_ok(tz=None, now=None):
    """True when it is between CALL_HOURS in the person's zone (falls back to Europe/London). Returns (ok, local label, next ok time UTC)."""
    now = now or time.time()
    try: z = ZoneInfo(str(tz or "Europe/London"))
    except Exception: z = ZoneInfo("Europe/London")
    loc = dt.datetime.fromtimestamp(now, z)
    lo, hi = CALL_HOURS
    if lo <= loc.hour < hi:
        return True, loc.strftime("%H:%M"), now
    nxt = loc.replace(hour=lo, minute=0, second=0, microsecond=0)
    if loc.hour >= hi: nxt += dt.timedelta(days=1)
    return False, loc.strftime("%H:%M"), nxt.timestamp()


# ------------------------------------------------------------------ collecting people from both systems
def _light_events(user, now):
    from . import webinar_system as W
    out = []
    for ev_pub in W.mine(user):
        try: ev = W.load(ev_pub["id"])
        except Exception: continue
        when = ev.get("when") or {}
        starts = float(when.get("starts") or 0) if when.get("picked", True) else 0
        total = int((ev.get("plan") or {}).get("total_min") or 60) * 60
        ends = starts + total if starts else 0
        live = bool(starts and starts <= now <= ends)
        over = bool(starts and now > ends)
        people = []
        for r in W.people(ev["id"]).values():
            st = "registered"
            last = float(r.get("last_seen") or 0)
            if r.get("bought"): st = "bought"
            elif r.get("attended") and live and last and now - last > LEFT_AFTER_S: st = "left_live"
            elif r.get("attended") and over and int(r.get("watch_s") or 0) < LEFT_EARLY_SHARE * total: st = "left_early"
            elif r.get("attended"): st = "attended"
            elif over: st = "no_show"
            people.append({"name": r.get("name") or r.get("email", "").split("@")[0], "email": r.get("email") or "", "phone": r.get("phone") or "",
                           "texts": bool(r.get("sms_consent") or r.get("consent")), "status": st, "watch_min": int(r.get("watch_s") or 0) // 60,
                           "demo": bool(r.get("demo")), "opted_out": bool(r.get("opted_out")), "token": r.get("token") or "",
                           "tz": r.get("tz") or when.get("tz"), "last_seen": last})
        out.append({"source": "webinar", "id": ev["id"], "title": (ev.get("plan") or {}).get("title") or "Webinar", "starts": starts, "ends": ends,
                    "live": live, "over": over, "tz": when.get("tz") or "Europe/London", "demo": bool(ev.get("demo")), "people": people,
                    "room": f"/w/{ev['id']}/room", "event": ev})
    return out


def _hosted_events(user, now):
    from . import sites, webinarrun as WR
    out = []
    try: mine = sites.mine(user)
    except Exception: return out
    for s in mine:
        if s.get("kind") != WR.KIND: continue
        try:
            m = sites._meta(s["slug"])
            with WR._T(m):
                rows = WR.regs(m)
                raw = {r["token"]: WR._reg(m, r["token"]) for r in rows}
            ph = WR.phase(m, now)
        except Exception:
            continue
        ev = m.get("event") or {}
        dur = int(ev.get("duration_min") or (m.get("copy") or {}).get("duration_min") or 60) * 60
        people = []
        for r in rows:
            rr = raw.get(r["token"]) or {}
            last = float(rr.get("last_seen") or 0)
            st = {"attended": "attended", "no-show": "no_show"}.get(r["status"], "registered")
            if r.get("booked"): st = "booked"
            elif st == "attended" and ph == "live" and last and now - last > LEFT_AFTER_S: st = "left_live"
            elif st == "attended" and ph in ("replay", "closed") and r.get("live_min", 0) * 60 < LEFT_EARLY_SHARE * dur: st = "left_early"
            people.append({"name": r.get("name") or "", "email": r.get("email") or "", "phone": r.get("phone") or "", "texts": bool(r.get("texts")),
                           "status": st, "watch_min": int(r.get("live_min") or 0), "demo": bool(rr.get("demo")), "opted_out": bool(rr.get("opted_out")),
                           "token": r["token"], "tz": rr.get("tz") or ev.get("tz"), "last_seen": last})
        out.append({"source": "webinarrun", "for_client": m.get("for_client"), "id": m["slug"], "title": (m.get("copy") or {}).get("title") or (m.get("copy") or {}).get("headline") or "Webinar",
                    "starts": float(ev.get("starts") or 0), "ends": float(ev.get("ends") or 0), "live": ph == "live", "over": ph in ("replay", "closed"),
                    "tz": ev.get("tz") or "Europe/London", "demo": False, "people": people, "room": f"/s/{m['slug']}/room", "event": None})
    return out


def collect(user, now=None):
    now = now or time.time()
    evs = _light_events(user, now) + _hosted_events(user, now)
    return sorted(evs, key=lambda e: -(e["starts"] or 0))


def counts(ev):
    p = ev["people"]; n = len(p)
    att = sum(1 for x in p if x["status"] in ("attended", "left_live", "left_early", "bought", "booked"))
    return {"registered": n, "demo": sum(1 for x in p if x["demo"]), "attended": att, "show_rate": round(100 * att / n) if n else 0,
            "no_show": sum(1 for x in p if x["status"] == "no_show"), "left_early": sum(1 for x in p if x["status"] == "left_early"),
            "left_live": sum(1 for x in p if x["status"] == "left_live"), "bought": sum(1 for x in p if x["status"] in ("bought", "booked"))}


# ------------------------------------------------------------------ text
def _when(ev):
    if not ev["starts"]: return "not scheduled yet"
    z = ZoneInfo(ev["tz"]) if ev.get("tz") else ZoneInfo("Europe/London")
    return dt.datetime.fromtimestamp(ev["starts"], z).strftime("%a %d %b, %H:%M") + (" (live now)" if ev["live"] else "")


def report_text(evs, limit=6):
    if not evs:
        return ("You don't have a webinar yet, so there's nothing to track. Say 'run a webinar for me' and I'll set one up; from then on I "
                "track every registrant, who attended, who left early and who didn't show.")
    real = [e for e in evs if e["people"]]
    lines = []
    shown = (real or evs)[:limit]
    for e in shown:
        c = counts(e)
        head = f"**{e['title']}** ({_when(e)}): {c['registered']} registered"
        if c["demo"]: head += f" ({c['demo']} DEMO)"
        if e["starts"] and (e["live"] or e["over"]):
            head += f", {c['attended']} attended ({c['show_rate']}% show rate), {c['no_show']} no-show"
            if c["left_early"]: head += f", {c['left_early']} left early"
            if c["left_live"]: head += f", **{c['left_live']} left and haven't come back**"
            if c["bought"]: head += f", {c['bought']} bought or booked"
        lines.append("- " + head + ".")
        names = [x for x in e["people"] if x["status"] in ("left_live", "no_show", "left_early")][:8]
        for x in names:
            lab = {"left_live": "left the live room", "no_show": "didn't show", "left_early": f"left early ({x['watch_min']} min)"}[x["status"]]
            lines.append(f"  - {x['name']}{' (DEMO)' if x['demo'] else ''}: {lab}")
    if not real:
        lines.append("\nNobody has registered on any of them yet, so there are no attendance numbers. I don't make numbers up: they appear here as people sign up and watch.")
    more = len(real or evs) - len(shown)
    if more > 0: lines.append(f"\n…and {more} more webinar{'s' if more != 1 else ''}.")
    lines.append("\nSay 'triage my no-shows' and I'll draft a rebook for each one, held for your approval. Nothing is sent until you approve it.")
    return "\n".join(lines)


# ------------------------------------------------------------------ drafts
def _first(n): return (str(n or "").replace("DEMO", "").strip().split() or ["there"])[0]


def draft_for(ev, person, base="", booking=""):
    """The rebook / rejoin message for one person. Plain, human, no invented facts or urgency."""
    nm = _first(person["name"])
    room = f"{base}{ev['room']}" + (f"?r={person['token']}" if person.get("token") else "")
    if person["status"] == "left_live":
        subj = f"We're still live: {ev['title']}"
        body = (f"Hi {nm},\n\nLooks like you dropped out of {ev['title']}. We're still going, and the part that matters most is coming up. "
                f"You can jump straight back in here: {room}\n\nIf now's not a good time, just reply and I'll send you the replay.")
        kind = "rejoin"
    elif person["status"] == "left_early":
        subj = f"The part you missed: {ev['title']}"
        body = (f"Hi {nm},\n\nThanks for joining {ev['title']}. You had to leave before the end, so here's the replay: {room}&replay=1"
                if person.get("token") else f"Hi {nm},\n\nThanks for joining {ev['title']}. You had to leave before the end; reply and I'll send you the replay.")
        body += ("\n\nIf it's easier, grab a short call and I'll walk you through the rest: " + booking if booking else
                 "\n\nIf it's easier, reply with a time that suits you and we'll have a short call so I can walk you through the rest.")
        kind = "rebook"
    else:
        subj = f"Sorry we missed you: {ev['title']}"
        body = (f"Hi {nm},\n\nWe missed you at {ev['title']}, no problem, life happens. ")
        body += (f"The replay is here: {room}&replay=1\n\n" if person.get("token") else "Reply and I'll send you the replay.\n\n")
        body += ("Or, if you'd rather talk it through, pick a time here: " + booking if booking else
                 "Or, if you'd rather talk it through, reply with a time that suits you and we'll set up a short call.")
        kind = "rebook"
    body += "\n\nReply STOP and I won't email you about this again."
    return {"kind": kind, "subject": subj, "body": body, "to": person["email"]}


def _base():
    try:
        from . import oauth_connect
        b = oauth_connect.public_base(None); return b if b.startswith("https://") else ""
    except Exception:
        return ""


def _booking(user):
    try:
        from . import member_booking
        return member_booking.booking_link(user)
    except Exception:
        return ""


def callback_task(ev, person, now=None):
    """A task for the member (not the lead): call this person back. Never dialled by the app."""
    ok, local, nxt = calling_hours_ok(person.get("tz") or ev.get("tz"), now)
    phone = person.get("phone") or ""
    if not phone:
        return {"ok": False, "why": "no phone number on their registration", "text": f"{person['name']} left the live room, but there's no phone number to call."}
    when = "now" if ok else "after " + dt.datetime.fromtimestamp(nxt, ZoneInfo(str(person.get("tz") or ev.get("tz") or "Europe/London"))).strftime("%a %H:%M") + " their time"
    return {"ok": ok, "when": when, "phone": phone, "local": local,
            "text": (f"Call {person['name']} back {when} on {phone}: they left \"{ev['title']}\" while it was live. Say who you are and that you're "
                     "following up on the webinar; if they ask, say plainly whether you're a person or an AI assistant. Offer the room link or a short call.")}


def triage(user, evs, only_name=None, now=None, base=None, only_event=None):
    """Queue one held draft per real no-show / leaver (idempotent); DEMO and named fictional people get practice drafts shown, not queued."""
    from . import db, webinar_system as W
    now = now or time.time(); base = _base() if base is None else base; booking = _booking(user)
    queued, practice, skipped, tasks = [], [], [], []
    want = (only_name or "").replace("DEMO", "").strip().lower()
    for ev in evs:
        if only_event and str(ev["id"]) != str(only_event): continue
        for p in ev["people"]:
            if p["status"] not in ("no_show", "left_early", "left_live"): continue
            if want and want not in (p["name"] or "").lower(): continue
            if p["opted_out"]: skipped.append((p["name"], "opted out")); continue
            if ev.get("event") is not None:
                why = W.suppress_reason(ev["event"], {"opted_out": p["opted_out"], "bought": p["status"] == "bought"}, now)
                if why and why not in ("no date picked yet",): skipped.append((p["name"], why)); continue
            d = draft_for(ev, p, base, booking)
            if p["demo"] or ev.get("demo") or not d["to"]:
                practice.append({"name": p["name"], **d}); continue
            key = f"webinar_ops:{ev['source']}:{ev['id']}:{d['kind']}:{p['token'] or p['email']}"
            st, qid = W.claim_task(key)
            if st != "new": skipped.append((p["name"], "already drafted")); continue
            try:
                qid = db.enqueue(None, "webinar_ops", f"webinar {d['kind']} email", "email", d["to"], d["subject"], d["body"],
                                 {"prospect_facing": True, "opener": False, "prior_contact": "registered on the webinar page",
                                  "webinar": ev["id"], "segment": p["status"], "task_key": key})
            except Exception:
                W.release_task(key); raise
            W.finish_task(key, qid); queued.append({"name": p["name"], "qid": qid, **d})
            if p["status"] == "left_live":
                t = callback_task(ev, p, now)
                if t.get("phone"):
                    tkey = f"webinar_ops:{ev['source']}:{ev['id']}:callback:{p['token'] or p['email']}"
                    st2, _ = W.claim_task(tkey)
                    if st2 == "new":
                        try:
                            tq = db.enqueue(None, "webinar_ops", "call-back task (for you)", "task", "you", f"Call back {p['name']}", t["text"],
                                            {"prospect_facing": False, "internal_task": True, "webinar": ev["id"], "task_key": tkey})
                        except Exception:
                            W.release_task(tkey); raise
                        W.finish_task(tkey, tq); tasks.append(t)
    return {"queued": queued, "practice": practice, "skipped": skipped, "tasks": tasks}


def _cal_live():
    try:
        from . import member_booking
        return bool(member_booking.calendar_live())
    except Exception: return False


def triage_text(res, evs, only_name=None):
    q, pr, sk, tk = res["queued"], res["practice"], res["skipped"], res["tasks"]
    out = []
    if q:
        out.append(f"I drafted {len(q)} follow-up{'s' if len(q) != 1 else ''} and put {'them' if len(q) != 1 else 'it'} in your approval queue:")
        out += [f"- {x['name']}: \"{x['subject']}\" ({'rejoin while live' if x['kind'] == 'rejoin' else 'replay + rebook a call'})" for x in q[:15]]
    if tk:
        out.append("\nCall-back tasks for you (no calls placed by this review):")
        out += [f"- {t['text']}" for t in tk[:10]]
    if pr:
        out.append(("\nPractice draft" + ("s" if len(pr) != 1 else "") + " for DEMO / fictional people, shown here and not queued:"))
        for x in pr[:3]:
            out.append(f"\n**{x['name']}**: {x['subject']}\n\n> " + x["body"].replace("\n", "\n> "))
    if sk:
        out.append("\nSkipped: " + "; ".join(f"{n} ({w})" for n, w in sk[:10]) + ".")
    if not (q or pr or sk):
        if only_name:
            out.append(f"I can't find {only_name} among your webinar no-shows or leavers yet.")
        elif not any(e["people"] for e in evs):
            out.append("Nobody has registered on your webinars yet, so there are no no-shows to triage.")
        else:
            out.append("No one to follow up right now: everyone who registered either attended, bought, or the webinar hasn't happened yet.")
    if q or pr:
        out.append("\nNothing has been sent. Approve, edit or reject each draft in Approvals." + ("" if _cal_live() else " Calendar booking isn't connected yet, so drafts ask for a time or use your booking link."))
    else:
        out.append("\nNothing has been sent.")
    return "\n".join(out)


def practice_for_named(name):
    """A fictional person the member names who isn't on any list: show a practice rebook draft, queue nothing."""
    ev = {"title": "your webinar", "room": "/w/your-webinar/room", "tz": "Europe/London"}
    p = {"name": name, "email": "", "status": "no_show", "token": ""}
    return draft_for(ev, p, "", "")


# ------------------------------------------------------------------ scheduler tick: live leavers
def leaver_tick(now=None):
    """While a light webinar with auto_rejoin on is live: queue a rejoin draft + call-back task once per person who left."""
    from . import webinar_system as W
    from . import autonomy,webinar_callback
    if autonomy.paused(): return 0
    now = now or time.time(); n = 0; tid = W._tid()
    try: dirs = list(W.root().iterdir())
    except OSError: return 0
    for d in dirs:
        try:
            ev = W.load(d.name)
        except Exception:
            continue
        if (ev.get("tenant") or "main") != tid or not ev.get("auto_rejoin"): continue
        user = {"username": ev.get("username") or "owner", "role": "owner"}
        evs = [e for e in _light_events(user, now) if e["id"] == ev["id"] and e["live"]]
        if not evs: continue
        for e in evs:
            e["people"] = [p for p in e["people"] if p["status"] == "left_live"]
            if ev.get("callback_binding"):
                for person in e["people"]:
                    try:
                        if webinar_callback.attempt(e,person,now): person["phone"]=""
                    except Exception as exc:
                        from . import db
                        db.audit("webinar_ops","callback_held",e["id"],type(exc).__name__)
        n += len(triage(user, evs, now=now)["queued"])
    return n


def _register_tick():
    try:
        from . import exec_hub as hub
        if leaver_tick not in hub.TICKS: hub.TICKS.append(leaver_tick)
    except Exception:
        pass


# ------------------------------------------------------------------ chat
def chat_turn(turn, tid, user, text):
    t = (text or "").strip()
    if not t or len(t) > 2000: return False
    tri = wants_triage(t); sta = (not tri) and wants_stats(t)
    if not (tri or sta): return False
    evs = collect(user)
    if sta:
        turn.emit({"t": "plan", "how": "rules", "tools": ["Webinar attendance"]})
        turn.step("w1", label="Read webinar attendance", tool="webinar_ops", status="done")
        turn.say(report_text(evs)); return True
    m = NAMED.search(t); only = m.group(1).strip() if m else None
    turn.emit({"t": "plan", "how": "rules", "tools": ["Triage no-shows and leavers"]})
    turn.step("w1", label="Triage no-shows and leavers", tool="webinar_ops", status="running")
    res = triage(user, evs, only_name=only)
    if only and not (res["queued"] or res["practice"] or res["skipped"]):
        d = practice_for_named(only)
        res["practice"].append({"name": only, **d})
    turn.step("w1", status="done")
    turn.say(triage_text(res, evs, only)); return True


# ------------------------------------------------------------------ API (member-owned webinars only)
from fastapi import APIRouter, Body, Depends, HTTPException   # noqa: E402
from . import auth   # noqa: E402

router = APIRouter()


@router.get("/api/webinar/ops/attendance")
def api_attendance(u=Depends(auth.require("mbang")), client: str = None):
    evs = collect(u)
    if client is not None:
        evs = [e for e in evs if ((e.get("event") or e).get("for_client") or "") == client]
    return {"webinars": [{"source": e["source"], "id": e["id"], "title": e["title"], "starts": e["starts"], "live": e["live"], "over": e["over"],
                          "auto_rejoin": bool((e.get("event") or {}).get("auto_rejoin")), "auto_call": bool((e.get("event") or {}).get("callback_binding")), "auto_noshow": bool((e.get("event") or {}).get("auto_noshow")),
                          "counts": counts(e), "people": [{k: p[k] for k in ("name", "status", "watch_min", "demo")} for p in e["people"]]} for e in evs],
            "note": "Names and statuses only. Emails and phone numbers stay in each webinar's registrant list."}


@router.post("/api/webinar/ops/triage")
def api_triage(b: dict = Body(default={}), u=Depends(auth.require("mbang"))):
    eid = (b or {}).get("id") or None
    evs = collect(u)
    if eid and not any(str(e["id"]) == str(eid) for e in evs): raise HTTPException(404, "not found")   # not this member's webinar
    res = triage(u, evs, only_name=(b or {}).get("name"), only_event=eid)
    return {"queued": [{k: x[k] for k in ("name", "kind", "subject", "qid")} for x in res["queued"]], "practice": len(res["practice"]),
            "skipped": res["skipped"], "callback_tasks": len(res["tasks"]), "sent": 0}


@router.post("/api/webinar/ops/{eid}/auto")
def api_auto(eid: str, b: dict = Body(...), u=Depends(auth.require("mbang"))):
    """Switch the automatic rejoin drafts (live leavers) and no-show drafts on a light webinar on or off. Drafts only, never a send."""
    from . import webinar_system as W
    if not W.EID_RX.match(eid or ""): raise HTTPException(404, "not found")
    try: ev = W._own(eid, u)
    except (OSError, ValueError): raise HTTPException(404, "not found")
    for k in ("auto_rejoin", "auto_noshow"):
        if k in (b or {}):
            if not isinstance(b[k],bool): raise HTTPException(400,"Choose on or off.")
            ev[k]=b[k]
    if "auto_call" in b:
        if u.get("role")!="owner": raise HTTPException(403,"Only the workspace owner can configure calls.")
        if not isinstance(b["auto_call"],bool): raise HTTPException(400,"Choose on or off.")
        if b["auto_call"]:
            from . import call_bridge,webinar_callback
            stamp=webinar_callback.binding()
            if ev.get("demo") or not ev.get("auto_rejoin") or not stamp or not call_bridge.readiness(refresh=True)["ready"]:
                raise HTTPException(409,"Enable rejoin drafts and finish the Auto-dial checklist with a rejoin workflow and AI voice disclosure first.")
            ev["callback_binding"]=stamp
        else: ev.pop("callback_binding",None)
    if not ev.get("auto_rejoin"): ev.pop("callback_binding",None)
    W.save(ev)
    return {"id": eid, "auto_rejoin": bool(ev.get("auto_rejoin")), "auto_noshow": bool(ev.get("auto_noshow"))}


_register_tick()
