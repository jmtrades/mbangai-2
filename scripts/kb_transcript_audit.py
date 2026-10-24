"""Full transcript audit (24 Oct): every video- or talk-derived doc in the KB, checked for a FULL transcript.
Flags: missing (status not ok / file absent), empty, placeholder ([Music]-only, title-only), very short for its length
(words per minute), truncated (last timestamp far before the end), plus catalogue videos with no doc at all, and Kajabi
lessons that only have a frame breakdown (no speech transcript). Writes data/kb/transcript_audit.json. Read-only on corpora."""
import json, re, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent; KB = ROOT / "data" / "kb"
VIDEO_CORPORA = ["owner_public", "owner_guest", "kajabi", "ref_ads_funnels", "ref_ads_funnels_clips", "ref_ads_funnels_guest",
                 "ref_webinars", "ref_webinars_podcast", "ref_webinars_guest"]

OFF_CHANNEL = [("DQkQ_hoV0xQ", "ref_webinars_guest", "Interview: How to Create the Perfect Webinar"),
               ("bTcpQ-bgRrc", "ref_webinars_guest", "Interview: One to Many author interview"),
               ("_2xqFkVF078", "ref_webinars_guest", "Webinar GOAT interview"),
               ("f-GlpngnaFw", "owner_guest", "Owner guest spot (Dutch podcast)")]

def secs(d):
    if d in (None, ""): return 0
    if isinstance(d, (int, float)): return int(d)
    s = str(d)
    if s.isdigit(): return int(s)
    p = [int(x) for x in s.split(":") if x.isdigit()]
    t = 0
    for x in p: t = t * 60 + x
    return t

def rows(c):
    p = KB / c / "manifest.jsonl"
    return [json.loads(l) for l in p.read_text().splitlines() if l.strip()] if p.exists() else []

def check(c, r):
    """None if complete, else (kind, detail)."""
    st = r.get("status")
    if st != "ok": return ("missing", f"status {st}")
    f = KB / c / r.get("file", "")
    if not r.get("file") or not f.exists(): return ("missing", "file absent")
    txt = f.read_text(encoding="utf-8", errors="replace"); w = len(txt.split()); dur = secs(r.get("duration"))
    if w == 0: return ("empty", "0 words")
    clean = re.sub(r"\[(music|applause|laughter|silence|__)\]|♪", " ", txt, flags=re.I)
    if len(clean.split()) < max(5, 0.3 * w): return ("placeholder", f"mostly [Music]/non-speech tags ({w} words)")
    if r.get("title") and clean.strip().lower() == str(r["title"]).strip().lower(): return ("title_only", "text equals title")
    if dur >= 120:
        wpm = w / (dur / 60)
        if wpm < 50: return ("very_short", f"{w} words for {dur}s ({wpm:.0f} wpm)")
        tp = KB / c / (r["file"][:-4] + ".times.json")
        if tp.exists():
            try: ts = json.loads(tp.read_text())
            except Exception: ts = []
            last = max((t if isinstance(t, (int, float)) else (t.get("start", 0) if isinstance(t, dict) else 0)) for t in ts) if ts else None
            # chunks are ~60 words (~25 s); allow a long silent/outro tail
            if last is not None and last > 0 and dur - last > max(300, 0.25 * dur):
                return ("truncated", f"last timestamp {int(last)}s of {dur}s")
    elif dur and dur < 120 and w < 8: return ("very_short", f"{w} words for {dur}s short")
    return None

def main():
    out = dict(docs=[], gaps=[]); seen_vid = set()
    for c in VIDEO_CORPORA:
        for r in rows(c):
            dt = r.get("doc_type")
            if c == "kajabi" and dt not in ("video", "breakdown"): continue
            if c == "ref_webinars_podcast" and dt != "podcast_transcript": continue
            vid = r.get("video_id") or (r["id"][4:] if r["id"].startswith("ytm-") else (r["id"] if r.get("source") == "youtube" else None))
            if vid: seen_vid.add(vid)
            if r.get("fills_video"): seen_vid.add(r["fills_video"])
            if c == "kajabi" and dt == "breakdown": continue   # judged per lesson below
            g = check(c, r)
            d = dict(corpus=c, id=r["id"], title=r.get("title", ""), duration=secs(r.get("duration")), words=r.get("words"), video=vid)
            out["docs"].append(d)
            if g: out["gaps"].append(dict(d, kind=g[0], detail=g[1], status=r.get("status")))
    # Kajabi: lessons with only a frame breakdown and no speech transcript
    kj = rows("kajabi"); tx = {r.get("lesson_id") or r.get("wistia_id") for r in kj if r.get("doc_type") == "video" and r.get("status") == "ok"}
    txt_titles = {str(r.get("title", "")).lower() for r in kj if r.get("doc_type") == "video"}
    for r in kj:
        if r.get("doc_type") == "breakdown" and r.get("status") == "ok":
            d = dict(corpus="kajabi", id=r["id"], title=r.get("title", ""), duration=secs(r.get("duration")), words=r.get("words"), video=None)
            out["docs"].append(d)
            if r.get("lesson_id") not in tx and str(r.get("title", "")).lower() not in txt_titles:
                out["gaps"].append(dict(d, kind="breakdown_only", detail="frame breakdown only, no speech transcript", status="ok"))
    # Catalogue videos with no doc at all
    for cat in ["ref_ads_funnels", "ref_ads_funnels_clips", "ref_webinars"]:
        p = KB / "youtube_catalog" / f"{cat}.json"
        if not p.exists(): continue
        data = json.loads(p.read_text()); vids = data if isinstance(data, list) else data.get("videos", data.get("items", []))
        for v in vids:
            vid = v.get("id") or v.get("video_id")
            if vid and vid not in seen_vid:
                d = dict(corpus=cat, id=vid, title=v.get("title", ""), duration=secs(v.get("duration")), words=0, video=vid)
                out["docs"].append(d); out["gaps"].append(dict(d, kind="missing", detail="catalogue video, no doc", status=None)); seen_vid.add(vid)
    # Off-channel talks listed in docs/SOURCES.md (guest interviews published on other people's YouTube channels)
    for vid, corp, title in OFF_CHANNEL:
        if vid not in seen_vid:
            d = dict(corpus=corp, id=vid, title=title, duration=0, words=0, video=vid)
            out["docs"].append(d); out["gaps"].append(dict(d, kind="missing", detail="off-channel video (docs/SOURCES.md), no doc", status=None))
    out["total"] = len(out["docs"]); out["complete"] = out["total"] - len(out["gaps"])
    (KB / "transcript_audit.json").write_text(json.dumps(out, indent=1, ensure_ascii=False))
    from collections import Counter
    print("audited", out["total"], "complete", out["complete"], "gaps", len(out["gaps"]), dict(Counter(g["kind"] for g in out["gaps"])))
    for g in out["gaps"]: print(f"  {g['corpus']:22} {g['kind']:14} {g['id']:40} {g['duration']:>6}s {g['detail']} | {g['title'][:60]}")

if __name__ == "__main__": main()
