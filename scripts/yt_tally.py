"""YouTube completeness tally (21 Oct 16:47 order, Part 3). Reads only local files and writes
data/kb/youtube_catalog/summary.json. A video counts as having text when we hold it through a legitimate route:
  captions          - caption track ingested before the bot check (ref_webinars manifest, status ok)
  podcast_audio     - the same talk's public podcast RSS audio, transcribed locally (title match >= 0.85)
  creator_blog      - the creator embedded the video in a post on his own blog that we ingested (a written version, not a verbatim transcript)
Nothing here touches YouTube."""
import difflib, json, re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from operator_ai import config
KB = Path(config.KB_DIR); CAT = KB / "youtube_catalog"

def rows(cid):
    p = KB / cid / "manifest.jsonl"
    return [json.loads(l) for l in p.read_text().splitlines() if l.strip()] if p.exists() else []
def norm(t): return re.sub(r"[^a-z0-9 ]", "", (t or "").lower()).strip()

def main():
    out = {}
    blog_ok = {r["id"] for r in rows("ref_ads_funnels_web") if r.get("status") == "ok"}
    vmap = json.loads((CAT / "haynes_blog_video_map.json").read_text()) if (CAT / "haynes_blog_video_map.json").exists() else {"pages": {}}
    blog_vids = {v for pg, d in vmap["pages"].items() if pg in blog_ok for v in d.get("videos", [])}
    pod = rows("ref_webinars_podcast")
    tx_titles = [norm(r["title"]) for r in pod if r.get("doc_type") == "podcast_transcript" and r.get("status") == "ok"]
    all_titles = [norm(r["title"]) for r in pod if r.get("doc_type") == "show_notes"]
    for cid in ("ref_ads_funnels", "ref_ads_funnels_clips", "ref_webinars"):
        f = CAT / f"{cid}.json"
        if not f.exists(): continue
        cat = json.loads(f.read_text()); vids = cat["videos"]
        caps = {r["id"] for r in rows(cid) if r.get("status") == "ok"}
        got = {"captions": 0, "podcast_audio": 0, "creator_blog": 0}; pending_audio = 0; have = 0; long_total = long_have = 0
        for v in vids:
            t = norm(v.get("title")); how = None
            if v["id"] in caps: how = "captions"
            elif cid == "ref_webinars" and t and difflib.get_close_matches(t, tx_titles, n=1, cutoff=0.85): how = "podcast_audio"
            elif v["id"] in blog_vids: how = "creator_blog"
            elif cid == "ref_webinars" and t and difflib.get_close_matches(t, all_titles, n=1, cutoff=0.85): pending_audio += 1
            if how: got[how] += 1; have += 1
            if v.get("tab") != "shorts": long_total += 1; long_have += bool(how)
        out[cid] = dict(channel=cat.get("channel"), status=cat.get("status"), total=len(vids),
                        by_tab={k: v.get("count", v) if isinstance(v, dict) else v for k, v in cat.get("tabs", {}).items()},
                        with_text=have, **got, podcast_audio_still_transcribing=pending_audio, missing=len(vids) - have,
                        long_form_total=long_total, long_form_with_text=long_have, long_form_missing=long_total - long_have)
    (CAT / "summary.json").write_text(json.dumps(out, indent=1))
    print(json.dumps(out, indent=1))

if __name__ == "__main__": main()
