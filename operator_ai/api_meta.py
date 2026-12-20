"""Connect Meta + run ads: HTTP surface for the cards (meta_ads.py does the work; agent_meta.py is the chat side).
Spend (launch, scale up) only ever happens through an owner's approve tap. Pausing is an approval card too. Tokens never leave the server."""
import urllib.parse
from fastapi import APIRouter, Body, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from . import auth, meta_ads
from .meta_graph import MetaError

router = APIRouter()
R = auth.require
P = "/api/mbang/meta"
CALLBACK = "/api/assistant/meta/oauth/callback"   # neutral alias of P (buyer workspaces never see the course name); add it to the Meta app's Valid OAuth Redirect URIs

def _err(e):
    if isinstance(e, MetaError): raise HTTPException(400, {"message": str(e), "fix": e.fix, "kind": e.kind, "code": e.code})
    if isinstance(e, meta_ads.SetupNeeded): raise HTTPException(409, {"message": str(e), "fix": "Add OPERATOR_META_APP_ID and OPERATOR_META_APP_SECRET on the server, or paste a system-user token instead.", "kind": "setup"})
    if isinstance(e, PermissionError): raise HTTPException(403, str(e))
    if isinstance(e, KeyError): raise HTTPException(404, "Not found")
    if isinstance(e, ValueError): raise HTTPException(400, str(e))
    raise e

def _base(request: Request):
    """Public base of this workspace (respects /t/<tenant> mounts and the proxy's scheme/host)."""
    from . import oauth_connect   # one registered redirect URI on the public URL (env OPERATOR_PUBLIC_URL)
    return oauth_connect.public_base(request)

def _user(u): return u.get("username") or "owner"

@router.get(P + "/status")
def status(u=Depends(R("ads"))): return {**meta_ads.status(), "can_edit": u["role"] == "owner"}

@router.post(P + "/oauth/start")
def oauth_start(request: Request, u=Depends(R("ads"))):
    acc = request.query_params.get("access")
    try: return {"url": meta_ads.oauth_start(_base(request) + CALLBACK, _user(u), write=acc == "write", social=acc == "social")}
    except Exception as e: _err(e)

@router.get(P + "/oauth/callback")
def oauth_callback(request: Request, code: str = "", state: str = "", error: str = "", u=Depends(R("ads"))):
    back = (request.scope.get("root_path", "") or "") + "/"
    if error: return RedirectResponse(back + "?oauth_error=cancelled&provider=meta&meta=cancelled", 303)
    try: result = meta_ads.oauth_callback(code, state, _user(u))
    except MetaError as e: return RedirectResponse(back + f"?oauth_error={getattr(e, 'kind', None) or 'failed'}&provider=meta&meta=failed", 303)
    if result and result.get("choose_page"):
        return RedirectResponse(back + "#/connections", 303)
    ready, msg = _ready_note()
    return RedirectResponse(back + "?" + urllib.parse.urlencode({"connected": "meta", "meta": "connected", "ready": "1" if ready else "0", "label": "Meta", "msg": msg[:200]}), 303)

def _ready_note():
    """t947u: the toast says 'ready' only when it is: an ad account is chosen and live is on; otherwise exactly what is left."""
    try: st = meta_ads.status()
    except Exception: return False, "Signed in to Meta. Open the Meta card to check it's ready."
    if not st.get("connected"): return False, "Meta didn't save the sign-in. Press Connect Meta again."
    if not st.get("ad_account_id"): return False, "Signed in to Meta. Still to do: pick the ad account (and Page and pixel) in the Meta card."
    if st.get("mode") != "live":
        why = (st.get("live_blockers") or [""])[0]
        return False, f"Meta is connected, but ads stay in practice (nothing real is spent) until live is switched on in the Meta card.{(' ' + str(why)) if why else ''}"
    return True, "Meta is connected and ready. Spend still waits for your approval."

@router.post(P + "/token")
def token(body: dict = Body(...), u=Depends(R("ads"))):
    try: r = meta_ads.save_token(body.get("token"), body.get("app_secret"), _user(u))
    except Exception as e: _err(e)
    return {**r, "status": meta_ads.status()}

@router.get(P + "/assets")
def assets(u=Depends(R("ads"))):
    try: return meta_ads.assets()
    except Exception as e: _err(e)

@router.post(P + "/select")
def select(body: dict = Body(...), u=Depends(R("ads"))):
    try: return meta_ads.select(body.get("account_id"), body.get("page_id"), body.get("pixel_id"), _user(u), names=body.get("names") or {}, currency=body.get("currency"))
    except Exception as e: _err(e)

@router.post(P + "/live")
def live(body: dict = Body(...), u=Depends(R("ads"))): return meta_ads.set_live(bool(body.get("on")), _user(u))

@router.post(P + "/cap")
def cap(body: dict = Body(...), u=Depends(R("ads"))):
    try: return meta_ads.set_auto_cap(body.get("amount") or 0, _user(u))
    except Exception as e: _err(e)

@router.post(P + "/disconnect")
def disconnect(u=Depends(R("ads"))): return meta_ads.disconnect(_user(u))

@router.get(P + "/actions/{aid}")
def action(aid: str, u=Depends(R("ads"))):
    a = meta_ads.public(aid)
    if not a: raise HTTPException(404, "Not found")
    return {**a, "can_approve": meta_ads.can_approve(u)}

@router.post(P + "/actions/{aid}/{decision}")
def decide(aid: str, decision: str, u=Depends(R("ads"))):
    if decision not in ("approve", "reject"): raise HTTPException(404, "Not found")
    from . import spend_guard as SG
    try:
        with SG.human_tap(u, "card", f"meta:{aid}"):   # this request IS the person's tap on this one card
            a = meta_ads.decide(aid, "approved" if decision == "approve" else "rejected", u)
    except Exception as e: _err(e)
    return {**a, "can_approve": meta_ads.can_approve(u)}

@router.get(P + "/perf")
def perf(u=Depends(R("ads"))):
    try: return meta_ads.performance()
    except Exception as e: _err(e)

@router.post(P + "/pause")
def pause(body: dict = Body(default={}), u=Depends(R("ads"))):
    """Pausing touches the ad account, so it returns an approval card (nothing changes until the owner taps). {adset_ids:[...]} or {losers:true}."""
    try:
        if body.get("losers"): out = meta_ads.pause_losers(u, thread_id=body.get("thread_id"))
        else:
            ids = [str(i) for i in (body.get("adset_ids") or [])][:50]
            p = meta_ads.performance(); rows = [r for r in p["rows"] if r["adset_id"] in ids]   # only ad sets this workspace runs
            if not rows: raise ValueError("Nothing to pause")
            out = {"paused": [], "proposed": rows, "mode": p["mode"], "action": meta_ads.request_pause(rows, u, body.get("reason") or "owner asked", p["mode"], body.get("thread_id"))}
        if out.get("action"): out["action"] = {**out["action"], "can_approve": meta_ads.can_approve(u)}
        return out
    except Exception as e: _err(e)

@router.post(P + "/scale")
def scale(body: dict = Body(default={}), u=Depends(R("ads"))):
    """Scale winners by ≤20%: returns an approval card (or runs inside the owner's standing cap)."""
    try: pct = min(20.0, max(1.0, float(body.get("pct") or 20)))
    except (TypeError, ValueError): raise HTTPException(400, "pct must be a number")
    try: return meta_ads.scale_winners(u, body.get("thread_id"), pct=pct / 100)
    except Exception as e: _err(e)

@router.get(P + "/calls")
def calls(u=Depends(R("ads"))): return {"calls": meta_ads.calls(100)}

@router.get(P + "/social-pages")
def social_pages(u=Depends(R("ads"))):
    from . import social_connect
    return social_connect.choices(_user(u))


@router.post(P + "/social-pages")
def choose_social_page(body: dict = Body(...), u=Depends(R("ads"))):
    from . import social_connect
    try:
        return social_connect.select(_user(u), str(body.get("page_id") or ""), body.get("revision"))
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from None
