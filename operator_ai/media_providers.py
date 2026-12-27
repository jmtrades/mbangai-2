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

class SpendBlocked(BlockedProvider):
    """The mandatory spend gate (ai_ledger) denied a paid media call. str(e) starts with 'AI spend blocked:' and says why."""
    def __init__(self, msg, code="held"):
        super().__init__(msg); self.code = code

XAI_EDIT_INPUT_MODEL = "grok-imagine-image:edit-input"   # pricing-table key for the per-input-image charge on edits

def xai_image(prompt, dest, aspect="1:1", image_bytes=None, image_mime="image/png", member=None):
    """One image from xAI (generate, or edit when image_bytes is given). Writes dest, returns {"path","model","usd"}. The key is read
    from env/secrets here only and never logged, returned or put in an error."""
    import base64, json, urllib.request, urllib.error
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
    from . import ai_ledger
    member = _xai_reserve(member)
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                 headers={"Authorization": "Bearer " + _secret("XAI_API_KEY"), "Content-Type": "application/json"})
    # Package 42: mandatory spend gate. Verified per-image pricing (and edit-input pricing for edits), an approval binding this
    # tenant/member/purpose/model, and room under every cap are required BEFORE the request; a denial says why, plainly.
    parts = [(XAI_EDIT_INPUT_MODEL, "image_input", 1)] if image_bytes else None
    try:
        with ai_ledger.charge("xai", model, "image", 1, purpose="image_edit" if image_bytes else "image", member=member, parts=parts,
                              meta={"kind": "edit" if image_bytes else "generate"}) as ch:
            ch.sent()
            try:
                with urllib.request.urlopen(req, timeout=180) as r: d = json.loads(r.read())
            except urllib.error.HTTPError as e:
                try: msg = json.loads(e.read()).get("error") or ""
                except Exception: msg = ""
                if e.code < 500:   # refused before render: not billed, give the slot back
                    ch.not_billed(f"HTTP {e.code}: refused before render"); _xai_release(member)
                else: ch.outcome_unknown(f"HTTP {e.code}: outcome unknown")
                raise RuntimeError(f"xAI image API returned {e.code} {str(msg)[:160]}") from None
            except urllib.error.URLError as e:
                if isinstance(getattr(e, "reason", None), (ConnectionRefusedError, __import__("socket").gaierror)):
                    ch.not_billed(f"connection never established ({type(e.reason).__name__})"); _xai_release(member)
                raise
            usd = ch.est_usd
            ch.settle(usd, {"images": 1, "edit_inputs": 1 if image_bytes else 0})
    except ai_ledger.LedgerHeld as e:
        _xai_release(member)
        raise SpendBlocked(ai_ledger.blocked_message(e), getattr(e, "code", "held")) from None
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

_XAI_VID_START = re.compile(r"^https://api\.x\.ai/v1/videos/generations$")

def guard_url(url):
    bare = re.sub(r"[?#].*", "", str(url or ""))
    if url and _XAI_VID_URL.match(bare) and xai_video_on():   # owner-enabled xAI video only
        if _XAI_VID_START.match(bare):
            # Package 42: starting a clip is the billed step. It must run inside an open ai_ledger.charge("xai", <model@res>,
            # "video_second", ...) block (verified pricing, bound approval, room under the caps). Polls stay free.
            from . import ai_ledger
            if not ai_ledger.in_charge("xai", "video_second"):
                raise SpendBlocked("AI spend blocked: this xAI video start is not reserved in the authoritative spend ledger "
                                   "(it must run inside ai_ledger.charge with verified pricing and a bound approval)", "not_reserved")
        return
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
API = "https://api.higgsfield.ai"
from . import higgsfield_registry as registry
ENDPOINTS = dict(registry.MODES)
TERMINAL = {"completed", "failed", "nsfw", "canceled"}
API_ASPECTS = {"image": ["1:1", "9:16", "16:9", "3:4", "4:3", "2:3", "3:2", "21:9"], "video": ["16:9", "9:16", "1:1"]}  # per the docs' enums

class NoKey(RuntimeError):
    pass

def _secret(name):
    v = _os.environ.get(name, "").strip()
    if v: return v
    try:
        from . import config
        if not config.secrets_file_allowed(): return ""   # J6: env only on the public host
        for line in config.SECRETS_FILE.read_text().splitlines():
            if line.strip().startswith(name + "="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    except Exception:
        pass
    return ""

def credentials():
    """KEY_ID:KEY_SECRET. Canonical OPERATOR_HIGGSFIELD_API_KEY (key id) + OPERATOR_HIGGSFIELD_API_SECRET first; legacy aliases
    HIGGSFIELD_API_KEY ("KEY_ID:KEY_SECRET") and HF_API_KEY_ID + HF_API_KEY_SECRET still work. Never logged."""
    i, s = _secret("OPERATOR_HIGGSFIELD_API_KEY"), _secret("OPERATOR_HIGGSFIELD_API_SECRET")
    if i and s: return f"{i}:{s}"
    if i and ":" in i and not s: return i   # the combined form pasted into the canonical name
    k = _secret("HIGGSFIELD_API_KEY")
    if k and ":" in k: return k
    if k and _secret("HIGGSFIELD_API_SECRET"):
        return f"{k}:{_secret('HIGGSFIELD_API_SECRET')}"
    i, s = _secret("HF_API_KEY_ID"), _secret("HF_API_KEY_SECRET")
    return f"{i}:{s}" if i and s else ""

def configured(): return bool(credentials())

def _hdr(extra=None):
    c = credentials()
    if not c: raise NoKey("Higgsfield isn't connected yet (HIGGSFIELD_API_KEY missing).")
    return {"Authorization": f"Key {c}", "Content-Type": "application/json", **(extra or {})}

def upstream_failure(payload):
    """Persist bounded diagnostic categories only. Free text can echo prompts and URLs."""
    if not isinstance(payload, dict):
        return "status=invalid"
    known = re.compile(r"\b(?:generation failed|temporar(?:y|ily)(?: unavailable)?|rate limit(?:ed)?|"
                       r"unsupported feature|invalid (?:argument|input|parameter)|validation|content policy|"
                       r"moderation|overloaded|busy|unavailable|timeout|timed out|capacity|failed|nsfw|"
                       r"canceled|rejected|quota|provider error|internal error|service unavailable|"
                       r"upstream error|model unavailable|too many requests|retry later)\b", re.I)
    result = []
    for key in ("status", "error", "message", "detail", "failure_reason", "code"):
        value = payload.get(key)
        if value is None:
            continue
        clean = re.sub(r"https?://\S+|(?:authorization|bearer|secret|token|api.key|password|\bkey\b).*", "", str(value)[:2048], flags=re.I|re.S)
        words = known.findall(clean.replace("_", " "))
        if key == "code" and re.fullmatch("[45][0-9]{2}", clean):
            words = [clean]
        result.append(f"{key}=" + (" ".join(words[:4]) or "unspecified"))
    return " ".join(result)[:400] or "status=unknown"


def failure_class(payload, http=None):
    summary = upstream_failure(payload).lower()
    if re.search("nsfw|moderation|content policy", summary):
        return "content"
    if "unsupported feature" in summary and http not in (401,403):
        return "transient"
    if re.search("validation|invalid|canceled|quota", summary) or http in (400, 401, 403, 422):
        return "input"
    if http == 429 or re.search("rate limit|busy|too many requests|overloaded|capacity|code=429", summary):
        return "busy"
    if http in (404, 423) or (http and 500 <= http < 600) or re.search(
            "unavailable|temporar|unsupported feature|internal error|provider error|upstream error|retry later|code=5..", summary):
        return "transient"
    if re.search("timed out|timeout", summary):
        return "timeout"
    return "unknown"


def report_failure(job, request, path, details, payload, http=None):
    import logging
    def ident(value):
        return value if re.fullmatch(r"[A-Za-z0-9_-]{1,180}", str(value or "")) else "-"
    why = upstream_failure(payload)
    logging.getLogger(__name__).warning(
        "creative upstream job=%s request=%s path=%s http=%s %s body=%s",
        ident(job), ident(request), path if path in registry.ENTRIES else "-", http or "-", why, details)
    return why


def diagnostic(body):
    return {**{k: body[k] for k in ("duration", "aspect_ratio", "sound", "multi_shots", "resolution", "quality") if k in body},
            "image_url": bool(body.get("image_url")), "last_image_url": bool(body.get("last_image_url")),
            "prompt_length": len(body.get("prompt") or ""), "keys": sorted(body)}


def body_for(kind, locked, prompt):
    import logging
    from urllib.parse import urlsplit
    if not isinstance(prompt, str):
        raise ValueError("Describe the scene before rendering.")
    if locked.get("_contract"):
        path = locked["_contract"]
        if path not in registry.ENTRIES or registry.ENTRIES[path]["kind"] != kind:
            raise SpendBlocked("This option is unavailable.", "no_approval")
        return path, registry.adapt(path,prompt,locked)
    aspect = locked.get("aspect_ratio")
    if kind == "image":
        if aspect not in API_ASPECTS[kind]:
            raise ValueError("Unsupported image aspect")
        path = ENDPOINTS[("image", locked.get("variant", "flare"))]
        fields = registry.ENTRIES[path]["fields"]
        if locked.get("quality") not in fields["quality"]["enum"] or locked.get("resolution") not in fields["resolution"]["enum"]:
            raise ValueError("Unsupported image settings.")
        body = {"prompt": prompt, "resolution": locked["resolution"], "aspect_ratio": aspect,
                "quality": locked["quality"], "enhance_prompt": False}
        if locked.get("image_urls"):
            body["image_urls"] = registry.adapt(path,prompt,locked)["image_urls"]
        return path, body
    if kind != "video":
        raise ValueError("Unsupported medium")
    mode = locked.get("mode", "std")
    image = "image_url" in locked or str(mode).endswith("_i2v")
    if image and not mode.endswith("_i2v"):
        mode += "_i2v"
    path = ENDPOINTS[("video", mode)]
    sound = locked.get("sound") or "on"
    if sound not in ("on", "off"):
        raise ValueError("Unsupported audio option")
    duration = max(3, min(15, int(locked.get("duration", 5))))
    body = {"prompt": prompt, "duration": duration, "sound": sound, "multi_shots": locked.get("multi_shots") is True}
    if image:
        for field in ("image_url", "last_image_url"):
            if field == "last_image_url" and not locked.get(field):
                continue
            url = str(locked.get(field) or "").strip()
            parsed = urlsplit(url)
            if parsed.scheme != "https" or not parsed.hostname or parsed.username is not None or re.search(r"\s", url):
                raise ValueError("A secure reference image is required.")
            body[field] = url
    elif aspect in API_ASPECTS["video"]:
        body["aspect_ratio"] = aspect
    else:
        raise ValueError("Unsupported video aspect")
    dropped = set(locked).difference(body)
    if dropped or duration != locked.get("duration"):
        logging.getLogger(__name__).info("Normalized %s duration=%d omitted=%s other=%d", path, duration,
            sorted(dropped & {"mode", "model", "profile", "multi_prompt", "last_image_url", "aspect_ratio"}), len(dropped))
    return path, body


def job_action(kind, locked):
    """Billing v2 action and quantity for one Higgsfield job: image x 1, or video_{1080p|4k} x seconds."""
    if kind == "image": return "image", 1
    return ("video_4k" if str(locked.get("mode")) == "4k" else "video_1080p"), int(locked.get("duration") or 5)


def submit(kind, locked, prompt, idem, member=None, credit=None, purpose=None, ledger_model=None):
    """Submit one Higgsfield job. Package 42: the job is a paid provider call, so it is reserved in the authoritative ledger
    first (verified per-job pricing for this exact endpoint, a bound approval, room under the caps) and fails closed otherwise.
    Billing v2 (B3): the member's worst-case credits are held first (credits.reserve_action, one hold per idempotency key) and the
    returned dict carries the hold; the caller settles it with finish_job() once the output passed, or releases it on failure."""
    from .live import net
    from . import ai_ledger, credits as _cr
    from . import usage as _um
    # The non-billable estimate route compares a blank prompt against the exact schema.
    # Paid orders always need a real scene, even when supplied directly by another module.
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("Describe the scene before rendering.")
    path, body = body_for(kind, locked, prompt)
    hdr = _hdr({"Idempotency-Key": idem})   # NoKey before anything is reserved or sent
    action, qty = job_action(kind, locked); hid = None
    model = ledger_model or ("higgsfield:" + path)
    if model != "higgsfield:" + path + ("#presenter" if purpose == "ugc" else ""):
        raise SpendBlocked("The render does not match its price.", "no_approval")
    binding = ai_ledger._BIND.get() or {}
    row = registry.ENTRIES.get(path)
    if not row:
        raise SpendBlocked("The requested render is unavailable.", "no_approval")
    if kind == "image" and not row["quote_required"]:
        from . import media_approval
        if media_approval.is_member_tenant(ai_ledger.current_binding()["tenant"]):
            expected = registry.approved_image_settings(row)
            if any(body.get(k) != v for k, v in expected.items()):
                raise SpendBlocked("Review the image settings and price before rendering.", "no_approval")
    if row["kind"]=="video" and body.get("duration",0)>row["max_units"]:
        raise SpendBlocked("Choose a shorter clip for this quality setting.", "no_approval")
    if binding.get("quoted_model"):
        quote = registry.quote(path, body.get("duration",1))
        if (binding["quoted_model"] != model or not binding.get("ad")
            or binding.get("quoted_credits") != quote["credits"]
            or binding.get("quoted_usd") != quote["usd"]
            or (kind == "video" and quote["units"] != body["duration"])):
            raise SpendBlocked("Review the price for this render.", "no_approval")
        credit=(quote["action"],quote["qty"])
    elif row["quote_required"] and not row.get("mode"):
        raise SpendBlocked("Review the price before rendering.", "no_approval")
    prepaid = binding.get("film") and binding.get("film") == binding.get("ad")
    if prepaid:
        pass  # Credit wallet already holds the entire film. USD is reserved below per actual provider call.
    elif credit:   # 26 Nov member renders: the approved member price (media_render x 1 = 60 credits), held first, settled only on a passing file
        action, qty = credit
        _um._check_limit("media_render", 1)
        hid = _cr.reserve_action(action, qty, job_id=idem, detail="professional render")
    elif _cr._v2():
        _um._check_limit("media_render", 1)
        hid = _cr.reserve_action(action, qty, job_id=idem, detail=f"Creative studio {kind} {locked.get('profile') or ''}".strip())
    else:
        _um.record("media_render", 1, f"Creative studio {kind}", enforce=True)
    try:
        with ai_ledger.charge("higgsfield", model, "job", 1, purpose=purpose or kind, member=member, meta={"idem": idem, "seconds": body.get("duration"), "sound":body.get("sound")}) as ch:
            ch.sent()
            try:
                r = net.request("POST", API + path, json=body, headers=hdr, timeout=60, attempts=1, idempotent=False, rate=1.0)
                d = r.json()
            except Exception as exc:
                status_code = getattr(exc, "status", None)
                report_failure((ai_ledger._BIND.get() or {}).get("ad"), None, path, diagnostic(body),
                               {"status":"failed", "message":str(exc)}, status_code)
                if status_code in (400, 401, 403, 404, 422, 423, 429):
                    ch.not_billed("Order declined")
                raise
            if not isinstance(d, dict) or not isinstance(d.get("request_id"), str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,180}", d["request_id"]):
                report_failure((ai_ledger._BIND.get() or {}).get("ad"), None, path, diagnostic(body), d, r.status_code)
                ch.outcome_unknown("no request id returned"); raise RuntimeError("Higgsfield did not return a request id")
            ch.settle(None, {"jobs": 1, "request_id": str(d.get("request_id"))[:80]})
    except ai_ledger.LedgerHeld as e:
        if hid: _cr.release(hid, "spend blocked")
        raise SpendBlocked(ai_ledger.blocked_message(e), getattr(e, "code", "held")) from None
    except BaseException:
        if hid: _cr.release(hid, "submit failed")
        raise
    if not prepaid and (credit or _cr._v2()): _um.record("media_render", 1, f"Creative studio {kind}", charge=False)
    est = ai_ledger.estimate_units("higgsfield:" + path, 1)
    try:
        from . import media_approval as _ma
        scaled = _ma.estimate(model, 1, seconds=body.get("duration"))
        est = scaled if scaled is not None else est
        if kind=="video" and body.get("sound")=="on" and row.get("mode") in ("std","std_i2v"):
            est=round(row["rate_usd"] * body["duration"],6)
    except Exception: pass
    return {**d, "_hold": hid, "_action": action, "_qty": qty, "_cost": est}


def finish_job(sub, ok, why=""):
    """Settle a submitted job's credit hold at the actual quantity (ok) or give it all back (failed, NSFW, cancelled, gate)."""
    hid = (sub or {}).get("_hold")
    if not hid: return 0
    from . import credits as _cr
    if ok: return _cr.settle(hid, sub.get("_qty", 1), provider_cost_usd=sub.get("_cost"), detail="Delivered creative")
    return _cr.release(hid, why or "failed")

def status(request_id):
    if not isinstance(request_id,str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,180}", request_id):
        raise ValueError("Invalid provider request identifier.")
    from .live import net
    reply = net.request("GET", f"{API}/requests/{request_id}/status", headers=_hdr(), timeout=30, rate=1.0).json()
    if not isinstance(reply, dict) or reply.get("request_id") != request_id:
        raise ValueError("Higgsfield did not confirm the submitted request.")
    return reply

def outputs(d, kind):
    """Only accept the requested medium. A video response can include image previews."""
    if not isinstance(d, dict): return []
    media = [d.get("video")] if kind == "video" else d.get("images")
    if not isinstance(media, list): return []
    return [item["url"].strip() for item in media if isinstance(item, dict)
            and isinstance(item.get("url"), str) and item["url"].strip()]

def output_url(d, kind=None):
    urls = outputs(d, kind) if kind else outputs(d, "video") or outputs(d, "image")
    return urls[0] if urls else None

def download(url, dest):
    from .live import net
    r = net.request("GET", url, timeout=180, rate=2.0)
    dest.write_bytes(r.content); return dest
