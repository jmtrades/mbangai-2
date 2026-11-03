"""YouTube captions pulled on Junior's own Mac (approved 21 Oct 17:33). This box never contacts YouTube.

A routine copies tarballs into /workspace/refs/youtube_mac/ (read-only to us). Each tarball holds caption files (.vtt/.srt) and
yt-dlp-style <name>.info.json files for @JeremyHaynesTraining, @TheHaynesFeed and @JasonFladlien (videos, streams and Shorts).
This lane:
  1. picks up a tar only when it is stable (same size and mtime across two checks, not modified in the last STABLE_SECS) and
     keys it on its sha256, so re-runs are idempotent. A tar that changes, or fails to extract, is skipped and retried next run.
     It is extracted under data/kb/youtube_mac/extract/<sha12>/ (never under refs), regular caption/JSON files only.
  2. parses captions into clean text: timing and styling tags stripped, rolling auto-caption repeats removed, manual English
     preferred over auto-generated, ~45-word lines with a start-time sidecar (citations show title + mm:ss).
  3. writes one doc per video into the channel's corpus as id "ytm-<video id>" (licence_pending, source_unconfirmed, author by
     channel, url = watch URL, Shorts tagged and down-weighted at retrieval), replacing any earlier copy of the same video.
  4. supersedes older YouTube-derived text for the same video id: the pre-block caption doc (corpus id == video id) and, for
     Fladlien, a podcast-audio transcript whose episode title matches the video title. Haynes' blog write-ups are a separate
     source and are kept. Superseded ids are listed in data/kb/superseded.json; scripts/kb_build.py leaves them out of ACTIVE.
  5. drops caption lines that trip the content guardrails (content_policy: drugs, evasion, stereotyping, slurs, Base44...)
     before they are stored; the index build filters chunks again.
Logs carry counts and short hashes only."""
import difflib, hashlib, html, json, os, re, shutil, tarfile, tempfile, time
from pathlib import Path
from . import config, content_policy, kb_sources, provenance, throttle

SRC_DIR = Path(os.environ.get("OPERATOR_YT_MAC_DIR", "/workspace/refs/youtube_mac"))
STABLE_SECS = float(os.environ.get("OPERATOR_YT_MAC_STABLE_SECS", "20"))
MAX_MEMBER = 50 * 1024 * 1024
# channel -> corpus. Matched on handle (uploader_id / uploader_url / channel_url) or channel id.
CHANNELS = {"@jeremyhaynestraining": "ref_ads_funnels", "@thehaynesfeed": "ref_ads_funnels_clips", "@jasonfladlien": "ref_webinars",
            "ucp6_pxa7bz0h3vn39syGzAQ".lower(): "ref_webinars"}
MIN_WORDS = {"short": 15, "long": 80}

def lane_dir(): return Path(config.KB_DIR) / "youtube_mac"
def state_path(): return lane_dir() / "state.json"
def superseded_path(): return Path(config.KB_DIR) / "superseded.json"

def _load(p, default):
    try: return json.loads(Path(p).read_text())
    except (OSError, ValueError): return default
def _save(p, obj):
    p = Path(p); p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp"); tmp.write_text(json.dumps(obj, indent=1)); os.replace(tmp, p)

def log(msg):
    d = Path(config.DATA_DIR) / "logs"; d.mkdir(parents=True, exist_ok=True)
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}"
    with open(d / "kb_youtube_mac.log", "a") as f: f.write(line + "\n")
    print(line, flush=True)

# ---------------------------------------------------------------- caption parsing
_TAGS = re.compile(r"<[^>]*>")
_VTT_TS = re.compile(r"^((?:\d+:)?\d{1,2}:\d{2}[.,]\d{1,3})\s+-->\s+((?:\d+:)?\d{1,2}:\d{2}[.,]\d{1,3})")

def _secs(ts):
    p = ts.replace(",", ".").split(":"); s = float(p[-1]) + 60 * int(p[-2]) + (3600 * int(p[-3]) if len(p) > 2 else 0)
    return int(s)

def _clean_text(t):
    t = html.unescape(_TAGS.sub("", t)).replace("\u200b", " ")
    t = re.sub(r"^\s*(?:>>|-)\s*", "", t)
    t = re.sub(r"\[(?:music|applause|laughter|inaudible|silence|__)\]|\((?:music|applause|laughter)\)|♪+", " ", t, flags=re.I)
    return re.sub(r"\s+", " ", t).strip()

def cues(text):
    """[(start_seconds, text_line)] for VTT or SRT input. Header, NOTE/STYLE blocks and cue numbers are skipped."""
    out, cur, skip_block = [], None, False
    for raw in text.replace("\r", "").split("\n"):
        line = raw.strip()
        if not line: skip_block = False; continue
        if skip_block: continue
        if line.startswith(("WEBVTT", "Kind:", "Language:")): continue
        if line.startswith(("NOTE", "STYLE", "REGION")): skip_block = True; continue
        m = _VTT_TS.match(line)
        if m: cur = _secs(m.group(1)); continue
        if cur is None or line.isdigit(): continue
        t = _clean_text(line)
        if t: out.append((cur, t))
    return out

def dedupe_rolling(cs):
    """YouTube auto-captions repeat the previous line at the top of every cue, and add tiny 10 ms cues that repeat it again.
    Keep only new text: drop lines seen among the last few kept lines; when a line extends the previous one, keep the tail."""
    kept, recent = [], []
    for t, line in cs:
        if line in recent: continue
        tail = line
        for r in recent[-2:]:
            if line.startswith(r + " "): tail = line[len(r):].strip(); break
        if tail and tail not in recent:
            kept.append((t, tail))
        recent = (recent + [line])[-4:]
    return kept

def pack(cs, words_per_line=45):
    words = [(t, w) for t, line in cs for w in line.split()]
    lines, buf, start = [], [], None
    for t, w in words:
        if start is None: start = t
        buf.append(w)
        if (len(buf) >= words_per_line and w[-1:] in ".?!") or len(buf) >= words_per_line * 2:
            lines.append((start, " ".join(buf))); buf, start = [], None
    if buf: lines.append((start or 0, " ".join(buf)))
    return lines

def parse_captions(text):
    return pack(dedupe_rolling(cues(text)))

# ---------------------------------------------------------------- choosing a caption file
_EN = re.compile(r"^en(?:[-_][A-Za-z0-9]+)?$")
def _lang_of(name, base):
    rest = name[len(base):].lstrip(".") if base and name.startswith(base) else name
    parts = rest.rsplit(".", 2)
    return parts[-2] if len(parts) >= 2 else ""

def caption_kind(lang, info, text):
    if lang in (info.get("subtitles") or {}) and not lang.endswith("-orig"): return "manual"
    if lang in (info.get("automatic_captions") or {}) or lang.endswith("-orig"): return "auto"
    return "auto" if re.search(r"<\d\d:\d\d:\d\d\.\d{3}>|<c>", text) else "manual"

def pick_caption(files, info):
    """files: [(path, lang)]. Manual English first (plain 'en', then regional), then auto (en-orig first). None if no English."""
    best = None
    for p, lang in files:
        if not _EN.match(lang or ""): continue
        txt = Path(p).read_text(encoding="utf-8", errors="ignore")
        kind = caption_kind(lang, info, txt)
        rank = (0 if kind == "manual" else 1, 0 if lang in ("en", "en-orig") else 1, 0 if str(p).endswith(".vtt") else 1)
        if best is None or rank < best[0]: best = (rank, p, lang, kind, txt)
    return None if best is None else dict(path=best[1], lang=best[2], kind=best[3], text=best[4])

# ---------------------------------------------------------------- metadata
def corpus_for(info):
    keys = [str(info.get(k) or "") for k in ("uploader_id", "channel_handle", "uploader_url", "channel_url", "channel_id")]
    for k in keys:
        k = k.lower().rstrip("/")
        for h, c in CHANNELS.items():
            if k == h or k.endswith("/" + h) or k.endswith("/channel/" + h): return c
    return None

def is_short(info):
    urls = " ".join(str(info.get(k) or "") for k in ("webpage_url", "original_url", "url"))
    if "/shorts/" in urls or str(info.get("media_type") or "").lower() == "short": return True
    w, h, d = info.get("width") or 0, info.get("height") or 0, info.get("duration") or 0
    return bool(d and d <= 180 and h and w and h > w)

def _upload_date(info):
    d = str(info.get("upload_date") or "")
    return f"{d[:4]}-{d[4:6]}-{d[6:8]}" if re.fullmatch(r"\d{8}", d) else (d or None)

def videos_in(root):
    """{video_id: {"info": dict, "captions": [(path, lang)]}} for an extracted tar."""
    root = Path(root); out = {}
    caps = [p for p in root.rglob("*") if p.is_file() and p.suffix.lower() in (".vtt", ".srt") and not p.name.startswith("._")]
    for ij in root.rglob("*.info.json"):
        if ij.name.startswith("._") or "__MACOSX" in ij.parts: continue
        try: info = json.loads(ij.read_text(encoding="utf-8", errors="ignore"))
        except ValueError: continue
        vid = info.get("id")
        if not isinstance(vid, str) or not re.fullmatch(r"[A-Za-z0-9_-]{11}", vid): continue
        base = ij.name[: -len(".info.json")]
        mine = [(p, _lang_of(p.name, base)) for p in caps if p.parent == ij.parent and p.name.startswith(base + ".")]
        if not mine:   # fall back to files that carry the id in their name
            mine = [(p, _lang_of(p.name, p.name.split(".")[0])) for p in caps if f"[{vid}]" in p.name or p.name.startswith(vid + ".")]
        e = out.setdefault(vid, {"info": info, "captions": []})
        e["captions"] += [m for m in mine if m not in e["captions"]]
    return out

# ---------------------------------------------------------------- tar handling
def sha256(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""): h.update(b)
    return h.hexdigest()

def stable(p, wait=None):
    wait = STABLE_SECS if wait is None else wait
    try: a = p.stat()
    except OSError: return False
    if time.time() - a.st_mtime < wait: return False
    time.sleep(wait)
    try: b = p.stat()
    except OSError: return False
    return (a.st_size, a.st_mtime) == (b.st_size, b.st_mtime) and a.st_size > 0

def wanted(m):
    """Regular caption/JSON members only. Mac tars carry AppleDouble '._name' companions (resource forks: binary, even when named
    .vtt or .info.json) and __MACOSX/ folders: never extracted. LIBARCHIVE.xattr.* pax headers are read by tarfile and ignored."""
    parts = m.name.replace("\\", "/").split("/")
    if not m.isfile() or m.size > MAX_MEMBER or any(x.startswith("._") or x == "__MACOSX" for x in parts): return False
    return m.name.lower().endswith((".vtt", ".srt", ".info.json"))

def extract(tar_path, dest):
    """Regular .vtt/.srt/.json members only, data filter (no links, absolute paths or '..'). Raises on a bad or partial tar."""
    tmp = Path(tempfile.mkdtemp(prefix="ytm_", dir=dest.parent))
    try:
        with tarfile.open(tar_path, "r:*") as tf:
            members = [m for m in tf.getmembers() if wanted(m)]
            n_ok = 0
            for m in members:
                try: tf.extract(m, tmp, filter="data"); n_ok += 1
                except tarfile.FilterError: pass          # unsafe member (absolute path, '..', link): skipped, the rest is kept
        if dest.exists(): shutil.rmtree(dest)
        os.replace(tmp, dest)
        return n_ok
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True); raise

def list_tars():
    if not SRC_DIR.exists(): return []
    return sorted([p for p in SRC_DIR.iterdir() if p.is_file() and re.search(r"\.(tar(\.(gz|bz2|xz))?|tgz)$", p.name)], key=lambda p: p.stat().st_mtime)

# ---------------------------------------------------------------- writing docs
def _norm(t): return re.sub(r"[^a-z0-9 ]", "", (t or "").lower()).strip()

def guard(lines):
    keep, dropped = [], 0
    for t, txt in lines:
        if content_policy.drug_promo(txt) or content_policy.flags(txt): dropped += 1; continue
        keep.append((t, txt))
    return keep, dropped

def build_doc(vid, entry, tar_sha, prior=None):
    info = entry["info"]; cid = corpus_for(info)
    if not cid: return None, "unknown_channel"
    meta = kb_sources.CORPORA[cid]; short = is_short(info)
    rec = dict(id=f"ytm-{vid}", video_id=vid, title=str(info.get("title") or vid)[:300], url=f"https://www.youtube.com/watch?v={vid}",
               published=_upload_date(info), channel=info.get("channel") or info.get("uploader"), duration=info.get("duration"),
               short=short, live=bool(info.get("was_live") or info.get("live_status") in ("was_live", "post_live")),
               doc_type="video_captions", source="youtube_mac", author=meta["author"], licence_status=meta["licence_status"],
               provenance=provenance.UNCONFIRMED, tar=tar_sha[:12], ingested=time.strftime("%Y-%m-%dT%H:%M:%S%z"),
               note="captions pulled on Junior's Mac (approved 21 Oct); copyright reserved, licence_pending")
    cap = pick_caption(entry["captions"], info)
    prev = (prior or {}).get(f"ytm-{vid}")
    if not cap:
        if prev and prev.get("status") == "ok": return None, "kept_previous"          # a later tar lost the file: keep what we have
        if prev and prev.get("status") == "no_english_captions": return None, "unchanged"
        return (cid, dict(rec, status="no_english_captions", words=0)), None
    csha = hashlib.sha256(cap["text"].encode()).hexdigest()[:16]
    if prev and prev.get("caption_sha") == csha and prev.get("status") in ("ok", "too_short"): return None, "unchanged"   # cumulative tars
    cs, d1 = guard(dedupe_rolling(cues(cap["text"])))     # cue level first, so one bad phrase doesn't take its neighbours with it
    lines, d2 = guard(pack(cs)); dropped = d1 + d2         # then the packed lines (phrases split across cues)
    words = sum(len(t.split()) for _, t in lines)
    rec.update(caption_kind=cap["kind"], caption_lang=cap["lang"], caption_sha=hashlib.sha256(cap["text"].encode()).hexdigest()[:16],
               guardrail_dropped_lines=dropped, words=words, lines=len(lines))
    if words < MIN_WORDS["short" if short else "long"]: return (cid, dict(rec, status="too_short")), None
    d = Path(config.KB_DIR) / cid; d.mkdir(parents=True, exist_ok=True)
    (d / f"ytm-{vid}.txt").write_text("\n".join(t for _, t in lines) + "\n", encoding="utf-8")
    (d / f"ytm-{vid}.times.json").write_text(json.dumps([s for s, _ in lines]))
    return (cid, dict(rec, status="ok", file=f"ytm-{vid}.txt")), None

def upsert(cid, recs):
    """Rewrite the corpus manifest with the new ytm-* rows replacing any earlier rows for the same video. Atomic."""
    p = kb_sources.manifest_path(cid); p.parent.mkdir(parents=True, exist_ok=True)
    new = {r["id"] for r in recs}
    old = [l for l in (p.read_text(encoding="utf-8").splitlines() if p.exists() else []) if l.strip()]
    keep = [l for l in old if _id(l) not in new]
    tmp = p.with_name(p.name + ".tmp"); tmp.write_text("\n".join(keep + [json.dumps(r) for r in recs]) + "\n", encoding="utf-8"); os.replace(tmp, p)

def _id(line):
    try: return json.loads(line).get("id")
    except ValueError: return None

def supersede(by_corpus):
    """Older YouTube-derived text for videos that now have Mac captions: the pre-block caption doc (same id, same corpus) and,
    for Fladlien, the podcast-audio transcript of the matching episode. Blog write-ups are kept."""
    sup = _load(superseded_path(), {}); n = 0
    pod = [m for m in kb_sources.read_manifest("ref_webinars_podcast", source=True) if m.get("doc_type") == "podcast_transcript" and m.get("status") == "ok"]
    pod_titles = {_norm(m.get("title")): m["id"] for m in pod}
    for cid, recs in by_corpus.items():
        have = {m["id"] for m in kb_sources.read_manifest(cid, source=True)}
        for r in recs:
            if r.get("status") != "ok": continue
            vid = r["video_id"]
            if vid in have and vid not in sup.get(cid, {}):
                sup.setdefault(cid, {})[vid] = f"replaced by ytm-{vid} (Mac captions)"; n += 1
            if cid == "ref_webinars":
                m = difflib.get_close_matches(_norm(r["title"]), list(pod_titles), n=1, cutoff=0.85)
                if m and pod_titles[m[0]] not in sup.get("ref_webinars_podcast", {}):
                    sup.setdefault("ref_webinars_podcast", {})[pod_titles[m[0]]] = f"same talk as video {vid}; replaced by ytm-{vid}"; n += 1
    _save(superseded_path(), sup)
    return n

def process_tar(p, sha):
    dest = lane_dir() / "extract" / sha[:12]; dest.parent.mkdir(parents=True, exist_ok=True)
    nfiles = extract(p, dest)
    vids = videos_in(dest); by_corpus, counts = {}, {}
    prior = {m["id"]: m for c in set(CHANNELS.values()) for m in kb_sources.read_manifest(c, source=True) if str(m.get("id", "")).startswith("ytm-")}
    for vid, e in vids.items():
        throttle.wait()
        res, err = build_doc(vid, e, sha, prior)
        if err: counts[err] = counts.get(err, 0) + 1; continue
        cid, rec = res; by_corpus.setdefault(cid, []).append(rec)
        k = f"{cid}:{rec['status']}"; counts[k] = counts.get(k, 0) + 1
    for cid, recs in by_corpus.items(): upsert(cid, recs)
    n_sup = supersede(by_corpus)
    shutil.rmtree(dest, ignore_errors=True)       # docs are written; cumulative tars make the extract redundant (disk)
    return dict(files=nfiles, videos=len(vids), superseded=n_sup, changed=sum(len(v) for v in by_corpus.values()), **counts)

def run(once_wait=None, after_each=None):
    """One pass over the drop folder. after_each(sha, result) runs after every tar (the CLI promotes a snapshot there).
    Returns a list of per-tar results (logged)."""
    st = _load(state_path(), {"tars": {}}); st.setdefault("seen", {}); results = []
    for p in list_tars():
        try: s0 = p.stat(); fp = f"{p.name}|{s0.st_size}|{int(s0.st_mtime)}"
        except OSError: continue
        if st["tars"].get(st["seen"].get(fp, ""), {}).get("status") == "done": continue      # known, unchanged: no re-hash
        if not stable(p, once_wait):
            log(f"tar {p.name[:40]}: still changing or too new; retry next run"); continue
        sha = sha256(p)
        if st["tars"].get(sha, {}).get("status") == "done":
            st["seen"][fp] = sha; _save(state_path(), st); continue
        try:
            r = process_tar(p, sha)
        except (tarfile.TarError, EOFError, OSError, ValueError) as e:
            log(f"tar {sha[:12]}: extract/parse failed ({type(e).__name__}); retry next run"); continue
        st = _load(state_path(), {"tars": {}}); st.setdefault("seen", {})
        st["tars"][sha] = dict(status="done", at=time.strftime("%Y-%m-%dT%H:%M:%S%z"), promoted=False, result=r); st["seen"][fp] = sha
        _save(state_path(), st); results.append((sha, r))
        log(f"tar {sha[:12]}: {json.dumps(r, sort_keys=True)}")
        if after_each and r.get("changed", 1): after_each(sha, r)
        elif not r.get("changed", 1): mark_promoted(sha)                 # nothing new in this tar: no snapshot needed
    return results

def pending_promote():
    return [s for s, v in _load(state_path(), {"tars": {}})["tars"].items() if not v.get("promoted")]

def mark_promoted(sha=None):
    st = _load(state_path(), {"tars": {}})
    for k, v in st["tars"].items():
        if sha is None or k == sha: v["promoted"] = True
    _save(state_path(), st)
