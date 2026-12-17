"""Google Sheets reporting (Sheets API v4, OAuth refresh token with the spreadsheets scope).
Ungated: it only writes to the owner's own spreadsheet. Creates 'MBang AI report' on first run (two tabs) and remembers its id;
later runs append rows. Agent actions are exported incrementally (only rows newer than the last export)."""
from .. import plurals as _pl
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
    if not isinstance(t, dict) or not str(t.get("access_token") or "").strip():
        raise hub.ExError("Google did not confirm Sheets access.", "Reconnect Google Sheets.", "auth")
    return {"Authorization": f"Bearer {t['access_token']}"}

def _t(c):
    h = hub.Http("sheets", "live"); _tok(h, c)   # raises when the token cannot be refreshed
    return True, "token valid (a report sheet is created on the first export)"

connections.CONN.setdefault("sheets", dict(
    label="Google Sheets (reporting)", rows=[], login="Google account that should own the report sheet",
    how="Google Cloud project > enable Sheets API > OAuth client (Web) > consent once with the drive.file scope to get a refresh token. "
        "I'll create 'MBang AI report' in that Drive and only ever open that file.",
    fields=[F("client_id", "OAuth client id", False), F("client_secret", "OAuth client secret"), F("refresh_token", "OAuth refresh token (drive.file scope)")], test=_t))
# t943u: no 'Existing spreadsheet id' field. drive.file can only open files MBang AI created, so the report always makes its own sheet.

def _key(ctx): return f"ex_sheets_id_{ctx['mode']}"

def run_report(h, p, ctx):
    hd = _tok(h, ctx["conn"]); sid = settings.get(_key(ctx)); created = False
    if not sid:
        j = h.req("POST", B, headers=hd, json_body={"properties": {"title": p.get("title") or "MBang AI report"}, "sheets": [{"properties": {"title": t}} for t in TABS]})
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

# t945: Google Docs and Drive inside drive.file. MBang AI can only see and change files it created itself, so these never touch the
# member's other files. A Doc is made by uploading plain text that Drive converts (no Docs API scope needed).
DRIVE = "https://www.googleapis.com/drive/v3/files"
UPLOAD = "https://www.googleapis.com/upload/drive/v3/files"
DOC_MIME = "application/vnd.google-apps.document"; FOLDER_MIME = "application/vnd.google-apps.folder"

def _name(p, what):
    n = re.sub(r"\s+", " ", str(p.get("name") or "")).strip()[:200]
    if not n: raise hub.ExError(f"The {what} needs a name.", f"Say e.g. 'create a Google Doc called Client onboarding'.", "invalid")
    return n

def run_create_doc(h, p, ctx):
    import json as _j, secrets as _s
    name = _name(p, "Doc"); text = str(p.get("text") or "")[:200000]
    meta = {"name": name, "mimeType": DOC_MIME, **({"parents": [str(p["folder_id"])]} if p.get("folder_id") else {})}
    b = "mbang" + _s.token_hex(8)
    body = (f"--{b}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n{_j.dumps(meta)}\r\n"
            f"--{b}\r\nContent-Type: text/plain; charset=UTF-8\r\n\r\n{text}\r\n--{b}--").encode("utf-8")
    hd = {**_tok(h, ctx["conn"]), "Content-Type": f"multipart/related; boundary={b}"}
    j = h.req("POST", UPLOAD, headers=hd, data=body if ctx["mode"] == "live" else {"name": name, "mimeType": DOC_MIME, "text": text},
              params={"uploadType": "multipart", "fields": "id,name,webViewLink"})
    return {"id": j.get("id"), "name": j.get("name") or name, "url": j.get("webViewLink") or (f"https://docs.google.com/document/d/{j.get('id')}/edit" if ctx["mode"] == "live" else "")}

def run_create_folder(h, p, ctx):
    name = _name(p, "folder")
    j = h.req("POST", DRIVE, headers=_tok(h, ctx["conn"]), json_body={"name": name, "mimeType": FOLDER_MIME}, params={"fields": "id,name,webViewLink"})
    return {"id": j.get("id"), "name": j.get("name") or name, "url": j.get("webViewLink") or ""}

def run_list_files(h, p, ctx):
    j = h.req("GET", DRIVE, headers=_tok(h, ctx["conn"]), params={"q": "trashed=false", "pageSize": 50, "orderBy": "modifiedTime desc",
                                                                  "fields": "files(id,name,mimeType,webViewLink,modifiedTime)"})
    kind = {DOC_MIME: "Doc", FOLDER_MIME: "folder", "application/vnd.google-apps.spreadsheet": "Sheet"}
    return {"files": [{"id": f.get("id"), "name": f.get("name"), "kind": kind.get(f.get("mimeType"), "file"), "url": f.get("webViewLink") or "",
                       "modified": f.get("modifiedTime")} for f in (j.get("files") or [])]}

def practice(method, url, body):
    if url.startswith(UPLOAD): return {"id": hub.fake_id("doc"), "name": (body or {}).get("name")}
    if url.startswith(DRIVE): return ({"files": [{"id": "practice-doc", "name": "MBang AI report", "mimeType": "application/vnd.google-apps.spreadsheet"}]}
                                      if method == "GET" else {"id": hub.fake_id("folder"), "name": (body or {}).get("name")})
    if url == B: return {"spreadsheetId": hub.fake_id("sheet")}
    return {"updates": {"updatedRows": len((body or {}).get("values") or [])}}

# Package 31/41: appending to the live sheet is a write to a connected Google account, so it waits for the owner's tap (gate "write");
# in labelled PRACTICE it runs at once on the simulator. Only the owner may ask for it on the live account.
_NO_READ = "Reading it back needs a fresh Google access token, and getting one takes a POST request, which the read-back check never sends."
hub.area("sheets", "Google Sheets", "sheets", {
    "report": {"gate": "write", "owner_only": True, "run": run_report, "no_verify": _NO_READ, "describe": lambda p: "Append " + ", ".join(f"{_pl.n(len(v), 'row')} to '{k}'" for k, v in (p.get("tabs") or {}).items()) + " in your report sheet"},
    "create_doc": {"gate": "write", "owner_only": True, "run": run_create_doc, "no_verify": _NO_READ, "describe": lambda p: f"Create the Google Doc '{str(p.get('name'))[:80]}' in your Drive"},
    "create_folder": {"gate": "write", "owner_only": True, "run": run_create_folder, "no_verify": _NO_READ, "describe": lambda p: f"Create the Drive folder '{str(p.get('name'))[:80]}'"},
    "list_files": {"gate": None, "owner_only": True, "run": run_list_files, "describe": lambda p: "List the Drive files MBang AI made for you (read only)"},
}, practice, live_note="Only touches files MBang AI made in your Drive (your report sheet, and Docs and folders it creates); it can't open your other files.", test=_t)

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
            return ("Created your report sheet and added" if r["created"] else "Added") + f" this week's numbers and {_pl.n(r['rows'].get('Agent actions', 0), 'new agent action')}." + (f" {r['url']}" if r["url"] else "") + f" {X.mode_line('sheets')}"
        a = X.propose_and_report(turn, sid, user, "sheets", "report", {"tabs": tabs, **({"actions_upto": upto} if upto else {})}, "Report sheet", done_say)
        if a["status"] == "done": turn.step(sid, label="Report sheet updated", status="done")
        return {"tool": "sheets_report", "status": a["status"], "final": True}

    DOC = re.compile(r"\b(?:create|make|start|set up|open)\s+(?:a\s+|me\s+a\s+)?(?:new\s+)?google\s+doc(?:ument)?\b(?:\s+(?:called|named|titled))?\s*[\"'“]?([^\"'”:\n]{1,120}?)[\"'”]?\s*(?:(?:[:\-–]|\b(?:saying|with|that says|containing)\b)\s*(.+))?$", re.I | re.S)
    FOLD = re.compile(r"\b(?:create|make|add|set up)\s+(?:a\s+)?(?:new\s+)?(?:google\s+)?drive\s+folder\b(?:\s+(?:called|named))?\s*[\"'“]?([^\"'”\n]{1,120}?)[\"'”]?\s*[.!]?$", re.I)
    LIST = re.compile(r"\b(?:list|show|what(?:'s| is| are)?|which)\b[^?]{0,30}\b(?:in\s+)?(?:my\s+)?(?:google\s+)?(?:drive\s+files|files\s+in\s+(?:my\s+)?(?:google\s+)?drive|google\s+docs)\b", re.I)

    def t_doc(turn, sid, c, user):
        if not X._owner_only_live(turn, sid, user, "sheets", "Making Google Docs"): return {"tool": "drive_doc", "final": True}
        m = DOC.search(turn.user_text or "")
        if not m or not m.group(1).strip(): turn.say("What should the Doc be called? e.g. 'create a Google Doc called Client onboarding: first paragraph…'."); return {"tool": "drive_doc", "final": True}
        a = X.propose_and_report(turn, sid, user, "sheets", "create_doc", {"name": m.group(1).strip(), "text": (m.group(2) or "").strip()}, "Google Doc",
                                 lambda a: f"Made '{a['result']['name']}'." + (f" {a['result']['url']}" if a["result"].get("url") else "") + f" {X.mode_line('sheets')}")
        if a["status"] != "done" and (a.get("error") or {}).get("kind") == "setup":
            turn.say("If you just want the document, say 'write me a document about …' and I'll make it here in MBang AI instead.")
        return {"tool": "drive_doc", "status": a["status"], "final": True}

    def t_folder(turn, sid, c, user):
        if not X._owner_only_live(turn, sid, user, "sheets", "Making Drive folders"): return {"tool": "drive_folder", "final": True}
        m = FOLD.search(turn.user_text or "")
        a = X.propose_and_report(turn, sid, user, "sheets", "create_folder", {"name": (m.group(1) if m else "").strip()}, "Drive folder",
                                 lambda a: f"Made the folder '{a['result']['name']}'." + (f" {a['result']['url']}" if a["result"].get("url") else "") + f" {X.mode_line('sheets')}")
        return {"tool": "drive_folder", "status": a["status"], "final": True}

    def t_files(turn, sid, c, user):
        if not X._owner_only_live(turn, sid, user, "sheets", "Reading Drive"): return {"tool": "drive_files", "final": True}
        a = X.propose_and_report(turn, sid, user, "sheets", "list_files", {}, "Drive files",
                                 lambda a: (lambda fs: (("Files I've made in your Drive: " + "; ".join(f"{f['name']} ({f['kind']})" for f in fs[:20]) + ". ") if fs else "I haven't made any files in your Drive yet. ")
                                            + "I can only see files I created (that's the permission you gave). " + X.mode_line("sheets"))((a.get("result") or {}).get("files") or []))
        return {"tool": "drive_files", "status": a["status"], "final": True}

    def fast(t, tid, user):
        if DOC.search(t or ""): return {"action": "tools", "say": "", "calls": [{"tool": "drive_doc"}]}, "fast"
        if FOLD.search(t or ""): return {"action": "tools", "say": "", "calls": [{"tool": "drive_folder"}]}, "fast"
        if LIST.search(t or ""): return {"action": "tools", "say": "", "calls": [{"tool": "drive_files"}]}, "fast"
        if R.search(t): return {"action": "tools", "say": "", "calls": [{"tool": "sheets_report"}]}, "fast"
    X.add_area_chat({"sheets_report": t_report, "drive_doc": t_doc, "drive_folder": t_folder, "drive_files": t_files}, "Google Sheets", fast,
                    "- sheets_report: append this week's numbers and new agent actions to the owner's Google Sheets report. args: none\n"
                    "- drive_doc: create a Google Doc in the owner's Drive ('create a Google Doc called X: text'). args: none\n"
                    "- drive_folder: create a Google Drive folder. args: none\n"
                    "- drive_files: list the Drive files MBang AI made. args: none")
