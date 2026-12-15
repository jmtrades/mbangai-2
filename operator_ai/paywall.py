"""Membership paywall (Junior t909u, 3 Dec 2026: "make sure that no one can just access the system unless they've paid and they have an
account").

Who gets the app:
  * the platform owner's workspace (owner, admins and staff it created): unchanged, never billed;
  * a member workspace (a "T.<tenant>." session) only while it holds a paid plan. Whop's signed webhook moves it onto the membership
    plan on payment / activation and back to Free on cancel / expiry (whop_billing). A plan the owner set from the console (audited
    admin action) or a legacy paid subscription counts as paid too. Credits on their own (codes, grants, top-ups) never unlock access.

A signed-in member without a paid plan reaches only the paths in UNPAID_OK: the account basics (who am I, sign out, password and
two-factor), the public pages, the public /preview shell files (logo, manifest, door script) and the way to pay. Everything else is refused at the door, before any route runs: API calls get 402
{"code": "membership_required"} and a browser page load is sent to /membership (plain page with the Join buttons). Deny by default:
a new route is covered without being listed anywhere.

OPERATOR_PAYWALL=0 switches the gate off (the offline test suite sets it; production never does). Default: on."""
import html, os, secrets, threading, time

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

router = APIRouter()

TTL_S = 15.0   # how long one worker trusts a PAID answer; a cancel lands within this, and invalidate() clears it at once.
# An unpaid answer is never cached: a payment (this worker or another) must open the app on the next request, not up to 15 s later.
_CACHE: dict = {}
_LOCK = threading.Lock()

MSG = "Your MBang AI membership isn't active. Join to unlock the app; your account and anything you saved are kept."

# A member session without a paid plan may open exactly these. Exact paths, then prefixes (a prefix ends with "/").
UNPAID_EXACT = {
    "/membership", "/api/membership", "/pricing", "/checkout/whop", "/checkout/whop/return", "/api/billing/whop/config",
    "/api/me", "/api/config", "/api/health", "/api/door", "/api/auth/logout", "/api/auth/sessions/revoke-others",
    "/health", "/healthz", "/ready", "/readyz", "/robots.txt", "/sitemap.xml", "/favicon.ico", "/icon.svg", "/icon-192.png",
    "/icon-512.png", "/apple-touch-icon.png", "/apple-touch-icon-precomposed.png", "/manifest.webmanifest", "/og-image.png",
    "/security.txt", "/embed.js", "/mini-widget.js",
    "/about", "/contact", "/privacy", "/terms", "/refunds", "/refund", "/cookies", "/dpa", "/acceptable-use", "/ai-disclaimer", "/security",
    "/subprocessors", "/support", "/data-deletion", "/data-deletion/status", "/meta/data-deletion",
    "/api/signup", "/api/join", "/api/owner/view-as/end",   # account creation / joining / ending the owner's read-only view
    "/api/checkout/notify", "/api/billing/whop/claim-email",
}
UNPAID_PREFIX = (
    "/api/auth/", "/api/signup/", "/api/security/", "/api/webhooks/", "/.well-known/", "/fx/fonts/",
    # public pages members publish (shared funnels, domains, webinar rooms, widgets, share-link previews): read by the public, not the app
    "/s/", "/d/", "/w/", "/mini/", "/p/", "/a/",
)
UNPAID_GET_ONLY = {"/api/credits", "/api/tenant/billing"}   # read the balance / billing card (also applies a purchase made from /pricing)


def enforced():
    return (os.environ.get("OPERATOR_PAYWALL") or "1").strip() != "0"


def _public_preview_shell(path):
    """A static /preview file the landing and the paywall already show to signed-out visitors (logo, manifest, door script,
    door bundle). The signed-in app shell is not in this list, so it stays behind the paywall."""
    if not isinstance(path, str) or not path.startswith("/preview/"): return False
    rel = path[len("/preview/"):]
    if not rel or rel.endswith("/"): return False
    from . import door_gate
    return bool(door_gate.anon_may_load(rel))


def _dot_segments(path):
    """True when the path (already percent-decoded by the server) holds a "." or ".." segment, a backslash or an empty segment.
    The allow-list is matched on the text of the path, so a path that a proxy or a file lookup could read as a different one is
    refused for an unpaid member instead of being matched by its prefix."""
    if "\\" in path or "%" in path and any(x in path.lower() for x in ("%2e", "%2f", "%5c")): return True
    segs = path.split("/")[1:]
    return any(s in (".", "..") for s in segs) or any(s == "" for s in segs[:-1])


def member_may(path, method="GET"):
    """True when a member WITHOUT a paid plan may open this path."""
    if not isinstance(path, str) or _dot_segments(path): return False   # 15 Dec: "/api/auth/../x" or "/api/credits/resume/.." is never an allowed path
    p = path if path == "/" else path.rstrip("/")
    if p in UNPAID_EXACT or path in UNPAID_EXACT: return True
    if p in UNPAID_GET_ONLY and method in ("GET", "HEAD"): return True
    if p in ("/api/security",): return True
    if method in ("GET", "HEAD") and (_public_preview_shell(path) or _public_preview_shell(p)): return True
    return path.startswith(UNPAID_PREFIX)


def invalidate(tid=None):
    with _LOCK:
        if tid is None: _CACHE.clear()
        else: _CACHE.pop(tid, None)


def _plan_now(ten):
    from . import tenancy, credits, whop_billing
    try: whop_billing.claim_for(ten)   # a purchase made on the public page with this login's email lands first
    except Exception: pass
    with tenancy.use(ten):
        return str((credits._wallet() or {}).get("plan") or "free")


def tenant_paid(ten):
    """True / False for a member workspace; None when it couldn't be checked (the caller refuses with 503, never lets it through)."""
    if not enforced(): return True
    if not ten or ten.get("kind") != "client": return True   # not a member workspace: the owner's own workspace is never billed
    try:   # Junior 11 Dec 2026: complimentary full access for the VIP addresses (vip_access.py); an error here never unlocks anyone
        from . import vip_access
        if vip_access.is_vip_tenant(ten): return True
    except Exception: pass
    tid = ten.get("id"); now = time.time()
    with _LOCK:
        hit = _CACHE.get(tid)
        if hit and hit[0] and hit[1] > now: return True   # paid is trusted briefly; unpaid is always re-read (claim + plan)
    try: paid = _plan_now(ten) != "free"
    except Exception as e:
        try:
            from . import ops_alerts; ops_alerts.report("paywall.check", e)
        except Exception: pass
        return None
    with _LOCK:
        if len(_CACHE) > 20000: _CACHE.clear()
        if paid: _CACHE[tid] = (True, now + TTL_S)
        else: _CACHE.pop(tid, None)
    return paid


def join_links(tid=None):
    from . import whop_billing, price_book
    v = whop_billing.view(tid); m = price_book.MEMBERSHIP
    return {"open": v["open"], "monthly_url": v["monthly_url"], "yearly_url": v["yearly_url"], "monthly": m["monthly"], "yearly": m["yearly"],
            "currency": m["currency"], "pricing": "/pricing", "page": "/membership"}


def status(ten=None):
    """What /api/me and /api/membership report."""
    if not ten or ten.get("kind") != "client": return {"required": False, "active": True, "owner_workspace": True}
    paid = tenant_paid(ten)
    out = {"required": enforced(), "active": bool(paid)}
    if not paid: out.update({"message": MSG, "join": join_links(ten.get("id"))})
    return out


def _wants_page(request):
    return request.method in ("GET", "HEAD") and "text/html" in (request.headers.get("accept") or "") and not request.url.path.startswith("/api/")


def refuse(request, ten, unknown=False):
    """The answer for a member without a paid plan (or 503 when the check itself failed)."""
    if unknown:
        return JSONResponse({"detail": "We couldn't check your membership just now. Try again in a moment.", "code": "membership_check_failed"},
                            status_code=503, headers={"Retry-After": "5", "Cache-Control": "no-store"})
    if _wants_page(request):
        return RedirectResponse("/membership", status_code=303, headers={"Cache-Control": "no-store"})
    return JSONResponse({"detail": MSG, "message": MSG, "code": "membership_required", "join": join_links((ten or {}).get("id"))},
                        status_code=402, headers={"Cache-Control": "no-store"})


# ------------------------------------------------------------------ the plain paywall page (the UI worker may restyle it)
@router.get("/api/membership")
def membership_api(request: Request):
    from . import auth, tenancy
    u = auth.current(request)
    if not u: return JSONResponse({"detail": "Sign in first"}, status_code=401)
    return status(tenancy.current() if tenancy.is_client() else None)


@router.get("/membership", include_in_schema=False)
def membership_page(request: Request):
    from . import auth, tenancy, legal as _legal
    u = auth.current(request)
    if not u: return RedirectResponse("/#/signin", status_code=303)
    ten = tenancy.current() if tenancy.is_client() else None
    if not ten or tenant_paid(ten): return RedirectResponse("/#/agent", status_code=303)   # paid: straight into the chat, where Get started opens
    from . import public_style as _ps   # v5 design system
    e = html.escape; j = join_links(ten.get("id")); nonce = secrets.token_urlsafe(16)
    if j["open"] and j["monthly_url"]:
        btns = f"<p><a class='btn' href='{e(j['monthly_url'])}'>Join monthly: ${j['monthly']:,} a month</a></p>"
        if j["yearly_url"]: btns += f"<p><a class='btn alt' href='{e(j['yearly_url'])}'>Join yearly: ${j['yearly']:,} a year</a></p>"
    else:
        btns = "<p>Card payments open shortly. Nothing is charged until then. <a href='/pricing'>See pricing</a>.</p>"
    body = ("<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1,viewport-fit=cover'>"
            "<meta name='robots' content='noindex'><title>Join MBang AI</title><meta name='theme-color' content='#030303'><style>" + _ps.PAYWALL_CSS + "</style></head><body><main>"
            "<p id='inapp' hidden>Open in Safari for the smoothest checkout.</p>"
            f"<p class='muted'>Signed in as {e(str(u.get('username') or ''))} · {e(str(ten.get('name') or ''))}</p>"
            "<h1>MBang AI Membership</h1><p>Your account is ready. The app opens as soon as your membership is active: "
            f"${j['monthly']:,} a month or ${j['yearly']:,} a year, with 50,000 credits every month.</p>"
            f"<div id='join'>{btns}</div>"
            "<p class='muted'>Use the same email you'll sign in with on MBang AI so your membership unlocks instantly.</p>"
            "<p><button id='paid-again' type='button'>Already paid? Check again</button></p>"
            "<div id='claim-box'><h2>Paid with a different email?</h2><p>Enter the email you paid with. We'll link that unclaimed membership to this account.</p>"
            "<p><input id='claim-email' type='email' autocomplete='email' inputmode='email' placeholder='Email you paid with' aria-label='Email you paid with' style='background:#0b0b0b;color:#f5f5f5;border:1px solid #c9a24a;border-radius:8px;padding:10px 12px;min-width:min(260px,100%);font-size:16px'> <button id='claim-go' type='button'>Link it</button></p><p id='claim-note'></p></div>"
            "<p class='muted'><button id='signout' type='button'>Sign out</button></p>"
            f"<p class='muted' data-operated-by>{html.escape(_legal.OPERATED_BY)}</p></main>"
            f"<script nonce='{nonce}'>document.getElementById('signout').addEventListener('click',function(){{var m=document.cookie.match(/(?:^|; )opai_csrf=([^;]*)/);"
            "fetch('/api/auth/logout',{method:'POST',credentials:'same-origin',headers:{'X-CSRF-Token':m?decodeURIComponent(m[1]):''}})"
            ".finally(function(){location.href='/'})});"
            "try{if(/Instagram|FBAN|FBAV|FB_IAB|FBIOS|FB4A|Messenger|TikTok|musical_ly|BytedanceWebview|Bytedance|Snapchat|Pinterest|LinkedInApp|Discord|\\bLine\\/|; wv\\)/.test(navigator.userAgent||'')){var ib=document.getElementById('inapp');if(ib)ib.hidden=false;}}catch(e){}"
            "(function(){var n=0,timer=null;function gap(){return n<40?3000:10000;}function schedule(){clearTimeout(timer);timer=setTimeout(tick,gap());}"
            "function tick(){fetch('/api/membership',{credentials:'same-origin',cache:'no-store',headers:{'Accept':'application/json'}})"
            ".then(function(r){return r.ok?r.json():null}).then(function(j){if(j&&j.active){location.replace('/#/agent');return;}n++;schedule();})"
            ".catch(function(){n++;schedule();});}"
            "document.addEventListener('visibilitychange',function(){if(document.visibilityState==='visible'){n=Math.min(n,39);tick();}});"
            "var again=document.getElementById('paid-again');if(again)again.addEventListener('click',function(){n=0;tick();});"
            "var cb=document.getElementById('claim-go');if(cb)cb.addEventListener('click',function(){var em=(document.getElementById('claim-email')||{}).value||'';"
            "var m=document.cookie.match(/(?:^|; )opai_csrf=([^;]*)/);fetch('/api/billing/whop/claim-email',{method:'POST',credentials:'same-origin',"
            "headers:{'Content-Type':'application/json','X-CSRF-Token':m?decodeURIComponent(m[1]):''},body:JSON.stringify({email:em})})"
            ".then(function(r){return r.json().then(function(j){return{ok:r.ok,j:j};});}).then(function(x){var note=document.getElementById('claim-note');"
            "if(note)note.textContent=(x.j&&(x.j.message||x.j.detail))||(x.ok?'Linked.':'Check that email and try again.');if(x.ok)setTimeout(tick,400);}).catch(function(){});});"
            "setTimeout(tick,1500);})();"
            "</script></body></html>")
    csp = f"default-src 'self'; script-src 'nonce-{nonce}'; style-src 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'"
    return HTMLResponse(body, headers={"Cache-Control": "no-store", "X-Robots-Tag": "noindex", "Content-Security-Policy": csp})
