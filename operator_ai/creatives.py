"""Ad creative generation (images + short video). Higgsfield is the ONLY provider (media_providers guards every other path).

Two ways to run, both at the locked HIGGSFIELD_QUALITY settings and both behind creative_gate (status, file, resolution,
aspect, blank/corrupt, ffprobe for video; retry ladder up to max_retries, then an honest failure, never a bad file):
- IN-APP (primary): the "Generate image ad" / "Generate video ad" buttons (Ads ops) call POST /api/mbang/creatives/generate.
  creative_jobs.start() runs a NEW background job per press against Higgsfield's public API (https://api.higgsfield.ai,
  header "Authorization: Key KEY_ID:KEY_SECRET") using env HIGGSFIELD_API_KEY="KEY_ID:KEY_SECRET" (or HF_API_KEY_ID +
  HF_API_KEY_SECRET). No key -> a friendly "needs_key" state, no network call.
- RUNNER (fallback): queue() stores jobs in DATA_DIR/creatives/queue.json; a box agent (scripts/creative_runner.md) generates
  them through the user-Higgsfield connector and imports them with scripts/creatives_import.py (which runs the same gate).
- SHOW: section() lists finished files under the ads deliverable; /api/mbang/creatives serves them to signed-in users.
Rules on every prompt: no income claims beyond the headline range, no testimonials, no real people's likeness, no named people."""
from . import plurals as _pl
import json
import re
import time
from pathlib import Path
from .config import DATA_DIR

# Locked Higgsfield quality for EVERY ad image/video job (checked with models_explore + get_cost on this account, 29 Oct 2026).
# Max tier of the best models available; no fast / lite / turbo / std / draft modes. The runner must send exactly these params.
HIGGSFIELD_QUALITY = {
    "image": {"model": "gpt_image_2_5", "params": {"quality": "max", "resolution": "4k", "variant": "flare"},
              "why": "best text rendering + typography on the account; top quality tier (low<medium<high<xhigh<max) at its top resolution",
              "aspects": ["1:1", "4:5", "9:16", "16:9"], "min_long_side": 3000, "min_long_side_by_aspect": {"1:1": 2880}, "credits": 15.0,
              "retry_ladder": [{"variant": "sunburst"}, {"variant": "flare"}]},
    "video": {"model": "kling3_0", "params": {"mode": "std", "duration": 10, "sound": "on", "multi_shots": False},
              "why": "Kling 3.0, 9:16, 10s with sound and a continuous shot. 4K only when the plan includes it and the member picks it. "
                     "An on-screen presenter is allowed only when clearly AI-generated.",
              "aspects": ["9:16", "16:9", "1:1"], "min_short_side": 1080, "min_duration": 4.5, "credits": 30.0,
              "retry_ladder": [{}, {}]},
    "max_retries": 2,
    "use_unlim": False,
}
BANNED_MODES = re.compile(r"\b(?:low|medium|std|standard|fast|turbo|lite|flash|draft|preview|480p|720p|1k)\b", re.I)

# Video quality profiles (billing v2 B3). 1080p is the default: Kling 3.0 std (or pro if the owner picks it). std/pro are allowed
# for the 1080p profile ONLY; images and the 4K profile keep the BANNED_MODES rule.
VIDEO_PROFILES = {
    "1080p": {"mode": "std", "modes": ("std", "pro"), "action": "video_1080p", "min_short_side": 1080, "label": "1080p"},
    "4k": {"mode": "4k", "modes": ("4k",), "action": "video_4k", "min_short_side": 2000, "label": "4K"},
}
DEFAULT_VIDEO_PROFILE = "1080p"


def profile_for_mode(mode):
    return "4k" if str(mode or "").lower() == "4k" else DEFAULT_VIDEO_PROFILE


def pick_video_profile(want=None):
    """4K only when the member asks for it AND the plan includes video_4k (the owner workspace, never charged, may pick it)."""
    if str(want or "").strip().lower() not in ("4k", "2160p", "uhd"): return DEFAULT_VIDEO_PROFILE
    try:
        from . import credits, price_book
        if not price_book.flag("video_4k_enabled"): return DEFAULT_VIDEO_PROFILE   # owner switch (B14 flags)
        if not credits._charged(): return "4k"
        return "4k" if price_book.features(credits._wallet()["plan"]).get("video_4k") else DEFAULT_VIDEO_PROFILE
    except Exception:
        return DEFAULT_VIDEO_PROFILE


def locked(kind, aspect=None, profile=None, mode=None):
    """Exact Higgsfield params for a job. Raises if someone tries to lower quality (std/pro only on the 1080p video profile)."""
    q = HIGGSFIELD_QUALITY[kind]
    a = aspect or q["aspects"][0]
    if a not in q["aspects"]: raise ValueError(f"aspect {a} not supported for {kind}")
    params = dict(q["params"])
    if kind == "video":
        name = profile or (profile_for_mode(mode) if mode else DEFAULT_VIDEO_PROFILE)
        if name not in VIDEO_PROFILES: raise ValueError(f"no such video profile {name}")
        prof = VIDEO_PROFILES[name]; params["mode"] = mode or prof["mode"]
        if params["mode"] not in prof["modes"]: raise ValueError(f"mode {params['mode']} is not allowed for the {name} profile")
        p = {"model": q["model"], "aspect_ratio": a, **params, "profile": name, "use_unlim": False}
        bad = [f"{k}={v}" for k, v in params.items() if k != "mode" and isinstance(v, str) and BANNED_MODES.search(v)]
    else:
        p = {"model": q["model"], "aspect_ratio": a, **params, "use_unlim": False}
        bad = [f"{k}={v}" for k, v in params.items() if isinstance(v, str) and BANNED_MODES.search(v)]
    if bad: raise ValueError("locked quality must not use fast/low modes: " + ", ".join(bad))
    return p

ROOT = DATA_DIR / "creatives"
FILES = ROOT / "files"
QUEUE = ROOT / "queue.json"
SNAP = Path(__file__).parent / "fixtures" / "creatives_2026-10-29.json"
SAFE = " No people, no faces, no real person's likeness, no brand logos, no testimonials, no income figures except the headline. An on-screen presenter must be clearly AI-generated, never a real person."
_BANNED = re.compile(r"mbang|m-bang|haynes|fladlien|devin|testimonial|guarantee(?:d)? (?:income|results)", re.I)

def _load(p, d):
    try: return json.loads(Path(p).read_text())
    except (OSError, ValueError): return d

def queue(briefs, kind="image", run_id=None, aspect=None):
    """Queue creative jobs from deliverable briefs. Prompts are scrubbed of names/claims and get the safety suffix."""
    ROOT.mkdir(parents=True, exist_ok=True)
    q = _load(QUEUE, [])
    ids = []
    for b in [str(x) for x in briefs if str(x).strip()][:4]:
        jid = f"cr{int(time.time()*1000)}{len(q)}"
        lk = locked(kind, aspect if aspect in HIGGSFIELD_QUALITY[kind]["aspects"] else None)
        q.append({"id": jid, "kind": kind, "aspect": lk["aspect_ratio"], "higgsfield": lk, "prompt": _BANNED.sub("", b)[:900] + SAFE, "status": "queued", "run_id": run_id, "created": time.time()})
        ids.append(jid)
    QUEUE.write_text(json.dumps(q, indent=1))
    return ids

def pending(): return [j for j in _load(QUEUE, []) if j.get("status") == "queued"]

def done(demo=False):
    """demo=True (owner's own workspace only): fall back to the shared example pack. Members and client workspaces never get it
    (stress test 12 Nov: members saw a '$50k-$100k/month' pack that wasn't theirs)."""
    live = [j for j in _load(QUEUE, []) if j.get("status") == "done" and j.get("file")]
    return live or (_load(SNAP, []) if demo else [])

def mark(jid, **kw):
    q = _load(QUEUE, [])
    for j in q:
        if j["id"] == jid: j.update(kw)
    QUEUE.write_text(json.dumps(q, indent=1))

def path(name):
    """Resolve a finished creative file by bare name (no traversal)."""
    if not re.fullmatch(r"[\w.-]{1,120}", name or ""): return None
    from . import whitelabel as _wl   # master prompt I-4: "ad-…" names shown to members also find the old "hf…" files
    for nm in dict.fromkeys([name, _wl.legacy_id(name)]):
        for d in (FILES, Path(__file__).parent / "static" / "creatives"):
            p = d / nm
            if p.is_file(): return p
    return None

def section(limit=6, *, workspace=False):
    """The operator inventory includes model details. Workspace drafts only link to the finished files."""
    rows = done()[:limit]
    if not rows: return ""
    md = ["## Sample creatives" if workspace else "## Sample creatives · Higgsfield", "", "_Created for an example coaching offer. Not live, not uploaded to any ad account._", ""]
    for j in rows:
        tag = "quality-gated" if (j.get("gate") or {}).get("ok") else "draft made before the quality lock, not ad-ready"
        if workspace:
            from . import member_face
            label = member_face.presentation(j.get("title") or j["kind"])
            md.append(f"- **{label}** ({j['kind']}, {j.get('aspect','')}, {tag}) — [Open creative](/api/assistant/creatives/{j['file']})")
            continue
        md.append(f"- **{j.get('title') or j['kind']}** ({j['kind']}, {j.get('aspect','')}, {j.get('model','')}, {tag}): `/api/assistant/creatives/{j['file']}`")
    q = pending()
    if q and not workspace: md += ["", f"_{_pl.n(len(q), 'more creative job')} queued for the box-side runner._"]
    return "\n".join(md) + "\n"
