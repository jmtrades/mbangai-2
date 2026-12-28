"""In-app Higgsfield generation jobs: every press of "Generate image ad" / "Generate video ad" starts a NEW job.

Flow (background thread, one job per press, fresh Idempotency-Key per attempt, never a cached file):
  queued -> generating (submit to Higgsfield public API at the locked max settings, poll status with 2s->10s backoff)
  -> checking (download + creative_gate) -> done | failed.  A failed gate retries up to max_retries with the retry ladder,
  then fails honestly; nothing below the gate is ever shown.  No key -> status "needs_key" with a friendly message.
Safety: one running job per kind, a daily cap (HIGGSFIELD_DAILY_MAX, default 12), scrubbed prompts with the SAFE suffix."""
import contextvars, json, logging, re
from . import member_context   # P9 #13: the one member-context contract
import os
import random
import threading
import time
import uuid
from pathlib import Path

from . import creatives as C
from . import media_providers as M

JOBS = C.ROOT / "live_jobs.json"
_LOCK = threading.Lock()
_SLEEP = time.sleep                     # tests swap this out
TIMEOUT = {"image": 600, "video": 1500}
VIDEO_HOLD = "Video studio couldn't finish this render right now — nothing was charged. Try again in a moment."
FRIENDLY = {
    "needs_key": "Ad generation isn't switched on for this workspace yet. Your brief is saved, so press the button again once it is.",
    "failed": "This one didn't come out at ad quality, so we didn't keep it. Nothing low-quality was saved. Press the button to try a fresh one.",
    "busy": "One is already being made. It will show here when it's ready.",
    "no_credits": "The professional renderer isn't available right now, so nothing was rendered and nothing was charged. The script and brief are saved: press Generate another later.",
    "cap": "Today's generation limit is reached. Try again tomorrow.",
}
def _owner_alert(key, text):
    """LB-13: provider names and env keys go to the owner's ops alert, never to the member's card."""
    try:
        from . import ops_alerts
        ops_alerts.alert(key, text)
    except Exception: pass

class NeedBrief(ValueError): pass
NEED_BRIEF = "Tell me what this ad is for (your offer and who it's for), or build it from one of your own ad copies."

def _brief_from_copy(cp, kind):
    """A brief built only from the member's own ad copy. Empty when there's nothing of theirs to go on."""
    if not isinstance(cp, dict): return ""
    from .ad_direction import copy_line
    # Duration and orientation come from the actual render settings. Do not
    # put incompatible instructions or an unrelated default scene in the brief.
    fields = (("offer", "Offer"), ("headline", "Headline"), ("hook", "Opening"),
              ("primary", "Message"), ("audience", "Audience"), ("mechanism", "Method"))
    parts, seen = [], set()
    for key, label in fields:
        if key == "audience" and not parts:
            return ""  # A market alone is insufficient for a job.
        value = cp.get("primary") or cp.get("primary_text") if key == "primary" else cp.get(key)
        text = copy_line(value, 250 if key == "primary" else 96)
        if text and text.casefold() not in seen:
            parts.append(f"{label}: {text}")
            seen.add(text.casefold())
    return ("Ad image. " if kind == "image" else "Video ad. ") + " | ".join(parts)


DEFAULT = {   # kept for the owner's own demo tooling only; never used as a member's brief
    "image": ["Scroll-stopping ad image for an online coaching programme: a calm, confident home office at golden hour, laptop showing a simple growth chart, bold headline space at top, premium editorial photography, high contrast.",
              "Bold typographic ad image: 'Build a coaching business that books its own calls' in clean modern type on a rich gradient background with subtle geometric shapes, premium and minimal.",
              "Ad image for a free training webinar: a bright, modern desk set-up with notebook and coffee, warm light, clear empty space for a headline, magazine-quality photo."],
    "video": ["Five-second vertical ad: slow cinematic push-in on a sunlit modern home office, laptop screen glowing with a rising chart, warm golden light, premium commercial look.",
              "Five-second ad: smooth tracking shot across a tidy creative workspace at sunrise, notebook pages turning in a light breeze, calm and aspirational, high-end commercial film.",
              "Five-second ad: abstract premium motion graphics feel, light streaks forming an upward arrow over a deep blue background, clean and modern."],
}

def _load(): return C._load(JOBS, {})
_VIEW = {"k": None, "d": {}}; _VIEW_LOCK = threading.Lock()
def _view():
    """READ-ONLY parsed jobs, re-parsed only when the file changes. Every in-flight chat's watcher polls its job every 6s: parsing the
    whole box-wide file each time (1.6MB after a 500-member burst) pinned the CPU and slowed every other reply. Never mutate the result."""
    try: st = JOBS.stat(); k = (st.st_mtime_ns, st.st_size, st.st_ino)
    except OSError: return {}
    with _VIEW_LOCK:
        if _VIEW["k"] != k: _VIEW.update(k=k, d=C._load(JOBS, {}))
        return _VIEW["d"]
def _save(d):
    C.ROOT.mkdir(parents=True, exist_ok=True)
    tmp = JOBS.with_suffix(".tmp"); tmp.write_text(json.dumps(d, indent=1)); os.replace(tmp, JOBS)
def _set(jid, **kw):
    with _LOCK:
        d = _load(); j = d.get(jid, {}); j.update(kw, updated=time.time()); d[jid] = j; _save(d); return j

def _platform_owner_view():
    """Provenance (provider, model, request id, cost) is for the platform owner only. A member workspace never receives it."""
    try:
        from . import tenancy
        if tenancy.is_client():
            return False
        t = tenancy.current()
        if t and t.get("kind") not in (None, "owner"):
            return False
    except Exception:
        return False
    return True


def public(j):
    """What the UI sees: no prompt internals beyond the brief, never credentials."""
    keep = ("id", "kind", "aspect", "status", "stage", "progress", "message", "file", "created", "updated", "attempts_made", "brief", "settings",
            "source", "reason", "spec", "layout", "need_credits", "fail", "renderer", "charged", "duplicate_of", "secs", "slides", "label", "ai_generated", "script",
            "queue_position", "wait_label", "for_client", "preview", "direction",
            "ad_style", "style_label", "length_notice", "seconds", "captions", "hook", "cta", "custom_style")
    out = {k: j.get(k) for k in keep if k in j}
    if not out.get("queue_position"): out.pop("queue_position", None)
    if not out.get("wait_label"): out.pop("wait_label", None)
    if isinstance(j.get("choice"), dict):
        out["choice"] = {"buy_url": j["choice"].get("buy_url"), "preview": True, "label": "Video Ad"}
    if j.get("placement"):
        out["aspect"] = j["placement"]
    if j.get("file"): out["url"] = f"/api/assistant/creatives/{j['file']}"
    if j.get("poster_file") and j.get("poster_file") == f"{j.get('id')}.jpg" and j.get("status") == "done":
        out["poster"] = f"/api/assistant/creatives/{j['poster_file']}"
    if isinstance(out.get("settings"), dict):
        settings = {k: v for k, v in out["settings"].items() if k != "model"}
        out["settings"] = settings
    if str(out.get("source") or "") in ("xai", "xai_video", "higgsfield"):
        out["source"] = "ai"
    if isinstance(j.get("fail"), dict): out["error"] = {"type": j["fail"].get("type"), "text": j["fail"].get("text")}   # fix 13 Nov: why it failed, plainly
    if j.get("project_id"): out["project_id"] = j["project_id"]
    if j.get("settled_credits") is not None: out["settled_credits"] = j["settled_credits"]
    if j.get("credit_estimate") is not None: out["credit_estimate"] = j["credit_estimate"]
    if j.get("variants"): out["variants"] = [{**v, "url": f"/api/assistant/creatives/{v['file']}"} for v in j["variants"] if v.get("file")]
    if isinstance(j.get("copy"), dict): out["copy"] = {k: j["copy"].get(k) for k in ("headline", "sub", "cta", "offer", "bullets", "hook_lines", "vo")}
    from .provider_scrub import creative_text
    def clean(value):
        if isinstance(value,dict):
            return {k:clean(v) for k,v in value.items() if k not in ("model","variant","request_id","upstream_fail")}
        if isinstance(value,list):
            return [clean(v) for v in value]
        return creative_text(value)
    for key in ("brief","stage","message","error","hook","cta","script","spec","label","style_label","custom_style",
                "copy","direction","fail","settings","renderer","reason"):
        if key in out:
            out[key]=clean(out[key])
    return out

def get(jid):
    v = _view(); j = v.get(jid)
    if not j:   # master prompt I-4: an old "hf…" job is shown to members as "ad-…"; both ids resolve
        from . import whitelabel as _wl
        j = v.get(_wl.legacy_id(jid))
    return public(j) if j else None

def _tenant_id():
    """The member workspace a job was made in (None for the owner's own workspace)."""
    try:
        from . import tenancy
        return tenancy.current()["id"] if tenancy.is_client() else None
    except Exception: return None

def owned_by_current(name_or_jid):
    """A member may read only the jobs/files made in their own workspace (the owner's renders stay owner-only)."""
    m = re.match(r"(hf\d+|ad-\d+)", str(name_or_jid or ""))
    if not m: return False
    from . import whitelabel as _wl
    cur = _load(); j = cur.get(m.group(1)) or cur.get(_wl.legacy_id(m.group(1))); tid = _tenant_id()
    if j and (j.get("shots") or j.get("reason") == "attached_media") and str(name_or_jid) != m.group(1):
        if j.get("status") != "done" or (name_or_jid not in (j.get("file"), j.get("poster_file")) and
                name_or_jid not in [v.get("file") for v in j.get("variants", [])]):
            return False
    return bool(j and tid and j.get("tenant") == tid)
def recent(limit=10, own_workspace_only=False):
    """own_workspace_only: leave out the renders made in member workspaces (the store is one file for the whole box)."""
    js = [j for j in _view().values() if not (own_workspace_only and j.get("tenant"))]
    return [public(j) for j in sorted(js, key=lambda j: -j.get("created", 0))[:limit]]

def made_in_a_member_workspace(name_or_jid):
    """True when this job or file belongs to a member workspace. Unknown names are False (the caller's own lookup then says not found)."""
    m = re.match(r"(hf\d+|ad-\d+)", str(name_or_jid or ""))
    if not m: return False
    from . import whitelabel as _wl
    cur = _load(); j = cur.get(m.group(1)) or cur.get(_wl.legacy_id(m.group(1)))
    return bool(j and j.get("tenant"))

NOT_OFFERED = {
    "mixed": "A mixed pack isn't one render. Ask for the image, the video and the carousel separately and each comes back as its own file.",
}
# Launch v3 L-W1: UGC is made from the member's OWN footage (footage_ads: hook-first cuts, captions from their own words, 9:16/4:5/1:1).
# Nothing renders from this answer and nothing is charged; the chat shows the credit cost before any render. No AI person is generated.
UGC = ("UGC ads are made from your own footage. Open Chat, use Attach a file to upload a clip of you talking to camera (MP4 or MOV with sound, "
       "up to 1 GB; the first 15 minutes are used), then ask for UGC ads. You'll see the credit cost before anything is made: hook-first "
       "15, 30 and 60 second cuts in 9:16, 4:5 and 1:1, with captions from your own words. We never generate a real person or put words in "
       "a real person's mouth; a clearly labelled AI presenter isn't available yet. Nothing was charged.")
UGC_PRESENTER = (" Or pick \"AI presenter\" in Your ads: an AI-generated person (never a real one) says one short line of your own script in a 5 second "
                 "9:16 clip, labelled as AI. It counts as one professional render.")

def ugc_answer():
    from . import footage_ads as FA
    if not FA.renders_enabled():
        return {"status": "use_footage", "kind": "ugc", "charged": 0, "where": "#/agent",
                "message": "UGC ads from your own footage aren't available in this workspace. Nothing was charged."}
    return {"status": "use_footage", "kind": "ugc", "charged": 0, "message": _ugc_text(), "where": "#/agent", "limits": FA.LIMITS,
            "credits_per_ad": FA_price(), "presenter": _presenter_on()}

def _presenter_on():
    """26 Nov: the AI presenter is offered in a member workspace once the member media approval is active and the renderer is configured."""
    try:
        from . import media_approval as MA
        return bool(_tenant_id()) and MA.active() and M.configured()
    except Exception: return False

def _ugc_text():
    if not _presenter_on(): return UGC
    return UGC.replace("; a clearly labelled AI presenter isn't available yet. Nothing was charged.", ".") + UGC_PRESENTER + " Nothing was charged."

def FA_price():
    try:
        from . import price_book
        return price_book.action_credits("footage_ad")
    except Exception: return None

def not_offered(kind):
    """Fix 13 Nov v2 (I-4): a format we can't make gets a plain reason and is never charged (no render is started)."""
    k = str(kind or "").lower()
    if k == "ugc": return ugc_answer()
    return {"status": "not_offered", "kind": k, "charged": 0, "offered": ["image", "video", "carousel"],
            "message": NOT_OFFERED.get(k, f"'{k}' isn't a format I can make. I can make an image (1:1, 4:5, 9:16), a video (9:16, 1:1, 4:5, 16:9) or a carousel.")}

INHOUSE_WHY = {"xai": "this one is an AI image", "no_credits": "the professional renderer isn't available", "cap": "today's render limit is reached", "needs_key": "the professional renderer isn't switched on",
               "failed": "the professional render didn't pass the quality check", "timeout": "the professional render took too long", "inhouse": "this one is designed in-house",
               "xai_cap": "today's AI image limit is reached", "xai_failed": "the AI image didn't come through",
               "xai_video_cap": "today's AI video limit is reached", "xai_video_failed": "the AI video didn't come through",
               # 26 Nov member professional renders (media_approval.json): plain reasons, no vendor names
               "member_cap": "you've used today's professional renders for this workspace (they reset at 00:00 UTC)",
               "global_cap": "today's professional renders across the platform are all used (they reset at 00:00 UTC)",
               "approval_off": "professional renders aren't switched on", "spend_blocked": "today's professional render budget is used",
               "attempts": "the professional render didn't pass the quality check", "busy": "one is already being made",
               "over_daily_usd": "today's professional render budget is used",
               "preview": "you chose a motion preview"}
INHOUSE_SETTINGS = {"renderer": "in-house designer", "quality": "designed layout"}   # never a 'pro'/'4K' label on in-house output
_LOG = logging.getLogger("operator_ai.creative_jobs")
_LOG_SECRET = re.compile(
    r"(?i)\b(?:authorization|api[_ -]?key|api[_ -]?secret|bearer|token)\b\s*[:=]?\s*\S+"
    r"|\bKey\s+\S+"
    r"|\b[A-Za-z0-9_\-]{6,}:[A-Za-z0-9_\-]{6,}\b")
# Several renders at once across workspaces (images 4–6, videos 3–4). One workspace still cannot spam a second
# non-batch job of the same kind (the busy check in start). An ad set queues and waits for a free slot.
def _slot_n(kind):
    raw = os.environ.get("CREATIVE_IMAGE_SLOTS" if kind == "image" else "CREATIVE_VIDEO_SLOTS", "")
    try: n = int(raw) if str(raw).strip() else (5 if kind == "image" else 4)
    except ValueError: n = 5 if kind == "image" else 4
    lo, hi = (4, 6) if kind == "image" else (3, 4)
    return max(lo, min(hi, n))

_SLOT = {"image": threading.BoundedSemaphore(_slot_n("image")), "video": threading.BoundedSemaphore(_slot_n("video"))}
_WAIT = {"image": [], "video": []}
_WAIT_LOCK = threading.Lock()
MEMBER_BLOCKED = "This one couldn't be made just now. Nothing was charged. Try again in a little while."

def _queue_wait(slot, jid):
    with _WAIT_LOCK:
        if jid not in _WAIT[slot]: _WAIT[slot].append(jid)
        pos = _WAIT[slot].index(jid) + 1
    lo = max(1, pos - 1) if slot == "image" else pos
    hi = pos if slot == "image" else pos + 1
    label = f"~{lo}–{hi} min" if hi > lo else f"~{lo} min"
    msg = f"Position {pos} in queue ({label})"
    _set(jid, queue_position=pos, wait_label=label, stage=msg, message=msg)
    return pos

def _queue_go(slot, jid):
    with _WAIT_LOCK:
        if jid in _WAIT[slot]: _WAIT[slot].remove(jid)
    _set(jid, queue_position=0)

def studio_video_route():
    """'studio' when a paid member can spend a Studio Video Ad, 'choice' when both balances are empty, else None
    (owner workspace, unpaid workspace, or the studio key isn't configured: the caller keeps its own path)."""
    tid = _tenant_id()
    if not tid or not M.configured(): return None
    try:
        from . import studio_video as SV
        if not SV.is_paid(tid): return None
        from . import media_credits as MC
        if MC.gate(MC.video_credits(15)):
            return "choice"
        return "studio"
    except Exception:
        return None

def _studio_opts(studio):
    from . import video_long as VL
    s = str(studio or "standard").strip().lower()
    asked = VL.parse_seconds(s)
    if asked and asked > 15:
        return {"duration": asked, "mode": "std", "label": f"{asked}-second Video Ad"}
    if s in ("extended", "long", "15"): return {"duration": 15, "mode": "pro", "label": "Extended Video Ad"}
    if s in ("cinema", "cinematic", "10"): return {"duration": 10, "mode": "pro", "label": "Cinema Video Ad"}
    return {"duration": 5, "mode": "std", "label": "Video Ad"}

def _video_buy(tid):
    try:
        from . import whop_billing
        return (whop_billing.video_offer(tid) or {}).get("checkout_url")
    except Exception:
        return None

def _release_studio(jid):
    j = _load().get(jid) or {}
    draw, tid = j.get("studio_draw"), j.get("tenant")
    if not draw or not tid or j.get("studio_kept"): return
    try:
        from . import studio_video as SV
        SV.refund(tid, draw)
    except Exception:
        return
    _set(jid, studio_draw=None)

def _inhouse_settings(aspect=None):
    return {**INHOUSE_SETTINGS, **({"aspect_ratio": aspect} if aspect else {})}

def _cap1(t): return t[:1].upper() + t[1:]

def _ledger_reason(code):
    """ai_ledger / media_approval denial code -> the in-house reason shown to the member."""
    return {"over_member_daily": "member_cap", "over_global_daily": "global_cap", "over_attempts": "attempts",
            "over_daily_usd": "global_cap"}.get(str(code or ""), "spend_blocked")

def _scrub_log_text(err):
    """One short line for the app log. Never an API key, secret, bearer token, or `key:secret` pair."""
    s = re.sub(r"\s+", " ", str(err or "")).strip()[:300]
    s = _LOG_SECRET.sub("(redacted)", s)
    return s or "-"

def _fallback_log(jid, kind, reason, err=None):
    """One line on the app logger (Render captures WARNING) whenever a creative job falls back to in-house or skips Higgsfield."""
    _LOG.warning("creative fallback job_id=%s kind=%s reason=%s error=%s",
                 str(jid or "-")[:80], str(kind or "-")[:40], _scrub_log_text(reason), _scrub_log_text(err))

def _release_failed_slot(jid, why):
    """A failed video render must not keep today's member slot. Released reservations do not count. Committed ones are left alone."""
    try:
        from . import ai_ledger as L
        with L._locked():
            rows = list(L._state().items())
        for rid, r in rows:
            if str(r.get("ad") or "") != str(jid):
                continue
            if r.get("state") in ("reserved", "open", "unknown"):
                try: L.release(rid, why)
                except Exception: pass
    except Exception:
        return


def _video_stop(jid, kind, j, why, err=None):
    """Video failures stay honest. No kinetic-text stand-in unless the member asked for the free preview."""
    if kind != "video" or (j or {}).get("preview") or (j or {}).get("source") == "inhouse":
        return False
    _release_failed_slot(jid, str(why))
    _release_studio(jid)
    _fallback_log(jid, kind, why, err)
    reason = (_load().get(jid) or {}).get("failure_kind")
    if why in ("member_cap", "global_cap"):
        reason = "cap"
    message = {"busy": "The video studio is busy. Try again in a few minutes.",
               "content": "This scene was declined. Change the description or reference and try again.",
               "timeout": "The video timed out. Try a shorter clip or a simpler scene.",
               "cap": "Today's render limit has been reached. Try again after midnight UTC.",
               "input": "Check your scene description and reference image before trying again.",
               "transient": "The video studio is temporarily unavailable. Try again shortly."}.get(reason)
    _set(jid, status="failed", stage="Not charged", progress=100, fallback=False, charged=0,
         message=message + " Nothing was charged." if message else VIDEO_HOLD, error=str(why)[:80])
    return True


UNDELIVERED = "This one couldn't be put in your chat, so it wasn't kept. Nothing was charged for it."

def undeliverable(jid):
    """The card for this render could not be saved where the member sees it (the chat and the Library read the same saved card).
    It is never charged: a render that hasn't started stops here; one already running is dropped and its hold given back when it
    finishes (_run_hf / _run_inhouse)."""
    j = _load().get(jid)
    if not j: return False
    if j.get("status") == "queued" and (j.get("source") == "inhouse" or j.get("awaiting_card")):   # deferred to the caller's queue: it simply never runs
        _set(jid, undeliverable=True, status="failed", stage="Not charged", progress=100, charged=0, fallback=False, message=UNDELIVERED)
    else:
        _set(jid, undeliverable=True)
    return True

def _drop_undelivered(jid, kind):
    _release_failed_slot(jid, "undeliverable")
    _release_studio(jid)
    _fallback_log(jid, kind, "undeliverable", None)
    _set(jid, status="failed", stage="Not charged", progress=100, charged=0, fallback=False, message=UNDELIVERED, error="undeliverable")


def _stop_rejected_image(jid):
    """An input rejection or a cancellation never authorises another purchase."""
    job = _load().get(jid) or {}
    category = job.get("failure_kind")
    if category not in ("content", "input", "canceled"):
        return False
    _release_studio(jid)
    why = {"content": "This image was declined. Try a different scene or reference.",
           "input": "Check the description and image format, then try again.",
           "canceled": "The image order was canceled."}[category]
    _set(jid, status="failed", progress=100, stage="Not charged", fallback=False, charged=0,
         message=why + " Nothing was charged.")
    return True


def _give_up(jid, kind, reason, err=None):
    if kind == "image" and _stop_rejected_image(jid):
        return
    if kind == "image" and "direction" in (_load().get(jid) or {}):
        _release_failed_slot(jid, str(reason))
        _fallback_log(jid, kind, reason, err)
        _set(jid, status="failed", progress=100, stage="Stopped", fallback=False, charged=0,
             message="Image generation failed. No substitute design was made.")
        return
    if kind == "video":
        j = _load().get(jid) or {}
        if not j.get("allow_motion_fallback") and _video_stop(jid, kind, j, reason, err): return
    _release_studio(jid)   # a studio credit is only spent when a studio file is delivered
    _fallback_log(jid, kind, reason, err)
    return run_inhouse(jid, reason)

# ---------------------------------------------------------------- 26 Nov: AI UGC presenter ads (member workspaces)
# A short vertical clip of a clearly AI-generated, fictional presenter saying one line of the member's script, rendered with native
# speech. Only AI-generated, non-real people: never a real, named or famous person, never "in the style of" anyone. Using the member's
# own face is not offered here (it would need their recorded likeness consent and a reference photo). The member records consent to
# the AI-presenter terms once per workspace (exact text below) before the first render. Scripts can't carry testimonials, results,
# income or guarantee claims. The clip is labelled AI-generated wherever it's shown.
PRESENTER_CONSENT = ("I understand this presenter is an AI-generated person, not a real one, and that my ad must say so. "
                     "The words are my own claims about my offer, with no testimonials, results or income claims.")
PRESENTER_LABEL = "AI-generated presenter"
LIMIT_TEXT = "today's limit is reached"
PRESENTER_MAX_CHARS = 140
PRESENTER_MAX_WORDS = 16   # about 5 seconds of natural speech
PRESENTER_LOOKS = {
    "friendly": "a friendly person in their thirties with a warm smile, casual knit sweater, bright home kitchen behind",
    "professional": "a confident person in their forties in a smart blazer, modern office with soft daylight behind",
    "energetic": "an upbeat person in their twenties in a simple t-shirt, sunny living room behind",
}
_PRESENTER_CLAIMS = re.compile(
    r"testimonial|review|5[- ]star|\bclients? (?:of mine )?(?:say|said)|changed my life|before (?:and|&) after|\bresults?\b|guarantee|"
    r"\bearn(?:ed|s|ing)?\b|\bincome\b|\bprofit|\brevenue\b|\bmillion|\b\d+\s*k\b|[$£€]\s?\d|\d+\s?(?:dollars|pounds|euros)|"
    r"per (?:month|week|day)|a (?:month|week|day)\b|\bmade me\b|\bi made\b|\bquit my job|\bget rich|\bpassive", re.I)
SAFE_PRESENTER = (" The presenter is a fictional, AI-generated person who does not resemble any real or famous person. No on-screen text, "
                  "no logos, no other people, no captions. Natural, unscripted-feeling delivery, handheld selfie framing.")

def _consent_path(): return C.ROOT / "presenter_consent.json"

def presenter_consent(tenant=None):
    try: return json.loads(_consent_path().read_text()).get(str(tenant or _tenant_id() or "owner"))
    except Exception: return None

def record_presenter_consent(text, user="-", tenant=None):
    if str(text or "").strip() != PRESENTER_CONSENT: raise ValueError("Tick the presenter terms exactly as shown to continue.")
    t = str(tenant or _tenant_id() or "owner")
    with _LOCK:
        try: d = json.loads(_consent_path().read_text())
        except Exception: d = {}
        d[t] = {"at": time.time(), "by": str(user), "text": PRESENTER_CONSENT}
        C.ROOT.mkdir(parents=True, exist_ok=True); _consent_path().write_text(json.dumps(d))
    try:
        from . import db as _db; _db.audit("creatives", "presenter_consent", f"tenant:{t}", str(user))
    except Exception: pass
    return d[t]

def check_presenter_script(line):
    """-> (ok, reason). One spoken line, the member's own claim: no real or named people, no lookalikes, no testimonials, results,
    income or guarantee claims."""
    from . import higgsfield as H
    t = re.sub(r"\s+", " ", str(line or "")).strip()
    if not t: return False, "Write the line the presenter should say (one or two short sentences)."
    if len(t) > PRESENTER_MAX_CHARS or len(t.split()) > PRESENTER_MAX_WORDS:
        return False, f"Keep it to about {PRESENTER_MAX_WORDS} words, which is what fits in a 5-second clip."
    if H._DENY.search(t) or C._BANNED.search(t): return False, "The presenter can't name or speak as a real person."
    if H._STYLE_OF.search(t): return False, "The presenter can't copy a real person's look, voice or style."
    names = [m.group(0) for m in H._PERSON.finditer(t) if m.group(0).split()[0] not in H._SAFE_CAPS]
    if names: return False, "Remove personal names from the script and try again."
    if _PRESENTER_CLAIMS.search(t): return False, "The script can't include testimonials, results, income or guarantee claims. Say what the offer is and who it's for."
    return True, ""

def presenter_prompt(line, look="friendly"):
    who = PRESENTER_LOOKS.get(str(look or "").lower(), PRESENTER_LOOKS["friendly"])
    clean = str(line).replace('"', "'").strip()
    return (f"Vertical UGC-style ad clip. {who[:1].upper() + who[1:]}, speaking directly to the camera in a natural, conversational tone. "
            f"They say clearly, in English: \"{clean}\". Lip movements match the words." + SAFE_PRESENTER)

def _studio_card(jid, user):
    """Give a direct studio order the same durable destination as a chat order, before spending."""
    from . import agent, threads
    job=_load()[jid]
    if job.get("tenant")!=_tenant_id() or user!=job["user"]:
        return False
    try:
        threads.init()
        title={"image":"Image ad","video":"Video ad","presenter":"Presenter ad"}[job["kind"]]
        tid=threads.create({"username":user},title,source=agent.SOURCE)
        if job.get("for_client"):
            agent._for_store(tid,job["for_client"])
            if agent._for_read(tid)!=job["for_client"]:
                raise LookupError
        card={"t":"card","kind":"creative","job":public(job),"spec":title,"at":0,"ts":0}
        mid=threads.add_message(tid,"assistant",title,meta={"events":[card]})
        if not mid or not agent.saved_creative(mid, jid, user):
            raise LookupError
        _set(jid,card_mid=mid,card_at=0,awaiting_card=False)
        return True
    except Exception as exc:
        _LOG.warning("Studio card unavailable job=%s category=%s",jid,type(exc).__name__)
        _set(jid,status="failed",charged=0,undeliverable=True,stage="Not charged",message=UNDELIVERED)
        return False


def start_presenter(line, look="friendly", user="-", sync=False, turn=None, studio_card=False, confirmed_credits=None, chat_card=False, seconds=None):
    """Queue one AI presenter clip for a member workspace. Fails closed with a plain answer (never charged) when consent is missing,
    the script breaks a rule, professional renders aren't on, or a cap is reached. There is no in-house stand-in for a presenter."""
    from . import media_approval as MA
    tid = _tenant_id()
    ok, why = check_presenter_script(line)
    base = {"status": "refused", "kind": "presenter", "charged": 0}
    if not ok: return {**base, "message": why + " Nothing was charged."}
    if tid and not presenter_consent(tid):
        return {**base, "status": "needs_consent", "consent_text": PRESENTER_CONSENT,
                "message": "Before the first AI presenter ad, confirm the presenter terms once. Nothing was charged."}
    if not M.configured() or not MA.active():
        return {**base, "status": "not_available", "message": "AI presenter ads aren't switched on for this workspace yet. Nothing was charged."}
    can, code = MA.can_start(tid) if tid else (True, None)
    if not can:
        return {**base, "status": "cap", "message": f"{_cap1(INHOUSE_WHY.get(code, LIMIT_TEXT))}. Nothing was charged."}
    jid = f"ad-{int(time.time()*1000)}{random.randint(100, 999)}"
    prm = MA.params("ugc") or {"mode": "std", "duration": 5, "sound": "on"}
    from . import video_long as VL
    want_secs = VL.clamp(seconds if seconds is not None else prm.get("duration") or 5)
    j = {"id": jid, "for_client": member_context.FOR_CLIENT.get(), "kind": "presenter", "aspect": "9:16", "brief": presenter_prompt(line, look), "script": str(line).strip()[:PRESENTER_MAX_CHARS],
         "look": look if look in PRESENTER_LOOKS else "friendly", "user": user, "created": time.time(), "updated": time.time(), "fallback": False,
         "status": "queued", "stage": "Queued", "message": "Making your AI presenter clip…", "progress": 5, "attempts_made": 0,
         "tenant": tid, "route": "member_pro" if tid else "owner", "source": "pro", "label": PRESENTER_LABEL, "ai_generated": True,
         "requested_seconds": want_secs, "studio_duration": min(want_secs, VL.SEGMENT_SECONDS),
         "settings": {"profile": "1080p", "duration": min(want_secs, VL.SEGMENT_SECONDS), "voice": "AI speech", "aspect_ratio": "9:16"},
         **({"long_form": VL.plan(want_secs)} if want_secs > VL.SEGMENT_SECONDS else {}),
         **({"turn_mid": turn.get("mid"), "turn_credits": float(turn.get("credits") or 0)} if isinstance(turn, dict) and turn.get("mid") else {})}
    if j.get("long_form"):
        try:
            amount = _prepare_film(j)
        except ValueError as exc:
            return {**base,"message":str(exc)+" Nothing was charged."}
        if tid and confirmed_credits != amount:
            return {"status":"needs_confirmation","kind":"presenter","charged":0,"credit_estimate":amount,
                    "message":f"Confirm {amount:g} credits in Your ads before rendering."}
    with _LOCK:
        d = _load()
        if any(x.get("kind") == "presenter" and x.get("tenant") == tid and x.get("status") in ("queued", "generating", "checking")
               and time.time() - x.get("updated", 0) < TIMEOUT["video"] * 3 for x in d.values()):
            return {**base, "status": "busy", "message": FRIENDLY["busy"]}
        if tid:
            try:
                from . import media_credits as MC
                need = MC.video_credits(want_secs)
                blocked = MC.gate(need)
                if blocked:
                    return {**base, **blocked}
                j["credit_estimate"] = need
            except Exception:
                return {**base, "status": "failed", "message": "Could not check your Video Ads. Please try again. Nothing was charged."}
        if studio_card or chat_card:
            j["awaiting_card"]=True
        d[jid] = j; _save(d)
    if chat_card or (studio_card and not _studio_card(jid,user)):
        return get(jid)
    if sync: run(jid)
    else: _ctx = contextvars.copy_context(); threading.Thread(target=lambda: _ctx.run(run, jid), daemon=True, name=f"presenter-{jid}").start()
    return get(jid)


def _reference_source(jid, user, tenant, client, *, allow_video=False):
    """An expiring capability may name only an owned, previously delivered output."""
    if not isinstance(jid, str) or not re.fullmatch(r"ad-\d+", jid):
        raise NeedBrief("Choose a finished creative from this workspace.")
    row = _view().get(jid, {})
    allowed = {"image": (".png", ".jpg", ".jpeg", ".webp")}
    if allow_video:
        allowed["video"] = (".mp4",)
    if (not user or row.get("user") != user or row.get("tenant") != tenant
            or (row.get("for_client") or None) != (client or None) or row.get("kind") not in allowed
            or row.get("status") != "done" or row.get("undeliverable") or row.get("preview")
            or row.get("source") in ("inhouse", "xai", "xai_video") or not row.get("file")):
        raise NeedBrief("Choose a finished creative from this workspace.")
    path = C.path(row["file"])
    if (not path or path.parent != C.FILES or path.is_symlink() or path.suffix.lower() not in allowed[row["kind"]]):
        raise NeedBrief("The original file is unavailable. Choose another creative.")
    return path


def can_reference(jid, user, client):
    try:
        _reference_source(jid, user, _tenant_id(), client, allow_video=True)
        return True
    except (NeedBrief, OSError):
        return False


def _library_inputs(job, references, duration):
    """Build the exact neutral request before quoting it. Tokens are usable only while the job is active."""
    from . import higgsfield_registry as registry
    base=os.environ.get("OPERATOR_PUBLIC_URL","").rstrip("/")
    if not base.startswith("https://"):
        raise NeedBrief("The secure image service is unavailable. No credits were used.")
    if not isinstance(references, list) or not 1 <= len(references) <= 3:
        raise NeedBrief("Choose up to two images or three videos.")
    handles = {}
    kinds = set()
    for id_ in references:
        path = _reference_source(id_, job["user"], job["tenant"], job.get("for_client"), allow_video=True)
        kinds.add("video" if path.suffix.lower() == ".mp4" else "image")
        handles[uuid.uuid4().hex] = id_
    if len(kinds) != 1 or len(set(references)) != len(references):
        raise NeedBrief("Select different files of the same type.")
    urls = [base + "/creative-frame/" + k for k in handles]
    video = "video" in kinds
    kind = job["kind"]
    if video:
        if kind != "video" or duration not in (5, 10):
            raise NeedBrief("Use video references for a 5 or 10 second video.")
        mode, inputs = "reference", {"video_urls": urls}
    else:
        if len(urls) > 2:
            raise NeedBrief("Choose one or two images.")
        mode = ("edit_image" if kind=="image" else "keyframes" if len(urls)==2 else
                "reference" if re.search(r"\b(style reference|use as reference|reference shot|reference look)\b",job["brief"],re.I)
                else "animate")
        inputs = {"image_urls":urls} if mode in ("edit_image","reference") else {"image_url":urls[0]}
        if mode=="keyframes":
            inputs["last_image_url"]=urls[1]
    aspect=job.get("provider_aspect") or job["aspect"]
    paths=registry.ranking(kind,mode,duration,aspect,premium=True,video_input=video,
                           with_audio=bool(job.get("require_audio")))
    routes=[]
    for path in paths:
        row=registry.ENTRIES[path]
        if mode=="keyframes" and row["capabilities"][0] not in ("animate","keyframes"):
            continue
        try:
            body=registry.adapt(path,job["brief"],dict(inputs, duration=duration, aspect_ratio=aspect))
        except (ValueError, KeyError):
            continue
        if all(url in str(body) for url in urls):
            routes.append(path)
    if not routes:
        raise NeedBrief("Choose a different length or placement for these references.")
    job["library_handles"]=handles
    return routes,inputs


def start(kind, aspect=None, prompt=None, user="-", sync=False, copy=None, fallback=False, ask=None, inhouse=False, defer=False, ai=False,
          quality=None, turn=None, pro=False, batch=False, because=None, studio=None, preview=False, direction=None, film_take=None,
          style=None, custom_style=None, seconds=None, captions=None, hook=None, cta=None, music=None, reference_image=None, confirmed_credits=None, studio_paths=None, studio_inputs=None, reference_jobs=None, studio_card=False, chat_card=False):
    """ai=True (a picture the member asked for in chat / the Generate button): when the owner has switched on xAI images
    (media_providers.xai_image_on) and Higgsfield can't render it, it's made as a real AI image on xAI; otherwise unchanged.
    fallback=True: if Higgsfield can't render (no credits, cap, no key, failed), make the ad in-house instead (operator_ai/inhouse_ad.py)."""
    # Legacy callers can explicitly request AI with an in-house alternative.
    # A studio order or a motion-only preview must never cross that boundary.
    allow_motion_fallback = bool(kind == "video" and ai and inhouse and fallback and not pro and not preview)
    if preview and kind == "video":
        inhouse = True
        because = because or "preview"
    if kind == "carousel": inhouse = True   # fix 13 Nov v2 (I-4): carousels are made in-house, one card per point
    elif kind not in ("image", "video"): raise ValueError(not_offered(kind)["message"])
    ck = kind; kind = "image" if ck == "carousel" else kind
    q = C.HIGGSFIELD_QUALITY[kind]
    asked = aspect   # fix 13 Nov v2: the in-house render honours what was asked (4:5 stays 4:5), even where Higgsfield can't
    aspect = aspect if aspect in M.API_ASPECTS[kind] and aspect in q["aspects"] else ("1:1" if kind == "image" else "9:16")
    brief = (prompt or "").strip() or _brief_from_copy(copy, kind)
    from . import offer_scope
    scope = offer_scope.CURRENT.get()
    if scope and (not scope.get("offer") or offer_scope.conflicts(f"{brief} {copy} {direction}", scope)):
        raise NeedBrief("Check the product and buyer before rendering this ad.")
    if not brief: raise NeedBrief(NEED_BRIEF)   # stress test 12 Nov: never a random shared demo brief ("$50k-$100k/month") for a member
    jid = f"ad-{int(time.time()*1000)}{random.randint(100, 999)}"   # master prompt I-4: product ids, no vendor prefix
    want = asked if asked in (("1:1", "4:5") if ck == "carousel" else ("1:1", "4:5", "9:16", "16:9") if kind == "image" else ("9:16", "1:1", "4:5", "16:9")) else         ("1:1" if ck == "carousel" else aspect)
    profile = C.pick_video_profile(quality or ("4k" if re.search(r"\b(?:4k|2160p|uhd)\b", f"{ask or ''} {prompt or ''}", re.I) else None)) \
        if kind == "video" else None
    tid0 = _tenant_id()
    pro_code = None
    if pro and ck != "carousel" and tid0 and not inhouse:   # 26 Nov: a member workspace's professional render (media_approval.json)
        from . import media_approval as MA
        can, pro_code = MA.can_start(tid0)
        if can: profile = "1080p" if kind == "video" else None   # the approved tier: 1080p std 5 s video, 2k image; never 4K
        else: inhouse = True
    member_pro = bool(pro and tid0 and not inhouse and ck != "carousel")
    from . import video_long as VL
    want_secs = VL.parse_seconds(ask, prompt, studio) if kind == "video" else None
    if kind == "video" and seconds is not None and not (style or custom_style):
        want_secs = VL.clamp(seconds)
    directed = isinstance(direction, dict) and ck in ("image", "video") and not preview
    base = {**({"product_brief": dict(scope)} if scope else {}), **({"direction": direction} if directed else {}), "allow_motion_fallback": allow_motion_fallback, "for_client": member_context.FOR_CLIENT.get(), "preview": bool(preview), "id": jid, "kind": ck, "aspect": want if ck == "carousel" else aspect, "brief": C._BANNED.sub("", brief)[:900], "user": user, "created": time.time(), "fallback": bool(fallback),
            "copy": copy if isinstance(copy, dict) else None, "want_aspect": want, "ask": C._BANNED.sub("", str(ask or ""))[:600],
            "settings": _inhouse_settings(want) if inhouse else
                        ({k: v for k, v in (C.locked(kind, aspect, profile) if kind == "video" else C.locked(kind, aspect)).items() if k != "use_unlim" and not (member_pro and k == "model")}
                         | (_pro_settings(kind) if member_pro else {})),
            **({"route": "member_pro", "source": "pro"} if member_pro else {}),
            "attempts_made": 0, "progress": 0, "tenant": _tenant_id(), **({"profile": profile} if profile else {}),
            **({"turn_mid": turn.get("mid"), "turn_credits": float(turn.get("credits") or 0)} if isinstance(turn, dict) and turn.get("mid") else {})}
    cinema = quality == "cinema_4k"
    if cinema:
        from . import cinema_offer
        if (ck != "video" or asked != "16:9" or want_secs != 15 or preview or inhouse or batch or style
                or custom_style or film_take or reference_image or reference_jobs or studio_paths or studio_inputs
                or (tid0 and not member_pro) or not M.configured() or not cinema_offer.available()):
            raise NeedBrief("This 15-second 4K film is unavailable. Choose a standard video or try again later.")
        # Never accept a route, price, resolution or fallback from the browser.
        studio_paths = [cinema_offer.PATH]
        studio_inputs = {"resolution": "4k", "sound": "on"}
        base.update(cinema_delivery=True, require_audio=True)
    if chat_card and ck == "image" and isinstance(copy, dict):
        base["chat_still"] = True
    if ck == "image" and (base.get("copy") or {}).get("text_free"):
        # A typeset fallback cannot fulfil a request for just the photograph.
        if inhouse or not M.configured():
            return {"status":"unavailable", "charged":0,
                    "message":"The image studio is unavailable. Try the text-free image again later. Nothing was charged."}
        fallback = base["fallback"] = False
    if film_take and kind == "video":
        base["film_take"] = film_take
        if film_take.get("seconds"):
            try:
                take_secs = max(3, min(15, int(film_take["seconds"])))
            except (TypeError, ValueError):
                take_secs = None
            if take_secs and take_secs > 5:
                settings = dict(base.get("settings") or {})
                settings["duration"] = take_secs
                base["settings"] = settings
                base["studio_duration"] = take_secs
    if ck == "image" and not inhouse and (copy or directed or asked == "4:5"):
        from . import static_ad
        try:
            base["static_plan"] = static_ad.plan(base)
        except ValueError as exc:
            raise NeedBrief(str(exc)) from None
        base["placement"] = want
        if want == "4:5":
            base["provider_aspect"] = "3:4"
    if reference_image and str(reference_image).startswith("https://"):
        base["reference_image"] = str(reference_image)[:500]
    styled = None
    if kind == "video" and not (style or custom_style or film_take or batch or inhouse or preview):
        from . import higgsfield_registry as registry
        if (want_secs or 0) <= VL.SEGMENT_SECONDS and registry.requests_audio(ask or brief):
            base["require_audio"] = True
    if reference_jobs:
        if inhouse or preview or style or custom_style or film_take or batch or ck=="carousel":
            raise NeedBrief("Use the image or video editor to work with saved images.")
        candidates, handles = _library_inputs(base, reference_jobs, want_secs or (5 if member_pro else 10))
        if studio_paths and any(path not in candidates for path in studio_paths):
            raise NeedBrief("That option cannot use these references. Review the available formats.")
        studio_paths = studio_paths or candidates
        studio_inputs = {**handles, **({"sound":studio_inputs["sound"]} if studio_inputs and "sound" in studio_inputs else {})}
    if not (inhouse or preview or style or custom_style or film_take or batch or ck=="carousel"):
        from . import higgsfield_registry as registry
        length = want_secs or (5 if member_pro else 10)
        request = ask if base.get("require_audio") and ask else brief
        routes = studio_paths or registry.choose(kind, request, length, aspect, bool(reference_image))
        if kind=="video" and not routes and re.search(r"(?i)\b(4k|2160p|uhd)\b",brief):
            raise NeedBrief("For ultra-high resolution, choose a clip between 3 and 5 seconds.")
        if base.get("require_audio") and not routes:
            raise NeedBrief("This length or placement is unavailable with sound. Try a 5-second portrait clip.")
        if kind == "video" and not routes and not reference_image and member_pro and length <= VL.SEGMENT_SECONDS:
            from . import creative_requests
            # Explicit chat orders get the same up-front quote and credit binding
            # as an editor order. Preserve ordinary ad-set and studio defaults.
            if creative_requests.request(ask or ""):
                path = registry.MODES.get(("video", "std"))
                if not path or path not in registry.ENTRIES:
                    raise NeedBrief("This video format is temporarily unavailable.")
                routes = [path]
        if routes and (kind=="image" or length<=15):
            from . import higgsfield, media_credits
            valid, _ = higgsfield.check_prompt(brief,user)
            if not valid:
                raise NeedBrief("Use a fictional subject and leave out brands, testimonials and private details.")
            quote = registry.quote(routes[0],length)
            if cinema:
                review = cinema_offer.review(quote, confirmed_credits)
                if review:
                    return review
            if confirmed_credits != quote["credits"]:
                return {"status":"needs_confirmation", "kind":kind, "charged":0, "credit_estimate":quote["credits"],
                        "message":f"Confirm up to {quote['credits']:g} credits for this render. Nothing was charged."}
            need = media_credits.gate(quote["credits"])
            if need:
                return need
            base["studio_paths"] = [path for path in routes if registry.quote(path,length)["credits"] <= quote["credits"]]
            base["studio_inputs"] = studio_inputs or {}
            base["credit_estimate"] = quote["credits"]
            base["fallback"] = False
            if kind == "video":
                want_secs = quote["units"]
                base["profile"] = "4k" if cinema or "/4k/" in routes[0] else "1080p"
                base["settings"].update(profile=base["profile"],duration=want_secs)
    if kind == "video" and not preview and not inhouse and not film_take and not base.get("studio_paths"):
        from . import ad_styles as AS
        styled = AS.resolve(style, custom_style, " ".join(str(x or "") for x in (ask, prompt, style, custom_style)))
        if styled:
            board = AS.storyboard(styled, brief, seconds or want_secs or AS.MIN_SECONDS, aspect,
                                  custom_style, hook=hook, cta=cta)
            want_secs = board["seconds"]
            aspect = board["aspect"]
            base["aspect"] = aspect
            base["ad_style"] = styled
            base["style_label"] = board["label"]
            base["custom_style"] = board.get("custom") or str(custom_style or "")[:240]
            if styled == "custom" and not base["custom_style"] and style and str(style) not in ("custom",):
                base["custom_style"] = str(style)[:240]
                board = AS.storyboard(styled, brief, seconds or want_secs or AS.MIN_SECONDS, aspect,
                                      base["custom_style"], hook=hook, cta=cta)
                base["storyboard"] = board
                base["style_label"] = board["label"]
            base["seconds"] = want_secs
            base["captions"] = board["captions"] if captions is None else bool(captions)
            base["requested_copy"] = {"hook":hook,"cta":cta}
            base["hook"] = board["hook"]
            base["cta"] = board["cta"]
            base["music"] = True if music is None else bool(music)
            base["storyboard"] = board
            base["requested_seconds"] = want_secs
    if kind == "video" and want_secs and not inhouse:
        settings = dict(base.get("settings") or {})
        settings["duration"] = min(want_secs, VL.SEGMENT_SECONDS) if want_secs > VL.SEGMENT_SECONDS else want_secs
        base["settings"] = settings
        base["requested_seconds"] = want_secs
        base["studio_duration"] = settings["duration"]
        if not styled:
            base.update(hook=hook, cta=cta, captions=captions, music=music)
        if want_secs > VL.SEGMENT_SECONDS:
            base["long_form"] = VL.plan(want_secs)
            base["studio_duration"] = VL.SEGMENT_SECONDS
    if seconds and str(seconds).isdigit() and int(seconds) > VL.MAX_SECONDS:
        base["length_notice"] = f"The longest video is {VL.MAX_SECONDS // 60} minutes. The quote covers that length."
    if base.get("long_form") or base.get("storyboard"):
        try:
            amount = _prepare_film(base)
        except ValueError as exc:
            raise NeedBrief(str(exc)) from None
        if tid0 and confirmed_credits != amount:
            return {"status":"needs_confirmation", "kind":"video", "charged":0, "credit_estimate":amount,
                    "message":f"Review your {want_secs}-second video in Your ads and confirm {amount:g} credits before rendering."}
    with _LOCK:
        d = _load(); today = time.strftime("%Y-%m-%d")
        same_ws = (lambda x: x.get("tenant") == base["tenant"]) if member_pro else (lambda x: x.get("route") != "member_pro")   # 26 Nov: members don't block each other
        if not M.configured():
            j = {**base, "status": "needs_key", "stage": "Ad generation not switched on", "message": FRIENDLY["needs_key"]}
        elif not batch and any(same_ws(x) and x.get("kind") == kind and x.get("source") != "inhouse" and x.get("status") in ("queued", "generating", "checking") and time.time() - x.get("updated", 0) < TIMEOUT[kind] * 3 for x in d.values()):
            j = {**base, "status": "busy", "stage": "Already generating", "message": FRIENDLY["busy"]}
        elif any(x.get("status") == "no_credits" and x.get("kind") != "video" and time.time() - x.get("updated", 0) < NOCRED_COOLDOWN for x in d.values()):
            j = {**base, "status": "no_credits", "stage": "Renderer unavailable", "message": FRIENDLY["no_credits"], "updated": time.time()}
        elif not member_pro and sum(1 for x in d.values() if x.get("route") != "member_pro" and time.strftime("%Y-%m-%d", time.localtime(x.get("created", 0))) == today and x.get("source") != "inhouse" and x.get("status") not in ("needs_key", "busy", "cap", "no_credits")) >= int(os.environ.get("HIGGSFIELD_DAILY_MAX", "12")):
            j = {**base, "status": "cap", "stage": "Daily limit reached", "message": FRIENDLY["cap"]}
        else:
            j = {**base, "status": "queued", "stage": "Queued", "message": "Generating…", "updated": time.time()}
        if directed and pro_code:
            j = {**base, "status": "failed", "stage": "Stopped", "progress": 100, "charged": 0,
                 "message": "The professional render limit was reached. No substitute file was made."}
        elif ai and ck == "image" and M.xai_image_on() and (inhouse or j["status"] != "queued"):   # grokparity-v1: owner-enabled AI images
            j = {**base, "status": "queued", "source": "xai", "reason": "xai", "stage": "Queued for an AI image", "message": "Generating…", "progress": 5,
                 "updated": time.time(), "fallback": True}
        elif ai and kind == "video" and not preview and _video_on() and (inhouse or j["status"] != "queued"):   # gp2: owner-enabled AI video (xAI), capped
            j = {**base, "status": "queued", "source": "xai_video", "reason": "xai_video", "stage": "Queued for an AI video", "message": "Generating…", "progress": 5,
                 "updated": time.time(), "fallback": True}
        elif directed and inhouse:
            j = {**base, "status": "failed", "stage": "Stopped", "charged": 0, "progress": 100,
                 "message": "The selected generator is unavailable. No substitute file was made."}
        elif inhouse and pro_code and kind == "video":
            j = {**base, "status": "failed", "stage": "Not charged", "message": VIDEO_HOLD, "progress": 100, "reason": pro_code}
        elif inhouse and pro_code:   # 26 Nov: a member asked for a professional render but a cap / the approval says no: honest in-house label
            j = {**base, "status": "queued", "source": "inhouse", "reason": pro_code, "stage": f"{INHOUSE_WHY[pro_code][:1].upper() + INHOUSE_WHY[pro_code][1:]}, so I'm making it in-house",
                 "message": "Making it in-house…", "progress": 5, "updated": time.time()}
        elif inhouse and because in INHOUSE_WHY and because not in ("inhouse", "role"):
            j = {**base, "status": "queued", "source": "inhouse", "reason": because, "stage": f"{_cap1(INHOUSE_WHY[because])}, so I'm making it in-house",
                 "message": "Making it in-house…", "progress": 5, "updated": time.time()}
        elif inhouse:   # caller asked for the in-house design (carousel, or Higgsfield isn't available for this workspace)
            j = {**base, "status": "queued", "source": "inhouse", "reason": "inhouse", "stage": "Queued to render in-house", "message": "Making it in-house…", "progress": 5, "updated": time.time()}
        elif fallback and kind == "video" and not preview and j["status"] in ("needs_key", "no_credits", "cap"):
            j = {**j, "fallback": False, "status": "failed", "stage": "Not charged", "message": VIDEO_HOLD, "progress": 100, "updated": time.time()}
        elif fallback and j["status"] in ("needs_key", "no_credits", "cap"):
            j = {**j, "status": "queued", "source": "inhouse", "reason": j["status"], "stage": f"{INHOUSE_WHY[j['status']].capitalize()}, so I'm making it in-house",
                 "settings": _inhouse_settings(want), "message": "Making it in-house…", "progress": 5, "updated": time.time()}
        tid_sv = j.get("tenant")
        if (kind == "video" and tid_sv and not inhouse and j.get("status") == "queued"
                and j.get("source") not in ("inhouse", "xai", "xai_video")):
            try:
                from . import media_credits as MC
                from . import video_long as VL
                opts = _studio_opts(studio)
                asked = VL.parse_seconds(j.get("ask"), j.get("brief"), studio, default=opts["duration"])
                opts = {**opts, "duration": j.get("requested_seconds") or j.get("seconds") or asked or opts["duration"]}
                scenes = (j.get("storyboard") or {}).get("clips")
                need = j.get("credit_estimate") or MC.estimate("video", opts["duration"], scenes=scenes, character=bool((j.get("storyboard") or {}).get("character")))["credits"]
                blocked = MC.gate(need)
                if blocked:
                    j = {**j, "status": "needs_credits", "source": "choice", "stage": "Buy more credits",
                         "message": blocked["message"], "choice": blocked["choice"], "progress": 0,
                         "need_credits": blocked["need_credits"], "credit_estimate": need}
                else:
                    settings = dict(j.get("settings") or {})
                    settings.update({"duration": min(int(opts["duration"]), VL.SEGMENT_SECONDS), "creative": opts["label"]})
                    j = {**j, "studio_duration": settings["duration"], "studio_mode": j.get("studio_mode") or ("std" if member_pro else opts["mode"]),
                         "studio_label": opts["label"], "credit_estimate": need, "settings": settings}
            except Exception:
                # Never submit an order if the studio entitlement could not be checked.
                j = {**j, "status": "failed", "stage": "Stopped", "message": "Could not check your Video Ads. Please try again.", "progress": 100}
        if (defer or studio_card or chat_card) and j.get("status") == "queued" and j.get("source") != "inhouse":
            j["awaiting_card"] = True
        d[jid] = j; _save(d)
    if j.get("awaiting_card") and (defer or chat_card or not _studio_card(jid,user)):
        return get(jid)
    if j.get("source") == "inhouse" or j.get("status") in ("needs_key", "no_credits", "cap"):
        _fallback_log(jid, j.get("kind"), because or j.get("reason") or j.get("status") or "inhouse", None)
    if j["status"] == "queued" and j.get("source") == "xai":
        if sync: run_xai(jid)
        else: _ctx = contextvars.copy_context(); threading.Thread(target=lambda: _ctx.run(run_xai, jid), daemon=True, name=f"xai-{jid}").start()
        return get(jid)
    if j["status"] == "queued" and j.get("source") == "xai_video":
        def deliver():
            try: run_xai_video(jid)
            finally: reconcile_turn(jid)
        if sync: deliver()
        else: _ctx = contextvars.copy_context(); threading.Thread(target=lambda: _ctx.run(deliver), daemon=True, name=f"xaiv-{jid}").start()
        return get(jid)
    if defer and j["status"] == "queued" and j.get("source") == "inhouse": return get(jid)   # the caller renders it (run_inhouse) in its own queue
    if j["status"] == "queued" and j.get("source") == "inhouse":
        if sync: run_inhouse(jid)
        else: _ctx = contextvars.copy_context(); threading.Thread(target=lambda: _ctx.run(run_inhouse, jid), daemon=True, name=f"inhouse-{jid}").start()
    elif j["status"] == "queued":
        if sync: run(jid)
        else: _ctx = contextvars.copy_context(); threading.Thread(target=lambda: _ctx.run(run, jid), daemon=True, name=f"higgsfield-{jid}").start()
    return get(jid)

class RenderUnconfirmed(Exception):
    """The transport retries the same request. Never submit a new paid job on an uncertain outcome."""
    abort = True


class NoCredits(Exception):
    abort = True   # creative_gate stops the retry ladder: retrying can't succeed until the balance is topped up

class MemberOutOfCredits(Exception):
    """The MEMBER's wallet can't cover the next attempt's hold (billing v2). The job pauses with its brief and settings kept
    (the checkpoint) and resumes by itself after a top-up (resume_paused)."""
    abort = True
    def __init__(self, need): self.need = float(need or 0); Exception.__init__(self, f"needs {self.need:g} credits")

def _member_out(e):
    return type(e).__name__ == "OutOfCredits"   # PaymentsFrozen (a dispute) is NOT a pause: it stays blocked until resolved

def resume_paused(now=None):
    """After a top-up / grant / allowance refresh: requeue this workspace's paused_for_credits jobs that the balance now covers.
    Each resume is audited (job_resumed). Returns the resumed ids."""
    from . import credits as _cr, db as _db
    tid = _tenant_id(); out = []
    try:
        b = _cr.balance() or {}
        avail = float(b.get("available", b.get("balance")) or 0) if b.get("charged") else float("inf")
    except Exception: return out
    for jid, j in sorted(_load().items(), key=lambda kv: kv[1].get("paused_at", 0)):
        if j.get("status") != "paused_for_credits" or j.get("tenant") != tid: continue
        need = float(j.get("need_credits") or 0)
        if avail <= 0 or avail < need: continue
        avail -= need
        _set(jid, status="queued", stage="Resuming after your top-up", message="Generating…", progress=5, resumed_at=time.time())
        try: _db.audit("credits", "job_resumed", f"creative:{jid}", f"{need:g} credits")
        except Exception: pass
        out.append(jid)
        _ctx = contextvars.copy_context(); threading.Thread(target=lambda jid=jid, _ctx=_ctx: _ctx.run(run, jid), daemon=True, name=f"resume-{jid}").start()
    return out

def paused(limit=20):
    tid = _tenant_id()
    return [public(j) | {"need_credits": j.get("need_credits")} for j in sorted(_view().values(), key=lambda j: -j.get("paused_at", 0))
            if j.get("status") == "paused_for_credits" and j.get("tenant") == tid][:limit]

CREDIT_RX = __import__("re").compile(r"credit balance|insufficient (credit|fund|balance)|top up|payment required|\b402\b", __import__("re").I)
NOCRED_COOLDOWN = 600

def _failed_order(jid, request_id, payload, http=None):
    j = _load().get(jid) or {}
    why = M.report_failure(jid, request_id, j.get("endpoint"), j.get("sent_fields"), payload, http)
    canceled = isinstance(payload, dict) and payload.get("status") in ("canceled", "cancelled")
    _set(jid, upstream_fail=why, failure_kind="canceled" if canceled else M.failure_class(payload, http))


def _poll(jid, kind, request_id, n):
    from .live.net import LiveError
    t0, delay = time.time(), 2.0
    missing = 0
    while True:
        try:
            s = M.status(request_id)
        except LiveError as exc:
            # A new job can take time to reach the status service. Poll only
            # the accepted ID. An ambiguous read never authorizes another POST.
            _failed_order(jid, request_id, {"status":"failed", "message":str(exc)}, exc.status)
            missing += 1
            if missing <= 2 and (exc.retryable or exc.status == 404) and time.time() - t0 < TIMEOUT[kind]:
                _set(jid, stage="Waiting for the renderer to confirm progress")
                _SLEEP(2 ** missing + random.uniform(0,.5))
                continue
            raise RenderUnconfirmed("Could not confirm the submitted render.") from exc
        except Exception as exc:
            raise RenderUnconfirmed("Could not confirm the submitted render.") from exc
        st = s.get("status") if isinstance(s, dict) else None
        if (not isinstance(st, str) or st not in M.TERMINAL | {"queued", "in_progress", "running", "pending"}
                or s.get("request_id", request_id) != request_id):
            raise RenderUnconfirmed("Unexpected status for the submitted render.")
        el = time.time() - t0
        live = _load().get(jid) or {}
        if live.get("deadline") and (time.time() >= live["deadline"] or live.get("undeliverable")):
            return {"status":"timeout"}
        if live.get("shots") and live.get("segment") is not None:
            i, total = live["segment"], len(live["shots"])
            _set(jid, stage=f"Rendering scene {i+1} of {total}", progress=5 + int(85*i/total))
        else:
            _set(jid, stage=f"Rendering ({st or 'working'})", progress=min(90, 10 + int(80 * el / (TIMEOUT[kind] * 0.5))))
        if st == "completed" and not M.output_url(s,kind) and missing < 2 and el < TIMEOUT[kind]:
            missing += 1
            _set(jid, stage="Waiting for the finished file")
            _SLEEP(2 ** missing)
            continue
        if st in M.TERMINAL:
            if st != "completed":
                _failed_order(jid, request_id, s)
            return s
        limit = TIMEOUT[kind]
        if (_load().get(jid) or {}).get("ad_style"):
            limit = max(limit, 3600)
        if el > limit:
            _failed_order(jid, request_id, {"status":"timeout"})
            return {"status": "timeout"}
        _SLEEP(delay + random.uniform(0, 0.5)); delay = min(delay * 1.5, 10.0)

def _pro_settings(kind):
    """The approved member tier, shown on the job (no vendor names): image 2k/high, video 1080p std 5 s."""
    from . import media_approval as MA
    p = MA.params("image" if kind == "image" else "video")
    return {"tier": "professional", **({"resolution": p.get("resolution", "2k"), "quality": p.get("quality", "high")} if kind == "image"
                                       else {"profile": "1080p", "mode": p.get("mode", "std"), "duration": int(p.get("duration") or 5)})}

def run(jid):
    """Submit one queued job. Several image jobs and several video jobs can render at once (bounded). A job that has to
    wait reports its queue position instead of sitting on 'Generating…'."""
    j0 = _load().get(jid) or {}
    with _LOCK:
        if j0.get("awaiting_card") or jid in _ACTIVE or j0.get("status") in ("done","failed","canceled"):
            return
        _ACTIVE.add(jid)
    slot = "video" if j0.get("kind") in ("video", "presenter") else "image"
    got = _SLOT[slot].acquire(blocking=False)
    if not got:
        _queue_wait(slot, jid)
        _SLOT[slot].acquire()
        _queue_go(slot, jid)
    try:
        if j0.get("kind") and j0.get("brief") and not j0.get("director"):
            from . import creative_director
            try:
                with member_context.for_saved_client({"username":j0.get("user") or "-"}, j0.get("for_client")):
                    j0=_set(jid,**creative_director.prepare(j0))
            except Exception as exc:
                _LOG.warning("Creative planning fallback job=%s category=%s",jid,type(exc).__name__)
        if j0.get("shots"):
            return _run_film_order(j0)
        return _run_hf(jid)
    finally:
        with _LOCK:
            _ACTIVE.discard(jid)
        _SLOT[slot].release()
        if j0.get("turn_mid"):
            reconcile_turn(jid)

def _provider_prompt(job):
    from . import creative_director
    brief = job["brief"]
    notes = creative_director.stage(job)
    if notes:
        brief += " " + notes
    if job.get("static_plan"):
        from . import ad_direction
        visual = re.split(r"(?i)\b(?:headline|small final action|one next step):", brief)[0]
        d = {**(job.get("direction") or {}), "text":False}
        return ad_direction.direct("image", job.get("provider_aspect",job["aspect"]), visual or brief, d, {},
            seed=job["id"]) + " Center the subject, leave negative space. No writing or logos." + C.SAFE
    if "direction" in job:
        from . import ad_direction
        silent = False
        if job["kind"] == "video" and job.get("route") == "member_pro":
            from . import media_approval
            silent = (media_approval.params("video") or {}).get("sound") == "off"
        brief = ad_direction.direct(job["kind"], job["aspect"], brief, job["direction"], job.get("copy"),
                                    seed=job.get("id",""), silent=silent)
        brief = C._BANNED.sub("", brief)
    if job.get("kind")=="video" and (job.get("film_take") or {}).get("animation") is True:
        return brief + (" Original stylized animation of fictional adult characters only. Never photoreal people, "
                        "real likenesses, existing franchise characters, logos, endorsements or written text.")
    if job.get("kind") == "video" and job.get("ad_style") in (
            "3d_animated_story", "ugc_presenter", "hybrid_story_to_lifestyle", "podcast_interview", "custom"):
        return brief + (" Original fictional adults only. Never a real person's likeness, logos, endorsements or written text.")
    return brief + C.SAFE


def _run_long_or_retries(job, gen, run_with_retries, kind, aspect, profile, base_extra, max_retries):
    """One clip, or several <=15 s clips stitched into the requested length."""
    from . import video_long as VL
    parts = list(job.get("long_form") or [])
    if len(parts) <= 1:
        extra = dict(base_extra or {})
        if job.get("requested_seconds"):
            extra["duration"] = min(int(job["requested_seconds"]), VL.SEGMENT_SECONDS)
        return run_with_retries(gen, kind, aspect, profile, base_extra=extra, max_retries=max_retries)
    clips, attempts = [], []
    presenter = job.get("kind") == "presenter"
    for i, secs in enumerate(parts):
        extra = dict(base_extra or {}, duration=int(secs))
        prompt_job = dict(job)
        prompt_job["brief"] = VL.segment_prompt(job.get("brief"), i, len(parts), presenter=presenter)
        # gen() reads the live job brief; temporarily point this attempt at the segment prompt.
        _set(job["id"], brief=prompt_job["brief"], segment=i, studio_duration=int(secs))
        one = run_with_retries(gen, kind, aspect, profile, base_extra=extra, max_retries=max_retries)
        attempts.extend(one.get("attempts") or [])
        if not one.get("ok"):
            return {"ok": False, "attempts": attempts, "path": None}
        clips.append(one["path"])
    dest = C.FILES / f"{job['id']}_long.mp4"
    VL.stitch(clips, dest)
    _set(job["id"], brief=job.get("brief"), segment=None)
    return {"ok": True, "attempts": attempts, "path": str(dest)}


def _anchor_character(job):
    """Generate a character still and keep its https URL for later scene jobs. Failures fall back to prompt continuity."""
    from . import ad_styles as AS
    if not AS.needs_character(job.get("ad_style")):
        return None
    prompt = AS.character_prompt(job.get("brief"), job.get("ad_style"), job.get("custom_style"))
    aspect = job.get("aspect") if job.get("aspect") in M.API_ASPECTS["image"] else "9:16"
    try:
        from . import media_approval as MA
        params = {"variant": "flare", "resolution": "2k", "quality": "high", "aspect_ratio": aspect}
        if job.get("route") == "member_pro":
            params.update({k: v for k, v in (MA.params("image") or {}).items() if k in ("resolution", "quality")})
        _set(job["id"], stage="Anchoring the character", progress=8)
        sub = M.submit("image", params, prompt, idem=str(uuid.uuid4()), purpose="image")
        s = _poll(job["id"], "image", sub["request_id"], 1)
        url = M.output_url(s, "image") if s.get("status") == "completed" else None
        M.finish_job(sub, bool(url), "character reference")
        if url and str(url).startswith("https://"):
            dest = C.FILES / f"{job['id']}_character.png"
            try:
                M.download(url, dest)
            except Exception:
                dest = None
            _set(job["id"], reference_image=str(url)[:500], character_file=dest.name if dest else None)
            return str(url)
    except Exception as exc:
        _fallback_log(job["id"], "image", "character_ref", f"{type(exc).__name__}: {exc}")
    return None


def _run_styled(job, gen, run_with_retries, kind, aspect, profile, base_extra, max_retries):
    """Scene-by-scene styled ad: optional character still, generation clips, stitch, fast-cut, finish."""
    from . import ad_finish, ad_styles as AS, video_long as VL
    board = job.get("storyboard") or AS.storyboard(
        job.get("ad_style"), job.get("brief"), job.get("seconds") or job.get("requested_seconds") or 15,
        aspect, job.get("custom_style"), hook=job.get("hook"), cta=job.get("cta"))
    clips_plan = list(board.get("clips") or [])
    if not clips_plan:
        clips_plan = [{"scene": 1, "seconds": min(15, int(board.get("seconds") or 15)), "prompt": job.get("brief")}]
    ref = job.get("reference_image") or _anchor_character(job)
    clips, attempts = [], []
    for i, clip in enumerate(clips_plan):
        extra = dict(base_extra or {}, duration=int(clip.get("seconds") or 5))
        live_action = bool(clip.get("live_action"))
        _set(job["id"], brief=clip.get("prompt") or job.get("brief"), segment=i,
             studio_duration=int(clip.get("seconds") or 5),
             reference_image=None if live_action else (ref or job.get("reference_image")),
             stage=f"Rendering scene {clip.get('scene') or i + 1} of {len(clips_plan)}")
        one = run_with_retries(gen, kind, aspect, profile, base_extra=extra, max_retries=max_retries)
        attempts.extend(one.get("attempts") or [])
        if not one.get("ok"):
            _set(job["id"], brief=job.get("brief"), segment=None, reference_image=ref)
            return {"ok": False, "attempts": attempts, "path": None}
        path = one["path"]
        planned = int(clip.get("planned") or 0)
        if planned and planned < int(clip.get("seconds") or planned):
            trimmed = C.FILES / f"{job['id']}_scene{i}.mp4"
            try:
                VL.trim_clip(path, trimmed, planned)
                if trimmed.is_file() and trimmed.stat().st_size > 1000:
                    path = str(trimmed)
            except Exception:
                path = one["path"]
        clips.append(path)
    _set(job["id"], scene_clips=list(clips))
    dest = C.FILES / f"{job['id']}_styled.mp4"
    VL.stitch(clips, dest)
    work = dest
    if board.get("fast_cut"):
        cut = C.FILES / f"{job['id']}_fast.mp4"
        try:
            VL.assemble_fast_cut(dest, cut, board.get("seconds") or job.get("seconds") or 15)
            if cut.is_file() and cut.stat().st_size > 1000:
                work = cut
        except Exception:
            work = dest
    finished = C.FILES / f"{job['id']}_final.mp4"
    try:
        ad_finish.finish(
            work, finished, aspect=board.get("aspect") or aspect, script=board.get("script") or "",
            hook=job.get("hook") or board.get("hook") or "", cta=job.get("cta") or board.get("cta") or "",
            captions=bool(job.get("captions", board.get("captions", True))),
            music=bool(job.get("music", True)), sfx=True,
        )
        if finished.is_file() and finished.stat().st_size > 1000:
            work = finished
    except Exception:
        pass
    _set(job["id"], brief=job.get("brief"), segment=None, reference_image=ref)
    return {"ok": True, "attempts": attempts, "path": str(work)}


# A single durable state machine for new plain and storyboard films. Old queued jobs
# retain the original runner and format. No URLs or authentication headers in a shot.
MAX_FILM_USD = 40
FILM_TIMEOUT = 55 * 60   # inside the credit wallet's one-hour hold TTL
_ACTIVE = set()


def _prepare_film(job):
    from . import media_credits, video_long
    shots = video_long.shots(job)
    if not shots or len(shots) > 64:
        raise ValueError("Choose fewer scenes.")
    anchor = bool((job.get("storyboard") or {}).get("character") and not job.get("reference_image"))
    resolution = "4k" if job.get("profile") == "4k" else "1080p"
    generated = sum(s["seconds"] for s in shots)
    amount = media_credits.estimate("video", generated, resolution=resolution, character=anchor)["credits"]
    job.update(shots=shots, anchor_required=anchor, generated_seconds=generated, credit_estimate=amount,
               original_reference=job.get("reference_image"), studio_mode="4k" if resolution == "4k" else "std",
               max_usd=MAX_FILM_USD)
    return amount


def _checkpoint(jid, key, **patch):
    with _LOCK:
        data = _load()
        job = data[jid]
        row = job.setdefault("anchor", {}) if key == "anchor" else job["shots"][key]
        row.update(patch)
        job["updated"] = time.time()
        _save(data)
        return dict(row)


def _film_order(jid, key, order):
    """Journal before POST, and again when accepted. A crash between these writes cannot trigger a second buy."""
    job = _load()[jid]
    row = job.get("anchor", {}) if key == "anchor" else job["shots"][key]
    if row.get("state") in ("submitted", "checking"):
        return {"request_id": row["request_id"]}
    if row.get("state") == "submitting":
        raise RenderUnconfirmed("The prior order could not be confirmed.")
    if job.get("undeliverable") or time.time() > job["deadline"]:
        raise RenderUnconfirmed("The film stopped.")
    attempt = int(row.get("attempt", 0)) + 1
    from . import media_approval, ai_ledger
    maximum = int(media_approval.record()["max_attempts_per_ad"]) if job.get("tenant") else ai_ledger.OWNER_HF_ATTEMPTS
    if attempt > maximum:
        raise RenderUnconfirmed("Attempt limit reached.")
    _checkpoint(jid, key, state="submitting", attempt=attempt)
    sub = order(f"{jid}-{key}-{attempt}")
    _checkpoint(jid, key, state="submitted", request_id=sub["request_id"])
    return sub


def _frame_url(job, index, path):
    from .video_long import last_frame
    base = os.environ.get("OPERATOR_PUBLIC_URL", "").rstrip("/")
    if not base.startswith("https://"):
        raise RenderUnconfirmed("The secure frame service is unavailable.")
    name = uuid.uuid4().hex
    folder = C.ROOT / "continuity"
    folder.mkdir(mode=0o700, exist_ok=True)
    last_frame(path, folder / (name + ".jpg"), job["aspect"])
    _checkpoint(job["id"], index, frame=name)
    return f"{base}/creative-frame/{name}"


def continuation(name):
    """Serve an active continuity frame or an authorised reference. No job ID or path accepted."""
    if not re.fullmatch("[0-9a-f]{32}", name):
        return None
    for j in _view().values():
        if (j.get("status") in ("generating","checking") and not j.get("undeliverable")
                and j.get("input_expiry",0)>time.time() and name in j.get("library_handles",{})):
            try:
                return _reference_source(j["library_handles"][name],j["user"],j["tenant"],j.get("for_client"), allow_video=True)
            except NeedBrief:
                return None
        if j.get("status") in ("generating", "checking") and not j.get("undeliverable") and j.get("deadline", 0) > time.time():
            if any(s.get("frame") == name for s in j.get("shots", [])):
                return C.ROOT / "continuity" / (name + ".jpg")
    return None


def _film_reference(job):
    from . import ai_ledger, ad_styles, creative_gate
    if not job["anchor_required"]:
        return job.get("original_reference")
    jid = job["id"]
    if job.get("anchor", {}).get("state") == "completed":
        return job["anchor"]["reference"]
    prompt = ad_styles.character_prompt(job["brief"], job["ad_style"], job.get("custom_style"))
    params = {"variant":"flare", "resolution":"2k", "quality":"high", "aspect_ratio":job["aspect"]}
    path, body = M.body_for("image", params, prompt)
    _set(jid, status="generating", stage="Preparing the reference", endpoint=path, sent_fields=M.diagnostic(body))
    with ai_ledger.binding(segment=64):
        sub = _film_order(jid, "anchor", lambda idem: M.submit("image", params, prompt, idem, purpose="image"))
    reply = _poll(jid, "image", sub["request_id"], 1)
    url = M.output_url(reply, "image")
    if reply.get("status") != "completed" or not url or not url.startswith("https://"):
        raise RenderUnconfirmed("The reference could not be prepared.")
    dest = C.FILES / (jid + "_character.png")
    M.download(url, dest)
    if not creative_gate.check(dest, "image", job["aspect"], min_long=1900)["ok"]:
        raise RenderUnconfirmed("The reference did not pass its check.")
    _checkpoint(jid, "anchor", state="completed", reference=url, file=dest.name)
    _set(jid, character_file=dest.name)
    return url


def _film(job, gen, retry, base_extra, retries):
    from . import video_long as vl, ad_finish, creative_gate
    jid = job["id"]
    ref = _film_reference(job)
    shots = job["shots"]
    clips, attempts = [], []
    for index, shot in enumerate(shots):
        if (_load().get(jid) or {}).get("undeliverable") or time.time() > job.get("deadline",float("inf")):
            raise RenderUnconfirmed("The video was stopped.")
        if shot["state"] == "completed":
            path = C.FILES / shot["file"]
            if not path.is_file():
                raise RenderUnconfirmed("An earlier scene is missing.")
        else:
            if index and shot["state"] not in ("submitted","checking"):
                ref = _frame_url(job, index, clips[-1])
            elif index:
                ref = job.get("reference_image")
            _set(jid, segment=index, reference_image=ref, scene_prompt=shot["prompt"],
                 studio_duration=shot["seconds"], stage=f"Rendering scene {index+1} of {len(shots)}")
            extra = dict(base_extra, duration=shot["seconds"], multi_shots=shot.get("multi_shots") is True)
            if job.get("ad_style") == "ugc_presenter":
                extra["sound"] = "on"
            one = retry(gen, "video", job["aspect"], job.get("profile"), base_extra=extra, max_retries=retries)
            attempts.extend(one["attempts"])
            if not one["ok"]:
                _checkpoint(jid, index, state="failed")
                return {"ok":False, "attempts":attempts}
            path = Path(one["path"])
            if shot["planned"] < shot["seconds"]:
                path = vl.trim_clip(path, C.FILES / f"{jid}_scene{index}.mp4", shot["planned"])
            _checkpoint(jid, index, state="completed", file=path.name)
        clips.append(path)
    _set(jid, segment=None, reference_image=job.get("original_reference"), scene_prompt=None, stage="Joining scenes",
         scene_clips=list(map(str, clips)), progress=93)
    board = job.get("storyboard") or {}
    scenes = {s["n"]: s for s in board.get("scenes", [])}
    fades = [i for i, s in enumerate(shots) if i and s.get("scene") != shots[i-1].get("scene")
             and scenes.get(s.get("scene"), {}).get("transition") == "fade"]
    work = vl.stitch(clips, C.FILES / f"{jid}_long.mp4", fades=fades)
    if board or any(job.get(k) for k in ("captions","music","hook","cta","speech")):
        work = ad_finish.finish(work, C.FILES / f"{jid}_final.mp4", aspect=job["aspect"], strict=True,
            script=" ".join(s["dialogue"] for s in shots), hook=job.get("hook"), cta=job.get("cta"),
            captions=bool(job.get("captions")), music=bool(job.get("music")), speech=job.get("speech"), sfx=bool(board))
    audio = bool(job.get("music") or job.get("speech") or job["kind"] == "presenter"
                 or job.get("ad_style") == "ugc_presenter" or base_extra.get("sound", "on") == "on")
    vl.verify(work, job["requested_seconds"], job["aspect"], audio)
    work = creative_gate.lift_video(work, C.HIGGSFIELD_QUALITY["video"]["min_short_side"])
    gate = creative_gate.check(work, "video", job["aspect"], "completed")
    return {"ok":gate["ok"], "attempts":attempts + [gate], "path":str(work), "job_id":None}


def _run_film_order(job):
    """A finished MP4 waits in a private checkpoint until the saved card and wallet agree."""
    from . import ai_ledger, credits, usage
    jid = job["id"]
    holds = [tuple(h) for h in job.get("film_holds", [])]
    settled = False
    try:
        deadline = job.get("deadline") or time.time() + FILM_TIMEOUT
        if job.get("undeliverable") or time.time() >= deadline:
            raise RenderUnconfirmed("The film is no longer active.")
        if not job.get("pending_film"):
            if len(job["shots"]) > 1 and not os.environ.get("OPERATOR_PUBLIC_URL", "").startswith("https://"):
                raise RenderUnconfirmed("The secure frame service is unavailable.")
            _set(jid, deadline=deadline, status="generating")
            usage._check_limit("media_render", 1)
            reservations = dict(job.get("film_reservations") or {})
            for action, qty in (("video_4k" if job["studio_mode"] == "4k" else "video_1080p", job["generated_seconds"]),
                                ("image", int(job["anchor_required"]))):
                if not qty or action in reservations:
                    continue
                hold = credits.reserve_action(action, qty, job_id=jid, detail="Complete video")
                if hold and (hold,qty) not in holds:
                    holds.append((hold, qty))
                reservations[action] = hold
                _set(jid, film_holds=holds, film_reservations=reservations)
            with ai_ledger.binding(tenant=job.get("tenant") or "owner", member=job["user"], ad=jid,
                                   film=jid, film_limit=job["max_usd"]):
                _run_hf(jid)
        result = _load()[jid]
        final = {**result, **(result.get("pending_film") or {})}
        ok = final["status"] == "done"
        if ok and (time.time() >= deadline or result.get("undeliverable") or
                   not final.get("file") or not (C.FILES / final["file"]).is_file()):
            raise RenderUnconfirmed("The film could not be delivered.")
        if result.get("card_mid"):
            from . import agent
            event = agent._late_event(result["card_mid"], {"t":"card","kind":"creative","job":public(final),
                "_deliver_to":job["user"], "at":result["card_at"], "spec":"Video ad",
                "credits":result["credit_estimate"] if ok else 0})
            if not event:
                _set(jid, status="failed", stage="Not charged", file=None, charged=0, message=UNDELIVERED,
                     undeliverable=True, pending_film=None)
                return
        if ok:
            if not (C.FILES / final["file"]).is_file() or _load()[jid].get("undeliverable"):
                raise RenderUnconfirmed("The delivery file is missing.")
            credits.settle_film(jid, holds)
            settled = True
            holds.clear()
            _set(jid, film_settled=True, film_holds=[], pending_film=None, **(result.get("pending_film") or {}))
            _save_project(jid, "video")
            usage.record("media_render", 1, "Finished video", charge=False)
    except Exception as exc:
        if settled:
            # A metrics outage must never mark a delivered, paid order as failed.
            _LOG.error("Film post-delivery update job=%s category=%s", jid, type(exc).__name__)
            return
        _set(jid, pending_film=None, file=None, charged=0)
        if _member_out(exc):
            _set(jid, status="needs_credits", stage="Not charged", charged=0,
                 message="Top up your credits before rendering. Nothing was charged.")
        else:
            _video_stop(jid, "video", job, "failed", type(exc).__name__)
    finally:
        for hid, _ in holds:
            try:
                credits.release(hid, "Film not delivered")
            except Exception as exc:
                _LOG.error("Film hold release failed job=%s category=%s", jid, type(exc).__name__)
        for scene in (_load().get(jid) or {}).get("shots", []):
            name = scene.get("frame")
            if name and re.fullmatch("[0-9a-f]{32}", name):
                (C.ROOT / "continuity" / (name + ".jpg")).unlink(missing_ok=True)


def release_card(jid, mid, at):
    """Flush the initial card and verify that the member can find it before starting a worker."""
    from . import agent
    job = _load().get(jid)
    if not job or not job.get("awaiting_card") or job.get("tenant") != _tenant_id():
        return
    try:
        turn = agent.live(mid)
        if turn and not turn.done:
            with turn._lock:
                if not turn.done:
                    turn.persist()
        if at is None or not agent.saved_creative(mid, jid, job["user"]):
            raise LookupError
    except Exception as exc:
        _LOG.warning("Chat card unavailable job=%s category=%s", jid, type(exc).__name__)
        undeliverable(jid)
        reconcile_turn(jid)
        return
    with _LOCK:
        data = _load()
        j = data.get(jid)
        if not j or not j.get("awaiting_card") or j.get("undeliverable") or j.get("tenant") != _tenant_id():
            return
        j.update(awaiting_card=False, card_mid=mid, card_at=at)
        _save(data)
    try:
        threading.Thread(target=contextvars.copy_context().run, args=(run,jid), daemon=True, name="creative-card").start()
    except RuntimeError:
        _drop_undelivered(jid, j["kind"])
        reconcile_turn(jid)


def sweep_stale(now=None):
    """Expire abandoned single renders without placing another order."""
    from . import tenancy
    from contextlib import nullcontext
    now = time.time() if now is None else now
    expired = []
    with _LOCK:
        data = _load()
        for jid, job in data.items():
            kind = job.get("kind")
            if job.get("status") != "queued" and (job.get("shots") or job.get("awaiting_card") or kind not in TIMEOUT):
                continue
            if job.get("status") not in ("queued", "generating", "checking"):
                continue
            stamp = job.get("updated") or job.get("created")
            if not stamp or now - stamp < TIMEOUT.get(kind, 3600): continue
            job.update(status="failed", stage="Not charged", progress=100, updated=now,
                       charged=0, error="timeout", message="The render timed out. Nothing was charged.")
            expired.append((jid, job.copy()))
        if expired: _save(data)
    for jid, job in expired:
        with tenancy.use(job["tenant"]) if job.get("tenant") else nullcontext():
            if job.get("pending_hold"):
                M.finish_job({"_hold":job["pending_hold"]}, False, "Render timed out")
            _release_failed_slot(jid, "Render timed out")
            _release_studio(jid)
    return len(expired)


def resume_films():
    """Called once by the elected worker. Rebind the stored workspace before any account read."""
    from . import tenancy
    for job in _view().values():
        if job.get("awaiting_card") or not job.get("shots") or job.get("status") not in ("generating", "checking", "queued"):
            continue
        def resume(j=job):
            if j.get("tenant"):
                with tenancy.use(j["tenant"]):
                    run(j["id"])
            else:
                run(j["id"])
        threading.Thread(target=resume, daemon=True, name="film-recovery").start()


def _save_project(jid, kind):
    try:
        from . import video_projects as VP
        saved = _load().get(jid) or {}
        project = VP.create_from_job(saved, saved.get("scene_clips"))
        if project:
            _set(jid, project_id=project["id"])
    except Exception as exc:
        _fallback_log(jid, kind, "project", f"{type(exc).__name__}: {exc}")



def _run_hf(jid):
    j = _load()[jid]
    presenter = j["kind"] == "presenter"
    kind, aspect, n = ("video" if presenter else j["kind"]), j["aspect"], {"i": int(j.get("attempts_made") or 0)}
    pro = j.get("route") == "member_pro"
    C.FILES.mkdir(parents=True, exist_ok=True)
    from .creative_gate import run_with_retries

    subs = {}   # billing v2: one credit hold per attempt; only the attempt that passes the gate is charged

    def gen(params):
        if j.get("film_take"):
            params = {**params,"multi_shots":False}
        live = _load().get(jid) or j
        for rid, previous in list(subs.items()):
            if previous.get("_hold"):
                M.finish_job(previous,False,"Prior attempt did not pass the quality gate")
                subs.pop(rid)
        if live.get("scene_prompt"):
            live = {**live, "brief":live["scene_prompt"]}
        if presenter:
            from .creative_director import stage
            prompt_now = live["brief"] + " " + stage(live)
        else:
            prompt_now = _provider_prompt(live)
        if live.get("studio_duration"):
            params = {**params, "duration": int(live["studio_duration"])}
            if live.get("studio_mode") in ("std", "pro", "4k"): params = {**params, "mode": live["studio_mode"]}
        elif params.get("duration"):
            params = {**params, "duration": int(params["duration"])}
        ref = str(live.get("reference_image") or "")
        if ref.startswith("https://") and kind == "video":
            params = {**params, "image_url": ref}
        spoken = presenter or live.get("ad_style") == "ugc_presenter"
        if spoken:
            params = {**params, "sound":"on"}
        routes = live.get("studio_paths") or []
        if routes:
            contract = routes[min(n["i"],len(routes)-1)]
            params = {**params, **live.get("studio_inputs",{}), "_contract":contract}
            if pro and not spoken and M.registry.ENTRIES[contract].get("mode") in ("std","std_i2v"):
                params["sound"]="off"
            if n["i"]:
                _LOG.warning("creative fallback job=%s path=%s prior=%s",jid,contract,live.get("upstream_fail","quality gate"))
        if live.get("provider_aspect"):
            params = {**params,"aspect_ratio":live["provider_aspect"]}
        path, body = M.body_for(kind, params, prompt_now)
        _set(jid, endpoint=path, sent_fields=M.diagnostic(body))
        n["i"] += 1
        _set(jid, status="generating", stage=f"Submitting (attempt {n['i']})", attempts_made=n["i"], progress=5)
        try:
            from . import ai_ledger as _L
            with _L.binding(ad=jid, tenant=live.get("tenant") or "owner", segment=live.get("segment")):
                if routes:
                    q = M.registry.quote(path, body.get("duration",1))
                    if q["credits"] > live["credit_estimate"]:
                        raise M.SpendBlocked("The price changed. Review this render.", "no_approval")
                    with _L.binding(quoted_model="higgsfield:"+path, quoted_credits=q["credits"], quoted_usd=q["usd"]):
                        sub = M.submit(kind, params, prompt_now, idem=str(uuid.uuid4()), purpose=kind)
                elif live.get("shots"):
                    purpose = "ugc" if spoken else kind
                    lm = "higgsfield:" + path + ("#presenter" if spoken else "")
                    sub = _film_order(jid, live["segment"], lambda idem: M.submit(kind, params, prompt_now,
                                      idem=idem, purpose=purpose, ledger_model=lm))
                elif pro or spoken:
                    purpose = "ugc" if spoken else kind
                    lm = ("higgsfield:" + path + "#presenter") if spoken else None
                    from . import media_credits as MC
                    sub = M.submit(kind, params, prompt_now, idem=str(uuid.uuid4()),
                                   credit=MC.member_charge(kind, params) if (pro or presenter) else None,
                                   purpose=purpose, ledger_model=lm)
                else:
                    sub = M.submit(kind, params, prompt_now, idem=str(uuid.uuid4()))
        except Exception as e:
            if _member_out(e): raise MemberOutOfCredits(getattr(e, "cost", 0)) from None
            if isinstance(e, (M.NoKey, M.SpendBlocked, NoCredits)): raise
            if CREDIT_RX.search(str(e)): raise NoCredits("Media provider balance unavailable.") from None
            http = getattr(e, "status", None)
            _failed_order(jid, None, {"status":"failed","message":str(e)}, http)
            if http and M.failure_class({"message":str(e)}, http) in ("busy","transient"):
                if live.get("shots"):
                    _checkpoint(jid, live["segment"], state="failed")
                return None, "failed", None
            raise RenderUnconfirmed("Could not confirm the render order.") from e
        subs[sub["request_id"]] = sub
        _set(jid, pending_hold=sub.get("_hold"), request_id=str(sub.get("request_id") or "")[:80], cost_usd=sub.get("_cost"))
        s = _poll(jid, kind, sub["request_id"], n["i"])
        if s.get("status") != "completed":
            if live.get("shots"):
                _checkpoint(jid, live["segment"], state="failed")
            M.finish_job(sub, False, str(s.get("status") or "failed")); subs.pop(sub["request_id"], None)
            if CREDIT_RX.search(str(s.get("error") or "")): raise NoCredits(str(s.get("error"))[:200])
            if s.get("status") != "failed" or M.failure_class(s) not in ("transient", "busy", "timeout"):
                raise RenderUnconfirmed("The render stopped or timed out.")
            return (None, s.get("status"), sub["request_id"])
        url = M.output_url(s, kind)
        if not url: raise RenderUnconfirmed("The completed render has no matching media.")
        _set(jid, status="checking", stage="Checking quality", progress=92)
        ext = Path(url.split("?")[0]).suffix.lower().lstrip(".")
        ext = ext if ext in (("mp4", "mov", "webm") if kind == "video" else ("png", "jpg", "jpeg", "webp")) else ("mp4" if kind == "video" else "png")
        dest = C.FILES / f"{jid}_{n['i']}.{ext}"
        try:
            path = M.download(url, dest)
            if not path or not Path(path).is_file() or not Path(path).stat().st_size:
                raise ValueError("No file received")
        except Exception as exc:
            dest.unlink(missing_ok=True)
            raise RenderUnconfirmed("Could not retrieve the completed render.") from exc
        if live.get("shots"):
            _checkpoint(jid, live["segment"], state="checking")
        return (path, "completed", sub["request_id"])

    def finish_still(path):
        from . import static_ad
        dest = Path(path).with_name(Path(path).stem + "_ad.png")
        try:
            report = static_ad.deliver(j, path, dest)
            _set(jid, artwork_check=report)
            return dest
        except Exception:
            dest.unlink(missing_ok=True)
            raise

    finish_options = ({"finish_still":finish_still, "source_aspect":j.get("provider_aspect")}
                      if j.get("static_plan") else {})

    def _finish(passed=None):
        for rid, sub in list(subs.items()):
            try:
                amount = M.finish_job(sub, rid == passed, "Quality check failed or render stopped")
                if rid == passed and sub.get("_hold") and isinstance(amount, (int, float)):
                    _set(jid, settled_credits=amount)
            except Exception as exc:
                _LOG.error("Render settlement job=%s category=%s", jid, type(exc).__name__)
                # Release is idempotent if settlement already committed.
                try:
                    M.finish_job(sub, False, "Settlement interrupted")
                except Exception as err:
                    _LOG.error("Render hold release job=%s category=%s", jid, type(err).__name__)
            subs.pop(rid, None)

    r = None
    delivered = None
    try:
        if j.get("studio_paths"):
            if j.get("library_handles"):
                for ref in j["library_handles"].values():
                    _reference_source(ref,j["user"],j["tenant"],j.get("for_client"), allow_video=True)
                _set(jid,input_expiry=time.time()+TIMEOUT[kind]*2)
            from . import media_approval as MA
            retries = 0 if j.get("smoke") else int(MA.record()["max_attempts_per_ad"]) - 1 if pro else C.HIGGSFIELD_QUALITY["max_retries"]
            r = run_with_retries(gen,kind,aspect,j.get("profile"),base_extra={"duration":j.get("requested_seconds",5)},
                mins_extra={"min_long":1900} if kind=="image" else {"require_audio":j.get("require_audio"),
                    "cinema_delivery":j.get("cinema_delivery")},
                max_retries=retries,**finish_options)
        elif j.get("shots"):
            from . import media_approval as MA
            extra = MA.params("ugc" if presenter or j.get("ad_style") == "ugc_presenter" else "video") if pro else {}
            retries = 0 if j.get("smoke") else int(MA.record()["max_attempts_per_ad"]) - 1 if pro else C.HIGGSFIELD_QUALITY["max_retries"]
            r = _film(j, gen, run_with_retries, extra, retries)
        elif pro or presenter:   # 26 Nov: the approved tier and attempts per ad (media_approval.json)
            from . import media_approval as MA
            rec = MA.record() or {}
            mr = max(0, int(rec.get("max_attempts_per_ad") or 1) - 1)
            if presenter:
                r = _run_long_or_retries(j, gen, run_with_retries, "video", "9:16", "1080p",
                                         {k: v for k, v in (MA.params("ugc") or {"sound": "on"}).items() if k in ("mode", "duration", "sound")}, mr)
            elif kind == "video" and j.get("ad_style"):
                r = _run_styled(j, gen, run_with_retries, kind, aspect, "1080p",
                                {k: v for k, v in MA.params("video").items() if k in ("mode", "duration", "sound")}, mr)
            elif kind == "video":
                r = _run_long_or_retries(j, gen, run_with_retries, kind, aspect, "1080p",
                                         {k: v for k, v in MA.params("video").items() if k in ("mode", "duration", "sound")}, mr)
            else:
                r = run_with_retries(gen, kind, aspect, base_extra={k: v for k, v in MA.params("image").items() if k in ("resolution", "quality")},
                                     mins_extra={"min_long": 1900}, max_retries=mr, **finish_options)
        else:
            if kind == "video" and j.get("ad_style"):
                r = _run_styled(j, gen, run_with_retries, kind, aspect, j.get("profile"), {}, C.HIGGSFIELD_QUALITY["max_retries"])
            elif kind == "video" and (j.get("long_form") or j.get("requested_seconds")):
                r = _run_long_or_retries(j, gen, run_with_retries, kind, aspect, j.get("profile"), {}, C.HIGGSFIELD_QUALITY["max_retries"])
            else:
                r = run_with_retries(gen, kind, aspect, j.get("profile")) if kind == "video" else run_with_retries(gen, kind, aspect, **finish_options)
        if r.get("ok") and j.get("film_take"):
            # This check runs before _finish. Reject the take without
            # automatically ordering a paid replacement.
            r["ok"] = False
            from . import film_edit
            order = j["film_take"]
            prior = [item["film_signature"] for item in _view().values()
                     if item.get("status") == "done" and item.get("film_signature")
                     and (item.get("film_take") or {}).get("id") == order["id"]
                     and all(item.get(k) == j.get(k) for k in ("tenant", "user", "for_client"))]
            try:
                signature = film_edit.inspect_generated(Path(r["path"]), order["seconds"], prior)
                _set(jid, film_signature=signature)
                r["ok"] = True
            except film_edit.EditError as exc:
                r["film_error"] = str(exc)
                r["attempts"][-1].update(ok=False, reasons=[str(exc)])
                Path(r["path"]).unlink(missing_ok=True)
        if r.get("ok") and kind == "video" and not j.get("shots") and j.get("requested_seconds"):
            from . import video_long
            fields = (_load().get(jid) or {}).get("sent_fields",{})
            try:
                video_long.verify(r["path"],j["requested_seconds"],aspect,
                                  bool(j.get("cinema_delivery")) or fields.get("sound")=="on")
            except Exception:
                r["ok"] = False
                r["attempts"].append({"ok":False, "reasons":["The complete video did not match the requested length, audio or size."]})
        if r.get("ok") and not Path(r["path"]).is_file():
            raise RenderUnconfirmed("The finished file could not be found.")
        if r.get("ok") and j.get("card_mid") and not j.get("shots"):
            from . import agent
            delivery = public({**j,"status":"done","progress":100,"stage":"Ready","file":Path(r["path"]).name})
            if not agent._late_event(j["card_mid"], {"t":"card","kind":"creative","job":delivery,
                                                       "at":j["card_at"], "_deliver_to":j["user"]}):
                _set(jid,undeliverable=True)
        if r.get("ok") and (_load().get(jid) or {}).get("undeliverable"):
            # Nowhere to show it: before _finish, so the passing attempt's hold is given back like a failed one.
            r["ok"] = False; r["undelivered"] = True
            Path(r["path"]).unlink(missing_ok=True)
        if r.get("ok") and not j.get("shots"):
            # Do not settle on a quality result alone. Persist the Library item first.
            _set(jid,status="done",file=Path(r["path"]).name,progress=100,stage="Ready")
            delivered = r.get("job_id")
    except MemberOutOfCredits as e:
        _set(jid, status="paused_for_credits", stage="Paused: out of credits", progress=0, need_credits=e.need, paused_at=time.time(),
             message=f"Paused, nothing lost. About {e.need:g} credits to finish. Top up or upgrade and it resumes by itself.")
        try:
            from . import db as _db; _db.audit("credits", "job_paused_for_credits", f"creative:{jid}", f"{e.need:g} credits")
        except Exception: pass
        return
    except NoCredits as e:
        _owner_alert("render_no_credits", "Ad renderer (HIGGSFIELD_API_KEY account) is out of credits: top it up. Members see a neutral message.")
        if _video_stop(jid, kind, j, "no_credits", e): return
        if j.get("fallback"): return _give_up(jid, kind, "no_credits", e)
        _fallback_log(jid, kind, "no_credits", e)
        _release_studio(jid)
        _set(jid, status="no_credits", stage="Renderer unavailable", progress=100, message=FRIENDLY["no_credits"]); return
    except M.NoKey as e:
        _owner_alert("render_no_key", "Ad renderer key (HIGGSFIELD_API_KEY) is missing. Members see a neutral message.")
        if _video_stop(jid, kind, j, "needs_key", type(e).__name__): return
        if j.get("fallback"): return _give_up(jid, kind, "needs_key", type(e).__name__)
        _fallback_log(jid, kind, "needs_key", type(e).__name__)
        _release_studio(jid)
        _set(jid, status="needs_key", stage="Ad generation not switched on", message=FRIENDLY["needs_key"]); return
    except M.SpendBlocked as e:              # Package 42: say plainly that paid generation is blocked and why
        code = getattr(e, "code", "") or ""
        why = _ledger_reason(code) if pro else "spend_blocked"
        _set(jid, spend_blocked=why or "spend_blocked")
        if presenter:   # no in-house stand-in for a presenter: a plain final state, the credit hold was already given back
            _fallback_log(jid, kind, why, f"{code}: {e}")
            _set(jid, status="cap" if why in ("member_cap", "global_cap") else "spend_blocked", stage="Not made", progress=100,
                 message=f"{_cap1(INHOUSE_WHY[_ledger_reason(code)])}. Nothing was charged."); return
        if _video_stop(jid, kind, j, why, f"{code}: {e}"): return
        if j.get("fallback"): return _give_up(jid, kind, why, f"{code}: {e}")
        _fallback_log(jid, kind, why, f"{code}: {e}")
        _release_studio(jid)
        _set(jid, status="spend_blocked", stage="Couldn't finish this one", progress=100, message=MEMBER_BLOCKED); return
    except Exception as e:                       # never a blank page: always a final, friendly state
        if _video_stop(jid, kind, j, "failed", f"{type(e).__name__}: {e}"): return
        if kind == "image" and _stop_rejected_image(jid): return
        if j.get("fallback"): return _give_up(jid, kind, "failed", f"{type(e).__name__}: {e}")
        _fallback_log(jid, kind, "failed", f"{type(e).__name__}: {e}")
        _release_studio(jid)
        _set(jid, status="failed", stage="Stopped", message=FRIENDLY["failed"], error=f"{type(e).__name__}"[:80]); return
    finally:
        _finish(delivered)
    if r.get("undelivered"): return _drop_undelivered(jid, kind)
    if any("NoKey" in " ".join(a.get("reasons", [])) for a in r.get("attempts", [])):
        if j.get("fallback"): return _give_up(jid, kind, "needs_key", "quality gate reported NoKey")
        _fallback_log(jid, kind, "needs_key", "quality gate reported NoKey")
        _set(jid, status="needs_key", stage="Ad generation not switched on", message=FRIENDLY["needs_key"]); return
    gate_log = [{"job_id": a.get("job_id"), "ok": a.get("ok"), "reasons": a.get("reasons", [])[:4]} for a in r["attempts"]]
    gate_why = "; ".join(str(x) for a in r.get("attempts") or [] for x in (a.get("reasons") or []))[:300]
    if not r["ok"]:
        gate_why = ((str((_load().get(jid) or {}).get("upstream_fail") or "") + " ") + gate_why).strip()
    if r["ok"]:
        ready = dict(status="done", stage="Ready", progress=100, file=Path(r["path"]).name, gate=gate_log, charged=1 if pro else j.get("charged"),
             studio_kept=True,
             message=("Ready: your AI presenter clip passed the quality check. It shows an AI-generated person, so label it as AI in your ad." if presenter
                      else "Ready. Passed the quality gate."))
        if j.get("shots"):
            _set(jid, status="checking", stage="Saving your film", progress=99, pending_film=ready)
        else:
            _set(jid, **ready)
            _save_project(jid, kind)
    elif _video_stop(jid, kind, j, "failed", gate_why or "quality gate"):
        _set(jid, gate=gate_log)
        if r.get("film_error"): _set(jid, message=r["film_error"])
        return
    elif j.get("fallback"):
        _set(jid, gate=gate_log); return _give_up(jid, kind, "failed", gate_why or "quality gate")
    else:
        _fallback_log(jid, kind, "failed", gate_why or "quality gate")
        _release_studio(jid)
        _set(jid, status="failed", stage="Didn't pass the quality gate", progress=100, message=FRIENDLY["failed"], gate=gate_log)


def run_xai(jid):
    """grokparity-v1: one real AI image on xAI (owner-enabled, capped per day). Any failure falls back to the in-house builder, labelled."""
    j = _load()[jid]
    C.FILES.mkdir(parents=True, exist_ok=True)
    _set(jid, status="generating", stage="Generating the AI image", progress=20, attempts_made=1)
    aspect = j.get("want_aspect") or j.get("aspect") or "1:1"
    try:
        out = M.xai_image(_provider_prompt(j), C.FILES / f"{jid}_1.png", aspect=aspect if aspect in M.XAI_ASPECTS else "1:1", member=j.get("tenant"))
    except M.XaiCap as e:
        return _give_up(jid, "image", "xai_cap", e)
    except M.SpendBlocked as e:              # Package 42: the in-house fallback is labelled with the plain reason
        _set(jid, spend_blocked=str(e)[:300]); return _give_up(jid, "image", "spend_blocked", f"{getattr(e, 'code', '')}: {e}")
    except Exception as e:
        _set(jid, error=f"xai:{type(e).__name__}"[:80]); return _give_up(jid, "image", "xai_failed", f"{type(e).__name__}: {e}")
    _set(jid, status="done", stage="Ready", progress=100, file=Path(out["path"]).name, source="xai",
         message=f"Made as a real AI image ({out['model']}, about ${out['usd']:.3f}).", spec={"model": out["model"], "usd": out["usd"]})

def _video_on():
    try: from . import media_video as V; return V.on()
    except Exception: return False

def _want_secs(j):
    """A clip length the member asked for ("a 2-second video"), else 6 s; clamped to the owner's max per clip."""
    m = re.search(r"\b(\d{1,2})[- ]?(?:s\b|secs?\b|seconds?\b)", f"{j.get('ask') or ''} {j.get('brief') or ''}", re.I)
    return int(m.group(1)) if m else 6

def _check_clip(path, aspect, seconds):
    """Reject missing, truncated, audio-only and incorrectly framed provider output before delivery."""
    import subprocess
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "V:0",
                        "-show_entries", "stream=width,height,duration:format=duration", "-of", "json", str(path)],
                       timeout=30, capture_output=True, check=True)
    meta = json.loads(r.stdout)
    stream = meta["streams"][0]
    duration = float(stream.get("duration") or meta["format"]["duration"])
    w, h = map(int, aspect.split(":"))
    if not 0.9 * seconds <= duration <= 1.1 * seconds or abs(stream["width"] * h / (stream["height"] * w) - 1) > .05:
        raise ValueError("Video length or framing does not match the order")


def run_xai_video(jid):
    """Render and verify one real AI clip. A motion fallback requires explicit opt-in."""
    from . import media_video as V
    j = _load()[jid]
    C.FILES.mkdir(parents=True, exist_ok=True)
    _set(jid, status="generating", stage="Generating the AI video (about a minute)", progress=20, attempts_made=1)
    aspect = j.get("want_aspect") or j.get("aspect") or "9:16"
    if aspect not in V.ASPECTS: aspect = "9:16"
    try:
        out = V.generate(_provider_prompt(j), C.FILES / f"{jid}_1.mp4", seconds=_want_secs(j), aspect=aspect,
                         wait_s=420, member=j.get("tenant") or "owner", check_output=_check_clip)
    except V.VideoCap as e:
        _set(jid, cap_note=str(e)[:200]); return _give_up(jid, "video", "xai_video_cap", e)
    except Exception as e:
        _set(jid, error=f"xai_video:{type(e).__name__}"[:80]); return _give_up(jid, "video", "xai_video_failed", f"{type(e).__name__}: {e}")
    _set(jid, status="done", stage="Ready", progress=100, file=Path(out["path"]).name, source="xai_video", aspect=aspect, secs=out["seconds"],
         message=f"Made as a real AI video ({out['model']}, {out['seconds']} s at {out['resolution']}, about ${out['usd']:.2f}).",
         spec={"model": out["model"], "usd": out["usd"], "seconds": out["seconds"], "resolution": out["resolution"]})

def _copy_for(j):
    """The written copy for an in-house ad: the job's own copy, or written now from the brief + saved profile."""
    from . import inhouse_ad as I
    if j.get("product_brief"):
        profile = j["product_brief"]
        base = I.brief_copy(profile, I.default_copy(profile["offer"], profile["niche"]))
        if not base.get("grounded"):
            raise I.RenderFailed("needs_brief", "Check the product name and try again.")
        return I.norm_copy(j.get("copy") or {}, base)
    if j.get("chat_still") and j.get("copy", {}).get("headline"):
        # Chat supplies only the display lines. A generic default for the other
        # fields would change the offer on the progress card and the export.
        from . import ad_direction
        brief = j["copy"]
        facts = ad_direction.facts(j["user"])
        base = I.brief_copy(facts, I.default_copy())
        if not base.get("grounded"):
            base = I.brief_copy({"offer": brief["headline"]}, I.default_copy())
        if not base.get("grounded"):
            raise I.RenderFailed("needs_brief", "Add the offer name and try again.")
        lines = I.norm_copy(brief, base)
        cuts = list(dict.fromkeys([lines["headline"], *lines["bullets"]]))
        lines["hook_lines"] = [line for line in cuts if line != lines["cta"]] + [lines["cta"]]
        lines["vo"] = " ".join(x if x.endswith("?") else x + "." for x in lines["hook_lines"])
        return lines
    if isinstance(j.get("copy"), dict) and j["copy"].get("headline"): return I.norm_copy(j["copy"])
    prof, ctx = {}, ""
    try:
        from . import mbang
        prof = member_context.profile(j.get("user") or "-"); ctx = mbang._context(j.get("user") or "-")
    except Exception: pass
    from . import ad_direction
    confirmed = ad_direction.facts(j.get("user") or "-")
    from . import market_patterns
    structure = market_patterns.direction(market_patterns.collect(j.get("user"), confirmed, j.get("ask") or ""))
    if structure:
        confirmed["structure_guidance"] = structure
    c, _ = I.write_copy(j["kind"], ((j.get("ask") or "") + "\nCREATIVE IDEA: " + (j.get("brief") or "")).strip(), ctx, str(prof.get("offer") or "the programme"), str(prof.get("niche") or __import__("operator_ai.business_fit", fromlist=["x"]).audience(prof, default="business owners")), profile=confirmed)
    return c

def _copy_charged(j, jid):
    """P0-04 / AG-40: write the copy inside its own charge box, so "N credits were used to write the copy" counts only this job's own
    ledger row. The old way (balance before minus after) also counted any other job or chat spending at the same time."""
    from . import usage
    with usage.one_charge("copy", label=f"Ad copy ({jid})") as box:
        copy = _copy_for(j)
    return copy, round(float((box or {}).get("credits") or 0), 2)

_INHOUSE_SEM = threading.BoundedSemaphore(max(1, int(os.environ.get("OPERATOR_INHOUSE_RENDERS", "2") or 2)))

def run_inhouse(jid, reason=None):
    """At most OPERATOR_INHOUSE_RENDERS (default 2) in-house renders at once box-wide: each is a headless Chrome (+ ffmpeg), so a launch-night
    burst queues instead of exhausting memory. Waiting jobs show 'Queued to render in-house'."""
    try:
        from . import member_context as mc
        j = _load()[jid]
        cid = j.get("for_client")
        token = mc.FOR_CLIENT.set(cid)
        try:
            if cid:
                try: mc._client(j["user"], cid)
                except LookupError:
                    _set(jid, status="failed", stage="Stopped", progress=100, message="This client is no longer available.")
                    return
            with _INHOUSE_SEM: return _run_inhouse(jid, reason)
        finally:
            mc.FOR_CLIENT.reset(token)
    finally:
        try: reconcile_turn(jid)   # P0-03: the turn's receipt now equals what this render really cost
        except Exception: pass

def _run_inhouse(jid, reason=None):
    """Higgsfield couldn't render: lay the ad out in-house (designed templates + headless Chrome; ffmpeg for motion). Honest label, never 'Higgsfield'."""
    from . import inhouse_ad as I
    j = _load()[jid]; reason = reason or j.get("reason") or "no_credits"
    if j.get("undeliverable"): return _drop_undelivered(jid, j.get("kind"))   # no card to show it on: no in-house stand-in, no charge
    why = INHOUSE_WHY.get(reason, "the professional renderer couldn't render it")
    _set(jid, status="generating", source="inhouse", reason=reason, progress=15, settings=_inhouse_settings(j.get("want_aspect") or j.get("aspect")),
         stage=("Writing the hook and captions" if j["kind"] == "video" else "Writing the copy and laying out the ad") + " in-house")
    try:
        copy, copy_cr = _copy_charged(j, jid)   # P0-04 / AG-40: this job's own charge, never the workspace balance drop
        _set(jid, copy=copy, copy_credits=copy_cr, progress=35, stage="Rendering the motion ad, frame by frame" if j["kind"] == "video" else "Designing it in 3 sizes with alternate layouts")
        previous = [x for x in _view().values() if x.get("source") == "inhouse" and x.get("kind") == "image"
                    and x.get("status") == "done" and x.get("user") == j.get("user")
                    and x.get("for_client") == j.get("for_client") and x.get("tenant") == j.get("tenant")]
        sizes = I.VIDEO_SIZES if j["kind"] == "video" else I.SIZES
        aspect = j.get("want_aspect") if j.get("want_aspect") in sizes else ("9:16" if j["kind"] == "video" else ("4:5" if j.get("aspect") not in I.SIZES else j["aspect"]))
        kit = I.D.kit(j.get("user"))
        order, note = I.D.research_order()
        layout = I.D.lead_layout(copy, kit, order, note, previous)
        from . import carousel_copy as _ccn, ctx_scope
        with ctx_scope.scoped(I.SLIDES):
            I.SLIDES.set(_ccn.count(str(j.get("ask") or "")) if j["kind"] == "carousel" else 0)   # v5 P1-4: "5 slides" is five, cover and end card included
            out = I.make(j["kind"], aspect, copy, jid, layout=layout, dur=I.want_secs(j.get("ask")), user=j.get("user"), kit=kit)
    except Exception as e:   # fix 13 Nov: the real reason (type + plain sentence), never "hit a snag"; credits were given back by inhouse_ad.make
        code, text = I.explain(e)
        _set(jid, status="failed", stage="Stopped", progress=100, error=f"inhouse:{code}"[:80], fail={"type": code, "text": text, "charged": 0},
             message="No ad was made: " + _itemise(text, _copy_spent(jid))
                     + (" Press Make another to try again." if code not in ("out_of_credits", "payments_paused", "daily_limit") else ""))
        return
    _set(jid, status="done", progress=100, stage="Ready", file=out["file"], variants=out.get("variants") or [], spec=out["spec"], secs=out.get("secs"), layout=out.get("layout"),
         aspect=out.get("aspect") or aspect, copy=out["copy"], renderer=out.get("renderer"), renderer_note=out.get("renderer_note"),
         sha256=I._sha(I.C.FILES / out["file"]) if out.get("file") else None, charged=out.get("charged", 1), duplicate_of=out.get("duplicate_of"), slides=out.get("slides"),
         message=(f"This came out identical to an ad you already have ({out['duplicate_of']}), so it wasn't charged. " if out.get("duplicate_of") else "") + (f"Made in-house in the simple layout, because {out['renderer_note'][:1].lower() + out['renderer_note'][1:].rstrip('.')}. Built from your copy, ready to run."
                  if out.get("renderer") == "basic" and out.get("renderer_note") else"Designed in-house from your copy with real type, ready to run." if reason == "inhouse" else
                  f"{(j.get('cap_note') or why)[:1].upper() + (j.get('cap_note') or why)[1:]}, so this is an in-house motion ad instead: built from your copy with real type, ready to run." if reason in ("xai_video_cap", "xai_video_failed") else
                  f"Made in-house ({why}). Built from your copy with real type, ready to run."))


def reconcile_turn(jid):
    """P0-03 / AG-26: the chat turn that started this render put turn_credits on its receipt. Once the job has ended, move that receipt
    to what the job really cost (its own copy charge + the render if it was charged), so receipt = ledger. Runs once per job."""
    j = _view().get(jid) or {}
    mid, booked = j.get("turn_mid"), float(j.get("turn_credits") or 0)
    if not mid or j.get("turn_reconciled") or j.get("status") not in ("done", "failed", "needs_key", "busy", "cap", "no_credits", "needs_credits", "canceled", "spend_blocked"): return False
    actual = float(j.get("copy_credits") or 0)
    if j.get("status") == "done" and j.get("charged", 1):
        try:
            from . import credits as _cr
            from . import media_credits as MC
            if j.get("settled_credits") is not None:
                actual += float(j["settled_credits"])
            elif j.get("kind") in ("video", "presenter"):
                actual += float(j.get("credit_estimate") or MC.video_credits(j.get("seconds") or j.get("requested_seconds") or 15))
            elif j.get("kind") == "image":
                actual += float(MC.image_credits()) if (_cr._charged() and _cr._v2()) else 0.0
            else:
                actual += float(_cr.cost("media_render", 1)) if (_cr._charged() and _cr._v2()) else 0.0
        except Exception: pass
    _set(jid, turn_reconciled=True)
    try:
        from . import agent
        agent.receipt_adjust(mid, round(actual - booked, 2))
    except Exception as e:
        from . import ops_alerts; ops_alerts.report("creative_jobs.reconcile_turn", e)
    return True

def _copy_spent(jid):
    """P0-04 / AG-40: the copy write's own charge (set by _copy_charged); 0 when the copy was never written. Never a balance drop."""
    return (_view().get(jid) or {}).get("copy_credits") or 0


def _bal():
    try:
        from . import credits as _cr
        if not _cr._charged(): return None
        bb = _cr.balance(); return float(bb.get("available", bb.get("balance")) or 0)   # LB-07: spendable now
    except Exception: return None


def _itemise(text, copy_cr):
    """Fix prompt v2 (ledger wording): never say "Nothing was charged" when writing the copy used credits. The render itself is never
    charged on a failure; the copy debit, if any, is named with its amount (it is in Credits history too)."""
    t = text[:1].lower() + text[1:]
    try:
        from . import credits as _cr
        from . import media_credits as MC
        rc = MC.image_credits() if _cr._charged() else 0
    except Exception: rc = 0
    render = f"The render was not charged ({rc:g} credits)." if rc else "The render was not charged."
    t = re.sub(r"\s*Nothing was charged(?: for it)?\.?", "", t).rstrip()
    t = (t + ("" if t.endswith(".") else ".")) + " " + render
    if copy_cr and copy_cr > 0: t += f" {copy_cr:g} credits were used to write the copy."
    elif not rc: t += " Nothing was charged for it."
    return t


def mine(limit=60, *, for_client=None):
    """Fix 13 Nov v2 (I-2): this workspace's own jobs, newest first (a member workspace: jobs stamped with its tenant id; the owner's
    workspace: jobs with no tenant). Never another workspace's."""
    tid = _tenant_id()
    rows = [j for j in _view().values() if (j.get("tenant") == tid if tid else not j.get("tenant"))]
    # Scope before pagination. None retains the workspace collection for existing callers.
    if for_client is not None:
        rows = [j for j in rows if (j.get("for_client") or "") == for_client]
    return [public(j) for j in sorted(rows, key=lambda j: -j.get("created", 0))[:limit]]
