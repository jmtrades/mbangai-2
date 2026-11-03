"""Higgsfield is the ONLY image/video generation provider this app may use.

Audit (29 Oct 2026, grow-v1): the app had no other image/video generation path. llm.py only calls xAI /chat/completions
(text). This module makes that permanent. Every outbound HTTP layer (live/net.request, llm.chat) calls guard_url / guard_model,
which refuse any known non-Higgsfield image/video generation endpoint or model (xAI grok-imagine / grok image, OpenAI
images/videos/DALL-E/Sora, Stability, Replicate, fal, Runway, Midjourney, Ideogram, Leonardo, Luma, Pika, Google Imagen/Veo).
Higgsfield itself is reached only through the box-side runner (MCP connector), see creatives.py."""
import re
import os as _os

PROVIDER = "higgsfield"

class BlockedProvider(RuntimeError):
    pass

MSG = ("Image/video generation is Higgsfield-only in this app. {what} is disabled. "
       "Queue the job with creatives.queue() and the box-side Higgsfield runner will generate it (scripts/creative_runner.md).")

_URL = re.compile(
    r"api\.x\.ai/v\d+/(?:images?|videos?)\b|/images/(?:generations|edits|variations)\b|"
    r"api\.openai\.com/v\d+/(?:images|videos)|api\.stability\.ai|api\.replicate\.com|(?:queue|fal)\.run\b|fal\.ai|"
    r"api\.dev\.runwayml\.com|runwayml\.com/v\d|api\.midjourney|api\.ideogram\.ai|cloud\.leonardo\.ai|api\.lumalabs\.ai|"
    r"api\.pika\.art|generativelanguage\.googleapis\.com/.*(?:imagen|veo)|aiplatform\.googleapis\.com/.*(?:imagen|veo)", re.I)
_MODEL = re.compile(r"imagine|grok-\d[\w.-]*-image|\bimage\b|-image\b|image-|video|dall-?e|sora|gpt-image|imagen|veo|flux|stable-diffusion|sdxl|midjourney", re.I)

# ---------------- grokparity-v1: optional xAI Grok Imagine images, OFF unless the owner switches it on ----------------
# OPERATOR_IMAGE_PROVIDER=xai (env or secrets file) + XAI_API_KEY present -> image jobs render on xAI's image API instead of
# falling back to the in-house template builder when Higgsfield can't (no credits). Default stays Higgsfield-only: with the flag
# off every xAI image/video endpoint is still refused by guard_url. Spend is capped per day (OPERATOR_XAI_IMAGE_DAILY, default 50; per member OPERATOR_XAI_IMAGE_MEMBER_DAILY, default 20)
# and every call is logged with its list-price estimate. Video on xAI is not wired (separate approval: $0.05+/second).
_XAI_IMG_URL = re.compile(r"^https://api\.x\.ai/v1/images/(?:generations|edits)$")
# Owner-enabled xAI video (OPERATOR_VIDEO_PROVIDER=xai, see media_video.py): only start + poll on api.x.ai are let through.
_XAI_VID_URL = re.compile(r"^https://api\.x\.ai/v1/videos/(?:generations|[\w-]{6,80})$")
XAI_IMAGE_MODEL_DEFAULT = "grok-imagine-image"
XAI_PRICE = {"grok-imagine-image": 0.02, "grok-imagine-image-2.0": 0.06, "grok-imagine-image-quality": 0.06}   # USD list price per output image (docs, Nov 2026)
XAI_EDIT_INPUT = 0.002
XAI_ASPECTS = ("1:1", "16:9", "9:16", "4:3", "3:4", "3:2", "2:3", "2:1", "1:2", "auto")

def _flag(name, default=""):
    v = _os.environ.get(name, "").strip()
    return v if v else (_secret(name) or default)

def xai_image_on():
    return _flag("OPERATOR_IMAGE_PROVIDER").lower() == "xai" and bool(_secret("XAI_API_KEY"))

def xai_image_model():
    m = _flag("OPERATOR_XAI_IMAGE_MODEL", XAI_IMAGE_MODEL_DEFAULT)
    return m if m in XAI_PRICE else XAI_IMAGE_MODEL_DEFAULT

def _xai_ledger_path():
    from . import config
    return config.DATA_DIR / "xai_image_usage.json"

def xai_usage():
    import json, time
    try: d = json.loads(_xai_ledger_path().read_text())
    except Exception: d = {}
    day = time.strftime("%Y-%m-%d")
    return d if d.get("day") == day else {"day": day, "n": 0, "usd": 0.0, "calls": []}

_XAI_LOCK = __import__("threading").Lock()

def xai_caps():
    """grokparity-v2 spend guards: a global daily cap (OPERATOR_XAI_IMAGE_DAILY, default 50 = about $1.10/day max) and a
    per-member (workspace) daily cap (OPERATOR_XAI_IMAGE_MEMBER_DAILY, default 20). Both reset at midnight server time."""
    def _i(name, d):
        try: return max(0, int(_flag(name, str(d)) or d))
        except ValueError: return d
    return {"global": _i("OPERATOR_XAI_IMAGE_DAILY", 50), "member": _i("OPERATOR_XAI_IMAGE_MEMBER_DAILY", 20)}

def xai_status():
    """Owner view: on/off, today's count + spend, caps and per-member counts. No key material."""
    d = xai_usage(); c = xai_caps(); by = d.get("by") or {}
    return {"on": xai_image_on(), "model": xai_image_model(), "day": d["day"], "today": d["n"], "usd_today": round(d["usd"], 4),
            "cap_global": c["global"], "cap_member": c["member"], "price_usd": XAI_PRICE.get(xai_image_model(), 0.02),
            "by_member": sorted(({"member": k, "n": v} for k, v in by.items()), key=lambda r: -r["n"])[:50]}

def _xai_reserve(member):
    """Check both caps and count the image before the paid call, under a lock, so parallel jobs can't overshoot."""
    import json
    c = xai_caps(); m = str(member or "unknown")[:80]
    with _XAI_LOCK:
        d = xai_usage(); by = d.setdefault("by", {})
        if d["n"] >= c["global"]: raise XaiCap(f"today's AI image limit for the server ({c['global']}) is reached")
        if by.get(m, 0) >= c["member"]: raise XaiCap(f"your daily AI image limit ({c['member']}) is reached; it resets at midnight")
        d["n"] += 1; by[m] = by.get(m, 0) + 1
        p = _xai_ledger_path(); tmp = p.with_suffix(".tmp"); tmp.write_text(json.dumps(d)); _os.replace(tmp, p)
    return m

def _xai_release(member):
    import json
    with _XAI_LOCK:
        d = xai_usage(); by = d.setdefault("by", {})
        d["n"] = max(0, d["n"] - 1)
        if by.get(member): by[member] -= 1
        p = _xai_ledger_path(); tmp = p.with_suffix(".tmp"); tmp.write_text(json.dumps(d)); _os.replace(tmp, p)

def _xai_bump(kind, model, usd, member=None):
    import json, time
    with _XAI_LOCK:
        d = xai_usage(); d["usd"] = round(d["usd"] + usd, 4)
        d["calls"] = (d.get("calls") or [])[-200:] + [{"at": time.time(), "kind": kind, "model": model, "usd": usd, "member": member}]
        p = _xai_ledger_path(); tmp = p.with_suffix(".tmp"); tmp.write_text(json.dumps(d)); _os.replace(tmp, p)

class XaiCap(RuntimeError):
    pass

def xai_image(prompt, dest, aspect="1:1", image_bytes=None, image_mime="image/png", member=None):
    """One image from xAI (generate, or edit when image_bytes is given). Writes dest, returns {"path","model","usd"}. The key is read
    from env/secrets here only and never logged, returned or put in an error."""
    import base64, json, time, urllib.request, urllib.error
    if not xai_image_on(): raise BlockedProvider(MSG.format(what="xAI image generation (OPERATOR_IMAGE_PROVIDER is not xai)"))
    model = xai_image_model()
    url = "https://api.x.ai/v1/images/" + ("edits" if image_bytes else "generations")
    body = {"model": model, "prompt": str(prompt)[:3800], "n": 1, "response_format": "b64_json"}
    if image_bytes:
        body["image"] = {"url": f"data:{image_mime};base64," + base64.b64encode(image_bytes).decode(), "type": "image_url"}
    else:
        body["aspect_ratio"] = aspect if aspect in XAI_ASPECTS else "1:1"
    try: from . import usage as _um; _um.record("media_render", 1, f"xai image {'edit' if image_bytes else 'generate'}", enforce=True)
    except ImportError: pass
    member = _xai_reserve(member)
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                 headers={"Authorization": "Bearer " + _secret("XAI_API_KEY"), "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=180) as r: d = json.loads(r.read())
    except urllib.error.HTTPError as e:
        try: msg = json.loads(e.read()).get("error") or ""
        except Exception: msg = ""
        if e.code < 500: _xai_release(member)   # refused before render: not billed, give the slot back
        raise RuntimeError(f"xAI image API returned {e.code} {str(msg)[:160]}") from None
    usd = XAI_PRICE.get(model, 0.02) + (XAI_EDIT_INPUT if image_bytes else 0.0)
    _xai_bump("edit" if image_bytes else "generate", model, usd, member)
    item = (d.get("data") or [{}])[0]
    if item.get("b64_json"): data = base64.b64decode(item["b64_json"])
    elif item.get("url"):
        with urllib.request.urlopen(item["url"], timeout=120) as r: data = r.read()
    else: raise RuntimeError("xAI returned no image")
    if len(data) < 1000: raise RuntimeError("xAI returned an empty image")
    from pathlib import Path as _P
    dest = _P(dest)
    ext = ".jpg" if data[:3] == b"\xff\xd8\xff" else ".png" if data[:8] == b"\x89PNG\r\n\x1a\n" else ".webp" if data[8:12] == b"WEBP" else dest.suffix
    dest = dest.with_suffix(ext); dest.write_bytes(data)
    return {"path": str(dest), "model": model, "usd": usd}

def xai_video_on():
    return _flag("OPERATOR_VIDEO_PROVIDER").lower() == "xai" and bool(_secret("XAI_API_KEY"))

def guard_url(url):
    if url and _XAI_VID_URL.match(re.sub(r"[?#].*", "", str(url))) and xai_video_on(): return   # owner-enabled xAI video only
    if url and _XAI_IMG_URL.match(re.sub(r"[?#].*", "", str(url))) and xai_image_on(): return   # owner-enabled xAI images only
    if url and _URL.search(str(url)):
        raise BlockedProvider(MSG.format(what=f"Endpoint {re.sub(r'[?#].*', '', str(url))[:80]}"))

def guard_model(model):
    if model and _MODEL.search(str(model)):
        raise BlockedProvider(MSG.format(what=f"Model '{model}'"))

def generate(kind, prompt, provider=PROVIDER, **settings):
    """The one entry point for image/video generation inside the app: Higgsfield via the runner queue, or a refusal."""
    if str(provider).lower() != PROVIDER:
        raise BlockedProvider(MSG.format(what=f"Provider '{provider}'"))
    if kind not in ("image", "video"):
        raise ValueError("kind must be image or video")
    from . import creatives
    return creatives.queue([prompt], kind, **{k: v for k, v in settings.items() if k in ("run_id", "aspect")})


# ---------------- Higgsfield public API client (the only generator) ----------------
# Docs: https://docs.higgsfield.ai/docs (quickstart, polling, request status). Auth header: "Key {key_id}:{key_secret}".
# Credentials: env HIGGSFIELD_API_KEY="KEY_ID:KEY_SECRET" (or HF_API_KEY_ID + HF_API_KEY_SECRET), env or the secrets file.
# Never logged, stored, returned or put in an exception message.
import os as _os
API = "https://api.higgsfield.ai"
ENDPOINTS = {  # locked models -> public API workflow endpoints
    ("image", "flare"): "/marketing-studio/image/flare",          # GPT Image 2.5 Flare
    ("image", "sunburst"): "/marketing-studio/image/sunburst",    # GPT Image 2.5 Sunburst
    ("video", "4k"): "/kling-video/v3.0/4k/text-to-video",        # Kling 3.0 4K
}
TERMINAL = {"completed", "failed", "nsfw", "canceled"}
API_ASPECTS = {"image": ["1:1", "9:16", "16:9", "3:4", "4:3", "2:3", "3:2", "21:9"], "video": ["16:9", "9:16", "1:1"]}  # per the docs' enums

class NoKey(RuntimeError):
    pass

def _secret(name):
    v = _os.environ.get(name, "").strip()
    if v: return v
    try:
        from . import config
        for line in config.SECRETS_FILE.read_text().splitlines():
            if line.strip().startswith(name + "="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    except Exception:
        pass
    return ""

def credentials():
    k = _secret("HIGGSFIELD_API_KEY")
    if k and ":" in k: return k
    i, s = _secret("HF_API_KEY_ID"), _secret("HF_API_KEY_SECRET")
    return f"{i}:{s}" if i and s else ""

def configured(): return bool(credentials())

def _hdr(extra=None):
    c = credentials()
    if not c: raise NoKey("Higgsfield isn't connected yet (HIGGSFIELD_API_KEY missing).")
    return {"Authorization": f"Key {c}", "Content-Type": "application/json", **(extra or {})}

def body_for(kind, locked, prompt):
    """Map creatives.locked() params to the public API JSON body. Quality stays at the locked max."""
    if locked["aspect_ratio"] not in API_ASPECTS[kind]:
        raise ValueError(f"aspect {locked['aspect_ratio']} is not offered by the Higgsfield API for {kind}")
    if kind == "image":
        return ENDPOINTS[("image", locked.get("variant", "flare"))], {"prompt": prompt, "resolution": locked["resolution"],
               "aspect_ratio": locked["aspect_ratio"], "quality": locked["quality"], "enhance_prompt": False}
    return ENDPOINTS[("video", locked["mode"])], {"prompt": prompt, "duration": int(locked["duration"]),
           "aspect_ratio": locked["aspect_ratio"], "sound": locked["sound"]}

def submit(kind, locked, prompt, idem):
    from .live import net
    from . import usage as _um; _um.record("media_render", 1, f"higgsfield {kind}", enforce=True)
    path, body = body_for(kind, locked, prompt)
    r = net.request("POST", API + path, json=body, headers=_hdr({"Idempotency-Key": idem}), timeout=60, idempotent=True, rate=1.0)
    d = r.json()
    if not d.get("request_id"): raise RuntimeError("Higgsfield did not return a request id")
    return d

def status(request_id):
    from .live import net
    return net.request("GET", f"{API}/requests/{request_id}/status", headers=_hdr(), timeout=30, rate=1.0).json()

def output_url(d):
    if d.get("video", {}) and d["video"].get("url"): return d["video"]["url"]
    imgs = d.get("images") or []
    return imgs[0]["url"] if imgs and imgs[0].get("url") else None

def download(url, dest):
    from .live import net
    r = net.request("GET", url, timeout=180, rate=2.0)
    dest.write_bytes(r.content); return dest
