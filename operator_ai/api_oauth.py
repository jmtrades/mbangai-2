"""HTTP surface for one-click connections (oauth_connect.py).
POST /api/oauth/{provider}/start {area} -> {url} or 409 {kind: setup, missing: [ENV names]}; GET .../start?area= redirects (plain link).
GET  /api/oauth/callback/{provider}  (the one redirect URI to register) -> back to the chat with ?connected=<area> or ?oauth_error=<kind>.
POST /api/oauth/{provider}/disconnect {area} -> revokes where the provider allows, wipes the vault entry, switches the area back to practice.
GET  /api/oauth/inventory (owner) -> every integration with exact scopes, account identity, state, capability and generation; never a value."""
import urllib.parse
from fastapi import APIRouter, Body, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from . import auth, connections, exec_hub as hub, oauth_connect as oc

router = APIRouter()
R = auth.require

def _owner(u):
    if u.get("role") != "owner": raise HTTPException(403, "Only the workspace owner can connect accounts.")

_ALIAS = {"meta_ads": "meta", "facebook": "meta", "facebook_ads": "meta", "instagram": "meta"}   # L-08: old Meta Ads link (was 404)

_REGISTERED = {"twilio": "sms", "voice": "sms", "whatsapp": "whatsapp"}   # C-22: carrier / Meta registration the owner records first


def _registered(cid):
    """C-22: SMS / voice need A2P approved, WhatsApp needs its templates approved (owner-recorded settings, see lifecycle.requirements)."""
    ch = _REGISTERED.get(cid)
    if not ch: return True
    try:
        from . import lifecycle
        need = "a2p_registration" if ch == "sms" else "whatsapp_template_approval"
        return all(f["met"] for f in lifecycle.requirements(ch)["fields"] if f["id"] == need)
    except Exception: return False


def _member_listed(cid, status, provider="", capability=None):
    """C-22: a member list shows only what can be finished today: connected, or a connect path that works now."""
    from . import member_features as _mf
    if status == "connected": return True
    if capability == "unsupported" or not _registered(cid): return False
    return status == "available" and not _mf.connector_hidden(cid, provider)

def _not_offered(provider):
    """L-08: a member never gets "coming soon"; a connection that isn't offered is simply not there."""
    return HTTPException(404, {"kind": "not_offered", "provider": provider, "message": "That connection isn't offered in your workspace."})

def _soon(provider):
    """Phase 4: what a member gets when the platform side of a connector isn't ready: no env names, no redirect URIs."""
    label = (oc.PROV.get(provider) or {}).get("label", provider)
    return HTTPException(409, {"kind": "coming_soon", "provider": provider, "label": label, "missing": [],
                               "message": f"{label} is coming soon. We're finishing setup with the provider.", "fix": ""})

def _start(provider, area, request, u, access=None):
    _owner(u); hub.load_areas()
    provider = _ALIAS.get(provider, provider)
    if hub._is_member():
        from . import member_features as _mf
        if _mf.connector_hidden(provider, provider) or _mf.connector_hidden(area, ""): raise _not_offered(provider)
    if provider != "meta" and provider not in oc.PROV:   # Launch FINAL A-4: a connector id (google_calendar) starts through its provider (google)
        p2, a2 = connections._wiring(provider)
        if p2: provider, area = p2, (area or a2)
    if provider in oc.PROV and area and oc.AREA_PROVIDER.get(area) != provider:   # area given as a connector id
        a3 = next((a for a, c in oc.AREA_CONN.items() if c == area and oc.AREA_PROVIDER.get(a) == provider), "")
        if a3: area = a3
    if provider in oc.PROV and provider != "meta" and hub._is_member() and not oc.missing(provider):
        from . import connector_states as _cs
        if _cs.start_blocked(provider): raise _not_offered(provider)   # never send a member to a provider page known to fail
    if not area and provider != "meta":   # master II-8: a bare Connect (GET/POST .../start with no area) was a 400; use the provider's first area
        area = next((a for a, q in oc.AREA_PROVIDER.items() if q == provider), "")
    try: return _start_inner(provider, area, request, u, access)
    except HTTPException as e:
        if e.status_code == 409 and isinstance(e.detail, dict) and e.detail.get("kind") == "setup" and hub._is_member(): raise _not_offered(provider)
        raise

def _start_inner(provider, area, request, u, access=None):
    if provider == "meta":
        from . import meta_ads
        try: return meta_ads.oauth_start(oc.public_base(request) + "/api/assistant/meta/oauth/callback", u.get("username") or "owner",
                                         write=(access or request.query_params.get("access")) == "write")   # fix 13 Nov: read-only first; v2: the POST body's access counts too
        except meta_ads.SetupNeeded: raise HTTPException(409, {"kind": "setup", "provider": "meta", "label": oc.PROV["meta"]["label"], "missing": oc.missing("meta"),
                                                                 "redirect_uri": oc.info("social_meta", request)["redirect_uri"], "docs": "docs/CONNECT_SETUP.md#meta",
                                                                 "message": "Meta app credentials are missing on the server.",
                                                                 "fix": "Set " + " and ".join(oc.missing("meta")) + " (see docs/CONNECT_SETUP.md), restart, then press Connect again."})
    try: return oc.start(provider, area, u, request)
    except oc.SetupNeeded as e:
        raise HTTPException(409, {"kind": "setup", "provider": provider, "label": oc.PROV[provider]["label"], "missing": e.missing,
                                  "redirect_uri": oc.redirect_uri(provider, request), "docs": f"docs/CONNECT_SETUP.md#{provider}",
                                  "message": f"{oc.PROV[provider]['label']} app credentials are missing on the server.",
                                  "fix": "Set " + " and ".join(e.missing) + " (see docs/CONNECT_SETUP.md), restart, then press Connect again."})
    except KeyError: raise HTTPException(404, "Unknown provider")
    except ValueError as e: raise HTTPException(400, str(e))
    except oc.OAuthError as e: raise HTTPException(409 if e.kind == "rolling_out" else 400, {"kind": e.kind, "message": str(e), "fix": e.fix})   # G28

@router.post("/api/oauth/{provider}/start")
def start(provider: str, request: Request, p: dict = Body(default={}), u=Depends(R("ads"))):
    acc = str((p or {}).get("access") or "") or None
    return {"url": _start(provider, str(p.get("area") or ""), request, u, acc), "access": "write" if (acc or request.query_params.get("access")) == "write" else "read"}

@router.get("/api/oauth/{provider}/start")
def start_link(provider: str, request: Request, area: str = "", u=Depends(R("ads"))):
    return RedirectResponse(_start(provider, area, request, u), 303)

@router.get("/oauth/{slug}/start")
def start_pretty(slug: str, request: Request, area: str = "", u=Depends(R("ads"))):
    """Pretty start link (e.g. https://mbangai.com/oauth/kit/start): same handler as GET /api/oauth/{provider}/start."""
    p = oc.provider_for_slug(slug)
    if not p or (p not in oc.EXCH and p != "meta"): raise HTTPException(404, "Unknown provider")
    if not area: area = next((a for a, q in oc.AREA_PROVIDER.items() if q == p), "")
    return RedirectResponse(_start(p, area, request, u), 303)

@router.get("/oauth/{slug}/callback")
def callback_pretty(slug: str, request: Request, u=Depends(R("ads"))):
    """Pretty redirect URIs (https://mbangai.com/oauth/<provider>/callback). /oauth/crm/callback is HighLevel; /oauth/meta/callback is
    the Meta special path; /oauth/tiktok/callback is TikTok Content Posting, never TikTok Ads (which stays /api/oauth/callback/tiktok)."""
    if slug == "meta":
        from . import api_meta
        q = request.query_params
        return api_meta.oauth_callback(request, q.get("code", ""), q.get("state", ""), q.get("error", ""), u)
    p = oc.provider_for_slug(slug)
    if not p: raise HTTPException(404, "Unknown provider")
    return callback(p, request, u)

@router.get("/api/oauth/callback/{provider}")
def callback(provider: str, request: Request, u=Depends(R("ads"))):
    provider = _ALIAS.get(provider, provider)
    if provider == "meta":   # L-08: one callback pattern for every provider; the older Meta paths keep working too
        from . import api_meta
        q = request.query_params
        return api_meta.oauth_callback(request, q.get("code", ""), q.get("state", ""), q.get("error", ""), u)
    if provider not in oc.EXCH: raise HTTPException(404, "Unknown provider")
    q = dict(request.query_params)
    try: aid = oc.callback(provider, q, u)
    except oc.OAuthError as e: return RedirectResponse("/?" + urllib.parse.urlencode({"oauth_error": e.kind, "provider": provider, "msg": str(e)[:160]}), 303)
    res = {}
    try:
        cid = hub.AREAS[aid]["conn"] if hub.load_areas() or aid in hub.AREAS else None
        if cid and connections.has(cid): res = connections.test(cid, u["username"])
    except Exception: pass
    ok = "ok" if (res or {}).get("ok", True) else "test_failed"
    ident = "verified" if (cid and connections.identity(cid).get("verified")) else "unverified"   # a fake/unreadable account is never shown as connected
    return RedirectResponse("/?" + urllib.parse.urlencode({"connected": aid, "provider": provider, "test": ok, "identity": ident}), 303)

@router.post("/api/oauth/{provider}/disconnect")
def disconnect(provider: str, p: dict = Body(default={}), u=Depends(R("ads"))):
    _owner(u); hub.load_areas(); aid = str(p.get("area") or "")
    if aid not in hub.AREAS or oc.AREA_PROVIDER.get(aid) != provider: raise HTTPException(400, "Unknown area for that provider")
    try: hub.set_live(aid, False, u)
    except Exception: pass
    cid = hub.AREAS[aid]["conn"]; note = oc.revoke(cid); connections.clear(cid, u["username"])   # clear() marks revoked + moves the generation
    return {**hub.area_status(aid), "revoke": note, "state": connections.connection_state(cid), "generation": connections.generation(cid)}

@router.get("/api/oauth/inventory")
def inventory(u=Depends(R("ads"))):
    """Owner only. Names, scopes, states, booleans: no stored value ever leaves the vault."""
    _owner(u); hub.load_areas()
    rows = connections.inventory()
    if hub._is_member():   # audit LD-07 / NR-88: members get Connect / Coming soon / Add key and plain text, never env names or setup notes
        from . import connector_states as _cs
        for r in rows:
            mv = _cs.member_view(r["id"])
            r.update({"member_status": mv["status"], "member_label": mv["label"], "launch_reason": mv["text"], "state_reason": "", "missing_env": []})
        rows = [r for r in rows if _member_listed(r["id"], r.get("member_status"), r.get("provider") or "", r.get("capability"))]   # L-08: only connected / available
        for r in rows:   # L-08: the raw platform states (manual_only, access_blocked, pending_provider_review...) stay owner-side
            for k in ("launch_state", "state"):
                if k in r: r[k] = r["member_status"]
    return {"integrations": rows, "notices": connections.notices(unread_only=True), "states": list(connections.STATES), "capabilities": list(connections.CAPABILITIES)}

@router.post("/api/oauth/probe")
def probe(request: Request, u=Depends(R("ads"))):
    """Owner only (Launch FINAL A-4): GET every configured provider's authorize page and record the ones that reject our app."""
    _owner(u)
    if hub._is_member(): raise HTTPException(403, "Not available in this workspace")   # audit LD-07: platform owner only
    from . import connector_states as _cs
    return {"probed": _cs.probe_all(request), "integrations": [{"id": r["id"], "launch_state": r.get("launch_state")} for r in connections.inventory()]}

@router.get("/api/oauth/creds-check")
def creds_check(request: Request, u=Depends(R("ads"))):
    """Owner only (t939u): per provider, whether the provider accepts our app credentials (a deliberately invalid code at the token
    endpoint: invalid_grant = accepted, invalid_client = wrong), the authorize-page verdict and whether members can Connect. No values."""
    _owner(u)
    if hub._is_member(): raise HTTPException(403, "Not available in this workspace")   # platform owner only
    from . import connector_states as _cs
    return {"checked": _cs.creds_check_all(request)}

@router.post("/api/oauth/notices/read")
def notices_read(u=Depends(R("ads"))):
    _owner(u); connections.mark_notices_read(u["username"]); return {"ok": True}
