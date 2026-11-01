"""Webinar run (webinar-v1): invites, show-up reminders and post-webinar follow-ups go out ONLY after the owner's tap.
Every op is gated. Email goes through the member's connected email (same sender as the Email area); SMS has no provider wired yet, so
SMS drafts are kept and reported as not sent. DEMO registrants are never sent to, even after approval. Zoom / YouTube Live are OFF
without keys and say so."""
import os, re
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
                f"{len(ms)} message(s), {len(real)} to real registrants ({sum(1 for m in real if m.get('ch') == 'sms')} SMS kept as drafts); DEMO registrants are never sent to")
    return f

hub.area("webinar", "Webinar sends", "email_send", {
    "invite": {"gate": "send", "run": _send, "describe": _d("invites")},
    "reminders": {"gate": "send", "run": _send, "describe": _d("show-up reminders")},
    "followup": {"gate": "send", "run": _send, "describe": _d("post-webinar follow-ups")},
    "zoom_create": {"gate": "post", "run": _no_keys("Zoom Webinar", ("ZOOM_ACCOUNT_ID", "ZOOM_CLIENT_ID", "ZOOM_CLIENT_SECRET"), "Connect a Zoom Webinar licence with a Server-to-Server OAuth app."),
                    "describe": lambda p: f"Create a Zoom webinar for '{str(p.get('title'))[:60]}'"},
    "youtube_live": {"gate": "post", "run": _no_keys("YouTube Live", ("YOUTUBE_OAUTH_TOKEN",), "Connect a YouTube channel with live streaming enabled."),
                     "describe": lambda p: f"Create a YouTube Live broadcast for '{str(p.get('title'))[:60]}'"},
}, em.practice, live_note="Only registrants of this webinar; DEMO registrants are never contacted; SMS is not wired to a provider.", hidden=True)

# ------------------------------------------------------------------ chat: 'run a webinar on X for my offer Y'
RX = re.compile(r"\b(run|host|plan|set up|setup|launch|schedule|do|create|build)\b[^.?!\n]{0,30}\b(webinar|workshop|masterclass|live training)\b[^.?!\n]{0,20}\b(on|about|for|teaching)\b", re.I)

def chat(X):
    from .. import webinar_system as W, sites, mbang

    def t_webinar(turn, sid, c, user):
        text = turn.user_text or ""
        turn.step(sid, label="Planning the webinar from the course method", status="running", tool="webinar")
        try:
            from .. import workers
            prof = workers.get_profile(user["username"])["data"]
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
        if RX.search(t or ""): return {"action": "tools", "say": "", "calls": [{"tool": "webinar_run"}]}, "fast"
    X.add_area_chat({"webinar_run": t_webinar}, "Webinar", fast,
                    "- webinar_run: plan, build (pages + slide deck) and schedule a whole webinar with a watch room; reminders/follow-ups go to the approval queue. args: none")
