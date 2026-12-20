"""grokparity2-v1: optional AI video (xAI Grok Imagine video), OFF unless the owner switches it on.

OPERATOR_VIDEO_PROVIDER=xai (env or secrets file) + XAI_API_KEY -> "make me a 6-second video of ..." renders a real .mp4 on xAI's video
API (async: start, poll, download). Off by default: with the flag off nothing here makes a network call, and media_providers.guard_url
still refuses xAI's video endpoints everywhere else. Spend is capped per day (OPERATOR_XAI_VIDEO_DAILY_USD, default $1.00) and per
clip (max OPERATOR_XAI_VIDEO_MAX_S seconds, default 8), and every call is logged with its list-price estimate in DATA_DIR/xai_video_usage.json.
Prices (USD per second of output, xAI list price, Nov 2026): grok-imagine-video-1.5-lite 480p 0.02 / 720p 0.03; grok-imagine-video
480p 0.05 / 720p 0.07; grok-imagine-video-1.5 480p 0.08 / 720p 0.14. Default: 1.5-lite at 480p, so a 6 s clip is about $0.12.
The key is read here only and never logged, returned or put in an error message."""
from __future__ import annotations
import json, os, threading, time, urllib.error, urllib.request
from pathlib import Path
from . import media_providers as M

API = "https://api.x.ai/v1/videos"
PRICE = {("grok-imagine-video-1.5-lite", "480p"): 0.02, ("grok-imagine-video-1.5-lite", "720p"): 0.03,
         ("grok-imagine-video", "480p"): 0.05, ("grok-imagine-video", "720p"): 0.07,
         ("grok-imagine-video-1.5", "480p"): 0.08, ("grok-imagine-video-1.5", "720p"): 0.14,
         ("grok-imagine-video-1.5-lite", "1080p"): 0.14, ("grok-imagine-video-1.5", "1080p"): 0.25}
DEFAULT_MODEL, DEFAULT_RES = "grok-imagine-video-1.5-lite", "480p"
ASPECTS = ("16:9", "9:16", "1:1", "4:3", "3:4", "3:2", "2:3")
_lock = threading.Lock()

class VideoOff(RuntimeError): pass
class VideoCap(RuntimeError): pass

def on(): return M.xai_video_on()
def model():
    m = M._flag("OPERATOR_XAI_VIDEO_MODEL", DEFAULT_MODEL)
    return m if any(k[0] == m for k in PRICE) else DEFAULT_MODEL
def resolution():
    r = M._flag("OPERATOR_XAI_VIDEO_RES", DEFAULT_RES)
    return r if (model(), r) in PRICE else DEFAULT_RES
def _num(k, d):
    try: return float(M._flag(k, str(d)) or d)
    except ValueError: return d
def daily_cap_usd(): return max(0.0, min(_num("OPERATOR_XAI_VIDEO_DAILY_USD", 1.0), 50.0))
def member_cap(): return int(max(0, min(_num("OPERATOR_XAI_VIDEO_MEMBER_DAILY", 3), 50)))   # clips per member (workspace) per day
def max_seconds(): return int(max(1, min(_num("OPERATOR_XAI_VIDEO_MAX_S", 8), 15)))
def price(seconds, m=None, res=None): return round(PRICE.get((m or model(), res or resolution()), 0.25) * int(seconds), 4)

def _ledger():
    from . import config
    return config.DATA_DIR / "xai_video_usage.json"
def usage():
    try: d = json.loads(_ledger().read_text())
    except Exception: d = {}
    day = time.strftime("%Y-%m-%d")
    return d if d.get("day") == day else {"day": day, "n": 0, "usd": 0.0, "calls": []}
def _write(d):
    p = _ledger(); tmp = p.with_suffix(".tmp"); tmp.write_text(json.dumps(d)); os.replace(tmp, p)
def _bump(entry):
    with _lock:
        d = usage(); d["n"] += 1; d["usd"] = round(d["usd"] + entry["usd"], 4)
        d["calls"] = (d.get("calls") or [])[-200:] + [entry]; _write(d)
def _reserve(member, est):
    """Check the server $ cap and the per-member clip cap, and hold the spend before the paid call, under one lock, so parallel
    jobs can't overshoot. Released if the clip never starts."""
    m = str(member or "unknown")[:80]
    with _lock:
        d = usage(); by = d.setdefault("by", {})
        if d["usd"] + est > daily_cap_usd() + 1e-9: raise VideoCap(f"today's AI video budget (${daily_cap_usd():.2f}) is used up")
        if by.get(m, 0) >= member_cap(): raise VideoCap(f"your daily AI video limit ({member_cap()} clips) is reached; it resets at midnight")
        by[m] = by.get(m, 0) + 1; d["usd"] = round(d["usd"] + est, 4); d["n"] += 1; _write(d)
    return m
def _release(m, est):
    with _lock:
        d = usage(); by = d.setdefault("by", {})
        if by.get(m): by[m] -= 1
        d["usd"] = round(max(0.0, d["usd"] - est), 4); d["n"] = max(0, d["n"] - 1); _write(d)
def _log_call(entry):
    with _lock:
        d = usage(); d["calls"] = (d.get("calls") or [])[-200:] + [entry]; _write(d)

def room(member):
    """Can this member start one more (shortest, 1 s) clip today? Used to route a video ask: no room -> the free in-house motion ad."""
    if not on(): return False
    u = usage(); m = str(member or "unknown")[:80]
    return (u.get("by") or {}).get(m, 0) < member_cap() and u["usd"] + price(1) <= daily_cap_usd() + 1e-9

def status():
    """Owner view (command centre): on/off, model, price, today's spend against the $ cap, per-member clips. No key material."""
    u = usage(); by = u.get("by") or {}
    return {"on": on(), "model": model(), "resolution": resolution(), "price_per_s": PRICE.get((model(), resolution()), 0.25), "max_s": max_seconds(),
            "day": u["day"], "today": u["n"], "usd_today": round(u["usd"], 4), "cap_usd": daily_cap_usd(), "cap_member": member_cap(),
            "by_member": sorted(({"member": k, "n": v} for k, v in by.items() if v), key=lambda r: -r["n"])[:50]}

def quote(seconds=6, aspect="16:9", member=None):
    """The cost of one clip BEFORE anyone asks for it: list-price estimate, caps and whether this member has room today. Makes no
    network call and reserves nothing. Every paid clip is an outgoing, approval-gated action; this is the number the approval card shows."""
    secs = int(max(1, min(int(seconds or 6), max_seconds()))); m, res = model(), resolution()
    return {"provider": "xai", "on": on(), "model": m, "resolution": res, "seconds": secs, "aspect": aspect if aspect in ASPECTS else "16:9",
            "usd": price(secs, m, res), "price_per_s": PRICE.get((m, res), 0.25), "cap_usd": daily_cap_usd(), "cap_member": member_cap(),
            "room": room(member) if on() else False, "outgoing": True, "paid": True, "requires_approval": True,
            "note": "Estimate at xAI list price; nothing is generated or charged until the owner approves this exact clip." if on() else status_text()}

def status_text():
    if not on(): return "AI video is switched off (the owner can turn it on: OPERATOR_VIDEO_PROVIDER=xai)."
    u = usage(); return f"AI video is on: {model()} at {resolution()}, up to {max_seconds()} s per clip, ${u['usd']:.2f} of ${daily_cap_usd():.2f} used today."

def _call(method, url, body=None, timeout=60):
    M.guard_url(url)   # refuses unless the owner switched xAI video on
    req = urllib.request.Request(url, data=json.dumps(body).encode() if body is not None else None, method=method,
                                 headers={"Authorization": "Bearer " + M._secret("XAI_API_KEY"), "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r: return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try: msg = json.loads(e.read()).get("error") or ""
        except Exception: msg = ""
        raise RuntimeError(f"xAI video API returned {e.code} {str(msg)[:160]}") from None

def generate(prompt, dest, seconds=6, aspect="16:9", image_data_url=None, wait_s=600, poll_s=5, member=None, check_output=None, *, strict_delivery=False):
    """Charge the workspace only on delivery. A provider's billed start stays on its separate ledger."""
    if not on(): raise VideoOff(status_text())
    from . import usage
    if strict_delivery:
        # A replacement has the same per-second workspace tariff as the original.
        usage._check_limit("media_render", 1)
        from . import credits
        payment = credits.hold("video_1080p", int(seconds), "Video generation")
    else:
        payment = usage.hold("media_render", 1, "xai video")
    with payment:
        out = _generate(prompt, dest, seconds, aspect, image_data_url, wait_s, poll_s, member, strict_delivery)
        if check_output:
            try:
                check_output(out["path"], aspect, out["seconds"])
            except Exception:
                Path(out["path"]).unlink(missing_ok=True)
                raise
    if strict_delivery:
        usage.record("media_render", 1, "Video generation", charge=False)
    return out


def _generate(prompt, dest, seconds, aspect, image_data_url, wait_s, poll_s, member, strict_delivery=False):
    """One clip. Writes dest (.mp4) and returns {"path","model","resolution","seconds","usd","request_id"}."""
    if not on(): raise VideoOff(status_text())
    seconds = int(max(1, min(int(seconds or 6), max_seconds())))
    m, res = model(), resolution(); est = price(seconds, m, res)
    mem = _reserve(member, est)
    body = {"model": m, "prompt": str(prompt)[:3800], "duration": seconds, "resolution": res, "aspect_ratio": aspect if aspect in ASPECTS else "16:9"}
    if image_data_url: body["image"] = {"url": image_data_url}
    from . import ai_ledger
    try:
        # Package 42: the start is the billed step. Reserve it in the authoritative ledger (verified per-second pricing for this
        # model@resolution, an approval binding tenant/member/purpose, room under the caps); guard_url refuses the start otherwise.
        with ai_ledger.charge("xai", f"{m}@{res}", "video_second", seconds, purpose="video", member=mem,
                              meta={"seconds": seconds, "resolution": res}) as ch:
            ch.sent()
            try: d = _call("POST", API + "/generations", body)
            except RuntimeError as e:
                code = str(e).split("returned ", 1)[-1][:3]
                if code.isdigit() and int(code) < 500: ch.not_billed(f"HTTP {code}: refused before start")
                raise
            rid = d.get("request_id")
            if not rid: ch.outcome_unknown("no request id returned"); raise RuntimeError("xAI didn't return a request id")
            ch.settle(est, {"seconds": seconds})
    except ai_ledger.LedgerHeld as e:
        _release(mem, est); raise M.SpendBlocked(ai_ledger.blocked_message(e), getattr(e, "code", "held")) from None
    except BaseException:
        _release(mem, est); raise   # daily counter only; the ledger keeps a sent-but-unclear start as UNKNOWN
    _log_call({"at": time.time(), "model": m, "res": res, "seconds": seconds, "usd": est, "request_id": rid, "member": mem})   # billed once started
    t = time.time() + wait_s; st = {}
    while time.time() < t:
        time.sleep(poll_s)
        st = _call("GET", f"{API}/{rid}")
        s = str(st.get("status") or "").lower()
        if s == "done": break
        if s in ("failed", "expired", "error"): raise RuntimeError(f"xAI video {s}")
    else: raise RuntimeError("the video took too long to render")
    url = (st.get("video") or {}).get("url")
    if not url or not str(url).startswith("https://"): raise RuntimeError("xAI returned no video")
    if strict_delivery:
        from .render_files import retrieve
        data = retrieve(url)
    else:
        with urllib.request.urlopen(url, timeout=180) as r: data = r.read(200 * 1048576)
    if len(data) < 2000: raise RuntimeError("xAI returned an empty video")
    dest = Path(dest).with_suffix(".mp4"); dest.write_bytes(data)
    return {"path": str(dest), "model": m, "resolution": res, "seconds": seconds, "usd": est, "request_id": rid,
            "duration": (st.get("video") or {}).get("duration")}
