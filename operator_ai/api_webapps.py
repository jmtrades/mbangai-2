"""Web app builder + 'Connect your domain': HTTP surface (member-only, workspace-scoped). Mounted through api_custom_domains.router.

  GET    /api/mbang/webapps/status                       what works now (preview, download) and the publish gate (Beta)
  POST   /api/mbang/webapps/draft          {text}        first-draft app spec from a plain ask (the member edits it)
  POST   /api/mbang/webapps/generate       {spec}        the generated files (schema.sql, src/worker.js, public/index.html, ...)
  POST   /api/mbang/webapps/download       {spec}        the same as a .zip
  POST   /api/mbang/webapps/previews       {spec}        start a private preview on its own temp SQLite database
  GET    /api/mbang/webapps/previews/{id}/               the preview app (front end)
  *      /api/mbang/webapps/previews/{id}/api/{path}     the preview app's API (same routes as the published worker)
  DELETE /api/mbang/webapps/previews/{id}
  POST   /api/mbang/webapps/publish        {spec}        behind the hosting-approval gate: answers needs_hosting_approval until approved
  GET    /api/mbang/webapps/domains                      this workspace's connected domains and their records
  POST   /api/mbang/webapps/domains        {host, app}   start connecting a domain: returns the DNS records to add
  POST   /api/mbang/webapps/domains/{host}/verify        look the records up in DNS now; TLS is gated like publish
  POST   /api/mbang/webapps/domains/{host}/remove
  GET    /api/mbang/webapps/studio                       a simple member page for all of the above
Nothing here uses AI credits: generation and preview are local and deterministic."""
import secrets

from fastapi import APIRouter, Body, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response

from . import webapp_codegen as G, webapp_domains as D, webapp_preview as PV, webapp_publish as P, webapp_spec as S
from .auth import require as R

router = APIRouter()


def _tid():
    from . import sites
    return sites._tid()


def _spec(p):
    try: return S.validate((p or {}).get("spec"))
    except S.SpecError as e: raise HTTPException(400, str(e))


@router.get("/api/mbang/webapps/status")
def wa_status(u=Depends(R("mbang"))):
    return {"build": "available", "preview": "available", "download": "available", "label": "Beta", **{"hosting": P.status()},
            "domains": {"connect": "available", "tls": "live" if P.status()["publish"] == "available" else "needs_hosting_approval"}}


@router.post("/api/mbang/webapps/draft")
def wa_draft(p: dict = Body(...), u=Depends(R("mbang"))):
    t = str((p or {}).get("text") or "")[:2000]
    if not t.strip(): raise HTTPException(400, "Describe the app in a sentence, like 'track my clients, bookings and invoices'.")
    return {"spec": S.draft_from_text(t), "note": "First draft. Rename tables and fields or add new ones before you preview."}


@router.post("/api/mbang/webapps/generate")
def wa_generate(p: dict = Body(...), u=Depends(R("mbang"))):
    spec = _spec(p)
    return {"spec": spec, "files": G.generate(spec), "label": "Beta"}


@router.post("/api/mbang/webapps/download")
def wa_download(p: dict = Body(...), u=Depends(R("mbang"))):
    spec = _spec(p)
    return Response(G.bundle_zip(spec), media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{G.slug(spec)}.zip"', "Cache-Control": "no-store"})


@router.post("/api/mbang/webapps/previews")
def wa_preview_new(p: dict = Body(...), u=Depends(R("mbang"))):
    spec = _spec(p)
    try: return PV.public(PV.create(_tid(), spec))
    except PV.PreviewError as e: raise HTTPException(e.status, str(e))


def _preview(pid):
    try: return PV.get(_tid(), pid)
    except PV.PreviewError as e: raise HTTPException(e.status, str(e))


@router.get("/api/mbang/webapps/previews/{pid}/")
def wa_preview_page(pid: str, u=Depends(R("mbang"))):
    pv = _preview(pid)
    nonce = secrets.token_urlsafe(16)
    h = G.index_html(pv.spec, api=f"/api/mbang/webapps/previews/{pv.id}/api", nonce=nonce, csrf_cookie="opai_csrf",
                     banner="Preview (Beta): private to you, on a temporary test database that is deleted after 45 minutes.")
    return HTMLResponse(h, headers={"Cache-Control": "no-store", "X-Robots-Tag": "noindex", "X-Frame-Options": "DENY", "Referrer-Policy": "no-referrer",
                                    "Content-Security-Policy": f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'unsafe-inline'; "
                                                               "connect-src 'self'; img-src 'self' data:; form-action 'none'; frame-ancestors 'none'; base-uri 'none'"})


@router.api_route("/api/mbang/webapps/previews/{pid}/api/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
async def wa_preview_api(pid: str, path: str, request: Request, u=Depends(R("mbang"))):
    pv = _preview(pid)
    body = None
    if request.method in ("POST", "PUT", "PATCH"):
        raw = await request.body()
        if len(raw) > 200000: return JSONResponse({"error": "That request is too large."}, 400)
        if raw:
            if not (request.headers.get("content-type") or "").lower().startswith("application/json"):
                return JSONResponse({"error": "Send JSON (content-type: application/json)."}, 400)
            import json
            try: body = json.loads(raw)
            except ValueError: return JSONResponse({"error": "That isn't valid JSON."}, 400)
    status, out = PV.handle(pv, request.method, path, request.headers.get("authorization"), body, dict(request.query_params))
    return JSONResponse(out, status, headers={"Cache-Control": "no-store"})


@router.delete("/api/mbang/webapps/previews/{pid}")
def wa_preview_end(pid: str, u=Depends(R("mbang"))):
    try: PV.delete(_tid(), pid)
    except PV.PreviewError as e: raise HTTPException(e.status, str(e))
    return {"ok": True}


@router.post("/api/mbang/webapps/publish")
def wa_publish(p: dict = Body(...), u=Depends(R("mbang"))):
    spec = _spec(p)
    out = P.publish(_tid(), spec)
    return JSONResponse(out, 202 if out.get("status") == P.NeedsHostingApproval.status else 200)


def _derr(e): return HTTPException(e.status, str(e))


@router.get("/api/mbang/webapps/domains")
def wa_domains(u=Depends(R("mbang"))):
    return {"domains": [D.public(d) for d in D.for_tenant(_tid())], "target": D.target(), "tls": P.status()}


def _wa_domain_guard(host, u):
    """perf1216 s6: a domain that is already connected in this workspace is re-pointed or removed only by the owner or a coach
    (the record does not say which member connected it, so no other role may change it)."""
    try: cur = D.get(D.check_host(host))
    except Exception: cur = None
    if cur and cur.get("state") != "removed" and cur.get("tenant") == _tid() and u.get("role") not in ("owner", "coach"):
        raise HTTPException(404, "That domain isn't connected here.")

@router.post("/api/mbang/webapps/domains")
def wa_domain_connect(p: dict = Body(...), u=Depends(R("mbang"))):
    _wa_domain_guard((p or {}).get("host"), u)
    try: return D.connect(_tid(), (p or {}).get("host"), (p or {}).get("app"))
    except D.DomainError as e: raise _derr(e)


@router.post("/api/mbang/webapps/domains/{host}/verify")
def wa_domain_verify(host: str, u=Depends(R("mbang"))):
    try: return D.verify(_tid(), host)
    except D.DomainError as e: raise _derr(e)


@router.post("/api/mbang/webapps/domains/{host}/remove")
def wa_domain_remove(host: str, u=Depends(R("mbang"))):
    _wa_domain_guard(host, u)
    try: return D.remove(_tid(), host)
    except D.DomainError as e: raise _derr(e)


STUDIO = r"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>App builder (Beta)</title><style>
body{font-family:system-ui,-apple-system,Segoe UI,sans-serif;max-width:900px;margin:24px auto;padding:0 16px;color:#14171a}
textarea,input{width:100%;box-sizing:border-box;padding:8px;border:1px solid #ccd;border-radius:6px;font:inherit;margin:6px 0}
textarea.code{font-family:ui-monospace,monospace;font-size:13px;min-height:260px}button{padding:8px 14px;border:0;border-radius:6px;background:#2457ff;color:#fff;cursor:pointer;margin:4px 4px 4px 0}
.card{border:1px solid #e3e6ee;border-radius:10px;padding:16px;margin:16px 0}.tag{background:#fff3cd;border-radius:4px;padding:2px 6px;font-size:13px}
table{border-collapse:collapse;width:100%}td,th{border-bottom:1px solid #eef;padding:6px;text-align:left;font-size:14px;word-break:break-all}.msg{color:#555}.err{color:#b00020}
</style></head><body>
<h1>Build a web app <span class="tag">Beta</span></h1>
<div class="card"><h2>1. Describe it</h2><input id="ask" placeholder="e.g. an app to track my clients, bookings and invoices"><button id="draft">Draft the app</button>
<p class="msg">Edit the tables and fields below (JSON). Field types: text, longtext, integer, number, money, boolean, date, datetime, email, url, phone, choice.</p>
<textarea id="spec" class="code"></textarea><button id="preview">Try it (private preview)</button><button id="download">Download the code</button><button id="publish">Publish</button>
<p id="out" class="msg"></p></div>
<div class="card"><h2>2. Connect your domain</h2><input id="host" placeholder="www.yourbrand.com"><button id="connect">Show the records to add</button>
<div id="doms"></div></div>
<script __NONCE__>
const $ = (id) => document.getElementById(id);
function csrf() { const m = document.cookie.match(/(?:^|; )opai_csrf=([^;]*)/); return m ? decodeURIComponent(m[1]) : ""; }
async function call(method, path, body, raw) {
  const r = await fetch("/api/assistant/webapps" + path, { method, credentials: "same-origin", headers: { "content-type": "application/json", "x-csrf-token": csrf() }, body: body ? JSON.stringify(body) : undefined });
  if (raw && r.ok) return r;
  const j = await r.json().catch(() => ({})); if (!r.ok) throw new Error(j.detail || j.error || ("HTTP " + r.status)); return j;
}
function say(t, bad) { $("out").textContent = t; $("out").className = bad ? "err" : "msg"; }
function spec() { try { return JSON.parse($("spec").value); } catch (e) { throw new Error("The app description isn't valid JSON."); } }
$("draft").onclick = async () => { try { const j = await call("POST", "/draft", { text: $("ask").value }); $("spec").value = JSON.stringify(j.spec, null, 2); say(j.note); } catch (e) { say(e.message, 1); } };
$("preview").onclick = async () => { try { const j = await call("POST", "/previews", { spec: spec() }); window.open(j.url, "_blank", "noopener"); say(j.label); } catch (e) { say(e.message, 1); } };
$("download").onclick = async () => { try { const r = await call("POST", "/download", { spec: spec() }, true); const b = await r.blob(); const a = document.createElement("a"); a.href = URL.createObjectURL(b); a.download = "app.zip"; a.click(); } catch (e) { say(e.message, 1); } };
$("publish").onclick = async () => { try { const j = await call("POST", "/publish", { spec: spec() }); say(j.message || ("Published: " + (j.app_ref || ""))); } catch (e) { say(e.message, 1); } };
function render(list) {
  const box = $("doms"); box.replaceChildren();
  for (const d of list) {
    const c = document.createElement("div"); c.className = "card";
    const h = document.createElement("h3"); h.textContent = d.host + " - " + d.state.replace(/_/g, " "); c.appendChild(h);
    const p = document.createElement("p"); p.textContent = d.status + (d.detail ? " " + d.detail : ""); c.appendChild(p);
    const t = document.createElement("table"); const hr = document.createElement("tr"); for (const k of ["Type", "Host / name", "Value", ""]) { const th = document.createElement("th"); th.textContent = k; hr.appendChild(th); } t.appendChild(hr);
    for (const r of d.records) { const tr = document.createElement("tr"); for (const v of [r.type, r.host, r.value, r.note || r.why || ""]) { const td = document.createElement("td"); td.textContent = v; tr.appendChild(td); } t.appendChild(tr); }
    c.appendChild(t);
    const v = document.createElement("button"); v.textContent = "Check now"; v.onclick = async () => { try { await call("POST", "/domains/" + encodeURIComponent(d.host) + "/verify"); load(); } catch (e) { p.textContent = e.message; } };
    const x = document.createElement("button"); x.textContent = "Disconnect"; x.onclick = async () => { if (confirm("Disconnect " + d.host + "?")) { await call("POST", "/domains/" + encodeURIComponent(d.host) + "/remove"); load(); } };
    c.append(v, x); box.appendChild(c);
  }
}
async function load() { try { render((await call("GET", "/domains")).domains); } catch (e) {} }
$("connect").onclick = async () => { try { await call("POST", "/domains", { host: $("host").value }); load(); } catch (e) { $("doms").textContent = e.message; } };
load();
</script></body></html>"""


@router.get("/api/mbang/webapps/studio")
def wa_studio(u=Depends(R("mbang"))):
    nonce = secrets.token_urlsafe(16)
    return HTMLResponse(STUDIO.replace("__NONCE__", f'nonce="{nonce}"'), headers={
        "Cache-Control": "no-store", "X-Frame-Options": "DENY", "Referrer-Policy": "no-referrer", "X-Robots-Tag": "noindex",
        "Content-Security-Policy": f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'unsafe-inline'; connect-src 'self'; "
                                   "img-src 'self' data:; form-action 'none'; frame-ancestors 'none'; base-uri 'none'"})
