"""Hosted member web apps (t936u): the public app at /a/<slug>/ and its API, plus the member's own list / publish endpoints.
Drafts answer only their builder (sites.draft_gate rules); published apps answer everyone. No AI credits are used here."""
import json
import secrets

from fastapi import APIRouter, Body, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from . import webapp_codegen as G, webapp_hosted as H, webapp_preview as PV, webapp_spec as S
from .auth import require as R

router = APIRouter()


def _tid():
    from . import sites
    return sites._tid()


def _app(slug, request):
    try: h = H.get(slug)
    except H.AppError: raise HTTPException(404, "not found")
    from . import sites
    sites.draft_gate(h.meta, request)
    return h


def _csp(nonce):
    return (f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'unsafe-inline'; connect-src 'self'; img-src 'self' data:; "
            "form-action 'none'; frame-ancestors 'self'; base-uri 'none'")


@router.get("/a/{slug}", include_in_schema=False)
def hosted_root(slug: str):
    if not H.SLUG_RX.match(slug or ""): raise HTTPException(404, "not found")
    return RedirectResponse(f"/a/{slug}/", status_code=307)


@router.get("/a/{slug}/", include_in_schema=False)
def hosted_page(slug: str, request: Request):
    h = _app(slug, request)
    nonce = secrets.token_urlsafe(16)
    banner = "" if h.meta.get("published") else "Draft (Beta): only you can open this until you say 'publish my app'. Data you add here is kept."
    html = G.index_html(h.spec, api=f"/a/{slug}/api", nonce=nonce, csrf_cookie=None, banner=banner)
    return HTMLResponse(html, headers={"Cache-Control": "no-store", "X-Robots-Tag": "noindex" if not h.meta.get("published") else "noindex, nofollow",
                                       "Referrer-Policy": "no-referrer", "X-Content-Type-Options": "nosniff", "Content-Security-Policy": _csp(nonce)})


@router.api_route("/a/{slug}/api/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"], include_in_schema=False)
async def hosted_api(slug: str, path: str, request: Request):
    h = _app(slug, request)
    if request.method == "POST" and path.strip("/") in ("auth/login", "auth/signup"):
        from .buyer import client_ip   # G2: the one trusted-proxy-aware reader
        ip = client_ip(request)
        if not H.rate_ok(slug, ip): return JSONResponse({"error": "Too many attempts. Wait a few minutes and try again."}, 429)
    body = None
    if request.method in ("POST", "PUT", "PATCH"):
        raw = await request.body()
        if len(raw) > 200000: return JSONResponse({"error": "That request is too large."}, 400)
        if raw:
            if not (request.headers.get("content-type") or "").lower().startswith("application/json"):
                return JSONResponse({"error": "Send JSON (content-type: application/json)."}, 400)
            try: body = json.loads(raw)
            except ValueError: return JSONResponse({"error": "That isn't valid JSON."}, 400)
    status, out = PV.handle(h, request.method, path, request.headers.get("authorization"), body, dict(request.query_params))
    return JSONResponse(out, status, headers={"Cache-Control": "no-store", "X-Robots-Tag": "noindex"})


def _own(slug, u):
    try: h = H.get(slug)
    except H.AppError: raise HTTPException(404, "not found")
    if h.meta.get("tenant") != _tid() or (h.meta.get("username") != u.get("username") and u.get("role") not in ("owner", "coach")):
        raise HTTPException(404, "not found")
    return h


@router.get("/api/mbang/webapps/apps")
def apps_list(u=Depends(R("mbang"))):
    return {"apps": [H.public(h) for h in H.mine(_tid(), u.get("username"))]}


@router.post("/api/mbang/webapps/apps")
def apps_create(p: dict = Body(...), u=Depends(R("mbang"))):
    try:
        spec = (p or {}).get("spec") or S.draft_from_text(str((p or {}).get("text") or "")[:2000])
        return H.public(H.create(_tid(), u.get("username"), spec))
    except (S.SpecError, H.AppError) as e: raise HTTPException(getattr(e, "status", 400), str(e))


@router.put("/api/mbang/webapps/apps/{slug}")
def apps_update(slug: str, p: dict = Body(...), u=Depends(R("mbang"))):
    h = _own(slug, u)
    try: return H.public(H.update_spec(h, (p or {}).get("spec"), "edited in the builder"))
    except (S.SpecError, H.AppError) as e: raise HTTPException(getattr(e, "status", 400), str(e))


@router.post("/api/mbang/webapps/apps/{slug}/publish")
def apps_publish(slug: str, u=Depends(R("mbang"))):
    return H.public(H.set_published(_own(slug, u), True))


@router.post("/api/mbang/webapps/apps/{slug}/unpublish")
def apps_unpublish(slug: str, u=Depends(R("mbang"))):
    return H.public(H.set_published(_own(slug, u), False))
