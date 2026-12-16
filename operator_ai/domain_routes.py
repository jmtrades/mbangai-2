"""HTTP surface for the domain agent + autonomous funnels (domains-v1).
  POST /api/mbang/domains/auto            {brand, offer, niche?, audience?, kind?}  -> pick + register (sandbox) + DNS + build funnel
  GET  /api/mbang/domains                 this workspace's domains (sandbox + real) with their funnel
  GET  /api/mbang/domains/{d}/bundle      deployable static zip
  POST /api/mbang/domains/{d}/buy         real purchase -> approval card with the exact price (needs Porkbun keys; never automatic)
  POST /api/mbang/domains/{d}/netlify     Netlify deploy -> approval card (publish_site area, gate 'post')
  GET  /d/{domain}/{page}, POST /d/{domain}/submit   serve a registered domain's funnel on this host
  Host header middleware: a request whose Host is a registered domain with a funnel is served that funnel at /."""
from fastapi import APIRouter, Body, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from . import autofunnel, domain_agent as da, sites
from .auth import require as R

router = APIRouter()

def _site_for(domain):
    from . import custom_domains as _cd
    known, live = _cd.resolve(domain)
    if known:   # launch B: own domain -> only while live, and only that workspace's own funnel
        if not live: raise HTTPException(404, "not found")
        try: m = sites._meta(live["slug"])
        except Exception: raise HTTPException(404, "not found")
        if m.get("tenant") != live["tenant"]: raise HTTPException(404, "not found")
        return {"domain": live["domain"], "slug": live["slug"], "status": "registered", "tenant": live["tenant"]}, m
    r = da.get(domain)
    if not r or r.get("status") != "registered" or not r.get("slug"): raise HTTPException(404, "not found")
    return r, sites._meta(r["slug"])

def _mine(domain, u):
    """This workspace's domain, and (perf1216 s6) when it carries a funnel, only for the member who built that funnel or the
    owner / a coach: sites._own, the same rule every /api/mbang/sites route uses."""
    r = da.get(domain)
    if not r or r.get("tenant") != sites._tid(): raise HTTPException(404, "not found")
    if r.get("slug"):
        try: sites._own(r["slug"], u)
        except HTTPException: raise
        except Exception: raise HTTPException(404, "not found")
    return r

@router.post("/api/mbang/domains/auto")
def domains_auto(p: dict = Body(...), u=Depends(R("mbang"))):
    brand = str(p.get("brand") or "").strip()[:60]
    if not brand: raise HTTPException(400, "Give me the brand name")
    res = autofunnel.run(u, brand, str(p.get("offer") or "")[:120], str(p.get("niche") or "")[:60], str(p.get("audience") or "")[:120],
                         kind=p.get("kind") if p.get("kind") in ("vsl", "webinar") else None)
    return res

@router.get("/api/mbang/domains")
def domains_list(u=Depends(R("mbang"))):
    return {"domains": [{**r, "events": da.events(r["domain"])} for r in da.for_tenant(sites._tid())], "sandbox_label": da.SANDBOX_LABEL}

@router.get("/api/mbang/domains/{domain}/bundle")
def domains_bundle(domain: str, request: Request, u=Depends(R("mbang"))):
    r = _mine(domain, u)
    if not r.get("slug"): raise HTTPException(400, "No funnel on this domain yet")
    from . import oauth_connect
    base = oauth_connect.public_base(request) or str(request.base_url)
    z = autofunnel.bundle(sites._meta(r["slug"]), base)
    return Response(z, media_type="application/zip", headers={"Content-Disposition": f'attachment; filename="{domain}-funnel.zip"'})

@router.post("/api/mbang/domains/{domain}/buy")
def domains_buy(domain: str, u=Depends(R("mbang"))):
    if u.get("role") != "owner": raise HTTPException(403, "Only the owner can buy a domain")
    r = _mine(domain, u)
    res = da.PorkbunRegistrar().register(domain, {"tenant": sites._tid(), "username": u.get("username"), "user": u, "slug": r.get("slug")})
    return res

@router.post("/api/mbang/domains/{domain}/netlify")
def domains_netlify(domain: str, u=Depends(R("mbang"))):
    r = _mine(domain, u)
    if not r.get("slug"): raise HTTPException(400, "No funnel on this domain yet")
    from . import exec_hub as hub
    title = ((sites._meta(r["slug"]) or {}).get("title") or domain)[:80]   # the card names the real funnel, not 'your funnel'
    return hub.propose("publish_site", "publish", {"slug": r["slug"], "title": title}, u, None)

def _serve(domain, page, base, e="", request=None):
    r, m = _site_for(domain)
    sites.draft_gate(m, request)   # perf1216 s6: a draft, unpublished or archived funnel is not public on its domain either (as on /s/<slug>)
    if not page: return RedirectResponse(f"{base}/{m['pages'][0]}")
    alias = {"thanks": "confirm", "thank-you": "confirm", "index": m["pages"][0], "index.html": m["pages"][0]}.get(page)
    if page not in m["pages"] and alias in m["pages"]: page = alias
    if page not in m["pages"]: raise HTTPException(404, "not found")
    h = autofunnel.page_html(m, page, lambda p: f"{base}/{p}")
    if e == "email": h = h.replace("<body>", '<body><div role="alert" style="background:#fff4e5;color:#7a4b00;text-align:center;padding:12px">That email doesn\'t look right. Check it and try again.</div>', 1)
    hd = dict(sites._HDR)
    if (m.get("copy") or {}).get("video"): hd["Content-Security-Policy"] += f"; frame-src {sites.FRAME_SRC}"
    return HTMLResponse(h, headers=hd)

async def _submit(domain, request, base):
    r, m = _site_for(domain)
    sites.draft_gate(m, request)
    resp = await sites.site_submit(r["slug"], request)
    loc = resp.headers.get("location", "")
    if loc.startswith(f"/s/{r['slug']}/"): resp.headers["location"] = f"{base}/" + loc[len(f"/s/{r['slug']}/"):]
    return resp

@router.get("/d/{domain}", include_in_schema=False)
@router.get("/d/{domain}/", include_in_schema=False)
def d_root(domain: str, request: Request): return _serve(domain, "", _base(domain, request), request=request)
@router.get("/d/{domain}/{page}", include_in_schema=False)
def d_page(domain: str, page: str, request: Request, e: str = ""): return _serve(domain, page, _base(domain, request), e, request=request)
@router.post("/d/{domain}/submit", include_in_schema=False)
async def d_submit(domain: str, request: Request): return await _submit(domain, request, _base(domain, request))

def _base(domain, request): return "" if request.scope.get("_funnel_host") == domain else f"/d/{domain}"

class HostRouter:
    """ASGI middleware: Host = a registered funnel domain -> serve that funnel at the root (sandbox domains on staging, real ones once pointed here).
    Only GET/HEAD page paths and POST /submit are mapped; /api, /s, /d and everything else on such a Host is a 404 (no app surface on funnel hosts)."""
    def __init__(self, app): self.app = app
    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            host = next((v.decode() for k, v in scope.get("headers") or [] if k == b"host"), "")
            r = da.resolve_host(host) if host and "." in host and not host.split(":")[0].replace(".", "").isdigit() and not host.startswith("localhost") else None
            if not r and host and "." in host:   # launch B: a member's own domain that isn't live yet -> neutral 404, never the app or another site
                try:
                    from . import custom_domains as _cd
                    known, _live = _cd.resolve(host)
                except Exception: known = False
                if known:
                    resp = HTMLResponse("Not found", status_code=404); return await resp(scope, receive, send)
            if r:
                path = scope.get("path") or "/"; seg = path.strip("/")
                import re
                if seg in ("robots.txt", "sitemap.xml") and scope.get("method") in ("GET", "HEAD"):   # launch D1/D3: the member's own, never the app's
                    from . import public_site
                    try: pages = [k for k in (sites._meta(r["slug"]).get("pages") or {})] if r.get("slug") else []
                    except Exception: pages = []
                    resp = (Response(public_site.member_robots(r["domain"]), media_type="text/plain") if seg == "robots.txt"
                            else Response(public_site.member_sitemap(r["domain"], [p for p in pages if isinstance(p, str) and re.fullmatch(r"[a-z][a-z\-]{0,30}", p)]), media_type="application/xml"))
                    return await resp(scope, receive, send)
                if seg and not re.fullmatch(r"[a-z][a-z\-]{0,30}(\.html)?", seg):
                    resp = HTMLResponse("Not found", status_code=404); return await resp(scope, receive, send)
                seg = seg[:-5] if seg.endswith(".html") else seg
                scope = dict(scope); scope["path"] = f"/d/{r['domain']}/{seg}" if seg else f"/d/{r['domain']}/"; scope["raw_path"] = scope["path"].encode()
                scope["_funnel_host"] = r["domain"]
        await self.app(scope, receive, send)
