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
def _bump(entry):
    with _lock:
        d = usage(); d["n"] += 1; d["usd"] = round(d["usd"] + entry["usd"], 4)
        d["calls"] = (d.get("calls") or [])[-200:] + [entry]
        p = _ledger(); tmp = p.with_suffix(".tmp"); tmp.write_text(json.dumps(d)); os.replace(tmp, p)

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

def generate(prompt, dest, seconds=6, aspect="16:9", image_data_url=None, wait_s=600, poll_s=5):
    """One clip. Writes dest (.mp4) and returns {"path","model","resolution","seconds","usd","request_id"}."""
    if not on(): raise VideoOff(status_text())
    seconds = int(max(1, min(int(seconds or 6), max_seconds())))
    m, res = model(), resolution(); est = price(seconds, m, res)
    if usage()["usd"] + est > daily_cap_usd() + 1e-9: raise VideoCap(f"today's AI video budget (${daily_cap_usd():.2f}) would be passed by this ${est:.2f} clip")
    body = {"model": m, "prompt": str(prompt)[:3800], "duration": seconds, "resolution": res, "aspect_ratio": aspect if aspect in ASPECTS else "16:9"}
    if image_data_url: body["image"] = {"url": image_data_url}
    try: from . import usage as _um; _um.record("media_render", 1, "xai video", enforce=True)
    except ImportError: pass
    d = _call("POST", API + "/generations", body)
    rid = d.get("request_id")
    if not rid: raise RuntimeError("xAI didn't return a request id")
    _bump({"at": time.time(), "model": m, "res": res, "seconds": seconds, "usd": est, "request_id": rid})   # billed once started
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
    with urllib.request.urlopen(url, timeout=180) as r: data = r.read(200 * 1048576)
    if len(data) < 2000: raise RuntimeError("xAI returned an empty video")
    dest = Path(dest).with_suffix(".mp4"); dest.write_bytes(data)
    return {"path": str(dest), "model": m, "resolution": res, "seconds": seconds, "usd": est, "request_id": rid,
            "duration": (st.get("video") or {}).get("duration")}
