"""Launch package B: HTTP surface for members' own domains (operator_ai/custom_domains.py).
  GET  /api/mbang/custom-domains                       this workspace's domains, plan limit, which paths are available
  POST /api/mbang/custom-domains                       {domain, slug, path: netlify|builtin, primary: apex|www} -> approval card
  POST /api/mbang/custom-domains/{d}/approve           {hash, yes} the member's tap on that exact card
  POST /api/mbang/custom-domains/{d}/remove            -> approval card (detach; DNS is never touched)
  POST /api/mbang/custom-domains/{d}/retry
  GET  /api/owner/domains/pending                      platform owner: built-in hostnames waiting to be added on Render
  POST /api/owner/domains/{d}/done                     platform owner: marks that infrastructure step done (a person did it)"""
from fastapi import APIRouter, Body, Depends, HTTPException
from . import custom_domains as CD, sites, tenancy
from .auth import require as R

router = APIRouter()

def _err(e): return HTTPException(e.status, str(e))

@router.get("/api/mbang/custom-domains")
def cd_list(u=Depends(R("mbang"))):
    return {"domains": [CD.public(d) for d in CD.for_tenant(sites._tid()) if _visible(d, u)], "limit": CD.limit(),
            "netlify": {"available": CD.netlify_available(), "message": "" if CD.netlify_available() else CD.NETLIFY_SETUP_TEXT},
            "builtin": {"available": bool(CD.builtin_target())}}

def _may(m, u):
    """perf1216 s6: the member who built the page, the owner or a coach (the rule sites._own applies on every page route)."""
    return u.get("role") in ("owner", "coach") or (m or {}).get("username") == u.get("username")

def _visible(d, u):
    if u.get("role") in ("owner", "coach"): return True
    if _goal_site(d.get("slug"), u): return True
    try: return bool(sites._own(d.get("slug"), u))
    except HTTPException: return False

def _goal_site(slug, u):
    """A goal deployment is private to its tenant and creator, just like a built site."""
    if not str(slug or "").startswith("goal-"): return False
    from . import goal_engine, settings
    try: goal_engine._goal_for(u,slug[5:])
    except goal_engine.NotFound: return False
    return bool(settings.get(f"ex_netlify_site_live_{slug}", None))


def _domain_guard(domain, u):
    """A domain that is already on a page in this workspace can be changed only by someone who may change that page."""
    try: d = CD.get(domain)
    except Exception: d = None
    if not d or d.get("tenant") != sites._tid() or d.get("state") == "removed" or not d.get("slug"): return
    try: m = sites._meta(d["slug"])
    except Exception: m = None
    if not _may(m, u) and not _goal_site(d["slug"],u): raise HTTPException(404, "I can't find that domain in this workspace.")

NO_DOMAINS = "Your plan includes no own domains. A free MBang AI address is included; upgrade to connect your own domain."

@router.post("/api/mbang/sites/{slug}/domain")
def site_domain(slug: str, p: dict = Body(default={}), u=Depends(R("mbang"))):
    """Master I-7: the page card's 'use my own domain' (was a 404). Same rules as POST /api/mbang/custom-domains."""
    return cd_request({**(p or {}), "slug": slug}, u)

@router.post("/api/mbang/custom-domains")
def cd_request(p: dict = Body(...), u=Depends(R("mbang"))):
    if CD.limit() == 0 and not [d for d in CD.for_tenant(sites._tid()) if d.get("state") != "removed"]:
        raise HTTPException(402, NO_DOMAINS)   # master I-7: the plan answer first, before any page or hosting check
    slug = str(p.get("slug") or "")
    if not slug:   # stress test 12 Nov (C2): a domain alone 404'd. One page in the workspace -> use it; several -> ask which.
        live = [s for s in (sites.mine(u) or []) if not s.get("archived")]
        if len(live) == 1: slug = live[0]["slug"]
        elif not live: raise HTTPException(400, "Build a page or funnel first, then connect your domain to it.")
        else: raise HTTPException(400, {"message": "Which page should this domain show? Pick one and try again.",
                                        "choices": [{"slug": s["slug"], "title": s.get("title") or s["slug"]} for s in live[:20]]})
    try: m = sites._meta(slug)
    except Exception: m = None
    if not m or m.get("tenant") != sites._tid() or not _may(m, u):
        if p.get("path")!="netlify" or not _goal_site(slug,u): raise HTTPException(404, "I can't find that funnel in this workspace.")
    _domain_guard(p.get("domain"), u)   # a domain already pointing at someone else's page is not theirs to re-point
    try: return CD.request(p.get("domain"), slug, p.get("path") or "builtin", u, p.get("primary") or "apex")
    except CD.DomainError as e: raise _err(e)

@router.post("/api/mbang/custom-domains/{domain}/approve")
def cd_approve(domain: str, p: dict = Body(...), u=Depends(R("mbang"))):
    _domain_guard(domain, u)
    # The original approve action supplies just the exact card hash. Reject ambiguous explicit decisions.
    decision = p.get("yes", True)
    if type(decision) is not bool: raise HTTPException(400, "Confirm or decline the exact change on this card.")
    try: return CD.approve(domain, u, str(p.get("hash") or ""), decision)
    except CD.DomainError as e: raise _err(e)

@router.post("/api/mbang/custom-domains/{domain}/remove")
def cd_remove(domain: str, u=Depends(R("mbang"))):
    _domain_guard(domain, u)
    try: return CD.request_remove(domain, u)
    except CD.DomainError as e: raise _err(e)

@router.post("/api/mbang/custom-domains/{domain}/retry")
def cd_retry(domain: str, u=Depends(R("mbang"))):
    _domain_guard(domain, u)
    try: return CD.retry(domain, u)
    except CD.DomainError as e: raise _err(e)

def _platform_owner(u):
    if tenancy.is_client() or u.get("role") != "owner": raise HTTPException(403, "Not available in this workspace")

@router.get("/api/owner/domains/pending")
def cd_owner_pending(u=Depends(R("mbang"))):
    _platform_owner(u); return {"pending": CD.owner_pending(), "target": CD.builtin_target(), "apex_ip": CD.RENDER_A}

@router.post("/api/owner/domains/{domain}/done")
def cd_owner_done(domain: str, u=Depends(R("mbang"))):
    _platform_owner(u)
    try: return CD.owner_mark_done(domain, u)
    except CD.DomainError as e: raise _err(e)

# webapps-domains (3 Dec 2026): the web app builder and its 'Connect your domain' flow ride on this router (operator_ai/api_webapps.py).
from . import api_webapps as _api_webapps
router.include_router(_api_webapps.router)
from . import api_webapps_hosted as _api_webapps_hosted   # t936u: hosted member apps at /a/<slug>/ (build / edit / publish by chat)
router.include_router(_api_webapps_hosted.router)
