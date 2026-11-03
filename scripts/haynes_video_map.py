"""Which Haynes YouTube videos have a written version the creator published on his own site: crawl each ingested blog post
(jeremyhaynes.com, public, robots crawl-delay honoured, throttled) and record the YouTube video ids embedded in it.
Writes data/kb/youtube_catalog/haynes_blog_video_map.json {video_id: [blog doc ids]}. Resumable. Zero AI, no YouTube requests."""
import json, re, sys, time, urllib.request
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))
from operator_ai import kb_sources, throttle
OUT = ROOT / "data" / "kb" / "youtube_catalog" / "haynes_blog_video_map.json"
UA = "Mozilla/5.0 (X11; Linux x86_64) OperatorAI-KB/1.0 (research, low rate)"
YT = re.compile(r"(?:youtube(?:-nocookie)?\.com/(?:embed/|watch\?v=|shorts/)|youtu\.be/)([A-Za-z0-9_-]{11})")
def main():
    st = json.loads(OUT.read_text()) if OUT.exists() else {"pages": {}, "videos": {}}
    rows = [r for r in kb_sources.read_manifest("ref_ads_funnels_web", source=True) if r.get("url") and r.get("doc_type") in ("post", None)]
    todo = [r for r in rows if r["id"] not in st["pages"]]
    print(f"{len(todo)} of {len(rows)} posts to scan", flush=True)
    for i, r in enumerate(todo):
        if i % 10 == 0: throttle.wait()
        try: h = urllib.request.urlopen(urllib.request.Request(r["url"], headers={"User-Agent": UA}), timeout=40).read().decode("utf-8", "ignore")
        except Exception as e: st["pages"][r["id"]] = {"error": str(e)[:80]}; continue
        ids = sorted(set(YT.findall(h)))
        st["pages"][r["id"]] = {"videos": ids}
        for v in ids: st["videos"].setdefault(v, []).append(r["id"])
        if i % 20 == 0: OUT.write_text(json.dumps(st)); print(f"{i}/{len(todo)} scanned, {len(st['videos'])} videos mapped", flush=True)
        time.sleep(2)
    OUT.write_text(json.dumps(st)); print(f"done: {len(st['pages'])} posts, {len(st['videos'])} distinct videos", flush=True)
if __name__ == "__main__": main()
