"""Webinar run (webinar-v1): invites, show-up reminders and post-webinar follow-ups go out ONLY after the owner's tap.
Every op is gated. Email goes through the member's connected email (same sender as the Email area); SMS has no provider wired yet, so
SMS drafts are kept and reported as not sent. DEMO registrants are never sent to, even after approval. Zoom / YouTube Live are OFF
without keys and say so."""
from .. import plurals as _pl
import os, re
from .. import member_context   # P9 #13: the one member-context contract
from .. import exec_hub as hub
from . import email_send as em

def _send(h, p, ctx):
    sent, skipped, sms_kept = [], [], 0
    for m in (p.get("messages") or [])[:500]:
        if m.get("demo"): skipped.append(m.get("to")); continue          # labelled test registrant: never contacted
        if m.get("ch") == "sms": sms_kept += 1; continue
        to = str(m.get("to") or "")
        if not em.EMAIL.match(to): skipped.append(to); continue
        s, sk = em._send_batch(h, {"to": [to]}, ctx, str(m.get("subject") or "")[:200], str(m.get("body") or "")[:5000])
        sent += s; skipped += sk
    return {"sent": len(sent), "skipped_demo_or_unsubscribed": len(skipped), "sms_not_sent_no_provider": sms_kept}

def _no_keys(name, envs, fix):
    def run(h, p, ctx):
        if not all(os.environ.get(k) for k in envs): raise hub.ExError(f"{name} is OFF: no keys connected.", fix, "setup")
        raise hub.ExError(f"{name} adapter is approval-only and not yet enabled for live calls.", "Use the in-app evergreen room for now.", "setup")
    return run

def _d(kind):
    def f(p):
        ms = p.get("messages") or []; real = [m for m in ms if not m.get("demo")]
        return (f"Webinar '{str(p.get('title'))[:60]}': {kind}{' (' + p['segment'].replace('_', '-') + ')' if p.get('segment') else ''} — "
                f"{_pl.n(len(ms), 'message')}, {len(real)} to real registrants ({sum(1 for m in real if m.get('ch') == 'sms')} SMS kept as drafts); DEMO registrants are never sent to")
    return f

hub.area("webinar", "Webinar sends", "email_send", {
    "invite": {"gate": "send", "run": _send, "no_verify": "Email has no read-back: the mail service accepts each message and gives nothing that can be looked up afterwards. Bounces and replies are picked up later.", "describe": _d("invites")},
    "reminders": {"gate": "send", "run": _send, "no_verify": "Email has no read-back: the mail service accepts each message and gives nothing that can be looked up afterwards. Bounces and replies are picked up later.", "describe": _d("show-up reminders")},
    "followup": {"gate": "send", "run": _send, "no_verify": "Email has no read-back: the mail service accepts each message and gives nothing that can be looked up afterwards. Bounces and replies are picked up later.", "describe": _d("post-webinar follow-ups")},
    "zoom_create": {"gate": "post", "no_verify": "Not connected to a provider yet: this never reaches one, it only says what to connect.", "run": _no_keys("Zoom Webinar", ("ZOOM_ACCOUNT_ID", "ZOOM_CLIENT_ID", "ZOOM_CLIENT_SECRET"), "Connect a Zoom Webinar licence with a Server-to-Server OAuth app."),
                    "describe": lambda p: f"Create a Zoom webinar for '{str(p.get('title'))[:60]}'"},
    "youtube_live": {"gate": "post", "no_verify": "Not connected to a provider yet: this never reaches one, it only says what to connect.", "run": _no_keys("YouTube Live", ("YOUTUBE_OAUTH_TOKEN",), "Connect a YouTube channel with live streaming enabled."),
                     "describe": lambda p: f"Create a YouTube Live broadcast for '{str(p.get('title'))[:60]}'"},
}, em.practice, live_note="Only registrants of this webinar; DEMO registrants are never contacted; SMS is not wired to a provider.", hidden=True)

# ------------------------------------------------------------------ chat: 'run a webinar on X for my offer Y'
RX = re.compile(r"\b(run|host|plan|set up|setup|launch|schedule|do|create|build)\b[^.?!\n]{0,30}\b(webinar|workshop|masterclass|live training)\b[^.?!\n]{0,20}\b(on|about|for|teaching)\b", re.I)

BUILD_DECK = re.compile(r"\b(?:build|make|create|write|draft|put together|prepare)\b[^.?!\n]{0,60}\b(?:webinar|workshop|masterclass|live training)\b[^.?!\n]{0,60}\b(?:slide\s?deck|slides|deck|presentation|powerpoint|pptx)\b"
                        r"|\b(?:build|make|create|write|draft|put together|prepare)\b[^.?!\n]{0,40}\b(?:slide\s?deck|slides|deck|presentation|powerpoint|pptx)\b[^.?!\n]{0,40}\b(?:webinar|workshop|masterclass|live training)\b", re.I)
HOSTED = re.compile(r"\bhost(?:ed|ing)?\b|\brun (?:it|this|that|my|the|a)\b|\bschedule\b|\bgo live\b|\bput (?:it )?live\b|\bregistration\b|\breplay\b|\bon the day\b|\bdone[- ]for[- ]you\b", re.I)

OPS = re.compile(r"\b(?:invites?|invitations?|reminders?|follow[- ]?ups?|show[- ]?up (?:emails?|sequence))\b", re.I)

def chat(X):
    from .. import webinar_system as W, sites

    def _ops(turn, sid, user, text):
        """t214: 'schedule the invites, reminders and follow-ups' means the webinar they already have, not a brand-new one."""
        evs = W.mine(user); ev = W.load(evs[0]["id"]) if evs else None
        if not ev:
            ws = sites.latest(user, turn.tid, kind="webinar")
            if not ws: return None
            from datetime import datetime
            when = (sites._meta(ws["slug"]).get("when") or {})
            try: st = datetime.fromisoformat(when["iso"]).timestamp()
            except Exception: st = None
            ev = W.create(f"Plan a webinar on {ws['title']}", user, site=ws, starts=st)
            ev["plan"]["title"] = ws["title"]; ev["plan"]["sequence"] = W.sequence(ws["title"])
            if when.get("picked") is not None: ev["when"]["picked"] = bool(when.get("picked"))
            W.save(ev); W.link_site(ev, ws)
        title = ev["plan"]["title"]; seq = ev["plan"]["sequence"]; n_reg = len(W.people(ev["id"]))
        turn.step(sid, label=f"Using your webinar “{title[:70]}”", status="done", detail=ev["when"]["label"])
        queued = {}
        if n_reg:
            for k in ("invite", "reminders"): queued[k] = W.queue(W.load(ev["id"]), k, user, thread_id=turn.tid)["count"]
        n_rem = len(seq["reminders"]); n_fu = sum(len(v) for v in seq["followup"].values())
        turn.step(sid + "s", label=f"Show-up sequence ready: {len(seq['invite'])} invite, {n_rem} reminders, {n_fu} follow-ups", status="done",
                  detail="Reminders time themselves from the start; follow-ups split attended / no-show / bought")
        turn.emit({"t": "card", "kind": "queue" if any(queued.values()) else "note",
                   **({"count": 1, "text": "Webinar emails are waiting for your approval. Nothing has been sent."} if any(queued.values()) else
                      {"text": "No registrants yet: each reminder queues for your approval as people register. Nothing has been sent."})})
        def _pv(m, n):   # fix7 t221: previews showed raw {title}/{first_name} and cut mid-word ("Reply STOP to o")
            txt = re.sub(r"\{(\w+)\}", lambda g: title if g.group(1) == "title" else f"[{g.group(1).replace('_url', ' link').replace('_', ' ')}]", m.get("subject") or m["body"])
            txt = re.sub(r"\s+", " ", txt).strip()
            return txt if len(txt) <= n else txt[:n].rsplit(" ", 1)[0].rstrip(" ,.:;") + "…"
        lines = "\n".join(f"- {m['when']}: {_pv(m, 70)} ({'text message, kept as a draft' if m['ch'] == 'sms' else 'email'})" for m in seq["reminders"])
        fu = "\n".join(f"- {seg.replace('_', '-')}: " + "; ".join(f"{m['when']} {_pv(m, 60)}" for m in ms) for seg, ms in seq["followup"].items())
        turn.say(f"All set for **{title}** on {ev['when']['label']}.\n\n**Reminders** (timed from the start):\n{lines}\n\n**Follow-ups after it**, split by what each person did:\n{fu}\n\n"
                 + (f"{n_reg} people are registered, so their invite and reminders are in your approval queue now: one tap sends them. " if n_reg else
                    "Nobody has registered yet, so there is nothing to send. As people sign up on your registration page, their reminders queue for your approval; after the webinar I queue the right follow-ups for attendees, no-shows and buyers. ")
                 + "Nothing goes out without your tap, text messages stay as drafts (no SMS provider connected), and emails need your email connected first. "
                   "To invite people who haven't registered, give me their addresses or say 'write the invite email' and I'll draft it for your list. Want any of these reworded?")
        return {"tool": "webinar_run", "event": ev["id"], "final": True}

    def t_webinar(turn, sid, c, user):
        text = turn.user_text or ""
        if OPS.search(text) and not re.search(r"\b(?:new|another|second)\s+webinar\b|\bwebinar\s+(?:on|about)\b", text, re.I):
            r = _ops(turn, sid, user, text)
            if r: return r
        turn.step(sid, label="Planning the webinar from the course method", status="running", tool="webinar")
        try:
            prof = member_context.profile(user["username"])
        except Exception: prof = {}
        demo = bool(re.search(r"\b(demo|test|practice|sample)\b", text, re.I))
        ev = W.create(text, user, demo=demo, prof=prof); p = ev["plan"]
        turn.step(sid, label=f"Planned: “{p['title']}” — {len(p['slides'])} slides, {p['total_min']} min run of show", status="done",
                  detail=" · ".join(f"{s['segment']} {s['minutes']}m" for s in p["run_of_show"]))
        s2 = sid + "b"; turn.step(s2, label="Building registration, thank-you, replay pages + slide deck", status="running", tool="build")
        md = f"# {p['title']}\n\n{p['hook']}\n\n{p['promise']}\n\n" + "\n".join(f"## {s['title']}\n" + "\n".join(f"- {b}" for b in s["bullets"]) for s in p["slides"])
        site = None
        try: site = sites.build("webinar", user, md, p["title"], thread_id=turn.tid, ask=text)
        except Exception: pass
        ev = W.load(ev["id"]); ev["site"] = site; W.save(ev); W.link_site(ev, site)
        turn.step(s2, label=f"Built {len(site['pages']) if site else 0} pages + deck (HTML and PowerPoint)", status="done" if site else "error")
        if site: turn.emit({"t": "card", "kind": "site", "site": site, "label": "Webinar pages. Registrations land in your workspace and on the webinar's registrant list; nothing is emailed."})
        s3 = sid + "r"; turn.step(s3, label=f"Scheduled {ev['when']['label']} · watch room + calendar file ready", status="done")
        q = W.queue(W.load(ev["id"]), "reminders", user) if W.people(ev["id"]) else {"status": "empty", "count": 0}
        if q["count"]: turn.step(sid + "q", label=f"{q['count']} reminder drafts waiting in your approval queue", status="done")
        turn.emit({"t": "card", "kind": "queue", "count": 1 if q["count"] else 0, "text": "Reminder drafts are waiting for your approval. Nothing has been sent."} if q["count"] else
                  {"t": "card", "kind": "note", "text": "No registrants yet: reminders queue for approval once people register."})
        return {"tool": "webinar", "final": False, "webinar": {"id": ev["id"], "title": p["title"], "when": ev["when"]["label"], "room": f"/w/{ev['id']}/room",
                "deck_pptx": f"/api/webinar/{ev['id']}/deck.pptx", "deck_html": f"/api/webinar/{ev['id']}/deck.html", "ics": f"/w/{ev['id']}/event.ics",
                "pages": site and site["url"], "reminders_queued": q["count"], "demo": demo},
                "note": ("Tell them plainly what was built: the plan (" + p["title"] + "), the pages (" + (site["url"] if site else "not built") + "), the slide deck (PowerPoint + HTML), the "
                         "watch room /w/" + ev["id"] + "/room (an automated evergreen room that plays their recording or the slide deck with speaker notes at " + ev["when"]["label"] +
                         ", with live chat, attendance and an offer button), and the .ics calendar file. Reminders/follow-ups are DRAFTS waiting for their approval; nothing was sent. "
                         "Zoom/YouTube Live are off without keys; true live video needs a provider account. Proof slots are placeholders." + (" Registrants are clearly labelled DEMO test people." if demo else ""))}

    def fast(t, tid, user):
        # 14 Dec (live hunt): "Build me a webinar and the slide deck for it" matched RX on "build ... webinar ... for", so the hosted run
        # started: pages built, a date picked and "Done.", with no questions and no deck the member could download. A5 (20 Nov) already
        # says build / make / write gets the script and slides, and hosting starts only when it is asked for. A build ask that names
        # the slides is that case: leave it to the webinar build (which asks its questions first).
        if BUILD_DECK.search(t or "") and not HOSTED.search(t or "") and not OPS.search(t or ""): return None
        if (RX.search(t or "") or (OPS.search(t or "") and re.search(r"\bwebinar|workshop|masterclass\b", t or "", re.I) and re.search(r"\b(?:schedule|set up|queue|sort|line up|send|plan|write)\b", t or "", re.I))) \
                and not re.match(r"^\s*(?:how|what|why|should|when)\b", t or "", re.I): return {"action": "tools", "say": "", "calls": [{"tool": "webinar_run"}]}, "fast"
    X.add_area_chat({"webinar_run": t_webinar}, "Webinar", fast,
                    "- webinar_run: plan, build (pages + slide deck) and schedule a whole webinar with a watch room; reminders/follow-ups go to the approval queue. args: none")
