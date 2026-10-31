"""Higgsfield is the ONLY image/video generation provider this app may use.

Audit (29 Oct 2026, grow-v1): the app had no other image/video generation path. llm.py only calls xAI /chat/completions
(text). This module makes that permanent. Every outbound HTTP layer (live/net.request, llm.chat) calls guard_url / guard_model,
which refuse any known non-Higgsfield image/video generation endpoint or model (xAI grok-imagine / grok image, OpenAI
images/videos/DALL-E/Sora, Stability, Replicate, fal, Runway, Midjourney, Ideogram, Leonardo, Luma, Pika, Google Imagen/Veo).
Higgsfield itself is reached only through the box-side runner (MCP connector), see creatives.py."""
import re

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

def guard_url(url):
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
