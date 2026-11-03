"""Hormozi layer: the show's OWN published episode transcripts (podcast:transcript VTT links in the public RSS feed of
'The Game with Alex Hormozi'). Free, no audio download, no YouTube. Corpus ref_offers (licence_pending, source_unconfirmed).
Usage: .venv/bin/python scripts/kb_ingest_hormozi_feed.py --feed /workspace/topnames_feeds/hormozi.json [--limit 220]"""
import argparse, json, re, hashlib, sys, time, urllib.request
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent; sys.path.insert(0, str(ROOT))
from operator_ai import config, kb_sources
CID = "ref_offers"; UA = "Mozilla/5.0 (X11; Linux x86_64) OperatorAI-KB/1.0 (research, low rate)"
KW = re.compile(r"offer|sales|sell|clos|objection|lead|price|pricing|agency|client|scale|scaling|hire|hiring|team|content|ads|advertis|"
                r"money model|retention|churn|upsell|funnel|marketing|cold|outreach|referral|appointment|setter|show rate|guarantee|value|"
                r"bottleneck|constraint|grow|\$100m|leads|customer", re.I)
SKIP = re.compile(r"politic|dating|wife|relationship|crypto|diet|workout|fitness|religion", re.I)

def get(u):
    with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": UA}), timeout=60) as r: return r.read().decode("utf-8", "ignore")

def main(feed, limit):
    eps = [e for e in json.load(open(feed)) if e.get("transcript") and not SKIP.search(e["title"])]
    for e in eps: e["score"] = len(KW.findall(e["title"])) * 3 + len(KW.findall(e["desc"]))
    eps = [e for e in eps if e["score"] >= 3 and e["dur"] >= 8 * 60]
    eps.sort(key=lambda e: -e["score"])
    d = Path(config.KB_DIR) / CID; d.mkdir(parents=True, exist_ok=True)
    have = {m["id"] for m in kb_sources.read_manifest(CID, source=True)}; n = 0
    for e in eps[:limit]:
        did = "ep-" + re.sub(r"[^a-z0-9]+", "-", e["title"].lower())[:60].strip("-") + "-" + hashlib.sha1((e["guid"] or e["audio"]).encode()).hexdigest()[:6]
        if did in have: continue
        try: vtt = get(e["transcript"])
        except Exception as ex: print("ERR", did, ex); continue
        lines = kb_sources.vtt_to_lines(vtt, words_per_line=60)
        words = sum(len(t.split()) for _, t in lines)
        rec = dict(id=did, title=e["title"], url=e["link"] or e["audio"], transcript_url=e["transcript"], doc_type="podcast_transcript",
                   source="podcast", author="Alex Hormozi", show="The Game with Alex Hormozi", published=e["date"], duration=e["dur"],
                   licence_status="licence_pending", ingested=time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                   note="episode transcript published by the show in its own public RSS feed (podcast:transcript); copyright reserved, licence_pending",
                   provenance=dict(method="public_rss_podcast_transcript", licence="copyright reserved; licence_pending for product use"))
        if words >= 300:
            (d / f"{did}.txt").write_text("\n".join(t for _, t in lines) + "\n", encoding="utf-8")
            (d / f"{did}.times.json").write_text(json.dumps([s for s, _ in lines]))
            rec.update(status="ok", file=f"{did}.txt", words=words, lines=len(lines)); n += 1
        else: rec.update(status="too_short", words=words)
        with open(d / "manifest.jsonl", "a") as f: f.write(json.dumps(rec) + "\n")
        time.sleep(1.0)
    print(f"{n} Hormozi transcripts ingested (candidates {len(eps)})")

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--feed", default="/workspace/topnames_feeds/hormozi.json"); ap.add_argument("--limit", type=int, default=220)
    a = ap.parse_args(); main(a.feed, a.limit)
