"""G30: the member's weekly report runs and arrives on its own.

  * schedule  a default 'weekly_report' schedule (Monday 08:00 UK time, the scheduler's clock) is created when the member finishes or
              skips onboarding (member_onboard), and once for any member who finished before this existed (the next time their
              onboarding state loads). It is an ordinary schedule: the member can pause or delete it, and a deleted one is not recreated.
  * build     deterministic, no AI, no credits: only measured numbers from the workspace, each with where it came from and when.
              A number with no record says "no record", never 0; a measured zero is a measurement.
  * deliver   saved as a Deliverable, an in-app notification on the bell, and an OPTIONAL email copy to the member drafted into the
              approval queue (never sent on its own; approving sends it through the connected email like every other draft).
  * once      one report per member per week, however often the ticker or a retry runs (action_safety.once).
"""
import datetime as dt, json, re, time
from zoneinfo import ZoneInfo

from . import db

KIND = "weekly_report"
TZ = ZoneInfo("Europe/London")
TITLE = "Weekly report"
NO_RECORD = "no record"
_EMAIL = re.compile(r"^[^@\s<>]+@[^@\s<>]+\.[a-z]{2,}$", re.I)


def _has(table):
    try: return bool(db.q("SELECT name FROM sqlite_master WHERE name=?", (table,), one=True))
    except Exception: return False


def window(now=None):
    """The 7 days up to `now` (UK local days, DST-safe): (start_ts, end_ts, label)."""
    end = dt.datetime.fromtimestamp(now or time.time(), TZ)
    start = (end - dt.timedelta(days=7)).replace(hour=0, minute=0, second=0, microsecond=0)
    return start.timestamp(), end.timestamp(), f"{start.strftime('%a %d %b')} to {end.strftime('%a %d %b %Y')}"


def _iso(ts): return dt.datetime.fromtimestamp(ts, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _num(name, value, source, as_of, note=""):
    return {"name": name, "value": value if value is not None else NO_RECORD, "source": source, "as_of": _iso(as_of), **({"note": note} if note else {})}


def numbers(username, now=None):
    """Every figure in the report, with provenance. Missing tables / check-ins are 'no record'."""
    s, e, _ = window(now); out = []
    if _has("leads"):
        n = db.q("SELECT COUNT(*) n FROM leads WHERE CAST(created AS REAL)>=? AND CAST(created AS REAL)<=? AND COALESCE(demo,0)=0", (s, e), one=True)["n"]
        out.append(_num("New leads", int(n), "your Leads (date added)", e))
        hot = db.q("SELECT COUNT(*) n FROM leads WHERE CAST(created AS REAL)>=? AND CAST(created AS REAL)<=? AND COALESCE(demo,0)=0 AND tier='hot'", (s, e), one=True)["n"]
        out.append(_num("New hot leads", int(hot), "your Leads (tier)", e))
    else:
        out.append(_num("New leads", None, "your Leads", e, "no leads recorded yet"))
    if _has("bookings"):
        b = db.q("SELECT COUNT(*) n FROM bookings WHERE state='confirmed' AND updated>=? AND updated<=? AND COALESCE(mode,'')='live'", (s, e), one=True)["n"]
        out.append(_num("Calls booked on your calendar", int(b), "your connected calendar (confirmed bookings)", e))
    else:
        out.append(_num("Calls booked on your calendar", None, "your connected calendar", e, _gcal_why()))
    out += crm_numbers(s, e) + ads_numbers(s, e)   # S7: GoHighLevel and Google Ads, each with where it came from, or why there is no record
    if _has("queue"):
        appr = db.q("SELECT COUNT(*) n FROM queue WHERE status='approved' AND decided>=? AND decided<=? AND COALESCE(demo,0)=0", (s, e), one=True)["n"]
        wait = db.q("SELECT COUNT(*) n FROM queue WHERE status IN ('pending','blocked_guardrail') AND COALESCE(demo,0)=0", one=True)["n"]
        out.append(_num("Drafts you approved", int(appr), "your approval queue (decision time)", e))
        out.append(_num("Drafts waiting for you", int(wait), "your approval queue (now)", e))
    try:
        from . import member_journey as MJ
        h = {r["week"]: r for r in MJ.history(username, 2)}
        wk = MJ.week_of(dt.datetime.fromtimestamp(e, TZ).date() - dt.timedelta(days=1))
        row = h.get(wk) or h.get(MJ.week_of(dt.datetime.fromtimestamp(e, TZ).date()))
        a = MJ.actual(row) if row else None
        for k, label in (("outreach", "Outreach (messages + calls)"), ("conversations", "Conversations"), ("booked", "Calls booked (your check-in)"),
                         ("shown", "Calls held"), ("closed", "Clients closed")):
            out.append(_num(label, a[k] if a else None, f"your weekly check-in (week of {wk})", (row or {}).get("ts") or e,
                            "" if a else "no check-in for this week"))
    except Exception:
        out.append(_num("Weekly check-in", None, "your weekly check-in", e, "no check-in for this week"))
    return out


NOT_CONNECTED = "not connected"

def _gcal_why():
    try:
        from . import connections
        return "no bookings recorded yet" if connections.has("google_calendar") else "Google Calendar is not connected"
    except Exception: return "Google Calendar is not connected"


def crm_numbers(s, e):
    """S7: this week's GoHighLevel figures straight from its API (appointments per calendar, new contacts, open deals by stage,
    deals and value won), each labelled "GoHighLevel (location name)". Not connected, or a read that failed, is said in words."""
    try:
        from . import crm
        p = crm.provider()
    except Exception: p = None
    if p is None:
        return [_num("GoHighLevel appointments booked", None, "GoHighLevel", e, f"GoHighLevel is {NOT_CONNECTED}"),
                _num("GoHighLevel open deals by stage", None, "GoHighLevel", e, f"GoHighLevel is {NOT_CONNECTED}")]
    try:
        w = p.week(dt.datetime.fromtimestamp(s, dt.timezone.utc), dt.datetime.fromtimestamp(e, dt.timezone.utc))
    except Exception as ex:
        return [_num("GoHighLevel appointments booked", None, p.label, e, f"GoHighLevel did not answer ({type(ex).__name__}); nothing is shown rather than guessed")]
    src = p.label; out = []
    cal = ", ".join(f"{k} {v}" for k, v in w["by_calendar"].items())
    out.append(_num("GoHighLevel appointments booked", int(w["appointments"]), f"{src}: calendar events" + (f" ({cal})" if cal else ""), e))
    out.append(_num("GoHighLevel appointments showed", int(w["showed"]), f"{src}: calendar events marked showed", e))
    out.append(_num("GoHighLevel new contacts", int(w["new_contacts"]), f"{src}: contacts (date added)", e))
    if not w["by_stage"]: out.append(_num("GoHighLevel open deals by stage", None, src, e, "GoHighLevel returned no pipelines"))
    for r in w["by_stage"]:
        out.append(_num(f"GoHighLevel open deals: {r['pipeline']} / {r['stage']}", int(r["deals"]), f"{src}: opportunities (open, by stage)", e))
    out.append(_num("GoHighLevel deals won", int(w["won"]), f"{src}: opportunities (status won)", e))
    out.append(_num("GoHighLevel value won", f"{w['won_value']:,.2f}", f"{src}: opportunities (status won, monetary value)", e))
    return out


def ads_numbers(s, e):
    """S7: Google Ads impressions, clicks, spend (what Google calls cost) and conversions from the area's own read (GAQL, last 7 days), labelled with the
    customer id. Only a LIVE connection is read: the practice simulator's numbers never appear in a report."""
    names = ("Google Ads impressions", "Google Ads clicks", "Google Ads spend", "Google Ads conversions")
    try:
        from . import exec_hub as hub, connections
        hub.load_areas()
        live = connections.has("google_ads") and hub.mode("google_ads") == "live"
    except Exception: live = False
    if not live: return [_num(n, None, "Google Ads", e, f"Google Ads is {NOT_CONNECTED}") for n in names]
    try:
        from .areas import google_ads as GA
        ctx = hub.ctx_for("google_ads", "live")
        rows = GA.run_perf(hub.Http("google_ads", "live", read_only=False), {}, ctx).get("rows") or []
        cust = GA._cust(ctx)
    except Exception as ex:
        return [_num(n, None, "Google Ads", e, f"Google Ads did not answer ({type(ex).__name__}); nothing is shown rather than guessed") for n in names]
    src = f"Google Ads (customer {cust}): campaigns, last 7 days"
    if not rows: return [_num(n, None, src, e, "Google Ads returned no campaigns for this period") for n in names]
    return [_num(names[0], sum(int(r["impressions"]) for r in rows), src, e), _num(names[1], sum(int(r["clicks"]) for r in rows), src, e),
            _num(names[2], f"{sum(float(r['spend']) for r in rows):,.2f}", src, e), _num(names[3], round(sum(float(r["conversions"]) for r in rows), 1), src, e)]


def build(username, now=None):
    """-> {'title', 'markdown', 'numbers', 'period'}. Plain UK English; no AI; every number sourced."""
    s, e, label = window(now)
    nums = numbers(username, now)
    lines = [f"# {TITLE}: {label}", "", "Built automatically from what is recorded in your workspace. Every number says where it came from. "
             "\"No record\" means nothing was recorded, not zero.", "", "| What | Number | Where it comes from |", "|---|---|---|"]
    for x in nums:
        lines.append(f"| {x['name']} | {x['value']}{' (' + x['note'] + ')' if x.get('note') else ''} | {x['source']} |")
    missing = [x["name"] for x in nums if x["value"] == NO_RECORD]
    lines += ["", "## What's missing" if missing else "## Next", ""]
    lines.append(("These have no record this week: " + ", ".join(x["name"] + (f" ({x['note']})" if x.get("note") else "") for x in nums if x["value"] == NO_RECORD)
                  + ". Connect the source, or log your weekly check-in, and they'll be filled in next time.")
                 if missing else "Everything above was recorded this week. Keep the check-in going so next week compares like for like.")
    lines += ["", f"_Period: {label} (UK time). Generated {dt.datetime.fromtimestamp(e, TZ).strftime('%a %d %b %Y %H:%M')}._"]
    return {"title": f"{TITLE}: {label}", "markdown": "\n".join(lines), "numbers": nums, "period": {"start": _iso(s), "end": _iso(e), "label": label}}


def workspace_report(rep):
    """Keep CRM keys for internal accounting, project prose before saving or sharing."""
    from . import member_face
    return {**rep, "markdown": member_face.presentation(rep["markdown"]),
            "numbers": [{**n, **{k: member_face.presentation(n[k]) for k in ("name","note","source") if k in n}}
                        for n in rep["numbers"]]}


def _member_email(username):
    if _EMAIL.match(str(username or "")): return username
    try:
        from . import member_context as _mc
        v = str((_mc.profile(username) or {}).get("email") or "").strip()
        return v if _EMAIL.match(v) else ""
    except Exception:
        return ""


def deliver(user_row, now=None, manual=False):
    """Build, save as a Deliverable, notify in-app and draft the optional email copy into the approval queue. Once per member per week
    (a manual 'Run now' makes a fresh one). Returns {'deliverable_id', 'queue_id', 'skipped'}. Nothing is sent."""
    from . import action_safety as AS, notifications, mbang
    username = user_row["username"]
    s, e, label = window(now)
    iso = dt.datetime.fromtimestamp(e, TZ).isocalendar(); wk = f"{iso[0]}-W{iso[1]:02d}"
    if not manual and not AS.once(f"weekly_report:{username}:{wk}", KIND):
        return {"deliverable_id": None, "queue_id": None, "skipped": "already built this week"}
    raw = build(username, now)  # stable internal metric keys for provider audits
    rep = workspace_report(raw)
    mbang.init()
    did = db.x("INSERT INTO deliverables(owner,skill,title,request,markdown,sources,meta,run_id,created,demo) VALUES(?,?,?,?,?,?,?,?,?,0)",
               (username, "report", rep["title"][:160], "Scheduled weekly report", rep["markdown"], "[]",
                json.dumps({"weekly_report": True, "numbers": rep["numbers"], "period": rep["period"], "no_ai": True}), None, time.time()))
    qid = None
    to = _member_email(username)
    if to:
        body = (f"Your weekly report for {label} is ready in the app (Deliverables).\n\n" +
                "\n".join(f"- {x['name']}: {x['value']} ({x['source']})" for x in raw["numbers"]) +
                "\n\n\"No record\" means nothing was recorded, not zero.")
        qid = db.enqueue(None, KIND, "weekly report", "email", to, f"{TITLE}: {label}"[:160], body,
                         {"prospect_facing": False, "opener": False, "to_self": True, "deliverable_id": did, "transactional": True, "report": True, "provenance": rep["numbers"],
                          "note": "A copy for you. Approve it only if you want it emailed; it's already in the app."})
    try: notifications.add(username, "Your weekly report is ready", "#/deliverables", kind="schedule",
                           body="Built from your own numbers; anything not recorded says 'no record'." + (" An email copy is waiting in your approval queue." if qid else ""))
    except Exception: pass
    try: db.audit(KIND, "weekly_report_built", f"deliverable:{did}", f"{label}; email copy queued={bool(qid)}; nothing sent")
    except Exception: pass
    return {"deliverable_id": did, "queue_id": qid, "skipped": None}


def ensure_default(user, thread_id=None):
    """Create the member's default weekly report schedule once (Monday 08:00 UK). Never a second one; a deleted one is not recreated."""
    from . import agent_schedules as AS, action_safety as ASF
    u = user if isinstance(user, dict) else {"username": str(user), "role": "owner"}
    if any(x.get("kind") == KIND for x in AS.items(u["username"])): return None
    if not ASF.once(f"weekly_report_default:{u['username']}", KIND): return None   # created before (maybe deleted since): respect that
    return AS.create(u, {"freq": "weekly", "dow": 0, "dom": 1, "hour": 8, "minute": 0, "kind": KIND, "title": TITLE,
                         "prompt": "Build my weekly report from my own numbers"}, thread_id)
