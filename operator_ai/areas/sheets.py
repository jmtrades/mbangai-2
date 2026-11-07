"""Google Sheets reporting (Sheets API v4, OAuth refresh token with the spreadsheets scope).
Ungated: it only writes to the owner's own spreadsheet. Creates 'Operator AI report' on first run (two tabs) and remembers its id;
later runs append rows. Agent actions are exported incrementally (only rows newer than the last export)."""
import datetime as dt, re
from .. import connections, exec_hub as hub, settings

B = "https://sheets.googleapis.com/v4/spreadsheets"
TOKEN_URL = "https://oauth2.googleapis.com/token"
F = connections.F
TABS = {"Weekly numbers": ["Date", "Built", "Creatives", "Sourced answers", "Chats", "Waiting approval", "Plan week", "KPI", "Actual", "Target", "Data"],
        "Agent actions": ["When (UTC)", "Area", "Action", "Mode", "Status", "What"]}

def _tok(h, c):
    if h.mode != "live": return {}
    t = h.req("POST", TOKEN_URL, data={"grant_type": "refresh_token", "client_id": c.get("client_id"), "client_secret": c.get("client_secret"), "refresh_token": c.get("refresh_token")})
    return {"Authorization": f"Bearer {t.get('access_token')}"}

def _t(c):
    h = hub.Http("sheets", "live"); hd = _tok(h, c)
    if c.get("spreadsheet_id"): j = h.req("GET", f"{B}/{c['spreadsheet_id']}", headers=hd, params={"fields": "properties.title"}); return True, f"sheet '{(j.get('properties') or {}).get('title', '?')}' readable"
    return True, "token valid (a report sheet is created on the first export)"

connections.CONN.setdefault("sheets", dict(
    label="Google Sheets (reporting)", rows=[], login="Google account that should own the report sheet",
    how="Google Cloud project > enable Sheets API > OAuth client (Web) > consent once with the spreadsheets scope to get a refresh token. "
        "Leave the spreadsheet id empty and I'll create 'Operator AI report' in that Drive.",
    fields=[F("client_id", "OAuth client id", False), F("client_secret", "OAuth client secret"), F("refresh_token", "OAuth refresh token (spreadsheets scope)"),
            F("spreadsheet_id", "Existing spreadsheet id (optional)", False, False)], test=_t))

def _key(ctx): return f"ex_sheets_id_{ctx['mode']}"

def run_report(h, p, ctx):
    hd = _tok(h, ctx["conn"]); sid = (ctx["conn"].get("spreadsheet_id") if ctx["mode"] == "live" else None) or settings.get(_key(ctx)); created = False
    if not sid:
        j = h.req("POST", B, headers=hd, json_body={"properties": {"title": p.get("title") or "Operator AI report"}, "sheets": [{"properties": {"title": t}} for t in TABS]})
        sid = j.get("spreadsheetId"); settings.put(_key(ctx), sid, "exec_hub"); created = True
    added = {}
    for tab, rows in (p.get("tabs") or {}).items():
        vals = ([TABS.get(tab)] if created and TABS.get(tab) else []) + [[("" if v is None else v) for v in r] for r in rows[:500]]
        if not vals: continue
        rng = f"'{tab}'!A1"
        try:
            h.req("POST", f"{B}/{sid}/values/{rng}:append", headers=hd, json_body={"values": vals}, params={"valueInputOption": "USER_ENTERED", "insertDataOption": "INSERT_ROWS"})
        except hub.ExError as e:
            if e.kind != "invalid" or created: raise
            h.req("POST", f"{B}/{sid}:batchUpdate", headers=hd, json_body={"requests": [{"addSheet": {"properties": {"title": tab}}}]})   # tab was renamed/deleted
            h.req("POST", f"{B}/{sid}/values/{rng}:append", headers=hd, json_body={"values": ([TABS[tab]] if TABS.get(tab) else []) + vals}, params={"valueInputOption": "USER_ENTERED", "insertDataOption": "INSERT_ROWS"})
        added[tab] = len(rows)
    if p.get("actions_upto"): settings.put(f"ex_sheets_last_action_{ctx['mode']}", p["actions_upto"], "exec_hub")
    return {"spreadsheet_id": sid, "url": f"https://docs.google.com/spreadsheets/d/{sid}/edit" if ctx["mode"] == "live" else "", "created": created, "rows": added}

def practice(method, url, body):
    if url == B: return {"spreadsheetId": hub.fake_id("sheet")}
    return {"updates": {"updatedRows": len((body or {}).get("values") or [])}}

# Package 31/41: appending to the live sheet is a write to a connected Google account, so it waits for the owner's tap (gate "write");
# in labelled PRACTICE it runs at once on the simulator. Only the owner may ask for it on the live account.
hub.area("sheets", "Google Sheets", "sheets", {
    "report": {"gate": "write", "owner_only": True, "run": run_report, "describe": lambda p: "Append " + ", ".join(f"{len(v)} row(s) to '{k}'" for k, v in (p.get("tabs") or {}).items()) + " in your report sheet"},
}, practice, live_note="Only writes to your own report sheet (after your tap).", test=_t)

# ------------------------------------------------------------------ chat
def build_rows(user, mode):
    from .. import agent_plus, db
    n = agent_plus.numbers(user); kp = n.get("kpi") or {}
    nums = [[dt.date.today().isoformat(), n["built"], n["creatives"], n["answered"], n["chats"], n["pending"], n.get("week") or "", kp.get("kpi") or "", kp.get("actual") if kp.get("actual") is not None else "", kp.get("target") or "", "DEMO" if n["demo"] else "real"]]
    hub._init(); since = float(settings.get(f"ex_sheets_last_action_{mode}") or 0)
    acts = db.q("SELECT created, area, op, mode, status, summary FROM ex_actions WHERE created>? ORDER BY created LIMIT 500", (since,))
    rows = [[dt.datetime.fromtimestamp(a["created"], dt.timezone.utc).strftime("%Y-%m-%d %H:%M"), hub.AREAS.get(a["area"], {}).get("label", a["area"]), a["op"], a["mode"], a["status"], (a["summary"] or "")[:200]] for a in acts]
    return {"Weekly numbers": nums, "Agent actions": rows}, (acts[-1]["created"] if acts else None)

def chat(X):
    R = re.compile(r"\b(?:export|put|send|push|update|write|sync|log|add)\b[^?!\n]{0,50}\b(?:to|in|into)\s+(?:my |a |the )?(?:google )?(?:sheets?|spreadsheet)\b|\b(?:update|refresh|sync)\s+(?:my |the )?(?:report )?(?:google )?(?:sheet|spreadsheet)\b", re.I)

    def t_report(turn, sid, c, user):
        if not X._owner_only_live(turn, sid, user, "sheets", "Writing to the report sheet"): return {"tool": "sheets_report", "final": True}
        tabs, upto = build_rows(user, hub.mode("sheets"))
        def done_say(a):
            r = a["result"]
            return ("Created your report sheet and added" if r["created"] else "Added") + f" this week's numbers and {r['rows'].get('Agent actions', 0)} new agent action(s)." + (f" {r['url']}" if r["url"] else "") + f" {X.mode_line('sheets')}"
        a = X.propose_and_report(turn, sid, user, "sheets", "report", {"tabs": tabs, **({"actions_upto": upto} if upto else {})}, "Report sheet", done_say)
        if a["status"] == "done": turn.step(sid, label="Report sheet updated", status="done")
        return {"tool": "sheets_report", "status": a["status"], "final": True}

    def fast(t, tid, user):
        if R.search(t): return {"action": "tools", "say": "", "calls": [{"tool": "sheets_report"}]}, "fast"
    X.add_area_chat({"sheets_report": t_report}, "Google Sheets", fast,
                    "- sheets_report: append this week's numbers and new agent actions to the owner's Google Sheets report. args: none")
