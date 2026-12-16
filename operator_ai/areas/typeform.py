"""Typeform through OAuth (oauth_connect PROV["typeform"], `offline` scope for a refresh token).
  list_forms        forms in the account (read)
  create_form       create a form with fields built in MBang AI (write gate)
  add_fields        append fields to an existing form (read, then full update; write gate)
  read_responses    latest responses to a form (read; answers stay in this workspace)
  register_webhook  send a form's new responses to an HTTPS URL (write gate)
Practice never calls Typeform."""
from .. import plurals as _pl
import re
from .. import connections, exec_hub as hub

F = connections.F
API = "https://api.typeform.com"
TYPES = {"short_text", "long_text", "email", "phone_number", "number", "multiple_choice", "dropdown", "yes_no", "date", "rating", "opinion_scale", "website", "statement"}

def _H(ctx): return {"Authorization": f"Bearer {ctx['conn'].get('token')}"} if ctx["mode"] == "live" else {}

def _t(c):
    j = hub.Http("typeform", "live").req("GET", f"{API}/me", headers={"Authorization": f"Bearer {c['token']}"}) or {}
    return (True, f"Typeform account {j.get('email') or j.get('alias')} connected") if j.get("email") or j.get("alias") else (False, "Typeform didn't return your account")

connections.CONN.setdefault("typeform", dict(label="Typeform", rows=[], login="Your Typeform account",
    how="Press Connect and allow MBang AI to build forms and read responses.", fields=[F("token", "Access token (filled in by Connect)")], test=_t))

def _fid(p):
    v = str(p.get("form_id") or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9]{4,32}", v): raise hub.ExError("Missing or invalid Typeform form id.", "It's the code in the form's URL (typeform.com/to/<id>).", "invalid")
    return v

def _fields(p):
    out = []
    for f in p.get("fields") or []:
        if not isinstance(f, dict) or not str(f.get("title") or "").strip(): raise hub.ExError("Each field needs a title.", "For example {title: 'Your email', type: 'email'}.", "invalid")
        t = str(f.get("type") or "short_text")
        if t not in TYPES: raise hub.ExError(f"Typeform field type '{t}' isn't supported here.", "Use one of: " + ", ".join(sorted(TYPES)), "invalid")
        x = {"title": str(f["title"]), "type": t}
        if t in ("multiple_choice", "dropdown"):
            ch = [str(c) for c in f.get("choices") or [] if str(c).strip()]
            if not ch: raise hub.ExError(f"'{f['title']}' needs choices.", "Give a list of choices.", "invalid")
            x["properties"] = {"choices": [{"label": c} for c in ch]}
        if f.get("required"): x["validations"] = {"required": True}
        out.append(x)
    return out

def run_list(h, p, ctx):
    j = h.req("GET", f"{API}/forms", headers=_H(ctx), params={"page_size": 50}) or {}
    return {"forms": [{"id": f.get("id"), "title": f.get("title"), "url": (f.get("_links") or {}).get("display")} for f in j.get("items") or []]}

def run_create(h, p, ctx):
    title = str(p.get("title") or "").strip(); fields = _fields(p)
    if not title or not fields: raise hub.ExError("A form needs a title and at least one field.", "Give title and fields.", "invalid")
    j = h.req("POST", f"{API}/forms", headers=_H(ctx), json_body={"title": title, "fields": fields}) or {}
    return {"form_id": j.get("id"), "url": (j.get("_links") or {}).get("display")}

def run_add(h, p, ctx):
    fid = _fid(p); new = _fields(p)
    if not new: raise hub.ExError("No fields to add.", "Give at least one field.", "invalid")
    form = h.req("GET", f"{API}/forms/{fid}", headers=_H(ctx)) or {}
    if not form.get("id"): raise hub.ExError("Typeform didn't return that form.", "Check the form id.", "provider")
    keep = {k: form[k] for k in ("title", "type", "settings", "theme", "workspace", "hidden", "variables", "welcome_screens", "thankyou_screens", "logic") if k in form}
    h.req("PUT", f"{API}/forms/{fid}", headers=_H(ctx), json_body={**keep, "fields": list(form.get("fields") or []) + new})
    return {"form_id": fid, "fields": len(form.get("fields") or []) + len(new)}

def run_responses(h, p, ctx):
    j = h.req("GET", f"{API}/forms/{_fid(p)}/responses", headers=_H(ctx), params={"page_size": min(int(p.get("limit") or 25), 100)}) or {}
    return {"total": j.get("total_items"), "responses": [{"submitted_at": r.get("submitted_at"),
            "answers": [{"field": (a.get("field") or {}).get("ref"), "type": a.get("type"), "value": a.get(a.get("type") or "")} for a in r.get("answers") or []]}
            for r in j.get("items") or []]}

def run_webhook(h, p, ctx):
    url = str(p.get("url") or "").strip(); tag = str(p.get("tag") or "mbang").strip()
    if not url.startswith("https://"): raise hub.ExError("The webhook URL must be HTTPS.", "Use your MBang AI or Zapier HTTPS endpoint.", "invalid")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", tag): raise hub.ExError("Invalid webhook tag.", "Use letters, numbers, - or _.", "invalid")
    body = {"url": url, "enabled": True, "verify_ssl": True}
    if p.get("secret"): body["secret"] = str(p["secret"])
    h.req("PUT", f"{API}/forms/{_fid(p)}/webhooks/{tag}", headers=_H(ctx), json_body=body)
    return {"form_id": _fid(p), "tag": tag, "enabled": True}

# Phase H, part 2: read a write back from Typeform (one GET) before chat says it was done.
def _form(h, ctx, fid):
    j = (h.req("GET", f"{API}/forms/{fid}", headers=_H(ctx)) or {}) if fid else {}
    if not fid or str(j.get("id") or "") != fid: raise hub.ExError("Typeform doesn't show that form.", "Check your forms in Typeform.", "not_found")
    return j

def verify_create(h, p, res, ctx):
    j = _form(h, ctx, str(res.get("form_id") or ""))
    return {"link": (j.get("_links") or {}).get("display") or res.get("url")}

def verify_add(h, p, res, ctx):
    j = _form(h, ctx, str(res.get("form_id") or ""))
    if len(j.get("fields") or []) != res.get("fields"): raise hub.ExError("Typeform doesn't show the new fields on that form.", "Check the form in Typeform before adding them again.", "not_found")
    return {"link": (j.get("_links") or {}).get("display")}

def verify_webhook(h, p, res, ctx):
    fid, tag = str(res.get("form_id") or ""), str(res.get("tag") or "")
    j = (h.req("GET", f"{API}/forms/{fid}/webhooks/{tag}", headers=_H(ctx)) or {}) if fid and tag else {}
    if not tag or str(j.get("tag") or "") != tag or str(j.get("url") or "") != str(p.get("url") or "").strip():
        raise hub.ExError("Typeform doesn't show that webhook on the form.", "Check the form's webhooks in Typeform (Connect > Webhooks).", "not_found")
    return {}

def practice(method, url, body):
    if url.endswith("/me"): return {"alias": "practice", "email": "practice@example.invalid"}
    if url.endswith("/forms") and method == "GET": return {"items": [{"id": "PRACT1", "title": "Practice form", "_links": {"display": "https://example.typeform.com/to/PRACT1"}}]}
    if url.endswith("/responses"): return {"total_items": 0, "items": []}
    if url.endswith("/forms"): return {"id": "PRACT2", "_links": {"display": "https://example.typeform.com/to/PRACT2"}}
    if method == "GET": return {"id": "PRACT1", "title": "Practice form", "fields": []}
    return {}

hub.area("typeform", "Typeform", "typeform", {
    "list_forms": {"gate": None, "run": run_list, "describe": lambda p: "List your Typeform forms (read only)"},
    "create_form": {"gate": "write", "run": run_create, "verify": verify_create, "describe": lambda p: f"Create Typeform form '{p.get('title')}' with {_pl.n(len(p.get('fields') or []), 'field')}"},
    "add_fields": {"gate": "write", "run": run_add, "verify": verify_add, "describe": lambda p: f"Add {_pl.n(len(p.get('fields') or []), 'field')} to Typeform form {p.get('form_id')}"},
    "read_responses": {"gate": None, "run": run_responses, "describe": lambda p: f"Read the latest responses to Typeform form {p.get('form_id')}"},
    "register_webhook": {"gate": "write", "run": run_webhook, "verify": verify_webhook, "describe": lambda p: f"Send new responses of Typeform form {p.get('form_id')} to {p.get('url')}"},
}, practice, live_note="Each change waits for your approval.", test=_t)
