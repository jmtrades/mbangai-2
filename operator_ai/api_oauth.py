"""HTTP surface for one-click connections (oauth_connect.py).
POST /api/oauth/{provider}/start {area} -> {url} or 409 {kind: setup, missing: [ENV names]}; GET .../start?area= redirects (plain link).
GET  /api/oauth/callback/{provider}  (the one redirect URI to register) -> back to the chat with ?connected=<area> or ?oauth_error=<kind>.
POST /api/oauth/{provider}/disconnect {area} -> revokes where the provider allows, wipes the vault entry, switches the area back to practice.
GET  /api/oauth/inventory (owner) -> every integration with exact scopes, account identity, state, capability and generation; never a value."""
import time, urllib.parse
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
        return any(f.get("met") is True for f in lifecycle.requirements(ch)["fields"] if f["id"] == need)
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

def _crm_paused(provider):
    return provider in ("leadconnector", "ghl", "ghl_full", "crm") and connections.crm_pending("ghl", member=hub._is_member())


def _install_paused():
    return HTTPException(409, {"kind": "coming_soon", "message": "This CRM connection is coming soon."})


def require_install(cid):
    """Stop stale forms before any credential is read, tested or saved."""
    if connections.crm_pending(cid):
        raise _install_paused()


def _start(provider, area, request, u, access=None):
    _owner(u); hub.load_areas()
    provider = _ALIAS.get(provider, provider)
    if hub._is_member():
        from . import member_features as _mf
        if _mf.connector_hidden(provider, provider) or _mf.connector_hidden(area, ""): raise _not_offered(provider)
    if provider != "meta" and provider not in oc.PROV:   # Launch FINAL A-4: a connector id (google_calendar) starts through its provider (google)
        p2, a2 = connections._wiring(provider)
        if p2: provider, area = p2, (area or a2)
    if provider == "leadconnector" and u.get("demo"): raise _not_offered(provider)
    if _crm_paused(provider):
        if request is not None and request.method == "GET":
            return "/#/connections?q=ghl"
        # Preserve the API's not-offered response when no app is configured.
        # A configured app awaiting rollout is a temporary setup conflict.
        if oc.missing("leadconnector"):
            raise _not_offered("crm")
        raise _install_paused()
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
    try:
        if provider == "leadconnector" and access == "agency":
            url = oc.start(provider, area, u, request, agency=True)
        else:
            url = oc.start(provider, area, u, request)
        return google_notice_url(url, area, request) if provider == "google" else url
    except oc.SetupNeeded as e:
        raise HTTPException(409, {"kind": "setup", "provider": provider, "label": oc.PROV[provider]["label"], "missing": e.missing,
                                  "redirect_uri": oc.redirect_uri(provider, request), "docs": f"docs/CONNECT_SETUP.md#{provider}",
                                  "message": f"{oc.PROV[provider]['label']} app credentials are missing on the server.",
                                  "fix": "Set " + " and ".join(e.missing) + " (see docs/CONNECT_SETUP.md), restart, then press Connect again."})
    except KeyError: raise HTTPException(404, "Unknown provider")
    except ValueError as e: raise HTTPException(400, str(e))
    except oc.OAuthError as e: raise HTTPException(409 if e.kind == "rolling_out" else 400, {"kind": e.kind, "message": str(e), "fix": e.fix})   # G28

# t943u (Google Workspace user data policy, "transparent and accurate notice"): before Google's own consent screen, MBang AI shows its own
# notice saying what it will access, why, what it keeps and who processes it. The member has to press "Continue to Google"; nothing is
# requested before that. Built from legal.google_areas() so it says exactly what the Privacy Policy says.
GOOGLE_AUTH_PREFIX = "https://accounts.google.com/o/oauth2/v2/auth?"
NOTICE_PATH = "/api/oauth/google/notice"

def google_notice_url(url, area, request=None):
    return oc.public_base(request) + NOTICE_PATH + "?" + urllib.parse.urlencode({"area": area, "go": url})

def _our_google_start(go):
    """Only Google's authorize URL, with OUR client id and a state start() stored in the last 15 minutes (so the page can't be used to
    send someone to another app's consent screen from mbangai.com)."""
    if not go.startswith(GOOGLE_AUTH_PREFIX): return False
    q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(go).query))
    try:
        from . import db
        cid, _ = oc.creds("google")
        row = db.q("SELECT state FROM oauth_states WHERE state=? AND provider='google' AND created>?", (q.get("state", ""), time.time() - 900), one=True)
    except Exception: return False
    return bool(cid) and q.get("client_id") == cid and bool(row)

@router.get(NOTICE_PATH, include_in_schema=False)
def google_notice(area: str = "", go: str = "", u=Depends(R("ads"))):
    import html
    from fastapi.responses import HTMLResponse
    from . import legal
    if not _our_google_start(go): raise HTTPException(400, "That link has expired or isn't one of ours. Press Connect again.")   # never an open redirect
    rows = {a[0]: a for a in legal.google_areas()}
    if area not in rows or area == "signin": raise HTTPException(404, "Unknown Google feature")
    _, feature, scopes, use, keep = rows[area]
    e = html.escape
    body = f"""<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>
<title>Connect {e(feature)} · MBang AI</title><meta name='robots' content='noindex'>
<style>body{{font:16px/1.55 system-ui,-apple-system,Segoe UI,Roboto,sans-serif;max-width:620px;margin:40px auto;padding:0 20px;color:#1f1f1f}}
h1{{font-size:22px;margin:0 0 6px}}h2{{font-size:15px;margin:22px 0 6px}}ul{{padding-left:20px;margin:6px 0}}code{{font-size:13px}}
.muted{{color:#5f6368;font-size:14px}}.row{{display:flex;gap:10px;flex-wrap:wrap;margin-top:26px}}
.btn{{display:inline-block;padding:11px 18px;border-radius:10px;text-decoration:none;font-weight:600}}
.go{{background:#1a73e8;color:#fff}}.no{{border:1px solid #c4c7c5;color:#1f1f1f}}</style></head>
<body data-testid='google-notice'><p class='muted'>MBang AI</p><h1>Connect {e(feature)}</h1>
<p>MBang AI will ask Google for permission to use your Google account for this one feature. Here is what that means before you decide.</p>
<h2>What MBang AI will access and do</h2><p>{e(use)}</p>
<h2>What it keeps</h2><p>{e(keep)}</p>
<h2>Google permissions requested</h2><ul>{''.join(f'<li><code>{e(x)}</code></li>' for x in scopes)}</ul>
<h2>How your Google data is handled</h2><ul>
<li>Used only for this feature. Anything that sends to someone, publishes or spends money waits for your approval.</li>
<li>When you ask about this data in chat, the relevant details go to our AI model provider only to write your answer. It is never used to train AI models.</li>
<li>Never sold, never used for advertising. Our staff don't read it unless you ask us to, or for security or legal reasons.</li>
<li>Tokens are stored encrypted. Disconnect any time in Connections, or at myaccount.google.com/connections.</li></ul>
<p class='muted'>MBang AI's use and transfer of information received from Google APIs will adhere to the Google API Services User Data Policy, including
the Limited Use requirements. Details: <a href='/privacy#google-user-data'>Privacy Policy, Google user data</a>.</p>
<div class='row'><a class='btn go' href='{e(go)}' data-testid='google-notice-continue'>Continue to Google</a>
<a class='btn no' href='/' data-testid='google-notice-cancel'>Cancel</a></div></body></html>"""
    return HTMLResponse(body, headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})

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

@router.get("/oauth/paypal/onboarded")
def paypal_onboarded(request: Request, state: str = "", u=Depends(R("ads"))):
    """t947: back from PayPal partner onboarding. The query PayPal adds (merchantIdInPayPal, permissionsGranted, ...) is ignored: the
    merchant and its status are read back from PayPal by our own tracking id (paypal_onboard.complete)."""
    from . import paypal_onboard as po
    try: st = po.complete(state, u)
    except po.OnboardError as e: return RedirectResponse("/?" + urllib.parse.urlencode({"oauth_error": e.kind, "provider": "paypal", "msg": f"{e} {e.fix}"[:200]}), 303)
    except Exception: return RedirectResponse("/?" + urllib.parse.urlencode({"oauth_error": "provider", "provider": "paypal", "msg": "PayPal didn't answer. Press Connect again in a minute."}), 303)
    q = {"connected": "paypal_pay", "provider": "paypal", "test": "ok" if st["ready"] else "test_failed", "identity": "verified"}
    q["ready"] = "1" if st["ready"] else "0"; q["label"] = "PayPal"
    q["msg"] = "PayPal is connected and ready. Sends, spend and posts still wait for your tap." if st["ready"] else ("Signed in. Still to do at PayPal: " + "; ".join(st["todo"]))[:200]
    return RedirectResponse("/?" + urllib.parse.urlencode(q), 303)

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
    if provider == "leadconnector":
        _owner(u)
        if u.get("demo"): raise _not_offered(provider)
        if _crm_paused(provider):
            return RedirectResponse("/#/connections?q=ghl", 303)
    if provider == "meta":   # L-08: one callback pattern for every provider; the older Meta paths keep working too
        from . import api_meta
        q = request.query_params
        return api_meta.oauth_callback(request, q.get("code", ""), q.get("state", ""), q.get("error", ""), u)
    if provider not in oc.EXCH: raise HTTPException(404, "Unknown provider")
    q = dict(request.query_params)
    try: aid = oc.callback(provider, q, u)
    except oc.OAuthError as e:
        return RedirectResponse("/?" + urllib.parse.urlencode({"oauth_error": e.kind, "provider": provider, "area": getattr(e, "area", "") or "", "msg": str(e)[:160]}), 303)
    except HTTPException: raise
    except Exception as e:   # sweep t981u: the provider timed out or reset mid-exchange: back to the app with a plain line, never a bare error page
        try:
            from . import ops_alerts; ops_alerts.report("oauth.callback", e)
        except Exception: pass
        return RedirectResponse("/?" + urllib.parse.urlencode({"oauth_error": "provider", "provider": provider, "area": "",
                                                               "msg": f"{oc.PROV.get(provider, {}).get('label') or 'The provider'} didn't answer. Press Connect again."}), 303)
    if provider == "leadconnector" and aid == "crm_pick":
        return RedirectResponse("/?crm_pick=1#/connections?q=ghl", 303,
                                headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})
    res, cid = {}, None
    try:
        cid = hub.AREAS[aid]["conn"] if hub.load_areas() or aid in hub.AREAS else None
        if cid and connections.has(cid): res = connections.test(cid, u["username"])
    except Exception: pass
    ok = "ok" if res and res.get("ran") and res.get("ok") else "test_failed"
    ident = "verified" if (cid and connections.identity(cid).get("verified")) else "unverified"   # a fake/unreadable account is never shown as connected
    ready, msg, label = outcome(aid, res)
    return RedirectResponse("/?" + urllib.parse.urlencode({"connected": aid, "provider": provider, "test": ok, "identity": ident,
                                                           "ready": "1" if ready else "0", "label": label, "msg": msg[:200]}), 303)

def outcome(aid, res=None):
    """t947u: what to tell the member after a successful sign-in. (ready, plain sentence, label). 'ready' only when the card is fully usable:
    every needed detail saved, the first check passed, the account confirmed, no permission missing, and Run for real on. Otherwise the
    sentence says exactly what is left. Used by every provider's ?connected= toast."""
    res = res or {}
    try: st = hub.area_status(aid)
    except Exception: return False, "Signed in. Open its card to check it's ready.", aid
    label = st["label"]
    if not st["connected"]:
        return False, st.get("setup_note") or f"Signed in to {label}, but it still needs a detail. Open its card to finish.", label
    if not res.get("ran"):
        return False, f"Signed in to {label}, but the first check didn't run. Open its card and press Test connection.", label
    if res.get("ok") is False:
        return False, f"Signed in to {label}, but the first check failed: {str(res.get('message') or '')[:100]} Open its card for details.", label
    if not (connections.identity(st["conn"]) or {}).get("verified"):
        return False, f"Signed in to {label}, but MBang AI couldn't confirm which account it is. Open its card and press Test connection.", label
    if (st.get("reconnect") or {}).get("needed"):
        return False, f"{label} is connected, but one permission is missing. Press Reconnect on its card and approve it.", label
    if st["mode"] != "live":
        return False, f"{label} is connected, but \"Run for real\" is off, so nothing will act yet. Switch it on from its card.", label
    return True, f"{label} is connected and ready. Sends, spend and posts still wait for your tap.", label

@router.post("/api/oauth/{provider}/pick")
def pick(provider: str, p: dict = Body(default={}), u=Depends(R("ads"))):
    """t947u: the member's choice when Whop listed several businesses. Only an id Whop listed for this very login is accepted."""
    _owner(u)
    if provider == "leadconnector":
        from . import ghl_oauth
        if u.get("demo"): raise _not_offered(provider)
        require_install("ghl")
        try:
            ghl_oauth.choose(p.get("selection"), u["username"])
        except oc.OAuthError as e:
            raise HTTPException(400, str(e)) from None
        return {"ok": True, "message": "CRM sub-account verified and connected."}
    if provider != "whop": raise HTTPException(404, "Nothing to choose for that provider")
    try: hit = oc.pick(provider, p.get("company_id") or p.get("value"), u["username"])
    except ValueError as e: raise HTTPException(400, str(e))
    res = {}
    try: res = connections.test("whop", u["username"])
    except Exception: pass
    hub.load_areas(); ready, msg, label = outcome("whop", res)
    return {**hub.area_status("whop"), "chosen": hit, "ready": ready, "message": msg, "test": res}

@router.post("/api/oauth/{provider}/disconnect")
def disconnect(provider: str, p: dict = Body(default={}), u=Depends(R("ads"))):
    _owner(u); hub.load_areas(); aid = str(p.get("area") or "")
    if aid not in hub.AREAS or oc.AREA_PROVIDER.get(aid) != provider: raise HTTPException(400, "Unknown area for that provider")
    try: hub.set_live(aid, False, u)
    except Exception: pass
    cid = hub.AREAS[aid]["conn"]; note = oc.revoke(cid); connections.clear(cid, u["username"])   # clear() marks revoked + moves the generation
    if provider == "slack":   # sweep t981u: one Slack sign-in fills both cards (alerts and Slack); the token is revoked, so neither stays "connected"
        for other in ("notify", "slack"):
            try:
                if other != cid and connections.has(other) and (oc.oauth_meta(other) or {}).get("provider") == "slack": connections.clear(other, u["username"])
            except Exception: pass
    return {**hub.area_status(aid), "revoke": note, "state": connections.connection_state(cid), "generation": connections.generation(cid)}

@router.get("/api/oauth/inventory")
def inventory(u=Depends(R("ads"))):
    """Owner only. Names, scopes, states, booleans: no stored value ever leaves the vault."""
    _owner(u); hub.load_areas()
    rows = connections.inventory()
    if hub._is_member():   # audit LD-07 / NR-88: members get Connect / Coming soon / Add key and plain text, never env names or setup notes
        from . import connector_states as _cs
        snapshot = connections._load()
        with connections.card_read(snapshot):
            for r in rows:
                mv = _cs.member_view(r["id"], snapshot)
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
