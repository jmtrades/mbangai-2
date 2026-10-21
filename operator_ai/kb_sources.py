"""Extended knowledge-base corpora (SPEC_MBANG_v2.md section 2).

Every document carries: corpus, source, author, url, licence_status, method_internal, method_label.
  licence_status = owner              -> the programme owner's own material (course, SOPs, his own public videos). Always on.
                 = public_unlicensed  -> third-party public material (free YouTube/blog). OFF unless config.KB_THIRD_PARTY_PUBLIC.
Corpus directory names, doc ids and student-facing titles are neutral on purpose: no third-party names reach students.
The real author/source is kept in the manifest for internal docs and the owner's view (method_internal)."""
import json, re
from pathlib import Path
from . import config

OWNER, PUBLIC_UNLICENSED = "owner", "public_unlicensed"

# corpus id -> registry entry. author/method_internal are INTERNAL fields (owner view + docs only, never student-facing).
CORPORA = {
    "owner_public": dict(author="Programme owner (MBang)", licence_status=OWNER, source="youtube",
                         method_internal="MBang growth-operator / webinar method", method_label="Programme method",
                         urls=["https://www.youtube.com/channel/UClZxqXDyAqwECYhoupV8OjQ/videos"]),
    "ref_ads_funnels": dict(author="Jeremy Haynes", licence_status=PUBLIC_UNLICENSED, source="youtube",
                            method_internal="Haynes high-ticket ads & funnels method", method_label="High-ticket ads method",
                            urls=["https://www.youtube.com/@JeremyHaynesTraining/videos"]),
    "ref_ads_funnels_web": dict(author="Jeremy Haynes", licence_status=PUBLIC_UNLICENSED, source="blog",
                                method_internal="Haynes high-ticket ads & funnels method (blog)", method_label="High-ticket funnel method",
                                urls=["https://jeremyhaynes.com/post-sitemap.xml"]),
    "ref_webinars": dict(author="Jason Fladlien", licence_status=PUBLIC_UNLICENSED, source="youtube",
                         method_internal="Fladlien webinar method", method_label="Webinar method",
                         urls=["https://www.youtube.com/channel/UCP6_pxA7BZ0h3vn39syGzAQ/videos"]),
}

def enabled(licence_status, third_party=None):
    tp = config.KB_THIRD_PARTY_PUBLIC if third_party is None else third_party
    return licence_status == OWNER or (licence_status == PUBLIC_UNLICENSED and tp)

def manifest_path(cid): return Path(config.KB_DIR) / cid / "manifest.jsonl"

def read_manifest(cid):
    p = manifest_path(cid)
    if not p.exists(): return []
    out = []
    for line in p.read_text(encoding="utf-8").splitlines():
        try: out.append(json.loads(line))
        except ValueError: pass
    return out

def active_path(): return Path(config.KB_DIR) / "ACTIVE.json"

_ACTIVE_OVERRIDE = None   # set by scripts/kb_build.py to pre-build a snapshot before it is promoted
def active_ids():
    """The promoted snapshot ({corpus: [ids]}). Ingestion only writes files + manifests; nothing reaches the live app until
    scripts/kb_build.py promotes a snapshot (and pre-builds its index + embeddings). Missing file = no KB docs live."""
    if _ACTIVE_OVERRIDE is not None: return {k: set(v) for k, v in _ACTIVE_OVERRIDE.items()}
    try: return {k: set(v) for k, v in json.loads(active_path().read_text()).items()}
    except (OSError, ValueError): return {}

def list_documents(third_party=None):
    """Promoted KB documents that are switched on. Each dict matches corpus.list_documents() plus the metadata fields."""
    docs = []; act = active_ids()
    for cid, meta in CORPORA.items():
        if not enabled(meta["licence_status"], third_party): continue
        n = 0
        for m in read_manifest(cid):
            if m.get("status") != "ok" or m["id"] not in act.get(cid, ()): continue
            p = Path(config.KB_DIR) / cid / m["file"]
            if not p.exists(): continue
            n += 1
            third = meta["licence_status"] == PUBLIC_UNLICENSED
            # Student-facing title: owner's own titles are fine (provider name is scrubbed anyway); third-party titles are replaced.
            title = f"{meta['method_label']} · reference {n:03d}" if third else m.get("title", m["id"])
            docs.append(dict(doc_id=f"{cid}:{m['id']}", kind="transcript" if meta["source"] == "youtube" else "article",
                             subkind=meta["method_label"], title=title, path=str(p), quality="ok",
                             corpus=cid, source=meta["source"], author=meta["author"], url=m.get("url", ""),
                             licence_status=meta["licence_status"], method_internal=meta["method_internal"],
                             method_label=meta["method_label"], internal_title=m.get("title", "")))
    return docs

# ---------- transcript cleaning (YouTube auto-subtitles, WebVTT) ----------
_TAG = re.compile(r"<[^>]+>")
_TS = re.compile(r"^(\d\d:)?\d\d:\d\d\.\d{3}\s+-->\s+")

def _secs(ts):
    parts = ts.split(":"); s = float(parts[-1]) + 60 * int(parts[-2]) + (3600 * int(parts[-3]) if len(parts) > 2 else 0)
    return int(s)

def vtt_to_lines(vtt, words_per_line=45):
    """YouTube auto-captions repeat each phrase across rolling cues. Keep only new text, then pack into ~45-word lines.
    Returns [(start_seconds, text)] so citations can point at a timestamp."""
    cues, cur_t = [], 0
    for raw in vtt.splitlines():
        line = raw.strip()
        if not line or line.startswith(("WEBVTT", "Kind:", "Language:", "NOTE")): continue
        if _TS.match(line):
            cur_t = _secs(line.split()[0]); continue
        if line.isdigit(): continue
        txt = re.sub(r"\s+", " ", _TAG.sub("", line)).replace("&gt;", ">").replace("&lt;", "<").replace("&amp;", "&").replace("&nbsp;", " ").strip()
        if txt and not txt.startswith("["): cues.append((cur_t, txt))
    words, out_words = [], []          # de-duplicate rolling captions: drop a cue line identical to the previous kept line
    prev = None
    for t, txt in cues:
        if txt == prev: continue
        prev = txt
        for w in txt.split(): words.append((t, w))
    lines, buf, start = [], [], None
    for t, w in words:
        if start is None: start = t
        buf.append(w)
        if len(buf) >= words_per_line and w[-1:] in ".?!" or len(buf) >= words_per_line * 2:
            lines.append((start, " ".join(buf))); buf, start = [], None
    if buf: lines.append((start or 0, " ".join(buf)))
    return lines
