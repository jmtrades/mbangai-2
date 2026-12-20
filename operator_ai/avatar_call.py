"""Video call with MBang: a members-only page that shows a labelled AI avatar of MBang (hosted embed, no backend calls to the provider).

Why a page of its own (not a screen of the single-page app): the app's pages keep camera=() and a strict nonce-only CSP. This one route needs the
camera, the microphone and the embed's script/connect hosts, so it is served with its own headers and EVERY other route keeps the strict ones
(tests/test_avatar_call.py proves both).

The server decides before the page mounts the element: POST /api/avatar-call/permit answers yes or no (kill switch, per-member daily limit, global daily
minutes). The page mounts the element only on yes, logs the start and end, and ends the call from the host at max_seconds (the embed has no code-side
max duration). All counters live in the OWNER database (the avatar account is shared by every workspace); the switch and limits are ordinary owner
settings (settings.DEFAULTS) and are never env flips. No credits are charged yet: the owner sets a price later.

Member-visible copy never names the provider and never claims to be the real person."""
import html, json, re, secrets, threading, time
from fastapi import APIRouter, Body, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse

from . import auth, db, settings

router = APIRouter()
ROUTE = "/video-call"
API = "/api/avatar-call"
DEPLOYMENT_ID = "696d4a59-3a48-4982-9840-6b70f5c9b008"   # a public id, not a secret
EMBED_SRC = "https://unpkg.com/@tavus/embed@0.28.0"   # audit Dec 2026 (security 5): pinned. "@latest" ran whatever was published next, unreviewed, on a signed-in page
LABEL = "AI avatar. You're talking to an AI, not a real person."
KEYS = ("avatar_call_enabled", "avatar_call_per_member_per_day", "avatar_call_max_seconds", "avatar_call_global_daily_minutes")
HARD = {"avatar_call_per_member_per_day": (0, 20), "avatar_call_max_seconds": (30, 900), "avatar_call_global_daily_minutes": (0, 600)}
STALE_AFTER = 120   # seconds past max_seconds before an open call counts as ended (the browser died without telling us)
_CID = re.compile(r"^[A-Za-z0-9_\-]{1,100}$")
_LOCK = threading.Lock()
_seen = set()
auth.ACCESS["avatar_call"] = set(auth.ROLES)   # any signed-in role; the programme/demo checks below decide the rest

MODES = ("video", "voice")
VOICE_OVERRIDE = {"customization": {"conversation": {"modality": "audio"}}}   # documented override-config: audio-only conversation (no face video)


def clean_mode(m):
    m = str(m or "").strip().lower()
    return m if m in MODES else "video"


MSG = {
    "off": "Calls are switched off right now. Please check back soon.",
    "limit_member": "You've had today's call. A new one opens up tomorrow.",
    "limit_global": "Today's calls are all taken. Please try again tomorrow.",
    "open": "You already have a call open in another tab or window.",
    "workspace": "Calls aren't available in this workspace.",
    "demo": "Calls aren't available in the sample workspace. Create your own workspace to try it.",
    "bad": "That didn't work. Please refresh the page and try again.",
}


# ---- owner database (shared) ----
def _owner(fn, *a, **kw):
    with db.use(db.DB): return fn(*a, **kw)


def _init():
    if db.prepared(_seen, "avatar_calls"): return
    db.x("CREATE TABLE IF NOT EXISTS avatar_calls(id TEXT PRIMARY KEY, tid TEXT, username TEXT, day TEXT, started REAL, ended REAL, seconds REAL, state TEXT, conversation_id TEXT, end_reason TEXT)")
    db.x("CREATE INDEX IF NOT EXISTS avatar_calls_day ON avatar_calls(day)")
    cols = {r["name"] for r in db.q("PRAGMA table_info(avatar_calls)")}
    if "mode" not in cols: db.x("ALTER TABLE avatar_calls ADD COLUMN mode TEXT")   # t990u: 'video' or 'voice' (voice-only avatar call)
    _seen.add(str(db.path()))


def day_key(ts=None):
    import datetime as _dt
    from zoneinfo import ZoneInfo
    return _dt.datetime.fromtimestamp(ts or time.time(), ZoneInfo("Europe/London")).strftime("%Y-%m-%d")


def limits():
    """Owner settings (owner database), clamped to sane bounds; a bad stored value falls back to the default."""
    def _s(k): return _owner(settings.get, k, settings.DEFAULTS.get(k))
    out = {"enabled": _s("avatar_call_enabled") is not False}
    for k, (lo, hi) in HARD.items():
        try: v = int(_s(k))
        except (TypeError, ValueError): v = int(settings.DEFAULTS[k])
        out[k.replace("avatar_call_", "")] = max(lo, min(hi, v))
    return out


def clean_setting(k, v):
    """Validation for POST /api/settings (app.put_settings): returns the stored value or raises HTTPException(400)."""
    if k == "avatar_call_enabled":
        if not isinstance(v, bool): raise HTTPException(400, "avatar_call_enabled must be true or false")
        return v
    lo, hi = HARD[k]
    if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi: raise HTTPException(400, f"{k} must be a whole number from {lo} to {hi}")
    return v


def _who(u):
    from . import tenancy
    t = tenancy.current()
    return (t or {}).get("id") or "owner", str(u.get("username") or u.get("id") or "")[:120]


def _settle(now):
    """Close calls whose browser went quiet: counted at max_seconds, never more. Runs inside the owner database, under _LOCK."""
    lim = limits()["max_seconds"]
    for r in db.q("SELECT id,started FROM avatar_calls WHERE state='live' AND started<?", (now - lim - STALE_AFTER,)):
        db.x("UPDATE avatar_calls SET state='ended', ended=?, seconds=?, end_reason='timeout' WHERE id=? AND state='live'", (r["started"] + lim, lim, r["id"]))


def usage_today(now=None):
    """(used_seconds, open_calls) for today (UK day). An open call counts at its full max so the cap holds while it runs."""
    now = now or time.time(); day = day_key(now); lim = limits()["max_seconds"]
    used = 0.0; open_ = 0
    for r in db.q("SELECT state,seconds FROM avatar_calls WHERE day=?", (day,)):
        if r["state"] == "live": used += lim; open_ += 1
        else: used += float(r["seconds"] or 0)
    return used, open_


def _decide(who, now, *, starting):
    """The one gate, called under _LOCK in the owner database. Returns (code, limits); code is 'ok' or a key of MSG."""
    _init(); _settle(now); lim = limits()
    if not lim["enabled"]: return "off", lim
    tid, name = who; day = day_key(now)
    mine = db.q("SELECT state FROM avatar_calls WHERE day=? AND tid=? AND username=?", (day, tid, name))
    if any(r["state"] == "live" for r in mine): return "open", lim
    if len(mine) >= lim["per_member_per_day"]: return "limit_member", lim
    used, _ = usage_today(now)
    if used + lim["max_seconds"] > lim["global_daily_minutes"] * 60: return "limit_global", lim
    return "ok", lim


def _eligible(u):
    """None when this signed-in person may use the page, else a key of MSG."""
    from . import tenancy
    if u.get("demo") or db.is_demo_db(): return "demo"
    t = tenancy.current()
    if t and t.get("id") == "sample-studio": return "demo"
    if t and not tenancy.is_programme(): return "workspace"   # the avatar speaks as MBang: programme members and the owner workspace only
    return None


def first_name(u):
    n = str(u.get("display") or "").strip()
    if "@" in n or not n: return ""
    n = re.sub(r"[^\w' -]", "", n, flags=re.U).split(" ")[0][:30]
    return n


def context_for(u, lim):
    parts = ["This is a short practice call, about %d minutes at most. Keep answers brief and practical." % max(1, lim["max_seconds"] // 60)]
    n = first_name(u)
    if n: parts.insert(0, f"The member's first name is {n}.")
    return " ".join(parts)


def permit(u):
    """Page load: may the element be mounted? Never counts as a call (a call counts when it starts)."""
    bad = _eligible(u)
    if bad: return {"allowed": False, "code": bad, "message": MSG[bad]}
    now = time.time(); who = _who(u)
    def _go():
        with _LOCK: return _decide(who, now, starting=False)
    code, lim = _owner(_go)
    if code != "ok": return {"allowed": False, "code": code, "message": MSG[code]}
    return {"allowed": True, "code": "ok", "max_seconds": lim["max_seconds"], "context": context_for(u, lim)}


def start(u, conversation_id, mode="video"):
    """The embed reported the call started: re-run the gate, then log it. A refusal tells the page to end the call at once."""
    bad = _eligible(u)
    if bad: return {"allowed": False, "code": bad, "message": MSG[bad]}
    cid = str(conversation_id or "")
    if not _CID.match(cid): raise HTTPException(400, MSG["bad"])
    now = time.time(); who = _who(u); call_id = "ac_" + secrets.token_hex(8)
    def _go():
        with _LOCK:
            code, lim = _decide(who, now, starting=True)
            if code != "ok": return code, lim
            db.x("INSERT INTO avatar_calls(id,tid,username,day,started,state,conversation_id,mode) VALUES(?,?,?,?,?,'live',?,?)", (call_id, who[0], who[1], day_key(now), now, cid, clean_mode(mode)))
            db.audit(who[1], "avatar_call_start", f"{who[0]}:{call_id}", json.dumps({"conversation": cid, "max_seconds": lim["max_seconds"], "mode": clean_mode(mode)}))
            return "ok", lim
    code, lim = _owner(_go)
    if code != "ok": return {"allowed": False, "code": code, "message": MSG[code]}
    return {"allowed": True, "call_id": call_id, "max_seconds": lim["max_seconds"]}


def end(u, call_id, reason="ended"):
    """Close this member's own open call. Safe to repeat: a second end changes nothing."""
    cid = str(call_id or "")
    if not re.match(r"^ac_[0-9a-f]{16}$", cid): raise HTTPException(400, MSG["bad"])
    reason = re.sub(r"[^a-z_]", "", str(reason or "ended").lower())[:30] or "ended"
    now = time.time(); who = _who(u)
    def _go():
        with _LOCK:
            _init(); r = db.q("SELECT * FROM avatar_calls WHERE id=? AND tid=? AND username=?", (cid, who[0], who[1]), one=True)
            if not r: return None
            if r["state"] == "ended": return {"ok": True, "seconds": r["seconds"]}
            secs = max(0.0, min(now - r["started"], 3600.0))
            db.x("UPDATE avatar_calls SET state='ended', ended=?, seconds=?, end_reason=? WHERE id=? AND state='live'", (now, secs, reason, cid))
            db.audit(who[1], "avatar_call_end", f"{who[0]}:{cid}", json.dumps({"seconds": round(secs), "reason": reason}))
            return {"ok": True, "seconds": secs}
    out = _owner(_go)
    if out is None: raise HTTPException(404, MSG["bad"])
    return out


def owner_view(limit=50):
    def _go():
        with _LOCK:
            _init(); _settle(time.time())
        used, open_ = usage_today()
        rows = db.q("SELECT id,tid,username,day,started,ended,seconds,state,conversation_id,end_reason,mode FROM avatar_calls ORDER BY started DESC LIMIT ?", (max(1, min(200, int(limit))),))
        lim = limits()
        return {"enabled": lim["enabled"], "limits": lim, "today": {"day": day_key(), "minutes_used": round(used / 60, 1), "open_calls": open_,
                "minutes_left": round(max(0, lim["global_daily_minutes"] * 60 - used) / 60, 1)}, "calls": rows}
    return _owner(_go)


# ---- routes ----
@router.post(API + "/permit")
def api_permit(u=Depends(auth.require("avatar_call"))): return permit(u)


@router.post(API + "/start")
def api_start(p: dict = Body(default={}), u=Depends(auth.require("avatar_call"))): return start(u, p.get("conversation_id"), p.get("mode"))


@router.post(API + "/end")
def api_end(p: dict = Body(default={}), u=Depends(auth.require("avatar_call"))): return end(u, p.get("call_id"), p.get("reason"))


@router.get("/api/owner/avatar-call")
def api_owner_view(limit: int = 50, u=Depends(auth.require("settings"))):
    from . import tenancy
    if tenancy.is_client(): raise HTTPException(403, "Not available in this workspace")
    return owner_view(limit)


# ---- the page and its headers ----
def csp(nonce):
    """Only this route: the embed script (unpkg), its API and Daily's call hosts (https and wss, with the documented fallback domains), media and images.
    'unsafe-eval' is here because the embed's call library loads its bundle with Function() unless told otherwise (Daily CSP guide); the page has no user content."""
    daily = "https://*.daily.co https://*.dailywebrtc.com https://*.dailywebrtc.net"
    wss = "wss://*.daily.co wss://*.dailywebrtc.com wss://*.dailywebrtc.net"
    return "; ".join([
        "default-src 'none'",
        f"script-src 'self' 'nonce-{nonce}' https://unpkg.com {daily} 'unsafe-eval' 'wasm-unsafe-eval' blob:",
        "style-src 'self' 'unsafe-inline'",
        "img-src 'self' data: blob: https:", "media-src 'self' blob: https:", "font-src 'self' data: https:",
        f"connect-src 'self' https://tavusapi.com https://unpkg.com {daily} https://*.pluot.blue {wss} https://*.ingest.sentry.io",
        f"frame-src https://tavusapi.com https://*.tavus.io {daily}",
        "worker-src 'self' blob:", "base-uri 'none'", "form-action 'self'", "frame-ancestors 'none'"])


HEADERS = {"Permissions-Policy": "camera=(self), microphone=(self), geolocation=()", "X-Frame-Options": "DENY", "Referrer-Policy": "strict-origin-when-cross-origin",
           "X-Content-Type-Options": "nosniff", "Cache-Control": "no-store", "X-Robots-Tag": "noindex"}

_PAGE = """<!doctype html><html lang="en-GB"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex"><meta name="color-scheme" content="dark"><title>Video call with your AI coach</title>
<style>
*{box-sizing:border-box}html,body{margin:0;background:#0b0b0c;color:#f3f3f1;font:15px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif}
main{max-width:980px;margin:0 auto;padding:20px 16px 48px}a{color:#9bb7ff}
.top{display:flex;align-items:center;justify-content:space-between;gap:12px;margin-bottom:14px}
h1{font-size:22px;margin:0}p{margin:0 0 10px}.muted{color:#a8a8a2;font-size:13.5px}
.label{display:flex;gap:10px;align-items:flex-start;border:1px solid #3b3b3f;background:#17171a;border-radius:12px;padding:12px 14px;margin:12px 0 16px;font-weight:600}
.label b{display:inline-block;background:#f3f3f1;color:#0b0b0c;border-radius:6px;padding:1px 7px;font-size:12px;letter-spacing:.04em}
.stage{width:100%;max-width:960px;aspect-ratio:16/9;margin:0 auto;border-radius:14px;overflow:hidden;background:#000}
@media (max-width:900px){.stage{aspect-ratio:9/16;max-width:420px}}
.modes{display:inline-flex;gap:4px;border:1px solid #3b3b3f;border-radius:10px;padding:3px;margin:0 0 4px}
.modes a{color:#cfcfca;text-decoration:none;padding:6px 12px;border-radius:8px;font-size:14px}
.modes a[aria-current="true"]{background:#f3f3f1;color:#0b0b0c;font-weight:600}
.note{margin:14px 0 0;padding:12px 14px;border-radius:12px;background:#17171a;border:1px solid #2b2b2f}
[hidden]{display:none!important}
</style></head><body><main>
<div class="top"><h1>Video call with your AI coach</h1><a href="/">Back to MBang AI</a></div>
<div class="modes" role="group" aria-label="Call type" id="modes">
<a href="/video-call" id="m-video" data-testid="mode-video">Video call</a>
<a href="/video-call?mode=voice" id="m-voice" data-testid="mode-voice">Voice-only call</a>
</div>
<div class="label" role="note" data-testid="avatar-label"><b>AI</b><span>__LABEL__</span></div>
<p class="muted" id="rules">A short practice call: one a day, up to a few minutes. Allow your camera and microphone when your browser asks.</p>
<div id="msg" class="note" role="status" aria-live="polite" hidden></div>
<div id="stage" class="stage" hidden></div>
</main>
<script nonce="__NONCE__">
(function(){
var API="__API__", DEP="__DEP__", $=function(i){return document.getElementById(i)};
function say(t){var m=$("msg");m.textContent=t;m.hidden=false}
function csrf(){var m=document.cookie.match(/(?:^|; )opai_csrf=([^;]+)/);return m?decodeURIComponent(m[1]):""}
function post(p,b,keep){
  var ctrl=new AbortController(),limit=setTimeout(function(){ctrl.abort()},12000);
  return fetch(API+p,{method:"POST",credentials:"same-origin",keepalive:!!keep,signal:ctrl.signal,
    headers:{"Content-Type":"application/json","X-CSRF-Token":csrf()},body:JSON.stringify(b||{})})
    .then(function(r){return r.json().catch(function(){return{}}).then(function(j){return{ok:r.ok,status:r.status,j:j}})})
    .finally(function(){clearTimeout(limit)});
}
var MODE=(new URLSearchParams(location.search).get("mode")||"").toLowerCase()==="voice"?"voice":"video", VOICE=MODE==="voice";
var KIND=VOICE?"voice call":"video call";
$("m-"+(VOICE?"voice":"video")).setAttribute("aria-current","true");
if(VOICE){document.title="Voice call with your AI coach";document.querySelector("h1").textContent="Voice call with your AI coach"}
var el=null, callId=null, timer=null, finished=false, starting=false, closed=false, startedAt=0;
function mins(s){return Math.max(1,Math.round(s/60))}
function done(reason,text){
  if(timer){clearTimeout(timer);timer=null}
  if(callId&&!finished){finished=true;var id=callId;post("/end",{call_id:id,reason:reason},true).catch(function(){})}
  if(text)say(text);
}
function drop(text){try{if(el&&el.destroy)el.destroy();else if(el)el.remove()}catch(e){}el=null;$("stage").hidden=true;if(text)say(text)}
function mount(ctx,maxS){
  $("rules").textContent="A short practice call: one a day (video and voice share it), up to "+mins(maxS)+" minutes. "+(VOICE?"Voice only: no video, and your camera stays off. Allow your microphone when your browser asks.":"Allow your camera and microphone when your browser asks.");
  el=document.createElement("tavus-embed");el.setAttribute("deployment-id",DEP);if(ctx)el.setAttribute("conversational-context",ctx);
  if(VOICE){el.setAttribute("camera-on-start","off");el.setAttribute("override-config",JSON.stringify(__VOICE_OVERRIDE__));}
  document.addEventListener("tavus:conversation-started",function(e){
    if(starting || closed || !el)return;
    if(callId){if(finished){try{el.endConversation()}catch(x){}drop("You've had today's "+KIND+". A new one opens up tomorrow.")}return}
    var cid=(e.detail&&e.detail.conversationId)||"";
    starting=true;
    post("/start",{conversation_id:cid,mode:MODE}).then(function(r){
      starting=false;
      if(!r.ok||!r.j.allowed){try{el.endConversation()}catch(x){}drop(r.j&&r.j.message||"The "+KIND+" can't start right now. Please try again later.");return}
      callId=r.j.call_id;startedAt=Date.now();
      if(closed){done("left_page");drop();return}
      timer=setTimeout(function(){try{el.endConversation()}catch(x){}done("time_limit","Time's up for today's call. Thanks for talking.")},(r.j.max_seconds||maxS)*1000);
    }).catch(function(){try{el.endConversation()}catch(x){}drop("The "+KIND+" can't start right now. Please try again later.")});
  });
  document.addEventListener("tavus:conversation-ended",function(){
    if(finished||closed||(!starting&&!callId))return;
    closed=true;done("ended","The call has ended.");drop();
  });
  document.addEventListener("tavus:mode-change",function(e){
    var m=e.detail&&e.detail.mode;
    if(m==="unavailable"){closed=true;done("unavailable");drop();say("The "+KIND+" is unavailable right now. Please try again later.")}
  });
  document.addEventListener("tavus:error",function(e){
    var c=e.detail&&e.detail.code;
    if(c==="MICROPHONE_BLOCKED_BY_PAGE"||c==="MICROPHONE_BLOCKED"||c==="PERMISSION_DENIED")say(VOICE?"Your browser blocked the microphone. Allow it for this site and refresh the page.":"Your browser blocked the camera or microphone. Allow them for this site and refresh the page.");
  });
  $("stage").hidden=false;$("stage").appendChild(el);
}
window.addEventListener("pagehide",function(){closed=true;done("left_page");drop()});
window.addEventListener("pageshow",function(e){if(e.persisted&&closed)location.reload()});
function loadRoom(ctx,maxS){
  // Loading an external player is unnecessary until the member passes the gate.
  if(closed)return;
  say("Opening your "+KIND+"…");
  var script=document.createElement("script"),settled=false;
  function fail(){
    if(settled||closed)return;
    settled=true;clearTimeout(limit);
    say("The call player could not load. Check your connection and refresh the page.");
  }
  var limit=setTimeout(fail,12000);
  script.nonce="__NONCE__";script.src="__EMBED__";
  script.onerror=fail;
  script.onload=function(){
    if(!window.customElements){fail();return}
    window.customElements.whenDefined("tavus-embed").then(function(){
      if(settled||closed)return;
      clearTimeout(limit);$("msg").hidden=true;
      try{mount(ctx,maxS);settled=true}catch(e){drop();fail()}
    },fail)
  };
  document.head.appendChild(script);
}
post("/permit").then(function(r){
  if(!r.ok){say(r.status===401?"Please sign in again to use the "+KIND+".":((r.j&&r.j.detail)||"The "+KIND+" isn't available right now."));return}
  if(!r.j.allowed){say(r.j.message||"The "+KIND+" isn't available right now.");return}
  loadRoom(r.j.context||"",r.j.max_seconds||300);
}).catch(function(){say("The "+KIND+" can't load right now. Please refresh the page.")});
})();
</script></body></html>"""


def render(nonce):
    return (_PAGE.replace("__LABEL__", html.escape(LABEL, quote=False)).replace("__NONCE__", nonce).replace("__EMBED__", EMBED_SRC)
            .replace("__API__", API).replace("__DEP__", DEPLOYMENT_ID).replace("__VOICE_OVERRIDE__", json.dumps(VOICE_OVERRIDE)))


@router.get(ROUTE, include_in_schema=False)
@router.get(ROUTE + "/", include_in_schema=False)
def page(request: Request):
    u = auth.current(request)
    if not u:
        from . import public_site as _ps
        return _ps.browser_or_json(request, 401, "Sign in to open the video call.")
    if request.query_params.get("mode") == "local":
        # Only this document can ask for the camera. Keep the local call on
        # first-party assets under the normal workspace CSP, with no embed.
        auth.require("voice_agent")(request)
        from . import voice_provider
        voice_provider.require_member_access()
        from .app import WEB_DIST, _PREVIEW_HEADERS, _workspace_updating
        try:
            page = (WEB_DIST / "index.html").read_text(encoding="utf-8")
        except OSError:
            return _workspace_updating()
        if '<div id="root">' not in page:
            return _workspace_updating()
        return HTMLResponse(
            page.replace('<div id="root">', '<div id="root" data-call-room="local">', 1),
            headers={**_PREVIEW_HEADERS, **HEADERS},
        )
    nonce = secrets.token_urlsafe(16)
    return HTMLResponse(render(nonce), headers={**HEADERS, "Content-Security-Policy": csp(nonce)})
