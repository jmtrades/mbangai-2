"""Phase 1B: a member's OWN footage -> an ad pack, with the cost shown and confirmed before anything renders.

Built on video_ads.py (probe, word-timed transcript, hooks, 15/30/60s hook-first cuts, 9:16 / 4:5 / 1:1, burned-in captions). This adds:
  - a cost step: after the fast analysis the package waits ("awaiting_confirm") with a quote; nothing renders until the member taps
    Go ahead (cost_confirm 409 dialog for 100+ credits), credits are HELD for the ads asked for and SETTLED per ad that really rendered;
  - finishing: an intro still taken from THEIR footage with the hook text, b-roll cutaways from their own library (their other uploads),
    a music bed (their own audio upload, or a simple generated pad), their logo, and an end card with the call to action;
  - a parts list per ad saying which parts are theirs and which were made by MBang AI;
  - a filming script + shot list + tips when they'd rather record something new.

What is never done: their voice is never re-synthesised, re-timed inside a word or replaced; no new words are put in their mouth (captions are
their own transcript); their face is never altered or generated. Edits are cuts only (hook moved first, fillers and dead air removed), plus
things laid over or around their footage, each one labelled. Footage stays in the member's own workspace folder and is never offered to
any other workspace (video_ads._mine + the per-tenant scope_dir).
"""
import json, os, re, shutil, tempfile, textwrap, threading, time
from . import member_context   # P9 #13: the one member-context contract
from pathlib import Path
from . import video_ads as VA

ACTION = "footage_ad"
INTRO_SECS = 1.6
END_SECS = 2.5
BROLL_SECS = 1.8
MUSIC_VOL = 0.07
LIMITS = {"max_bytes": VA.MAX_BYTES, "max_minutes": VA.MAX_SECS // 60, "min_seconds": int(VA.MIN_SECS),
          "formats": sorted(VA.VIDEO_EXT), "note": "MP4 or MOV with sound, up to 1 GB. Only the first 15 minutes are used."}
MUSIC_CHOICES = ("none", "generated", "library")
INTRO_CHOICES = ("none", "frame")
BROLL_CHOICES = ("none", "library")


class FootageError(Exception):
    def __init__(self, msg, status=400, kind="error"):
        super().__init__(msg); self.msg, self.status, self.kind = msg, status, kind


# ------------------------------------------------------------------ the member's own library (same workspace, same member)
def _uploads_dir(user):
    from . import uploads
    return uploads._dir(user)

def _chat_scope(user, pkg):
    """New chat edits can use additional media only from the same private conversation."""
    if not pkg or not pkg.get("chat_media"):
        return None  # pre-existing packages and the standalone member library
    from . import db
    tid = pkg.get("thread_id")
    if not tid or user != pkg.get("user"):
        return set()
    rows = db.q("""SELECT m.meta FROM messages m JOIN threads t ON t.id=m.thread_id
                   WHERE t.id=? AND t.username=? AND m.role='user' AND m.meta LIKE '%"attachments"%'
                   ORDER BY m.id DESC LIMIT 40""", (tid, user))
    allowed = set()
    for row in rows:
        try:
            files = json.loads(row["meta"]).get("attachments")
        except (TypeError, ValueError, AttributeError):
            continue
        for item in files if isinstance(files, list) else []:
            if isinstance(item, dict) and item.get("owner") == user and isinstance(item.get("id"), str):
                allowed.add(item["id"])
    return allowed


def library(user, exclude=None, pkg=None):
    """Their other uploaded videos (b-roll) and audio (music), newest first. Only this member's folder in this workspace."""
    scope = _chat_scope(user, pkg)
    vids, auds = [], []
    try: d = _uploads_dir(user)
    except Exception: return {"video": [], "audio": []}
    for meta in sorted(d.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
        if not re.fullmatch(r"[a-f0-9]{18}", meta.stem) or (scope is not None and meta.stem not in scope):
            continue
        try: m = json.loads(meta.read_text())
        except Exception: continue
        if not isinstance(m, dict) or meta.stem != m.get("id"):
            continue
        fid, ext = m.get("id"), str(m.get("ext") or "").lower()
        if ext not in VA.VIDEO_EXT | VA.AUDIO_EXT: continue
        if not fid or fid == exclude: continue
        f = d / f"{fid}.{ext}"
        if not f.exists(): continue
        row = {"id": fid, "name": m.get("name") or f.name, "secs": m.get("secs"), "path": str(f)}
        if ext in VA.VIDEO_EXT and m.get("video", True): vids.append(row)
        elif ext in VA.AUDIO_EXT or (ext in VA.VIDEO_EXT and m.get("video") is False): auds.append(row)
    return {"video": vids[:6], "audio": auds[:6]}

def _logo(user, pkg=None):
    """The newest image this member uploaded that is named or described as a logo (same rule as ad_design.assets), as a file path."""
    try:
        from . import ad_design, uploads as U
        scope = _chat_scope(user, pkg)
        for j in sorted(_uploads_dir(user).glob("*.json"), key=lambda x: x.stat().st_mtime, reverse=True)[:40]:
            if not re.fullmatch(r"[a-f0-9]{18}", j.stem) or (scope is not None and j.stem not in scope):
                continue
            try: m = json.loads(j.read_text())
            except Exception: continue
            if m.get("kind") != "image": continue
            if ad_design._LOGO.search(m.get("name") or "") or re.search(r"logo", m.get("name") or "", re.I) or re.search(r"\blogo\b", (m.get("text") or "")[:600], re.I):
                fp = U.file_path(user, m.get("id"))
                if fp and Path(fp).exists(): return str(fp)
    except Exception: pass
    return None

def _profile(user):
    try:
        return member_context.profile(user) or {}
    except Exception: return {}


# ------------------------------------------------------------------ cost
def _todo(pkg, only=None):
    return [v for v in pkg.get("variants", []) if v.get("status") in ("queued", "failed", "not_selected") and (only is None or v["key"] in only)]

def quote(pkg, only=None):
    from . import cost_confirm, credits, price_book
    n = len(_todo(pkg, only))
    try:
        charged = bool(credits._charged() and credits._v2())
        price = credits.cost if charged else price_book.action_credits
        per = cost_confirm.checked_amount(price(ACTION, 1))
        # The ledger rounds once per order, not once per cut.
        total = cost_confirm.checked_amount(price(ACTION, n)) if n else 0
    except Exception as exc:
        raise cost_confirm.PriceUnavailable() from exc
    try:
        bal = cost_confirm.spendable() if charged else None
    except cost_confirm.PriceUnavailable:
        bal = None
    return {"ads": n, "per_ad": per, "credits": total if charged else 0, "list_credits": total, "charged": charged, "balance": bal,
            "balance_after": (round(bal - total, 2) if bal is not None else None),
            "note": ("Reading the video and finding the hooks is free. You're charged only for the ads that render; any that fail are refunded."
                     if charged else "Included in this workspace: no credits are used.")}

def defaults(user, pkg):
    from urllib.parse import urlsplit
    from .vslfunnel import public_name
    prof = _profile(user)
    # Snapshot the active client in the chat. A later worker may have a different default profile.
    try:
        web = urlsplit("https://" + str(prof.get("website") or "").split("://")[-1])
        site = web.hostname if not web.username and re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,24}", web.hostname or "") else ""
    except ValueError:
        site = ""
    try: brand = _member_copy(public_name(prof.get("business_name")), 60)
    except FootageError: brand = ""
    spoken = pkg.get("kind") == "speech"
    # Never splice in the most recent uploads by default. They may belong to a different client.
    return {"logo": False, "end_card": spoken, "cta": None, "website": site, "brand": brand,
            "music": "generated" if spoken else "none", "music_id": None,
            "broll": "none", "broll_ids": [], "opening": "",
            "intro": "frame" if spoken and VA.capabilities()["can_burn_text"] else "none"}


def _member_copy(text, limit):
    from . import verifier
    line = " ".join(str(text or "").split())
    if (len(line) > limit or VA.copy_flags(line) or verifier.LEAK.search(line) or verifier.WRAPPER.search(line)
            or verifier.INTERNAL.search(line) or re.search(r"[<>]", line)):
        raise FootageError(f"Use up to {limit} characters without unverified claims or internal references.", 422, "copy")
    return line


def await_confirm(user, pkg):
    """After analyse(): wait for the member. Nothing renders, nothing is charged."""
    pkg["status"] = "awaiting_confirm"; pkg["stage"] = f"Ready to edit {len(pkg.get('variants') or [])} ads. Waiting for your go-ahead"
    pkg["finish"] = defaults(user, pkg); pkg["quote"] = quote(pkg); pkg["limits"] = LIMITS
    VA._save(pkg); return pkg

def clean_options(user, pkg, opts):
    f = dict(pkg.get("finish") or defaults(user, pkg)); o = opts or {}
    for k in ("logo", "end_card"):
        if k in o: f[k] = bool(o[k])
    if "cta" in o: f["cta"] = _member_copy(o["cta"], 40) or None
    if "opening" in o: f["opening"] = _member_copy(o["opening"], 60)
    if isinstance(o.get("music"), str) and o["music"] in MUSIC_CHOICES: f["music"] = o["music"]
    if isinstance(o.get("intro"), str) and o["intro"] in INTRO_CHOICES: f["intro"] = o["intro"]
    if isinstance(o.get("broll"), str) and o["broll"] in BROLL_CHOICES: f["broll"] = o["broll"]
    lib = library(user, exclude=pkg.get("upload"), pkg=pkg); vids = {x["id"] for x in lib["video"]}; auds = {x["id"] for x in lib["audio"]}
    if "music_id" in o: f["music_id"] = o["music_id"] if isinstance(o["music_id"], str) and o["music_id"] in auds else None
    if "broll_ids" in o and isinstance(o["broll_ids"], list): f["broll_ids"] = [x for x in o["broll_ids"] if isinstance(x, str) and x in vids][:2]
    if pkg.get("chat_media"):
        if f["music"] == "library" and f.get("music_id") not in auds:
            raise FootageError("Choose a soundtrack attached to this chat.", 422, "music")
        if f["broll"] == "library" and (not f.get("broll_ids") or not set(f["broll_ids"]) <= vids):
            raise FootageError("Choose up to two cutaways attached to this chat.", 422, "broll")
    if f["music"] == "library" and f.get("music_id") not in auds: f["music_id"] = lib["audio"][0]["id"] if lib["audio"] else None
    if f["music"] == "library" and not f.get("music_id"): f["music"] = "generated"   # no track of their own: the generated pad (labelled AI)
    if f["broll"] == "library": f["broll_ids"] = [x for x in (f.get("broll_ids") or []) if x in vids] or [x["id"] for x in lib["video"][:2]]
    if f["broll"] == "library" and not f["broll_ids"]: f["broll"] = "none"
    if f["logo"] and not _logo(user, pkg): f["logo"] = False
    if f["intro"] == "frame" and not VA.capabilities()["can_burn_text"]: f["intro"] = "none"
    return f

RENDERS_OFF_MSG = "Video editing isn't available in this workspace. Nothing was charged and nothing is held."   # C-21

def renders_enabled():
    """Launch FINAL A-1: footage renders run inside the web process and one render can exhaust a 2 GB instance. On Render they stay OFF
    until a separate worker exists (OPERATOR_FOOTAGE_RENDERS=1 turns them on); elsewhere (local, tests) they stay on unless set to 0."""
    v = (os.environ.get("OPERATOR_FOOTAGE_RENDERS") or "").strip()
    if v: return v == "1"
    return not os.environ.get("RENDER")

STUCK_SECS = 15 * 60

def sweep_stuck(now=None):
    """Launch FINAL A-1: refund and release every package left 'rendering' (or with queued ads under a live hold) for over 15 minutes
    with no render running in this process. Idempotent: a settled hold is never released twice. Returns how many packages were fixed."""
    from . import tenancy
    from .agent_memory import scope_dir
    now = now or time.time(); fixed = 0
    def _one():
        n = 0
        root = scope_dir("video_ads")
        for f in root.glob("*/va*/pkg.json"):
            try: pkg = json.loads(f.read_text())
            except Exception: continue
            if pkg.get("status") not in ("rendering", "queued"): continue
            at = max([h.get("at") or 0 for h in pkg.get("holds") or []] + [pkg.get("confirmed_at") or 0])
            if now - at < STUCK_SECS: continue
            for v in pkg.get("variants") or []:
                if v.get("status") in ("queued", "rendering"): v["status"] = "failed"; v["error"] = "Stopped by a restart. Refunded."
            settle(pkg)
            pkg["status"] = "failed_refunded"; pkg["stage"] = "Stopped by a restart. Any credits held for it were given back."
            VA._save(pkg); n += 1
        return n
    try:
        for t in tenancy.all_tenants():
            if t.get("kind") == "owner" or t.get("legacy"): continue
            try:
                with tenancy.use(t): fixed += _one()
            except Exception as e: VA.log.warning("footage sweep %s: %s", t.get("id"), e)
    except Exception as e: VA.log.warning("footage sweep: %s", e)
    return fixed

_START_LOCKS, _START_L = {}, threading.Lock()


def start(user, pid, opts=None, only=None):
    """The member tapped Go ahead (or Retry). Confirm the cost (409 for 100+ credits), hold it, then render in the background.
    S0: one start per video at a time (a double tap reads the package after the first tap saved it as rendering), and the hold is keyed
    by the video and its attempt number, so two workers racing on the same tap reuse one hold."""
    with _START_L: lk = _START_LOCKS.setdefault(str(pid), threading.Lock())
    with lk: return _start(user, pid, opts, only)


def _start(user, pid, opts=None, only=None):
    from . import cost_confirm, credits, usage
    if not renders_enabled(): raise FootageError(RENDERS_OFF_MSG, 409, "renders_off")
    pkg = VA.get(user, pid)
    if not pkg: raise FootageError("not found", 404)
    if pkg["status"] in ("analysing", "rendering"): return pkg
    if (pkg.get("rights") or {}).get("revoked"): raise FootageError("You withdrew the rights to this footage, so it can't be edited into ads.", 409, "rights")
    todo = _todo(pkg, only)
    if not todo: return pkg
    pkg["finish"] = clean_options(user, pkg, opts)
    opening = pkg["finish"].get("opening")
    if opening or pkg.get("kind") in ("silent", "music", "pauses"):
        for variant in todo:
            variant["hook_text"] = opening or None
    q = quote(pkg, only)
    cost_confirm.require(ACTION, len(todo), what=f"Edit {len(todo)} ad{'s' if len(todo) != 1 else ''} from your video. Ads that fail are refunded.")
    try: hid = credits.reserve_action(ACTION, len(todo), job_id=f"{pid}-{len(pkg.get('holds') or [])}", detail=f"footage ads {pid}")
    except usage.OutOfCredits:
        raise FootageError(f"You need about {q['list_credits']:,.0f} credits for {len(todo)} ads. Top up, or pick fewer ads.", 402, "credits")
    pkg.setdefault("holds", []).append({"id": hid, "ads": [v["key"] for v in todo], "at": time.time()})
    keys = {v["key"] for v in todo}
    for v in pkg["variants"]:   # only the ads paid for render; the rest wait (a later Go ahead can pick them)
        if v["status"] == "queued" and v["key"] not in keys: v["status"] = "not_selected"
    for v in todo: v["status"] = "queued"; v.pop("error", None)
    pkg["quote"] = q; pkg["status"] = "rendering"; pkg["stage"] = f"Editing {len(todo)} ads"; pkg["confirmed_at"] = time.time()
    VA._save(pkg); VA.start_render(user, pid); return pkg

def cancel(user, pid):
    pkg = VA.get(user, pid)
    if not pkg: raise FootageError("not found", 404)
    if pkg["status"] == "awaiting_confirm":
        pkg["status"] = "cancelled"; pkg["stage"] = "Cancelled. Nothing was edited or charged."; VA._save(pkg)
    return pkg

def settle(pkg):
    """After render_all: charge each hold for the ads in it that really rendered (verified on disk); release the rest."""
    from . import credits
    done = {v["key"] for v in pkg.get("variants", []) if v.get("status") == "done"}
    for h in pkg.get("holds", []):
        if h.get("settled") or not h.get("id"): h["settled"] = h.get("settled") or time.time(); continue
        n = sum(1 for k in h["ads"] if k in done)
        try:
            if n: credits.settle(h["id"], n, detail=f"{n} of {len(h['ads'])} ads rendered")
            else: credits.release(h["id"], "no ad rendered")
        except Exception as e:
            VA.log.warning("footage settle %s failed: %s", h["id"], e); continue
        h["settled"] = time.time(); h["charged_ads"] = n


# ------------------------------------------------------------------ finishing
def _txt(d, name, text):
    p = Path(d) / name; p.write_text(text, encoding="utf-8"); return name

def _font(d):
    f = VA.font_file()
    if not f: return None
    shutil.copy(f, Path(d) / "font.ttf"); return "font.ttf"

def _still(src, at, out):
    VA._ff(["-ss", f"{max(0.0, at):.2f}", "-i", str(src), "-frames:v", "1", "-q:v", "2", str(out)], 120)

def _card(d, W, H, secs, out, text, sub=None, bg=None, logo=None):
    """A short clip: a still (bg image, one of THEIR frames) or a plain colour, with text, silent stereo audio."""
    font = _font(d); args = ["-threads", VA.THREADS]
    if bg: args += ["-loop", "1", "-t", f"{secs}", "-i", str(bg)]
    else: args += ["-f", "lavfi", "-t", f"{secs}", "-i", f"color=c=0x111111:s={W}x{H}:r=30"]
    args += ["-f", "lavfi", "-t", f"{secs}", "-i", "anullsrc=r=44100:cl=stereo"]
    if logo: args += ["-i", str(logo)]
    vf = [f"[0:v]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1,fps=30" + (",boxblur=8:1,eq=brightness=-0.18" if bg else "") + "[b]"]
    last = "b"
    if font:
        fs = int(W * 0.075); per_line = max(10, int(W * 0.84 / (fs * 0.55)))   # drawtext never wraps: wrap here so the text stays inside the frame
        lines = textwrap.wrap(re.sub(r"\s+", " ", text or "").strip(), per_line)[:4] or [""]
        if len(lines) == 4: fs = int(fs * 0.85)
        t1 = _txt(d, "t1.txt", "\n".join(lines))
        vf.append(f"[{last}]drawtext=fontfile={font}:textfile={t1}:fontcolor=white:fontsize={fs}:line_spacing={int(fs * 0.25)}:x=(w-text_w)/2:y=(h-text_h)/2:"
                  f"box=1:boxcolor=black@0.35:boxborderw={int(W * 0.03)}[t]"); last = "t"
        if sub:
            t2 = _txt(d, "t2.txt", sub)
            vf.append(f"[{last}]drawtext=fontfile={font}:textfile={t2}:fontcolor=white@0.9:fontsize={int(W * 0.045)}:x=(w-text_w)/2:y=h*0.62[s]"); last = "s"
    if logo:
        vf.append(f"[2:v]scale={int(W * 0.26)}:-1[lg]"); vf.append(f"[{last}][lg]overlay=(W-w)/2:H*0.18[l]"); last = "l"
    args += ["-filter_complex", ";".join(vf), "-map", f"[{last}]", "-map", "1:a", "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p",
             "-c:a", "aac", "-ar", "44100", "-shortest", str(Path(out).resolve())]
    VA._ff(args, 300, cwd=d)
    return out

def _broll_slots(base_dur, n):
    """Cutaway times inside the cut: never over the hook (first 3s) or the last 2s. At most n, BROLL_SECS each."""
    slots = []
    for frac in (0.42, 0.7)[:n]:
        a = round(base_dur * frac, 2)
        if a >= 3.0 and a + BROLL_SECS <= base_dur - 2.0: slots.append((a, round(a + BROLL_SECS, 2)))
    return slots

def finish(user, pkg, v, base_mp4, out_mp4):
    """Wrap ONE rendered cut of their footage: intro still (their frame), b-roll cutaways (their clips), music bed, logo, end card.
    Returns the parts list. Their audio track is passed through untouched apart from the music mixed underneath it."""
    f = pkg.get("finish") or {}; W, H = VA.ASPECTS[v["aspect"]]
    base_info = VA.probe(base_mp4); base_dur = float(base_info["duration"])
    lib = library(user, exclude=pkg.get("upload"), pkg=pkg); vids = {x["id"]: x for x in lib["video"]}; auds = {x["id"]: x for x in lib["audio"]}
    logo = _logo(user, pkg) if f.get("logo") else None
    prof = {} if "brand" in f else _profile(user)
    cta = f.get("cta") or (v.get("copy") or {}).get("cta") or VA.CTA
    parts, t = [], 0.0
    with tempfile.TemporaryDirectory(prefix="fa-") as d:
        seq = []
        if f.get("intro") == "frame" and v.get("hook_text"):
            still = Path(d) / "frame.jpg"; _still(pkg["src"], (v["plan"]["clips"] or [(0, 0)])[0][0] + 0.3, still)
            _card(d, W, H, INTRO_SECS, Path(d) / "intro.mp4", v["hook_text"], bg=still)
            seq.append(Path(d) / "intro.mp4")
            parts.append({"from": 0.0, "to": INTRO_SECS, "source": "yours+ai", "what": "Intro: a still frame from your video with the hook text added by MBang AI"})
            t = INTRO_SECS
        seq.append(Path(base_mp4))
        parts.append({"from": round(t, 2), "to": round(t + base_dur, 2), "source": "yours",
                      "what": "Your footage and your voice, exactly as filmed (cut only: hook first, fillers and pauses removed). Captions are your own words."})
        body_from = t; t += base_dur
        if f.get("end_card", True):
            web = f.get("website") or str(prof.get("website") or "")
            _card(d, W, H, END_SECS, Path(d) / "end.mp4", cta, sub=re.sub(r"^https?://", "", web)[:40] or (f.get("brand") or prof.get("business_name") or None), logo=logo)
            seq.append(Path(d) / "end.mp4")
            parts.append({"from": round(t, 2), "to": round(t + END_SECS, 2), "source": "ai", "what": f"End card made by MBang AI: \"{cta}\"" + (" with your logo" if logo else "")})
            t += END_SECS
        total = t
        # one pass: concat the pieces, then lay b-roll / logo over the body and mix the music under everything
        args = ["-threads", VA.THREADS]
        for p in seq: args += ["-i", str(p)]
        n = len(seq); idx = n
        fc = [f"[{i}:v]scale={W}:{H},setsar=1,fps=30[sv{i}];[{i}:a]aresample=44100,aformat=channel_layouts=stereo[sa{i}]" for i in range(n)]
        fc.append("".join(f"[sv{i}][sa{i}]" for i in range(n)) + f"concat=n={n}:v=1:a=1[cv][ca]")
        last = "cv"
        brolls = [vids[x] for x in (f.get("broll_ids") or []) if x in vids] if f.get("broll") == "library" else []
        for k, ((a, b), clip) in enumerate(zip(_broll_slots(base_dur, len(brolls)), brolls)):
            a2, b2 = round(body_from + a, 2), round(body_from + b, 2)
            args += ["-ss", "1.0", "-t", f"{BROLL_SECS + 0.2}", "-i", clip["path"]]
            fc.append(f"[{idx}:v]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1,fps=30,setpts=PTS-STARTPTS+{a2}/TB[br{k}]")
            fc.append(f"[{last}][br{k}]overlay=0:0:enable='between(t,{a2},{b2})':eof_action=pass[ov{k}]"); last = f"ov{k}"; idx += 1
            parts.append({"from": a2, "to": b2, "source": "yours", "what": f"B-roll from your library ({clip['name'][:40]}) over your voice, which keeps playing"})
        if logo:
            args += ["-i", str(logo)]
            fc.append(f"[{idx}:v]scale={int(W * 0.16)}:-1,format=rgba,colorchannelmixer=aa=0.85[lgo]")
            fc.append(f"[{last}][lgo]overlay=W-w-{int(W * 0.04)}:{int(H * 0.04)}:enable='between(t,{body_from},{round(body_from + base_dur, 2)})'[lo]"); last = "lo"; idx += 1
            parts.append({"from": round(body_from, 2), "to": round(body_from + base_dur, 2), "source": "yours", "what": "Your logo in the corner"})
        alast = "ca"
        music = f.get("music") or "none"
        if music == "library" and f.get("music_id") in auds:
            args += ["-stream_loop", "-1", "-i", auds[f["music_id"]]["path"]]; src = f"[{idx}:a]"; idx += 1
            mlabel = {"source": "yours", "what": f"Music: your track ({auds[f['music_id']]['name'][:40]}), kept low under your voice"}
        elif music == "generated":
            args += ["-f", "lavfi", "-t", f"{total:.2f}", "-i",
                     "aevalsrc='0.25*sin(2*PI*220*t)*(0.7+0.3*sin(2*PI*0.2*t))+0.18*sin(2*PI*277.18*t)+0.15*sin(2*PI*329.63*t)':s=44100:c=stereo"]
            src = f"[{idx}:a]"; idx += 1
            mlabel = {"source": "ai", "what": "Music: a simple background pad generated by MBang AI (no third-party track), kept low under your voice"}
        else: src = None
        if src:
            fc.append(f"{src}atrim=0:{total:.2f},asetpts=PTS-STARTPTS,lowpass=f=1800,volume={MUSIC_VOL},afade=t=in:d=0.8,afade=t=out:st={max(0.0, total - 1.2):.2f}:d=1.2[mus]")
            fc.append(f"[ca][mus]amix=inputs=2:duration=first:normalize=0[am]"); alast = "am"
            parts.append({"from": 0.0, "to": round(total, 2), **mlabel})
        args += ["-filter_complex", ";".join(fc), "-map", f"[{last}]", "-map", f"[{alast}]", "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
                 "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-movflags", "+faststart", "-t", f"{total:.2f}", str(Path(out_mp4).resolve())]
        VA._ff(args, 1200, cwd=d)
    return {"parts": sorted(parts, key=lambda p: (p["from"], p["source"] != "yours")), "duration": round(total, 2), "body": [round(body_from, 2), round(body_from + base_dur, 2)]}

def summary_line(parts):
    yours = sum(p["to"] - p["from"] for p in parts if p["source"] == "yours" and p["what"].startswith("Your footage"))
    ai = [p["what"].split(":")[0] for p in parts if p["source"] in ("ai", "yours+ai")]
    return f"{yours:.0f}s of your own footage" + (f"; added by MBang AI: {', '.join(ai)}" if ai else "; nothing AI-generated")


# ------------------------------------------------------------------ filming help
ANGLES = {
    "mistake": ("The mistake most {who} make", "Name one mistake, why it costs them, and the fix."),
    "story": ("How I {result}", "A short before/after story in your own words, then the lesson."),
    "myth": ("The myth about {topic}", "Say the common belief, why it's wrong, and what to do instead."),
    "steps": ("3 steps to {result}", "Three quick, concrete steps someone can try today."),
    "objection": ("\"I don't have time for {topic}\"", "Answer the biggest objection you hear, honestly."),
}

def filming_script(profile=None, angle="mistake"):
    """A script, shot list and filming tips for the chosen angle. Plain template (no AI cost); the words are suggestions to say in your own way."""
    p = profile or {}
    angle = angle if angle in ANGLES else "mistake"
    who = str(p.get("avatar") or "people you help")[:60]; result = str(p.get("result") or "get results")[:60]
    topic = str(p.get("niche") or p.get("offer") or "this")[:50]; offer = str(p.get("offer") or "my programme")[:80]
    pain = str(p.get("pain") or "the same thing keeps going wrong")[:80]
    title, brief = ANGLES[angle]; title = title.format(who=who, result=result, topic=topic)
    script = {
        "mistake": [f"Most {who} make one mistake with {topic}.", f"They {pain}.", "Here's why that keeps them stuck: [say it in one sentence].",
                    "Instead, do this: [your fix, in plain words].", f"If you want help with that, {offer} is how I do it with clients. Tap the link."],
        "story": [f"A year ago, [you or a client, only if true] couldn't {result}.", f"The problem was {pain}.", "What changed was [the one thing].",
                  "Here's what that looked like day to day: [one detail].", f"That's what {offer} is built around. Link below."],
        "myth": [f"Everyone tells {who} that [common belief about {topic}].", "It sounds right, but it's wrong because [reason].", "What actually works: [your way].",
                 "Try it this week: [one small step].", f"More on this in {offer}. Link below."],
        "steps": [f"Three steps to {result}.", "Step one: [first step].", "Step two: [second step].", "Step three: [third step].",
                  f"Want me to walk you through it? That's {offer}. Tap the link."],
        "objection": [f"\"I don't have time for {topic}.\" I hear this every week.", "Here's the honest answer: [your answer].", "It takes [real time it takes], not hours.",
                      "Start with this: [one small step].", f"If you want it done with you, that's {offer}."],
    }[angle]
    return {"angle": angle, "title": title, "brief": brief, "script": script,
            "shots": [{"n": 1, "shot": "Talking head, phone at eye level, framed chest up", "line": script[0], "secs": "3-4"},
                      {"n": 2, "shot": "Same framing, lean in slightly for the main point", "line": " ".join(script[1:3]), "secs": "10-20"},
                      {"n": 3, "shot": "B-roll: your hands, screen, workspace or product (no other people without their OK)", "line": "(no talking, 3-5 clips of 3s)", "secs": "10-15"},
                      {"n": 4, "shot": "Talking head again for the fix and the call to action", "line": " ".join(script[3:]), "secs": "8-12"}],
            "tips": ["Film vertical (9:16) at 1080p; we crop 4:5 and 1:1 from it, so keep your head in the middle third.",
                     "Face a window for soft light; avoid a bright window behind you.", "Use a wired or clip-on mic if you have one; quiet room, no music playing.",
                     "Say the first line within the first second: the hook is what we test.", "Record each line two or three times; we keep the best take and cut the pauses.",
                     "Only say results that are true and typical; we hold back income claims and guarantees.",
                     f"Keep it under 90 seconds of talking. Upload it (up to {LIMITS['max_bytes'] // (1024 ** 3)} GB, {LIMITS['max_minutes']} minutes) and say 'cut this into ads'."],
            "note": "These are prompts to say in your own words. Nothing is generated in your voice or with your face."}
