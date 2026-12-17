"""GoHighLevel (LeadConnector API v2, Version 2021-07-28) with a sub-account Private Integration token.
Ungated (inside your own CRM, nothing goes to anyone): upsert contacts, add tags, read pipelines/opportunities, create or move opportunities.
Gated (reaches a person): enrol a contact in a workflow (its automations send), send an SMS/email from the conversation, book an appointment."""
from .. import plurals as _pl
import datetime as dt, re, uuid
from .. import connections, exec_hub as hub
from ..live import ghl_http
from .. import booking_notify as BN

B = ghl_http.BASE   # S1: the host is named in live/ghl_http.py only
F = connections.F
EMAIL = re.compile(r"[\w.+'-]+@[\w-]+(?:\.[\w-]+)+")

def _t(c):
    h = hub.Http("ghl_full", "live"); j = api(h, c, "GET", f"/locations/{c['location_id']}")
    if not ghl_http.matches_location(j, c["location_id"]):
        return False, "GoHighLevel did not confirm the selected sub-account."
    return True, f"sub-account '{(j.get('location') or {}).get('name', '?')}' reachable"

# S9: there is ONE GoHighLevel card ("ghl" in connections.CONN). This area uses it; "ghl_full" is only an alias of the same vault entry.
def _tok(c): return c.get("private_token") or c.get("token")

def _mode():
    """S9: live when the one card is connected and the one live switch is on (adapters.ghl.live_switch, the same answer the goal
    engine and the voice setter get); otherwise the usual rule (a real workspace says 'setup' unless practice was chosen)."""
    from ..adapters import ghl as AG
    if connections.has("ghl") and AG.live_switch(): return "live"
    return "setup" if (hub._real() and not hub.practice_on("ghl_full")) else "practice"

def api(h, c, method, path, body=None, params=None):
    if h.mode == "live":   # WIRING 2026-11-23: in the owner / test workspace only the sandbox location (Alderstone is never reached)
        from .. import test_accounts as TA
        why = TA.ghl_location_reason(c.get("location_id"))
        if why: raise hub.ExError(why, "Connect the MBang AI Sandbox location instead.", "blocked")
        try: ghl_http.check(ghl_http.url(path), params, body, c.get("location_id"), "ex:ghl_full")   # S1: path, query, body and stored location
        except ghl_http.Refused as e: raise hub.ExError(str(e), "Connect the MBang AI Sandbox location instead.", "blocked", 403) from None
    hd = ghl_http.headers(_tok(c)) if h.mode == "live" else {}
    return h.req(method, ghl_http.url(path), headers=hd, json_body=body, params=params) or {}

def _loc(ctx): return ctx["conn"].get("location_id") if ctx["mode"] == "live" else "practiceLoc"

# ---- S12: every op checks its ids BEFORE it is queued or run (non-empty strings, an id shape, never "None"/"null"); a contact id is
# then resolved with GET /contacts/{id} in the allowlisted location before any card is made, and the card names the person.
_BAD_ID = {"", "none", "null", "undefined", "nan"}
_ID = re.compile(r"^[A-Za-z0-9_-]{2,64}$")
_WHAT = {"contact_id": "the contact", "calendar_id": "the calendar", "pipeline_id": "the pipeline", "stage_id": "the pipeline stage", "opportunity_id": "the deal", "workflow_id": "the workflow"}
def id_ok(v): return isinstance(v, str) and v.strip().lower() not in _BAD_ID and bool(_ID.match(v.strip()))
def _need(p, *keys):
    for k in keys:
        if not id_ok(p.get(k)):
            got = "nothing" if p.get(k) in (None, "") else repr(str(p.get(k))[:20])
            lead = "This needs a recipient: the contact" if k == "contact_id" else f"This needs {_WHAT.get(k, k)}"   # audit item 3's words for a send with nobody to send it to
            raise hub.ExError(f"{lead} ({k}) as a real GoHighLevel id, and it got {got}, so nothing was queued, sent or changed.",
                              "Tell me who or what it is for (an email I can look up works) and ask again.", "invalid", 422)
def v_tag(p):
    _need(p, "contact_id")
    if not [t for t in (p.get("tags") or []) if str(t).strip()]: raise hub.ExError("A tag change needs at least one tag, so nothing was queued.", "Say which tag to add.", "invalid", 422)
def v_note(p): _need(p, "contact_id")
def v_message(p): _need(p, "contact_id")
def v_book(p):
    _need(p, "calendar_id", "contact_id")
    try: _book_times(p)
    except Exception: raise hub.ExError("The booking needs a start time I can read (ISO 8601), so nothing was queued.", "Pick one of the free slots and ask again.", "invalid", 422) from None
def v_enroll(p):
    ids = p.get("contact_ids")
    if not isinstance(ids, list) or not ids or not all(id_ok(x) for x in ids):
        raise hub.ExError("Enrolling needs at least one real GoHighLevel contact id, and one was missing or empty, so nothing was queued or sent.", "Tell me who to enrol and ask again.", "invalid", 422)
    if p.get("workflow_id") is not None: _need(p, "workflow_id")
    elif not str(p.get("workflow_name") or "").strip(): raise hub.ExError("Enrolling needs the workflow's name, so nothing was queued.", "Say which workflow.", "invalid", 422)
def v_opportunity(p):
    if p.get("opportunity_id") not in (None, ""): _need(p, "opportunity_id", "stage_id")
    else:
        _need(p, "pipeline_id", "stage_id", "contact_id")   # a deal always belongs to a contact (GoHighLevel itself accepts a null one)
        if not str(p.get("name") or "").strip(): raise hub.ExError("A new deal needs a name, so nothing was created.", "Give the deal a name.", "invalid", 422)
def shown_contact(h, p, ctx): return [_contact_line(h, ctx["conn"], p["contact_id"])]
def shown_contacts(h, p, ctx): return [_contact_line(h, ctx["conn"], cid) for cid in p["contact_ids"][:25]]
def shown_opportunity(h, p, ctx): return [] if p.get("opportunity_id") else [_contact_line(h, ctx["conn"], p["contact_id"])]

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

def run_task(h, p, ctx):
    """t941u: a task on one contact (POST /contacts/{id}/tasks), due date ISO 8601 (default tomorrow 09:00 UTC). Internal: nobody is messaged."""
    title = str(p.get("title") or "").strip()
    if not p.get("contact_id") or not title: raise hub.ExError("A CRM task needs the contact and a title.", "Add them and ask again.", "invalid")
    due = str(p.get("due") or p.get("due_date") or "").strip()
    if due:
        try: dt.datetime.fromisoformat(due.replace("Z", "+00:00"))
        except ValueError: raise hub.ExError("The task's due date must be a date/time I can read (ISO 8601).", "For example 2026-12-08T09:00:00Z.", "invalid") from None
    else: due = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=1)).replace(hour=9, minute=0, second=0, microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")
    j = api(h, ctx["conn"], "POST", f"/contacts/{p['contact_id']}/tasks", {"title": title[:200], "body": str(p.get("body") or "")[:2000], "dueDate": due, "completed": False})
    tid = (j.get("task") or {}).get("id") or j.get("id")
    if not tid: raise hub.ExError("The CRM answered without a task id, so it's unknown whether the task was saved.", "Check the contact before trying again.", "unknown")
    return {"task_id": tid, "due": due}
def v_task(p): _need(p, "contact_id")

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
    # S12: the slot must still be free in GoHighLevel's own answer before a card is made (a taken slot is refused here, not after the tap)
    day = api(h, ctx["conn"], "GET", f"/calendars/{p['calendar_id']}/free-slots",
              params={"startDate": int((s - dt.timedelta(hours=12)).timestamp() * 1000), "endDate": int((s + dt.timedelta(hours=12)).timestamp() * 1000), "timezone": BN.tz_name()})
    free = [x for k, v in (day or {}).items() if re.match(r"^\d{4}-\d{2}-\d{2}$", str(k)) and isinstance(v, dict) for x in v.get("slots") or []]
    def _same(x):
        try: return abs(dt.datetime.fromisoformat(str(x).replace("Z", "+00:00")).timestamp() - s.timestamp()) < 60
        except Exception: return False
    if not any(_same(x) for x in free):
        raise hub.ExError("That slot is no longer free on that calendar, so nothing was booked or queued.", "Ask for free slots and pick another.", "slot_taken", 409)
    out += [f"Calendar: {cal.get('name')}", "When: " + BN.when_line(s, e), _contact_line(h, ctx["conn"], p["contact_id"])]
    return out

# Phase H, part 2: read a CRM write back (one GET through api(), so the same location checks apply) before chat says it was done.
def _gone(what): return hub.ExError(f"Your CRM doesn't show that {what}.", "Check the contact in your CRM.", "not_found")

def verify_upsert(h, p, res, ctx):
    cid = str(res.get("contact_id") or "")
    if not cid or str((api(h, ctx["conn"], "GET", f"/contacts/{cid}").get("contact") or {}).get("id") or "") != cid: raise _gone("contact")
    return {}

def verify_tag(h, p, res, ctx):
    ct = api(h, ctx["conn"], "GET", f"/contacts/{p['contact_id']}").get("contact") or {}
    have = {str(t).strip().lower() for t in ct.get("tags") or []}   # GoHighLevel lowercases tags on its side
    if str(ct.get("id") or "") != str(p["contact_id"]) or any(str(t).strip().lower() not in have for t in res.get("tagged") or [] if str(t).strip()): raise _gone("tag on the contact")
    return {}

def verify_opportunity(h, p, res, ctx):
    oid = str(res.get("opportunity_id") or res.get("moved") or "")
    o = (api(h, ctx["conn"], "GET", f"/opportunities/{oid}").get("opportunity") or {}) if oid else {}
    if not oid or str(o.get("id") or "") != oid: raise hub.ExError("Your CRM doesn't show that deal.", "Check the pipeline in your CRM.", "not_found")
    if str(o.get("pipelineStageId") or "") != str(p.get("stage_id") or ""): raise hub.ExError("Your CRM shows the deal, but not in the new stage yet.", "Check the pipeline in your CRM.", "provider", retry=True)   # the deal is there: accepted, not double-checked
    return {}

def verify_task(h, p, res, ctx):
    tid = str(res.get("task_id") or ""); j = api(h, ctx["conn"], "GET", f"/contacts/{p['contact_id']}/tasks/{tid}") if tid else {}
    if not tid or str((j.get("task") or j).get("id") or "") != tid: raise _gone("task")
    return {}

def verify_note(h, p, res, ctx):
    nid = str(res.get("note_id") or ""); j = api(h, ctx["conn"], "GET", f"/contacts/{p['contact_id']}/notes/{nid}") if nid else {}
    if not nid or str((j.get("note") or j).get("id") or "") != nid: raise _gone("note")
    return {}

def practice(method, url, body):
    p = url.replace(B, "")
    if p.startswith("/contacts/") and p.endswith("/notes"): return {"note": {"id": f"nt_{uuid.uuid4().hex[:8]}"}}
    if p.startswith("/contacts/") and p.endswith("/tasks"): return {"task": {"id": f"tk_{uuid.uuid4().hex[:8]}"}}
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

hub.area("ghl_full", "GoHighLevel", "ghl", {
    "upsert_contact": {"gate": None, "run": run_upsert, "verify": verify_upsert, "describe": lambda p: f"Add/update contact {p.get('email') or p.get('phone')}" + (f" tagged {', '.join(p.get('tags') or [])}" if p.get("tags") else "")},
    "tag": {"gate": "send", "run": run_tag, "verify": verify_tag, "validate": v_tag, "shown": shown_contact, "describe": lambda p: f"Tag contact {p.get('contact_id')} with {', '.join(p.get('tags') or [])}"},
    "pipeline": {"gate": None, "run": run_pipeline, "describe": lambda p: "Read pipelines and open deals by stage"},
    "opportunity": {"gate": None, "run": run_opportunity, "verify": verify_opportunity, "validate": v_opportunity, "shown": shown_opportunity, "describe": lambda p: f"{'Move' if p.get('opportunity_id') else 'Create'} deal {p.get('name') or p.get('opportunity_id')}"},
    "enroll": {"gate": "send", "run": run_enroll, "no_verify": "The CRM has no read that shows which workflows a contact is enrolled in.", "validate": v_enroll, "shown": shown_contacts, "describe": lambda p: f"Enrol {_pl.n(len(p.get('contact_ids', [])), 'contact')} in workflow '{p.get('workflow_name') or p.get('workflow_id')}' (its automations will message them)"},
    "message": {"gate": "send", "run": run_message, "no_verify": "Reading a sent message back needs a CRM permission (conversations/message.readonly) this connection does not ask for.", "prepare": prep_message, "validate": v_message, "shown": shown_contact, "describe": lambda p: f"Send {p.get('type', 'SMS')} to contact {p.get('contact_id')}: \"{str(p.get('message'))[:80]}\""},
    "add_task": {"gate": "write", "run": run_task, "verify": verify_task, "validate": v_task, "shown": shown_contact, "describe": lambda p: f"Add task '{p.get('title')}' on contact {p.get('contact_id')}"},
    "note": {"gate": "write", "run": run_note, "verify": verify_note, "validate": v_note, "shown": shown_contact, "describe": lambda p: f"Add a note to contact {p.get('contact_id')}: \"{str(p.get('body'))[:80]}\""},
    "book": {"gate": "send", "run": run_book, "no_verify": "Reading an appointment back needs a CRM permission (calendars/events.readonly) this connection does not ask for.", "prepare": prep_book, "validate": v_book, "shown": shown_book, "prospect_facing": lambda p: BN.resolve(p.get("notify")),
             "card_note": lambda p: BN.line(BN.resolve(p.get("notify"))),
             "describe": lambda p: f"Book '{p.get('title') or 'Call'}' at {p.get('start')} for contact {p.get('contact_id')}"},
}, practice, live_note="GHL has no sandbox: use a test sub-account first. Practice mode changes nothing. " + connections.GHL_POLICY_TEXT, test=_t, mode_fn=_mode)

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
        ok = [a for a in out if a["status"] == "done"]; wait = [a for a in out if a["status"] == "awaiting"]
        if wait:   # S9: on the live account an internal CRM change waits for one tap (unless standing permission for internal changes is on)
            turn.step(sid, label=f"{_pl.n(len(wait), 'contact change')} waiting for your approval", status="done")
            turn.say((f"Added {len(ok)} to GoHighLevel. " if ok else "") + f"{len(wait)} contact{'s are' if len(wait) != 1 else ' is'} ready to add and waiting for your approval "
                     f"(an internal CRM change on your live GoHighLevel: nothing is added until you tap Approve). Nobody is messaged either way. {X.mode_line('ghl_full', pending=True)}")
            return {"tool": "ghl_add", "status": "awaiting", "final": True}
        turn.step(sid, label=f"Added {_pl.n(len(ok), 'contact')} to GoHighLevel", status="done" if len(ok) == len(out) else "blocked")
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
        ids = []; held = 0
        try:
            from .. import crm as _crm
            _p = _crm.provider()
        except Exception: _p = None
        for ct in cs:
            have = None
            try: have = _p.find(email=ct["email"]) if _p else None   # S9/S12: someone already in the CRM is enrolled by their real id
            except Exception: have = None
            if have: ids.append(have["id"]); continue
            a = hub.propose("ghl_full", "upsert_contact", {**ct, "source": "MBang AI"}, user, turn.tid)
            if a["status"] == "done": ids.append(a["result"]["contact_id"])
            elif a["status"] == "awaiting": held += 1; X.action_card(turn, a, user)
        if not ids:
            turn.step(sid, label="Nobody to enrol yet", status="done")
            turn.say((f"{held} contact{'s are' if held != 1 else ' is'} not in GoHighLevel yet: adding them is waiting for your approval. Approve that first, then ask me to enrol them. "
                      if held else "I couldn't find or add those contacts in GoHighLevel, so there is nobody to enrol. ") + "Nobody was enrolled or messaged.")
            return {"tool": "ghl_enroll", "status": "awaiting" if held else "failed", "final": True}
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
