"""Free public Magnetic Marketing blog posts (Dan Kennedy) -> data/kb/ref_direct_response (27 Oct top-names layer).
robots.txt allows /blog/ for every user agent (only sales-letter/order-form pages are disallowed; never fetched). No login, no gated
downloads, nothing bought. 2 s between requests. Income/result claims are stripped at answer time (runtime.strip_income_claims)."""
import html, json, re, sys, time, urllib.request
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1])); sys.path.insert(0, str(Path(__file__).resolve().parent))
from operator_ai import config, kb_sources, throttle
from kb_ingest import article_text
CID = "ref_direct_response"; UA = "Mozilla/5.0 (X11; Linux x86_64) OperatorAI-KB/1.0 (research; low rate)"
SKIP_SLUG = {"blog", "dan-kennedy-blog", "dan-kennedy-podcast", "daily-emails"}
DIS = re.compile(r"sales-letter|order-form|wwd-mh")
def get(u):
    with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": UA}), timeout=30) as r: return r.read().decode("utf-8", "ignore")
def main(limit=260):
    d = Path(config.KB_DIR) / CID; d.mkdir(parents=True, exist_ok=True)
    have = {m["id"] for m in kb_sources.read_manifest(CID, source=True)}
    urls = [u for u in dict.fromkeys(re.findall(r"<loc>([^<]+)</loc>", get("https://magneticmarketing.com/sitemap.xml")))
            if "/blog/" in u and not DIS.search(u) and u.rstrip("/").rsplit("/", 1)[-1] not in SKIP_SLUG]
    n = 0
    for u in urls[:limit]:
        did = "mm-" + u.rstrip("/").rsplit("/", 1)[-1][:90]
        if did in have: continue
        throttle.wait()
        try: h = get(u)
        except Exception as e:
            print(did, "error", e, flush=True); time.sleep(2); continue
        t = re.search(r"<title>(.*?)</title>", h, re.S); title = html.unescape(t.group(1)).strip() if t else did
        lines = article_text(h); words = sum(len(l.split()) for l in lines)
        rec = dict(id=did, title=title, url=u, source="blog", author=kb_sources.CORPORA[CID]["author"], licence_status=kb_sources.PUBLIC_UNLICENSED,
                   provenance="public_blog", ingested=time.strftime("%Y-%m-%dT%H:%M:%S%z"))
        if words >= 250:
            (d / f"{did}.txt").write_text("\n".join(lines) + "\n", encoding="utf-8"); rec.update(status="ok", file=f"{did}.txt", words=words, lines=len(lines)); n += 1
        else: rec.update(status="too_short", words=words)
        with open(d / "manifest.jsonl", "a", encoding="utf-8") as f:
            import fcntl; fcntl.flock(f, fcntl.LOCK_EX); f.write(json.dumps(rec) + "\n")
        print(did, rec["status"], words, flush=True); time.sleep(2)
    print("done", n, flush=True)
if __name__ == "__main__": main(int(sys.argv[1]) if len(sys.argv) > 1 else 260)
