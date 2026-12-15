"""Airtable through OAuth (oauth_connect PROV["airtable"], PKCE). Access tokens last about an hour and refresh before use.
  list_bases      the bases this grant can see (read)
  list_tables     the tables of one base (read; schema.bases:read)
  list_records    up to 50 rows of one table, optionally only those holding some words (read; data.records:read)
  create_records  add up to 10 rows to a table (write gate)
  update_records  change fields on existing rows (write gate)
  upsert_records  update rows matched on merge fields, create the rest (write gate)
  create_table    add a table to a base (write gate; needs schema.bases:write)
  create_field    add a field to a table (write gate; needs schema.bases:write)
Practice never calls Airtable."""
from .. import plurals as _pl
import urllib.parse
from .. import connections, exec_hub as hub

F = connections.F
API = "https://api.airtable.com/v0"

def _H(ctx): return {"Authorization": f"Bearer {ctx['conn'].get('token')}"} if ctx["mode"] == "live" else {}

def _t(c):
    j = hub.Http("airtable", "live").req("GET", f"{API}/meta/whoami", headers={"Authorization": f"Bearer {c['token']}"}) or {}
    return (True, f"Airtable account {j.get('email') or j.get('id')} connected") if j.get("id") else (False, "Airtable didn't return your account")

connections.CONN.setdefault("airtable", dict(label="Airtable", rows=[], login="Your Airtable account",
    how="Press Connect and choose which bases MBang AI may use.", fields=[F("token", "Access token (filled in by Connect)")], test=_t))

def _base(p):
    b = str(p.get("base_id") or "").strip()
    if not b.startswith("app") or len(b) < 10: raise hub.ExError("Missing or invalid Airtable base id.", "It starts with 'app' (from the base's URL or list_bases).", "invalid")
    return b

def _table(p):
    t = str(p.get("table") or "").strip()
    if not t: raise hub.ExError("Which Airtable table?", "Give the table name or id.", "invalid")
    return urllib.parse.quote(t, safe="")

def _rows(p, need_id=False):
    rows = p.get("records") or ([p["fields"]] if isinstance(p.get("fields"), dict) else [])
    out = []
    for r in rows[:10]:                                                          # Airtable takes at most 10 records per request
        if not isinstance(r, dict): continue
        if need_id:
            if not r.get("id"): raise hub.ExError("Each row to update needs its record id.", "Read the rows first to get their ids.", "invalid")
            out.append({"id": r["id"], "fields": r.get("fields") or {}})
        else: out.append({"fields": r.get("fields") if isinstance(r.get("fields"), dict) else r})
    if not out: raise hub.ExError("No rows to write.", "Give at least one row of fields.", "invalid")
    return out

def run_bases(h, p, ctx):
    j = h.req("GET", f"{API}/meta/bases", headers=_H(ctx)) or {}
    return {"bases": [{"id": b.get("id"), "name": b.get("name"), "permission": b.get("permissionLevel")} for b in j.get("bases") or []]}

def run_tables(h, p, ctx):
    """The tables of one base (read only; schema.bases:read, already granted at Connect)."""
    j = h.req("GET", f"{API}/meta/bases/{_base(p)}/tables", headers=_H(ctx)) or {}
    return {"tables": [{"name": t.get("name"), "fields": len(t.get("fields") or []), "id": t.get("id")} for t in j.get("tables") or []]}

def _cell(v):
    if isinstance(v, list): v = ", ".join(str(x.get("name") or x.get("email") or x.get("url") or x.get("id") or "") if isinstance(x, dict) else str(x) for x in v[:5])
    elif isinstance(v, dict): v = str(v.get("name") or v.get("email") or v.get("url") or v.get("text") or "")
    return v if isinstance(v, (int, float, bool)) else str(v)[:160]

def run_records(h, p, ctx):
    """Rows of one table (read only; data.records:read, already granted at Connect). 'search' keeps the rows where any field holds the
    words; it is matched here, over the first 100 rows, so no formula is built from the member's text."""
    lim = min(max(int(p.get("limit") or 25), 1), 50); q = str(p.get("search") or "").strip().lower()[:120]
    j = h.req("GET", f"{API}/{_base(p)}/{_table(p)}?" + urllib.parse.urlencode({"pageSize": 100 if q else lim}), headers=_H(ctx)) or {}
    recs = [r for r in j.get("records") or [] if isinstance(r, dict)]
    if q: recs = [r for r in recs if q in " ".join(str(_cell(v)) for v in (r.get("fields") or {}).values()).lower()]
    rows = [{**{str(k): _cell(v) for k, v in list((r.get("fields") or {}).items())[:6]}, "id": r.get("id")} for r in recs[:lim]]
    t = str(p.get("table") or "")
    what = f" matching \"{q}\"" if q else ""
    more = bool(j.get("offset")) or len(recs) > lim
    if rows: say = f"{len(rows)}{'+' if more else ''} {_pl.word(len(rows) + (1 if more else 0), 'row')} in Airtable table {t}{what}."
    else: say = f"No rows in Airtable table {t}{what}" + (" in the first 100 rows." if q and j.get("offset") else ".")
    return {"rows": rows, "more": more, "say": say}

def run_create(h, p, ctx):
    j = h.req("POST", f"{API}/{_base(p)}/{_table(p)}", headers=_H(ctx), json_body={"records": _rows(p), "typecast": True}) or {}
    return {"created": [r.get("id") for r in j.get("records") or []]}

def run_update(h, p, ctx):
    j = h.req("PATCH", f"{API}/{_base(p)}/{_table(p)}", headers=_H(ctx), json_body={"records": _rows(p, need_id=True), "typecast": True}) or {}
    return {"updated": [r.get("id") for r in j.get("records") or []]}

def run_upsert(h, p, ctx):
    merge = [str(f) for f in p.get("merge_on") or [] if str(f).strip()]
    if not 1 <= len(merge) <= 3: raise hub.ExError("Say which 1-3 fields identify a row.", "For example merge_on: ['Email'].", "invalid")
    j = h.req("PATCH", f"{API}/{_base(p)}/{_table(p)}", headers=_H(ctx),
              json_body={"performUpsert": {"fieldsToMergeOn": merge}, "records": _rows(p), "typecast": True}) or {}
    return {"created": j.get("createdRecords") or [], "updated": j.get("updatedRecords") or []}

def verify_rows(h, p, res, ctx):
    """Phase H: one read of the table, filtered to the row ids Airtable gave back; every one of them must be there."""
    ids = [str(i) for k in ("created", "updated") for i in res.get(k) or [] if i]
    if not ids or not all(i.startswith("rec") and i.isalnum() for i in ids): raise hub.ExError("Airtable doesn't show those rows.", "Check the table.", "not_found")
    q = urllib.parse.urlencode({"filterByFormula": "OR(" + ",".join(f"RECORD_ID()='{i}'" for i in ids) + ")", "pageSize": 100})
    j = h.req("GET", f"{API}/{_base(p)}/{_table(p)}?{q}", headers=_H(ctx)) or {}
    got = {str(r.get("id") or "") for r in j.get("records") or [] if isinstance(r, dict)}
    if not all(i in got for i in ids): raise hub.ExError("Airtable doesn't show those rows.", "Check the table.", "not_found")
    return {}

def _fields(p):
    out = []
    for f in p.get("fields") or []:
        if not isinstance(f, dict) or not str(f.get("name") or "").strip(): raise hub.ExError("Each field needs a name and type.", "For example {name: 'Email', type: 'email'}.", "invalid")
        out.append({"name": str(f["name"]), "type": str(f.get("type") or "singleLineText"), **({"options": f["options"]} if f.get("options") else {})})
    return out

def run_table(h, p, ctx):
    name = str(p.get("name") or "").strip(); fields = _fields(p)
    if not name or not fields: raise hub.ExError("A table needs a name and at least one field.", "The first field becomes the primary field.", "invalid")
    body = {"name": name, "fields": fields}
    if p.get("description"): body["description"] = str(p["description"])
    j = h.req("POST", f"{API}/meta/bases/{_base(p)}/tables", headers=_H(ctx), json_body=body) or {}
    return {"table_id": j.get("id")}

def run_field(h, p, ctx):
    f = _fields({"fields": [p.get("field") or {}]})[0]
    j = h.req("POST", f"{API}/meta/bases/{_base(p)}/tables/{_table(p)}/fields", headers=_H(ctx), json_body=f) or {}
    return {"field_id": j.get("id")}

def _schema(h, p, ctx): return [t for t in (h.req("GET", f"{API}/meta/bases/{_base(p)}/tables", headers=_H(ctx)) or {}).get("tables") or [] if isinstance(t, dict)]

def verify_table(h, p, res, ctx):
    """Phase H: the base's table list must hold the new table before chat says it was created."""
    tid = str(res.get("table_id") or "")
    if not tid or not any(str(t.get("id") or "") == tid for t in _schema(h, p, ctx)): raise hub.ExError("Airtable doesn't show that table.", "Check the base.", "not_found")
    return {}

def verify_field(h, p, res, ctx):
    """Phase H: the base's table list must hold the new field before chat says it was added."""
    fid = str(res.get("field_id") or "")
    if not fid or not any(str(f.get("id") or "") == fid for t in _schema(h, p, ctx) for f in t.get("fields") or [] if isinstance(f, dict)):
        raise hub.ExError("Airtable doesn't show that field.", "Check the table.", "not_found")
    return {}

def practice(method, url, body):
    if url.endswith("/meta/whoami"): return {"id": "usrPRACTICE", "email": "practice@example.invalid"}
    if url.endswith("/meta/bases"): return {"bases": [{"id": "appPRACTICE00001", "name": "Practice base", "permissionLevel": "create"}]}
    if url.endswith("/tables") and method == "GET": return {"tables": [{"id": "tblPRACTICE", "name": "Practice table", "fields": [{"id": "fldPRACTICE", "name": "Name"}]}]}
    if method == "GET": return {"records": [{"id": "recPRACTICE0", "fields": {"Name": "Practice row"}}]}
    if url.endswith("/tables"): return {"id": "tblPRACTICE"}
    if url.endswith("/fields"): return {"id": "fldPRACTICE"}
    if (body or {}).get("performUpsert"): return {"createdRecords": ["recPRACTICE0"], "updatedRecords": [], "records": []}
    recs = (body or {}).get("records") or []
    return {"records": [{"id": r.get("id") or f"recPRACTICE{i}", "fields": r.get("fields")} for i, r in enumerate(recs)]}

hub.area("airtable", "Airtable", "airtable", {
    "list_bases": {"gate": None, "run": run_bases, "describe": lambda p: "List the Airtable bases MBang AI can use (read only)"},
    "list_tables": {"gate": None, "run": run_tables, "describe": lambda p: "List the tables in an Airtable base (read only)"},
    "list_records": {"gate": None, "run": run_records, "describe": lambda p: f"Read rows from Airtable table {p.get('table') or ''}".rstrip() + " (read only)"},
    "create_records": {"gate": "write", "run": run_create, "verify": verify_rows, "describe": lambda p: f"Add {_pl.n(len(p.get('records') or [1]), 'row')} to Airtable table {p.get('table')}"},
    "update_records": {"gate": "write", "run": run_update, "verify": verify_rows, "describe": lambda p: f"Update {_pl.n(len(p.get('records') or []), 'row')} in Airtable table {p.get('table')}"},
    "upsert_records": {"gate": "write", "run": run_upsert, "verify": verify_rows, "describe": lambda p: f"Add or update {_pl.n(len(p.get('records') or []), 'row')} in Airtable table {p.get('table')} (matched on {', '.join(p.get('merge_on') or [])})"},
    "create_table": {"gate": "write", "run": run_table, "verify": verify_table, "describe": lambda p: f"Create Airtable table '{p.get('name')}'"},
    "create_field": {"gate": "write", "run": run_field, "verify": verify_field, "describe": lambda p: f"Add field '{(p.get('field') or {}).get('name')}' to Airtable table {p.get('table')}"},
}, practice, live_note="Writes only to bases you granted MBang AI. Creating and updating things in your own account runs straight away; anything sent to other people waits for your approval.", test=_t)
