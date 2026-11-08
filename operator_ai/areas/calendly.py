"""Calendly booking links (token-based: a personal access token in the owner's own Calendly).
Ungated reads/creates only, because nothing is sent to anyone: list active event types with their scheduling links, and mint a
single-use booking link (POST /scheduling_links, max_event_count=1). Sharing the link with a lead is the owner's own step."""
import re
from .. import connections, exec_hub as hub

F = connections.F
API = "https://api.calendly.com"

def _H(ctx): return {"Authorization": f"Bearer {ctx['conn'].get('token')}"} if ctx["mode"] == "live" else {}

def _t(c):
    j = hub.Http("calendly", "live").req("GET", f"{API}/users/me", headers={"Authorization": f"Bearer {c['token']}"}) or {}
    return True, f"Calendly account {(j.get('resource') or {}).get('name') or ''} connected".strip()

connections.CONN.setdefault("calendly", dict(
    label="Calendly (booking links)", rows=[], login="Your Calendly account",
    how="Calendly → Integrations & apps → API and webhooks → Personal access tokens → Generate new token. Paste it here.",
    fields=[F("token", "Personal access token"),
            F("webhook_signing_key", "Webhook signing key (optional: lets a signed Calendly webhook confirm funnel bookings)", required=False)], test=_t))

def _me(h, ctx):
    r = (h.req("GET", f"{API}/users/me", headers=_H(ctx)) or {}).get("resource") or {}
    if not r.get("uri"): raise hub.ExError("Calendly didn't return your account.", "Reconnect Calendly with a fresh personal access token.", "auth")
    return r

def _types(h, ctx):
    me = _me(h, ctx)
    j = h.req("GET", f"{API}/event_types", headers=_H(ctx), params={"user": me["uri"], "active": "true", "count": 50}) or {}
    rows = [{"name": e.get("name"), "minutes": e.get("duration"), "link": e.get("scheduling_url"), "uri": e.get("uri")}
            for e in j.get("collection") or [] if e.get("active", True)]
    return me, rows

def run_types(h, p, ctx):
    me, rows = _types(h, ctx)
    return {"rows": rows, "page": me.get("scheduling_url")}

def _match(rows, want):
    if not want: return rows[0] if len(rows) == 1 else None
    w = set(re.findall(r"[a-z0-9]+", want.lower())) - {"call", "a", "the", "my", "min", "minute", "minutes"}
    best = max(rows, key=lambda r: len(w & set(re.findall(r"[a-z0-9]+", (r["name"] or "").lower()))), default=None)
    return best if best and w & set(re.findall(r"[a-z0-9]+", (best["name"] or "").lower())) else None

def run_link(h, p, ctx):
    _, rows = _types(h, ctx)
    if not rows: raise hub.ExError("You have no active Calendly event types.", "Create one in Calendly (e.g. 'Strategy Call'), then ask again.", "not_found")
    e = _match(rows, p.get("event"))
    if not e: raise hub.ExError("Which event type?" if not p.get("event") else f"No Calendly event type matches '{p['event']}'.",
                                "Pick one of: " + ", ".join(r["name"] for r in rows[:6]), "invalid")
    if not p.get("single_use"): return {"event": e["name"], "minutes": e["minutes"], "link": e["link"], "single_use": False}
    j = h.req("POST", f"{API}/scheduling_links", headers=_H(ctx), json_body={"max_event_count": 1, "owner": e["uri"], "owner_type": "EventType"}) or {}
    url = (j.get("resource") or {}).get("booking_url")
    if not url: raise hub.ExError("Calendly didn't return a booking link.", "Try again in a minute.", "provider")
    return {"event": e["name"], "minutes": e["minutes"], "link": url, "single_use": True}

def run_find(h, p, ctx):
    """Authenticated read-back (GET only) of a guest's active scheduled events on THIS Calendly account. Funnel bookings move to
    confirmed only from a live answer here (or a signed webhook); a practice answer never confirms anything."""
    email = str(p.get("email") or "").strip().lower()
    if "@" not in email: raise hub.ExError("I need the guest's email to look up their booking.", "Add it and ask again.", "invalid")
    me = _me(h, ctx)
    j = h.req("GET", f"{API}/scheduled_events", headers=_H(ctx), params={"user": me["uri"], "invitee_email": email, "status": "active", "count": 20}) or {}
    rows = [{"uri": ev.get("uri"), "start_time": ev.get("start_time"), "end_time": ev.get("end_time"), "name": ev.get("name"), "status": ev.get("status")}
            for ev in j.get("collection") or [] if ev.get("uri") and ev.get("status", "active") == "active"]
    return {"events": rows, "account": me.get("uri"), "authenticated": ctx["mode"] == "live" and h.mode == "live", "email": email}

def practice(method, url, body):
    if url.endswith("/users/me"): return {"resource": {"uri": "https://api.calendly.com/users/PRACTICE", "name": "Practice account", "scheduling_url": "https://calendly.com/practice-only"}}
    if "/event_types" in url:
        return {"collection": [{"name": n, "duration": d, "active": True, "uri": f"https://api.calendly.com/event_types/P{i}", "scheduling_url": f"https://calendly.com/practice-only/{s}"}
                               for i, (n, d, s) in enumerate([("Strategy Call", 30, "strategy-call"), ("Discovery Call", 15, "discovery-call"), ("Onboarding Session", 60, "onboarding")])]}
    if url.endswith("/scheduled_events"): return {"collection": []}   # the simulator never invents a guest's booking
    if url.endswith("/scheduling_links"): return {"resource": {"booking_url": "https://calendly.com/d/practice-single-use", "owner_type": "EventType"}}
    return {}

hub.area("calendly", "Calendly", "calendly", {
    "event_types": {"gate": None, "run": run_types, "describe": lambda p: "Read your active Calendly event types and their booking links"},
    "link": {"gate": None, "run": run_link,
             "describe": lambda p: f"Get {'a single-use' if p.get('single_use') else 'the'} Calendly booking link" + (f" for '{p['event']}'" if p.get("event") else "")},
    "find_booking": {"gate": None, "run": run_find, "describe": lambda p: f"Read back {p.get('email') or 'a guest'}'s scheduled Calendly events (read only)"},
}, practice, live_note="Only reads your event types and makes booking links; nothing is sent to anyone.", test=_t)

# ------------------------------------------------------------------ chat
def chat(X):
    R = re.compile(r"\bcalendly\b", re.I)
    R_ONE = re.compile(r"\b(?:single[- ]use|one[- ]time|one[- ]off|unique|just for (?:him|her|them))\b", re.I)
    R_FOR = re.compile(r"\b(?:for|to)\s+(?:my\s+|the\s+|a\s+|an\s+)?([A-Za-z][\w '-]{2,40}?)(?:\s+(?:call|session|meeting))?\s*(?:$|[.?!,]|\b(?:link|on|in|from)\b)", re.I)

    def t_links(turn, sid, c, user):
        a = hub.propose("calendly", "event_types", {}, user, turn.tid)
        if a["status"] != "done": X.action_card(turn, a, user); turn.say((a.get("error") or {}).get("message") or "Couldn't read Calendly."); return {"tool": "calendly_links", "final": True}
        rows = a["result"]["rows"]
        X.table_card(turn, "calendly", "Your Calendly booking links", [["name", "Event"], ["minutes", "Mins"], ["link", "Link"]], rows, X.mode_line("calendly"))
        turn.step(sid, label=f"Found {len(rows)} Calendly event types", status="done")
        turn.say((f"Here are your {len(rows)} booking links. Say 'one-time Calendly link for {rows[0]['name']}' for a link that works once." if rows else
                  "No active event types in Calendly yet.") + " " + X.mode_line("calendly"))
        return {"tool": "calendly_links", "final": True}

    def t_link(turn, sid, c, user):
        t = turn.user_text; m = R_FOR.search(re.sub(r"\bcalendly\b", "", t, flags=re.I))
        ev = (m.group(1).strip() if m else "") or None
        if ev and re.fullmatch(r"(?:it|this|that|them|him|her|me|lead|leads|a lead|booking|bookings|the lead)", ev, re.I): ev = None
        a = hub.propose("calendly", "link", {"event": ev, "single_use": bool(R_ONE.search(t))}, user, turn.tid)
        X.action_card(turn, a, user)
        if a["status"] != "done":
            e = a.get("error") or {}; _setup = e.get("kind") == "setup"
            turn.step(sid, label="Calendly needs connecting" if _setup else "Calendly link: stopped", status="blocked" if _setup else "failed", detail=(e.get("message") or "")[:200])
            turn.say(f"{e.get('message', 'It stopped.')} {'' if e.get('kind') == 'setup' else e.get('fix', '')}".strip()); return {"tool": "calendly_link", "final": True}
        r = a["result"]; turn.step(sid, label=f"Calendly link: {r['event']}", status="done")
        turn.say(f"{'Single-use' if r['single_use'] else 'Booking'} link for {r['event']} ({r['minutes']} min): {r['link']}. I haven't sent it to anyone; paste it where you need it. {X.mode_line('calendly')}")
        return {"tool": "calendly_link", "final": True}

    R_ASK = re.compile(r"\bcalendly\s+(?:booking\s+)?(?:links?|urls?|event types?)\b|\b(?:my|our|a|the|new|single[- ]use|one[- ]time|one[- ]off|unique)\s+(?:[\w-]+\s+){0,2}calendly\b", re.I)

    def fast(t, tid, user):
        # only short requests about the owner's own Calendly; never a DM/script that merely contains a calendly.com link
        if len(t) > 160 or "calendly.com" in t.lower() or not R_ASK.search(t): return None
        if re.search(r"\b(?:connect|set ?up|hook up|disconnect)\b\s+(?:my\s+)?calendly\b", t, re.I): return None
        if re.search(r"\b(?:how|why|should)\b", t, re.I) and "?" in t: return None
        go = lambda tool: ({"action": "tools", "say": "", "calls": [{"tool": tool}]}, "fast")
        if re.search(r"\b(?:links|event types|all)\b", t, re.I) and not R_ONE.search(t): return go("calendly_links")
        return go("calendly_link")
    X.add_area_chat({"calendly_links": t_links, "calendly_link": t_link}, "Calendly", fast,
                    "- calendly_links: list the owner's Calendly event types and booking links. calendly_link: one event type's booking link, or a single-use link (nothing is sent). args: none")
