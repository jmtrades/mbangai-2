"""In-app Higgsfield generation jobs: every press of "Generate image ad" / "Generate video ad" starts a NEW job.

Flow (background thread, one job per press, fresh Idempotency-Key per attempt, never a cached file):
  queued -> generating (submit to Higgsfield public API at the locked max settings, poll status with 2s->10s backoff)
  -> checking (download + creative_gate) -> done | failed.  A failed gate retries up to max_retries with the retry ladder,
  then fails honestly; nothing below the gate is ever shown.  No key -> status "needs_key" with a friendly message.
Safety: one running job per kind, a daily cap (HIGGSFIELD_DAILY_MAX, default 12), scrubbed prompts with the SAFE suffix."""
import json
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
FRIENDLY = {
    "needs_key": "Ad generation isn't switched on yet. An admin needs to add the Higgsfield API key (HIGGSFIELD_API_KEY) in Settings. Your brief is saved, so press the button again once it's added.",
    "failed": "This one didn't come out at ad quality, so we didn't keep it. Nothing low-quality was saved. Press the button to try a fresh one.",
    "busy": "One is already being made. It will show here when it's ready.",
    "no_credits": "The Higgsfield account behind ad generation is out of credits, so nothing was rendered. The script and brief are saved: once an admin tops up Higgsfield, press Generate another.",
    "cap": "Today's generation limit is reached. Try again tomorrow, or ask an admin to raise HIGGSFIELD_DAILY_MAX.",
}
DEFAULT = {
    "image": ["Scroll-stopping ad image for an online coaching programme: a calm, confident home office at golden hour, laptop showing a simple growth chart, bold headline space at top, premium editorial photography, high contrast.",
              "Bold typographic ad image: 'Build a $50k–$100k/month coaching business' in clean modern type on a rich gradient background with subtle geometric shapes, premium and minimal.",
              "Ad image for a free training webinar: a bright, modern desk set-up with notebook and coffee, warm light, clear empty space for a headline, magazine-quality photo."],
    "video": ["Five-second vertical ad: slow cinematic push-in on a sunlit modern home office, laptop screen glowing with a rising chart, warm golden light, premium commercial look.",
              "Five-second ad: smooth tracking shot across a tidy creative workspace at sunrise, notebook pages turning in a light breeze, calm and aspirational, high-end commercial film.",
              "Five-second ad: abstract premium motion graphics feel, light streaks forming an upward arrow over a deep blue background, clean and modern."],
}

def _load(): return C._load(JOBS, {})
def _save(d):
    C.ROOT.mkdir(parents=True, exist_ok=True)
    tmp = JOBS.with_suffix(".tmp"); tmp.write_text(json.dumps(d, indent=1)); os.replace(tmp, JOBS)
def _set(jid, **kw):
    with _LOCK:
        d = _load(); j = d.get(jid, {}); j.update(kw, updated=time.time()); d[jid] = j; _save(d); return j

def public(j):
    """What the UI sees: no prompt internals beyond the brief, never credentials."""
    keep = ("id", "kind", "aspect", "status", "stage", "progress", "message", "file", "created", "updated", "attempts_made", "brief", "settings")
    out = {k: j.get(k) for k in keep if k in j}
    if j.get("file"): out["url"] = f"/api/mbang/creatives/{j['file']}"
    return out

def get(jid): j = _load().get(jid); return public(j) if j else None
def recent(limit=10): return [public(j) for j in sorted(_load().values(), key=lambda j: -j.get("created", 0))[:limit]]

def start(kind, aspect=None, prompt=None, user="-", sync=False):
    if kind not in ("image", "video"): raise ValueError("kind must be image or video")
    q = C.HIGGSFIELD_QUALITY[kind]
    aspect = aspect if aspect in M.API_ASPECTS[kind] and aspect in q["aspects"] else ("1:1" if kind == "image" else "9:16")
    brief = (prompt or "").strip() or random.choice(DEFAULT[kind])
    jid = f"hf{int(time.time()*1000)}{random.randint(100, 999)}"
    base = {"id": jid, "kind": kind, "aspect": aspect, "brief": C._BANNED.sub("", brief)[:900], "user": user, "created": time.time(),
            "settings": {k: v for k, v in C.locked(kind, aspect).items() if k != "use_unlim"}, "attempts_made": 0, "progress": 0}
    with _LOCK:
        d = _load(); today = time.strftime("%Y-%m-%d")
        if not M.configured():
            j = {**base, "status": "needs_key", "stage": "Higgsfield key missing", "message": FRIENDLY["needs_key"]}
        elif any(x.get("kind") == kind and x.get("status") in ("queued", "generating", "checking") and time.time() - x.get("updated", 0) < TIMEOUT[kind] * 3 for x in d.values()):
            j = {**base, "status": "busy", "stage": "Already generating", "message": FRIENDLY["busy"]}
        elif any(x.get("status") == "no_credits" and time.time() - x.get("updated", 0) < NOCRED_COOLDOWN for x in d.values()):
            j = {**base, "status": "no_credits", "stage": "Higgsfield is out of credits", "message": FRIENDLY["no_credits"], "updated": time.time()}
        elif sum(1 for x in d.values() if time.strftime("%Y-%m-%d", time.localtime(x.get("created", 0))) == today and x.get("status") not in ("needs_key", "busy", "cap", "no_credits")) >= int(os.environ.get("HIGGSFIELD_DAILY_MAX", "12")):
            j = {**base, "status": "cap", "stage": "Daily limit reached", "message": FRIENDLY["cap"]}
        else:
            j = {**base, "status": "queued", "stage": "Queued", "message": "Generating…", "updated": time.time()}
        d[jid] = j; _save(d)
    if j["status"] == "queued":
        if sync: run(jid)
        else: threading.Thread(target=run, args=(jid,), daemon=True, name=f"higgsfield-{jid}").start()
    return get(jid)

class NoCredits(Exception):
    abort = True   # creative_gate stops the retry ladder: retrying can't succeed until the balance is topped up

CREDIT_RX = __import__("re").compile(r"credit balance|insufficient (credit|fund|balance)|top up|payment required|\b402\b", __import__("re").I)
NOCRED_COOLDOWN = 600

def _poll(jid, kind, request_id, n):
    t0, delay = time.time(), 2.0
    while True:
        s = M.status(request_id); st = s.get("status")
        el = time.time() - t0
        _set(jid, stage=f"Generating on Higgsfield ({st or 'working'})", progress=min(90, 10 + int(80 * el / (TIMEOUT[kind] * 0.5))))
        if st in M.TERMINAL: return s
        if el > TIMEOUT[kind]: return {"status": "timeout"}
        _SLEEP(delay + random.uniform(0, 0.5)); delay = min(delay * 1.5, 10.0)

def run(jid):
    j = _load()[jid]; kind, aspect, n = j["kind"], j["aspect"], {"i": 0}
    prompt = j["brief"] + C.SAFE
    C.FILES.mkdir(parents=True, exist_ok=True)
    from .creative_gate import run_with_retries

    def gen(params):
        n["i"] += 1
        _set(jid, status="generating", stage=f"Submitting to Higgsfield (attempt {n['i']})", attempts_made=n["i"], progress=5)
        sub = M.submit(kind, params, prompt, idem=str(uuid.uuid4()))
        s = _poll(jid, kind, sub["request_id"], n["i"])
        if s.get("status") != "completed":
            if CREDIT_RX.search(str(s.get("error") or "")): raise NoCredits(str(s.get("error"))[:200])
            return (None, s.get("status"), sub["request_id"])
        url = M.output_url(s)
        if not url: return (None, "no_output", sub["request_id"])
        _set(jid, status="checking", stage="Checking quality", progress=92)
        ext = Path(url.split("?")[0]).suffix.lower().lstrip(".")
        ext = ext if ext in (("mp4", "mov", "webm") if kind == "video" else ("png", "jpg", "jpeg", "webp")) else ("mp4" if kind == "video" else "png")
        dest = C.FILES / f"{jid}_{n['i']}.{ext}"
        return (M.download(url, dest), "completed", sub["request_id"])

    try:
        r = run_with_retries(gen, kind, aspect)
    except NoCredits:
        _set(jid, status="no_credits", stage="Higgsfield is out of credits", progress=100, message=FRIENDLY["no_credits"]); return
    except M.NoKey:
        _set(jid, status="needs_key", stage="Higgsfield key missing", message=FRIENDLY["needs_key"]); return
    except Exception as e:                       # never a blank page: always a final, friendly state
        _set(jid, status="failed", stage="Stopped", message=FRIENDLY["failed"], error=f"{type(e).__name__}"[:80]); return
    if any("NoKey" in " ".join(a.get("reasons", [])) for a in r.get("attempts", [])):
        _set(jid, status="needs_key", stage="Higgsfield key missing", message=FRIENDLY["needs_key"]); return
    gate_log = [{"job_id": a.get("job_id"), "ok": a.get("ok"), "reasons": a.get("reasons", [])[:4]} for a in r["attempts"]]
    if r["ok"]:
        _set(jid, status="done", stage="Ready", progress=100, file=Path(r["path"]).name, message="Ready. Passed the quality gate.", gate=gate_log)
    else:
        _set(jid, status="failed", stage="Didn't pass the quality gate", progress=100, message=FRIENDLY["failed"], gate=gate_log)
