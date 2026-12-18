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
        return {"domain": live["domain"], "slug": live["slug"], "status": "registered", "tenant": live["tenant"], "custom": True}, m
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
    if r.get("custom"):
        # Match the hosted renderer, publication checks and per-page policy for this exact site.
        target = page or m["pages"][0]
        if target in ("index", "index.html"): target = m["pages"][0]
        if not page or target == "watch" and sites.is_landing(m):
            suffix = ("?" + request.url.query) if request.url.query else ""
            return RedirectResponse(f"{base}/{sites.page_path(m, target)}{suffix}")
        response = sites.site_page(r["slug"], target, request, e)
        prefix = f"/s/{r['slug']}/"
        loc = response.headers.get("location", "")
        if loc.startswith(prefix): response.headers["location"] = f"{base}/" + loc[len(prefix):]
        if isinstance(response, HTMLResponse):
            response.body = response.body.replace(prefix.encode(), f"{base}/".encode())
            response.headers["content-length"] = str(len(response.body))
        return response
    if not page: return RedirectResponse(f"{base}/{m['pages'][0]}")
    alias = {"thanks": "confirm", "thank-you": "confirm", "index": m["pages"][0], "index.html": m["pages"][0]}.get(page)
    if page not in m["pages"] and alias in m["pages"]: page = alias
    if page not in m["pages"]: raise HTTPException(404, "not found")
    h = autofunnel.page_html(m, page, lambda p: f"{base}/{p}")
    if e == "email": h = h.replace("<body>", '<body><div role="alert" style="background:#fff4e5;color:#7a4b00;text-align:center;padding:12px">That email doesn\'t look right. Check it and try again.</div>', 1)
    hd = dict(sites._HDR)
    if (m.get("copy") or {}).get("video"): hd["Content-Security-Policy"] += f"; frame-src {sites.FRAME_SRC}"
    from . import funnel_studio
    return HTMLResponse(h, headers=funnel_studio.page_headers(hd, h))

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
                    if scope.get("path") == _cd.TLS_CHECK and scope.get("method") == "GET" and _cd.tls_pending(host):
                        resp = Response(status_code=204, headers={"X-Funnel-Host": _cd.norm(host.split(":")[0]), "Cache-Control": "no-store"})
                    else:
                        resp = HTMLResponse("Not found", status_code=404)
                    return await resp(scope, receive, send)
            if r:
                path = scope.get("path") or "/"; seg = path.strip("/")
                import re
                if scope.get("method") in ("GET", "HEAD") and re.fullmatch(r"fx/fonts/[A-Za-z0-9_-]{1,100}\.woff2", seg):
                    return await self.app(scope, receive, send)
                # Public resources for this exact domain's approved site. The webinar player also
                # builds absolute /s/<slug>/x/ URLs at run time. Never mount the app or host controls.
                prefix = "s/" + r["slug"] + "/"
                resource = seg.removeprefix(prefix)
                method = scope.get("method")
                auxiliary = (method in ("GET", "HEAD") and (
                    resource in ("x/room.js", "x/state") or re.fullmatch(r"m-[0-9a-f]{12}\.(mp4|webm|mov)", resource))
                    or method == "POST" and resource in ("x/chat", "x/ping", "x/offer", "engine-register", "tracking-consent"))
                if auxiliary:
                    try:
                        attached, meta = _site_for(r["domain"])
                        if (attached.get("custom") and attached["slug"] == r["slug"] and meta.get("published")
                                and not meta.get("archived") and (not resource.startswith("x/") or meta.get("kind") == "webr")):
                            url = "/" + prefix + resource
                            return await self.app(dict(scope, path=url, raw_path=url.encode()), receive, send)
                    except HTTPException:
                        pass
                    return await HTMLResponse("Not found", status_code=404)(scope, receive, send)
                # Engine registration and tracking consent return a hosted URL for the next page.
                if seg.startswith(prefix) and method in ("GET", "HEAD") and re.fullmatch(r"[a-z][a-z-]{0,30}", resource):
                    seg = resource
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
