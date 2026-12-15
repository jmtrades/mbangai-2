"""Canva Connect API through OAuth + PKCE (oauth_connect PROV["canva"]). The "build in MBang -> push out" path.
  list_brand_templates  the member's brand templates (read)
  create_design         a new blank design of a preset type (write gate)
  autofill_template     fill a brand template's data fields to make a new design (write gate; async job)
  upload_asset_from_url add an image/video from a public https link to the member's uploads (write gate; async job)
  export_design         export a design as PDF/PNG/JPG/MP4 (write gate; async job: the export link is private to the member)
  job_status            check an autofill / export / upload job (read)
Brand templates and autofill need a Canva Enterprise team (Canva's rule); on other plans Canva answers 403 and the card says so.
Practice never calls out."""
import re
from .. import plurals as _pl
from .. import connections, exec_hub as hub

F = connections.F
API = "https://api.canva.com/rest/v1"
PRESETS = ("doc", "whiteboard", "presentation")
EXPORTS = ("pdf", "png", "jpg", "mp4", "gif", "pptx")
JOBS = {"autofill": "autofills", "export": "exports", "upload": "url-asset-uploads"}


def _H(ctx):
    if ctx["mode"] != "live": return {}
    return {"Authorization": f"Bearer {ctx['conn'].get('token')}", "Content-Type": "application/json"}


def _id(p, key, label):
    v = str(p.get(key) or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9_-]{6,64}", v): raise hub.ExError(f"Give the Canva {label} id.", "", "invalid")
    return v


def _t(c):
    j = hub.Http("canva", "live").req("GET", f"{API}/users/me", headers={"Authorization": f"Bearer {c['token']}"}) or {}
    u = j.get("team_user") or {}
    return (True, f"Canva user {u.get('user_id')} connected") if u.get("user_id") else (False, "Canva didn't confirm the account")


connections.CONN.setdefault("canva", dict(label="Canva", rows=[], login="Your Canva account",
    how="Press Connect and allow MBang AI in Canva.",
    fields=[F("token", "Access token (filled in by Connect)"), F("user_id", "Canva user id (filled in by Connect)", secret=False, required=False)], test=_t))


def _enterprise(fn):
    def run(h, p, ctx):
        try: return fn(h, p, ctx)
        except hub.ExError as e:
            if e.code == 403:
                raise hub.ExError("Canva refused: brand templates and autofill need a Canva Enterprise team.", "Use create_design instead, or connect an Enterprise account.", "scope")
            raise
    return run


def run_templates(h, p, ctx):
    j = h.req("GET", f"{API}/brand-templates", headers=_H(ctx), params={"limit": 50}) or {}
    return {"templates": [{"id": t.get("id"), "title": t.get("title")} for t in (j.get("items") or [])][:50]}


def run_design(h, p, ctx):
    kind = str(p.get("type") or "presentation").lower()
    if kind not in PRESETS: raise hub.ExError(f"Design type must be one of: {', '.join(PRESETS)}.", "", "invalid")
    body = {"design_type": {"type": "preset", "name": kind}, "title": str(p.get("title") or "MBang AI design")[:255]}
    d = (h.req("POST", f"{API}/designs", headers=_H(ctx), json_body=body) or {}).get("design") or {}
    return {"design_id": d.get("id"), "edit_url": (d.get("urls") or {}).get("edit_url"), "title": d.get("title") or body["title"]}


def run_autofill(h, p, ctx):
    fields = p.get("fields")
    if not isinstance(fields, dict) or not fields: raise hub.ExError("Give the template fields to fill, as name: text.", "", "invalid")
    data = {str(k)[:100]: {"type": "text", "text": str(v)[:5000]} for k, v in list(fields.items())[:100]}
    body = {"brand_template_id": _id(p, "template_id", "brand template"), "data": data}
    if p.get("title"): body["title"] = str(p["title"])[:255]
    job = (h.req("POST", f"{API}/autofills", headers=_H(ctx), json_body=body) or {}).get("job") or {}
    return {"job_id": job.get("id"), "status": job.get("status"), "kind": "autofill"}


def run_upload(h, p, ctx):
    url = str(p.get("url") or "").strip()
    if not re.fullmatch(r"https://[^\s]{4,2000}", url): raise hub.ExError("Give a public https link to the file.", "", "invalid")
    body = {"name": str(p.get("name") or url.rsplit("/", 1)[-1] or "upload")[:50], "url": url}
    job = (h.req("POST", f"{API}/url-asset-uploads", headers=_H(ctx), json_body=body) or {}).get("job") or {}
    return {"job_id": job.get("id"), "status": job.get("status"), "kind": "upload"}


def run_export(h, p, ctx):
    fmt = str(p.get("format") or "pdf").lower()
    if fmt not in EXPORTS: raise hub.ExError(f"Export format must be one of: {', '.join(EXPORTS)}.", "", "invalid")
    body = {"design_id": _id(p, "design_id", "design"), "format": {"type": fmt}}
    job = (h.req("POST", f"{API}/exports", headers=_H(ctx), json_body=body) or {}).get("job") or {}
    return {"job_id": job.get("id"), "status": job.get("status"), "kind": "export"}


def run_job(h, p, ctx):
    kind = str(p.get("kind") or "").lower()
    if kind not in JOBS: raise hub.ExError("Say which job: autofill, export or upload.", "", "invalid")
    job = (h.req("GET", f"{API}/{JOBS[kind]}/{_id(p, 'job_id', 'job')}", headers=_H(ctx)) or {}).get("job") or {}
    out = {"job_id": job.get("id"), "status": job.get("status"), "kind": kind}
    if kind == "export": out["urls"] = job.get("urls") or []
    if kind == "autofill": out["design"] = ((job.get("result") or {}).get("design") or {}).get("url")
    if kind == "upload": out["asset_id"] = (job.get("asset") or {}).get("id")
    if job.get("error"): out["error"] = str((job.get("error") or {}).get("message") or "")[:200]
    return out


def verify_design(h, p, res, ctx):
    """Phase H: read the design back from Canva before chat says it was created."""
    did = str(res.get("design_id") or "")
    d = (h.req("GET", f"{API}/designs/{did}", headers=_H(ctx)) or {}).get("design") or {}
    if str(d.get("id") or "") != did: raise hub.ExError("Canva doesn't show that design.", "Check your Canva projects.", "not_found")
    return {"link": (d.get("urls") or {}).get("edit_url") or res.get("edit_url")}


def _verify_job(kind):
    def verify(h, p, res, ctx):
        """Phase H: read the job back from Canva; a job Canva lists as failed is not something that went through."""
        jid = str(res.get("job_id") or "")
        job = (h.req("GET", f"{API}/{JOBS[kind]}/{jid}", headers=_H(ctx)) or {}).get("job") or {}
        if str(job.get("id") or "") != jid or job.get("status") == "failed": raise hub.ExError(f"Canva doesn't show that {kind} as started.", "Check your Canva account.", "not_found")
        return {}
    return verify


def practice(method, url, body):
    if url.endswith("/brand-templates"): return {"items": [{"id": "DAPracticeTpl", "title": "Practice template"}]}
    if url.endswith("/designs"): return {"design": {"id": "DAPracticeDsg", "title": body.get("title"), "urls": {"edit_url": "https://www.canva.com/design/DAPracticeDsg/edit"}}}
    if url.endswith(("/autofills", "/exports", "/url-asset-uploads")): return {"job": {"id": "practicejob01", "status": "in_progress"}}
    return {"job": {"id": url.rsplit("/", 1)[-1], "status": "success", "urls": ["https://export.canva.com/practice.pdf"]}}


hub.area("canva", "Canva", "canva", {
    "list_brand_templates": {"gate": None, "run": _enterprise(run_templates), "describe": lambda p: "Read your Canva brand templates (read only)"},
    "create_design": {"gate": "write", "run": run_design, "verify": verify_design, "describe": lambda p: f"Create a Canva {p.get('type') or 'presentation'} \"{p.get('title') or 'MBang AI design'}\""},
    "autofill_template": {"gate": "write", "run": _enterprise(run_autofill), "verify": _verify_job("autofill"), "describe": lambda p: f"Fill Canva brand template {p.get('template_id')} with {_pl.n(len(p.get('fields') or {}), 'field')}"},
    "upload_asset_from_url": {"gate": "write", "run": run_upload, "verify": _verify_job("upload"), "describe": lambda p: f"Upload {p.get('url')} to your Canva uploads"},
    "export_design": {"gate": "write", "run": run_export, "verify": _verify_job("export"), "describe": lambda p: f"Export Canva design {p.get('design_id')} as {str(p.get('format') or 'pdf').upper()}"},
    "job_status": {"gate": None, "run": run_job, "describe": lambda p: f"Check Canva {p.get('kind')} job {p.get('job_id')}"},
}, practice, live_note="Designs stay private in your Canva account. Brand templates and autofill need Canva Enterprise.", test=_t)
