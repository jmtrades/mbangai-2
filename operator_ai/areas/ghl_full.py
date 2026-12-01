"""GoHighLevel (LeadConnector API v2, Version 2021-07-28) with a sub-account Private Integration token.
Ungated (inside your own CRM, nothing goes to anyone): upsert contacts, add tags, read pipelines/opportunities, create or move opportunities.
Gated (reaches a person): enrol a contact in a workflow (its automations send), send an SMS/email from the conversation, book an appointment."""
import datetime as dt, re, uuid
from .. import connections, exec_hub as hub
from ..live import ghl_http
from .. import booking_notify as BN

B = ghl_http.BASE   # S1: the host is named in live/ghl_http.py only
F = connections.F
EMAIL = re.compile(r"[\w.+'-]+@[\w-]+(?:\.[\w-]+)+")

def _t(c):
    h = hub.Http("ghl_full", "live"); j = api(h, c, "GET", f"/locations/{c['location_id']}")
    return True, f"sub-account '{(j.get('location') or {}).get('name', '?')}' reachable"

connections.CONN.setdefault("ghl_full", dict(
    label="GoHighLevel (contacts, pipeline, workflows, messages, appointments)", rows=[], login="GoHighLevel sub-account admin",
    how="In the sub-account: Settings > Private Integrations > Create, tick contacts, opportunities, workflows, conversations/message, "
        "calendars/events and locations (read). Copy the token. Location id is in Settings > Business Profile. "
        "Adding contacts and moving deals happen straight away; workflow enrolments, messages and bookings wait for your tap.",
    fields=[F("token", "Private Integration token"), F("location_id", "Location (sub-account) id", False)], test=_t))

def api(h, c, method, path, body=None, params=None):
    if h.mode == "live":   # WIRING 2026-11-23: in the owner / test workspace only the sandbox location (Alderstone is never reached)
        from .. import test_accounts as TA
        why = TA.ghl_location_reason(c.get("location_id"))
        if why: raise hub.ExError(why, "Connect the MBang AI Sandbox location instead.", "blocked")
        try: ghl_http.check(ghl_http.url(path), params, body, c.get("location_id"), "ex:ghl_full")   # S1: path, query, body and stored location
        except ghl_http.Refused as e: raise hub.ExError(str(e), "Connect the MBang AI Sandbox location instead.", "blocked", 403) from None
    hd = ghl_http.headers(c.get("token")) if h.mode == "live" else {}
    return h.req(method, ghl_http.url(path), headers=hd, json_body=body, params=params) or {}

def _loc(ctx): return ctx["conn"].get("location_id") if ctx["mode"] == "live" else "practiceLoc"

def run_upsert(h, p, ctx):
    if not (p.get("email") or p.get("phone")): raise hub.ExError("A contact needs an email or a phone number.", "Add one and ask again.", "invalid")
    body = {"locationId": _loc(ctx), **{k: p[k] for k in ("firstName", "lastName", "email", "phone", "source") if p.get(k)}, "tags": p.get("tags") or []}
    j = api(h, ctx["conn"], "POST", "/contacts/upsert", body)
    return {"contact_id": (j.get("contact") or {}).get("id"), "new": bool(j.get("new")), "tags": body["tags"]}

def run_tag(h, p, ctx):
    api(h, ctx["conn"], "POST", f"/contacts/{p['contact_id']}/tags", {"tags": p["tags"]}); return {"tagged": p["tags"]}

def run_pipeline(h, p, ctx):
    pipes = api(h, ctx["conn"], "GET", "/opportunities/pipelines", params={"locationId": _loc(ctx)}).get("pipelines") or []
    rows = []
    for pl in pipes[:3]:
        ops = api(h, ctx["conn"], "GET", "/opportunities/search", params={"location_id": _loc(ctx), "pipeline_id": pl["id"], "status": "open", "limit": 100}).get("opportunities") or []
        for st in pl.get("stages") or []:
            mine = [o for o in ops if o.get("pipelineStageId") == st["id"]]
            rows.append({"pipeline": pl["name"], "stage": st["name"], "stage_id": st["id"], "pipeline_id": pl["id"], "deals": len(mine), "value": round(sum(float(o.get("monetaryValue") or 0) for o in mine), 2)})
    return {"rows": rows}

def run_opportunity(h, p, ctx):
    if p.get("opportunity_id"):
        api(h, ctx["conn"], "PUT", f"/opportunities/{p['opportunity_id']}", {"pipelineStageId": p["stage_id"], **({"status": p["status"]} if p.get("status") else {})})
        return {"moved": p["opportunity_id"], "stage_id": p["stage_id"]}
    j = api(h, ctx["conn"], "POST", "/opportunities/", {"locationId": _loc(ctx), "pipelineId": p["pipeline_id"], "pipelineStageId": p["stage_id"], "name": p["name"],
                                                        "status": "open", "contactId": p["contact_id"], **({"monetaryValue": p["value"]} if p.get("value") else {})})
    return {"opportunity_id": (j.get("opportunity") or {}).get("id")}

def _workflow_id(h, ctx, p):
    if p.get("workflow_id"): return p["workflow_id"], p.get("workflow_name")
    wfs = api(h, ctx["conn"], "GET", "/workflows/", params={"locationId": _loc(ctx)}).get("workflows") or []
    want = (p.get("workflow_name") or "").lower()
    hit = [w for w in wfs if want and want in (w.get("name") or "").lower() and w.get("status") == "published"]
    if not hit: raise hub.ExError(f"No published workflow called '{p.get('workflow_name')}'.", "Published workflows: " + ", ".join(w.get("name", "?") for w in wfs if w.get("status") == "published")[:300], "not_found")
    return hit[0]["id"], hit[0]["name"]

def run_enroll(h, p, ctx):
    wid, name = _workflow_id(h, ctx, p); done = []
    for cid in p["contact_ids"]:
        api(h, ctx["conn"], "POST", f"/contacts/{cid}/workflow/{wid}", {"eventStartTime": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")}); done.append(cid)
    return {"workflow": name, "enrolled": len(done)}

def run_message(h, p, ctx):
    t = p.get("type", "SMS")
    if t not in ("SMS", "Email"): raise hub.ExError("Message type must be SMS or Email.", "", "invalid")
    msg = str(p.get("message") or "").strip()
    if not msg: raise hub.ExError("The message is empty.", "", "invalid")
    if t == "SMS" and not re.search(r"\bstop\b", msg, re.I): msg += " Reply STOP to opt out."
    body = {"type": t, "contactId": p["contact_id"], "message": msg, **({"subject": p.get("subject") or "A quick note", "html": msg.replace("\n", "<br>")} if t == "Email" else {})}
    j = api(h, ctx["conn"], "POST", "/conversations/messages", body)
    return {"message_id": j.get("messageId"), "type": t}

def prep_message(p):
    """S2: the opt-out line an SMS always carries is part of the payload the owner approves (it used to be added after the tap)."""
    msg = str(p.get("message") or "").strip()
    if msg and p.get("type", "SMS") == "SMS" and not re.search(r"\bstop\b", msg, re.I): p["message"] = msg + " Reply STOP to opt out."
    return p

def run_note(h, p, ctx):
    """Phase 1: an approved CRM note on one contact (nothing is messaged)."""
    txt = str(p.get("body") or "").strip()
    if not p.get("contact_id") or not txt: raise hub.ExError("A CRM note needs the contact and some text.", "Add them and ask again.", "invalid")
    j = api(h, ctx["conn"], "POST", f"/contacts/{p['contact_id']}/notes", {"body": txt[:5000]})
    nid = (j.get("note") or {}).get("id") or j.get("id")
    if not nid: raise hub.ExError("The CRM answered without a note id, so it's unknown whether the note was saved.", "Check the contact before trying again.", "unknown")
    return {"note_id": nid}

def prep_book(p):
    """S3: the notify choice is part of the payload the owner approves (default: nobody in the sandbox, the owner's choice elsewhere)."""
    p["notify"] = BN.resolve(p.get("notify")); return p

def _book_times(p):
    s = dt.datetime.fromisoformat(str(p["start"]).replace("Z", "+00:00")); return s, s + dt.timedelta(minutes=int(p.get("minutes") or 30))

def run_book(h, p, ctx):
    s, e = _book_times(p)
    j = api(h, ctx["conn"], "POST", "/calendars/events/appointments", {"calendarId": p["calendar_id"], "locationId": _loc(ctx), "contactId": p["contact_id"],
                                                                      "startTime": BN.iso(s), "endTime": BN.iso(e), "title": p.get("title") or "Call", "appointmentStatus": "confirmed",
                                                                      "toNotify": BN.resolve(p.get("notify"))})   # S3: always sent; HighLevel's own default is true
    return {"appointment_id": j.get("id"), "start": BN.iso(s), "notified": BN.resolve(p.get("notify"))}

def _contact_line(h, c, cid):
    ct = api(h, c, "GET", f"/contacts/{cid}").get("contact") or {}
    nm = " ".join(x for x in (ct.get("firstName"), ct.get("lastName")) if x).strip() or ct.get("contactName") or ""
    return f"Contact: {nm} <{ct.get('email') or 'no email on file'}>" if (nm or ct.get("email")) else "Contact: found, no name or email on file"

def shown_book(h, p, ctx):
    """S3: the booking card names the calendar, the time in the workspace timezone (zone labelled) and the person, not just ids."""
    out = []
    cals = api(h, ctx["conn"], "GET", "/calendars/", params={"locationId": _loc(ctx)}).get("calendars") or []
    cal = next((c for c in cals if c.get("id") == p.get("calendar_id")), None)
    if not cal: raise hub.ExError("That calendar isn't in this GoHighLevel location, so nothing was booked or queued.", "Pick one of: " + ", ".join(c.get("name") or "?" for c in cals)[:200], "invalid")
    s, e = _book_times(p)
    out += [f"Calendar: {cal.get('name')}", "When: " + BN.when_line(s, e), _contact_line(h, ctx["conn"], p["contact_id"])]
    return out

def practice(method, url, body):
    p = url.replace(B, "")
    if p.startswith("/contacts/") and p.endswith("/notes"): return {"note": {"id": f"nt_{uuid.uuid4().hex[:8]}"}}
    if p == "/contacts/upsert": return {"new": True, "contact": {"id": f"ct_{uuid.uuid4().hex[:8]}"}}
    if p.startswith("/opportunities/pipelines"):
        return {"pipelines": [{"id": "pl1", "name": "Demo: Sales", "stages": [{"id": "s1", "name": "New lead"}, {"id": "s2", "name": "Booked call"}, {"id": "s3", "name": "Won"}]}]}
    if p.startswith("/opportunities/search"):
        return {"opportunities": [{"id": "o1", "pipelineStageId": "s1", "monetaryValue": 0}, {"id": "o2", "pipelineStageId": "s1"}, {"id": "o3", "pipelineStageId": "s2", "monetaryValue": 0}]}
    if p.startswith("/workflows"): return {"workflows": [{"id": "wf1", "name": "Demo: New lead nurture", "status": "published"}, {"id": "wf2", "name": "Draft flow", "status": "draft"}]}
    if p == "/opportunities/": return {"opportunity": {"id": f"op_{uuid.uuid4().hex[:8]}"}}
    if p == "/conversations/messages": return {"messageId": f"msg_{uuid.uuid4().hex[:8]}"}
    if p.startswith("/calendars/events/appointments"): return {"id": f"ap_{uuid.uuid4().hex[:8]}"}
    return {}

hub.area("ghl_full", "GoHighLevel", "ghl_full", {
    "upsert_contact": {"gate": None, "run": run_upsert, "describe": lambda p: f"Add/update contact {p.get('email') or p.get('phone')}" + (f" tagged {', '.join(p.get('tags') or [])}" if p.get("tags") else "")},
    "tag": {"gate": "send", "run": run_tag, "describe": lambda p: f"Tag contact {p.get('contact_id')} with {', '.join(p.get('tags') or [])}"},
    "pipeline": {"gate": None, "run": run_pipeline, "describe": lambda p: "Read pipelines and open deals by stage"},
    "opportunity": {"gate": None, "run": run_opportunity, "describe": lambda p: f"{'Move' if p.get('opportunity_id') else 'Create'} deal {p.get('name') or p.get('opportunity_id')}"},
    "enroll": {"gate": "send", "run": run_enroll, "describe": lambda p: f"Enrol {len(p.get('contact_ids', []))} contact(s) in workflow '{p.get('workflow_name') or p.get('workflow_id')}' (its automations will message them)"},
    "message": {"gate": "send", "run": run_message, "prepare": prep_message, "describe": lambda p: f"Send {p.get('type', 'SMS')} to contact {p.get('contact_id')}: \"{str(p.get('message'))[:80]}\""},
    "note": {"gate": "send", "run": run_note, "describe": lambda p: f"Add a note to contact {p.get('contact_id')}: \"{str(p.get('body'))[:80]}\""},
    "book": {"gate": "send", "run": run_book, "prepare": prep_book, "shown": shown_book, "prospect_facing": lambda p: BN.resolve(p.get("notify")),
             "card_note": lambda p: BN.line(BN.resolve(p.get("notify"))),
             "describe": lambda p: f"Book '{p.get('title') or 'Call'}' at {p.get('start')} for contact {p.get('contact_id')}"},
}, practice, live_note="GHL has no sandbox: use a test sub-account first. Practice mode changes nothing.", test=_t)

# ------------------------------------------------------------------ chat
def chat(X):
    W = r"(?:ghl|gohighlevel|go ?high ?level|highlevel)"
    R_ADD = re.compile(r"\b(?:add|put|create|save)\b[^?!\n]{0,80}\b(?:to|in|into)\s+(?:my |the )?" + W + r"\b", re.I)
    R_PIPE = re.compile(r"\b(?:pipeline|deals|opportunities)\b", re.I)
    R_ENROLL = re.compile(r"\b(?:enrol|enroll|add|put|start)\b[^?!\n]{0,80}\b(?:in|into|on|to)\s+(?:the |my )?['\"]?([\w' -]{2,40}?)['\"]?\s+(?:workflow|automation)\b", re.I)
    HAS = re.compile(r"\b" + W + r"\b", re.I)

    def _contacts(text):
        tags = [t.strip() for t in re.findall(r"\btag(?:ged)?(?: (?:as|with))?\s+['\"]?([\w-]{2,30})", text, re.I)]   # S2: sent as typed (GoHighLevel lowercases on its side)
        return [{"email": e, "tags": tags} for e in dict.fromkeys(EMAIL.findall(text))]

    def t_add(turn, sid, c, user):
        if not X._owner_or_coach(turn, sid, user, "Changing the CRM"): return {"tool": "ghl_add", "final": True}
        cs = _contacts(turn.user_text)
        if not cs: turn.say("Who should I add? e.g. 'add sam@example.com to GHL tagged lead'."); return {"tool": "ghl_add", "final": True}
        out = [hub.propose("ghl_full", "upsert_contact", {**ct, "source": "MBang AI"}, user, turn.tid) for ct in cs]
        for a in out: X.action_card(turn, a, user)
        ok = [a for a in out if a["status"] == "done"]
        turn.step(sid, label=f"Added {len(ok)} contact(s) to GoHighLevel", status="done" if len(ok) == len(out) else "blocked")
        turn.say(f"Added {len(ok)} of {len(out)} to GoHighLevel. Nobody was messaged. {X.mode_line('ghl_full')}"); return {"tool": "ghl_add", "final": True}

    def t_pipe(turn, sid, c, user):
        a = hub.propose("ghl_full", "pipeline", {}, user, turn.tid)
        if a["status"] != "done": X.action_card(turn, a, user); turn.say((a.get("error") or {}).get("message") or "Couldn't read the pipeline."); return {"tool": "ghl_pipeline", "final": True}
        rows = a["result"]["rows"]
        X.table_card(turn, "ghl_full", "GoHighLevel pipeline · open deals", [["pipeline", "Pipeline"], ["stage", "Stage"], ["deals", "Deals"], ["value", "Value"]], rows, X.mode_line("ghl_full"))
        top = max(rows, key=lambda r: r["deals"]) if rows else None
        turn.step(sid, label=f"Pipeline: {sum(r['deals'] for r in rows)} open deals", status="done")
        turn.say(f"{sum(r['deals'] for r in rows)} open deals. Most are sitting in '{top['stage']}'." if top else "No pipelines found."); return {"tool": "ghl_pipeline", "final": True}

    def t_enroll(turn, sid, c, user):
        if not X._owner_or_coach(turn, sid, user, "Enrolling contacts"): return {"tool": "ghl_enroll", "final": True}
        m = R_ENROLL.search(turn.user_text); cs = _contacts(turn.user_text)
        if not (m and cs): turn.say("Say who and which workflow, e.g. 'add sam@example.com to the new lead nurture workflow in GHL'."); return {"tool": "ghl_enroll", "final": True}
        ids = []
        for ct in cs:
            a = hub.propose("ghl_full", "upsert_contact", {**ct, "source": "MBang AI"}, user, turn.tid)
            if a["status"] == "done": ids.append(a["result"]["contact_id"])
        a = X.propose_and_report(turn, sid, user, "ghl_full", "enroll", {"contact_ids": ids, "workflow_name": m.group(1).strip()}, "GHL workflow",
                                 lambda a: f"Enrolled under your standing permission. {X.mode_line('ghl_full')}")
        return {"tool": "ghl_enroll", "status": a["status"], "final": True}

    def fast(t, tid, user):
        go = lambda tool: ({"action": "tools", "say": "", "calls": [{"tool": tool}]}, "fast")
        if not HAS.search(t): return None
        if R_ENROLL.search(t): return go("ghl_enroll")
        if R_ADD.search(t) and EMAIL.search(t): return go("ghl_add")
        if R_PIPE.search(t): return go("ghl_pipeline")
    X.add_area_chat({"ghl_add": t_add, "ghl_pipeline": t_pipe, "ghl_enroll": t_enroll}, "GoHighLevel", fast,
                    "- ghl_add: add/update contacts (by email) in GoHighLevel with tags. ghl_pipeline: open deals by stage. ghl_enroll: enrol contacts in a named GHL workflow (one-tap). args: none")
