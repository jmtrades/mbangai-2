"""Ingest public material into the extended KB (SPEC_MBANG_v2.md section 3). Local/offline processing only: no AI calls, no paid APIs.

  YouTube: only ORIGINAL English captions are fetched (en-orig, or uploader en-GB/en-US). Machine-translated tracks are never
           requested: YouTube rate-limits them (HTTP 429), and a 429 stops the run.
  YouTube: yt-dlp lists the channel, ranks titles by webinar/funnel/ads relevance, downloads ONLY the auto-subtitles
           (no video/audio), cleans them to text lines + a timestamp sidecar.
  Blog:    reads the public sitemap, honours robots.txt Crawl-delay, extracts article text.
Stops the whole run on any sign of a block (HTTP 429, bot check, 403). It never retries around a block.
Usage: PYTHONPATH=. .venv/bin/python scripts/kb_ingest.py <corpus_id> [--limit N] [--sleep S]"""
import argparse, html, json, re, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path
from operator_ai import config, kb_sources

YTDLP = "/home/box/.local/bin/yt-dlp"
UA = "Mozilla/5.0 (X11; Linux x86_64) OperatorAI-KB/1.0 (research, low rate)"
PRIORITY = [(r"webinar|webinarmath|presentation|pitch", 6), (r"funnel|vsl|landing|registration|replay|show[- ]?(up|rate)", 5),
            (r"\bads?\b|advertis|creative|meta|facebook|retarget|hook", 4), (r"offer|high[- ]ticket|launch|close|closes|sales|objection", 3),
            (r"growth operat|rev[- ]?share|client|agency|info product|scale|scaling", 2), (r"email|sms|book(ed|ing)? calls?|appointment", 2)]
BLOCK = re.compile(r"HTTP Error 429|Sign in to confirm|not a bot|HTTP Error 403|Too Many Requests", re.I)

BOILER = re.compile(r"^(I hope you enjoy reading|Author:|Earnings Disclaimer|Get my content first|Add jeremyhaynes\.com|Owner and CEO|Do you have questions\?)|is the founder of Megalodon|click here", re.I)

class Blocked(Exception): pass

def score(title):
    t = title.lower(); return sum(w for rx, w in PRIORITY if re.search(rx, t))

def log(msg):
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}"; print(line, flush=True)
    with open(Path(config.DATA_DIR) / "logs" / "kb_ingest.log", "a") as f: f.write(line + "\n")

def done_ids(cid): return {m["id"] for m in kb_sources.read_manifest(cid)}

def append(cid, rec):
    p = kb_sources.manifest_path(cid); p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "a", encoding="utf-8") as f: f.write(json.dumps(rec) + "\n")

def yt_list(url):
    r = subprocess.run([YTDLP, "--flat-playlist", "--print", "%(id)s\t%(title)s\t%(duration)s", url], capture_output=True, text=True, timeout=300)
    if BLOCK.search(r.stderr): raise Blocked(r.stderr.strip().splitlines()[-1][:200])
    out = []
    for line in r.stdout.splitlines():
        p = line.split("\t")
        if len(p) == 3: out.append(dict(id=p[0], title=p[1], duration=int(float(p[2])) if p[2] not in ("NA", "None", "") else 0))
    return out

def yt_one(cid, v):
    d = Path(config.KB_DIR) / cid; d.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        r = subprocess.run([YTDLP, "--skip-download", "--write-auto-subs", "--write-subs", "--sub-langs", "en-orig,en-GB,en-US", "--sub-format", "vtt",
                            "-o", f"{tmp}/%(id)s.%(ext)s", f"https://www.youtube.com/watch?v={v['id']}"], capture_output=True, text=True, timeout=240)
        if BLOCK.search(r.stderr): raise Blocked(r.stderr.strip().splitlines()[-1][:200])
        vtts = sorted(Path(tmp).glob("*.vtt"), key=lambda p: (".en.vtt" not in p.name, len(p.name)))
        if not vtts: return dict(status="no_english_original_captions", note=(r.stderr.strip().splitlines() or [""])[-1][:160])
        lines = kb_sources.vtt_to_lines(vtts[0].read_text(encoding="utf-8", errors="ignore"))
    words = sum(len(t.split()) for _, t in lines)
    if words < 150: return dict(status="too_short", words=words)
    (d / f"{v['id']}.txt").write_text("\n".join(t for _, t in lines) + "\n", encoding="utf-8")
    (d / f"{v['id']}.times.json").write_text(json.dumps([s for s, _ in lines]))
    return dict(status="ok", file=f"{v['id']}.txt", words=words, lines=len(lines))

def ingest_youtube(cid, limit, sleep, min_dur=180):
    meta = kb_sources.CORPORA[cid]; have = done_ids(cid)
    vids = [v for v in yt_list(meta["urls"][0]) if v["duration"] >= min_dur and v["id"] not in have]
    vids.sort(key=lambda v: (-score(v["title"]), -v["duration"]))
    log(f"{cid}: {len(vids)} candidates not yet ingested; taking {min(limit, len(vids))}")
    n_ok = 0
    for v in vids[:limit]:
        res = yt_one(cid, v)
        append(cid, dict(id=v["id"], title=v["title"], url=f"https://www.youtube.com/watch?v={v['id']}", duration=v["duration"],
                         priority=score(v["title"]), source="youtube", author=meta["author"], licence_status=meta["licence_status"],
                         ingested=time.strftime("%Y-%m-%dT%H:%M:%S%z"), **res))
        n_ok += res["status"] == "ok"
        log(f"{cid}: {v['id']} {res['status']} {res.get('words', '')}")
        time.sleep(sleep)
    return n_ok

def _get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=30) as r: return r.read().decode("utf-8", "ignore")
    except urllib.error.HTTPError as e:
        if e.code in (403, 429): raise Blocked(f"HTTP {e.code} on {url}")
        raise

def article_text(h):
    m = re.search(r"<article.*?</article>", h, re.S) or re.search(r"<main.*?</main>", h, re.S)
    body = m.group(0) if m else h
    body = re.sub(r"<(script|style|nav|footer|form|aside)[^>]*>.*?</\1>", " ", body, flags=re.S)
    blocks = re.findall(r"<(?:p|h[1-4]|li)[^>]*>(.*?)</(?:p|h[1-4]|li)>", body, re.S)
    lines = [re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", b))).strip() for b in blocks]
    return [l for l in lines if len(l.split()) >= 4 and not BOILER.search(l)]

def ingest_blog(cid, limit, sleep):
    meta = kb_sources.CORPORA[cid]; have = done_ids(cid)
    robots = _get("https://jeremyhaynes.com/robots.txt")
    m = re.search(r"Crawl-delay:\s*(\d+)", robots); sleep = max(sleep, int(m.group(1)) if m else 0)
    urls = re.findall(r"<loc>([^<]+)</loc>", _get(meta["urls"][0]))
    urls = [u for u in urls if u.rstrip("/").rsplit("/", 1)[-1] not in have]
    urls.sort(key=lambda u: -score(u.replace("-", " ")))
    log(f"{cid}: {len(urls)} posts not yet ingested; taking {min(limit, len(urls))}; crawl-delay {sleep}s")
    d = Path(config.KB_DIR) / cid; d.mkdir(parents=True, exist_ok=True); n_ok = 0
    for u in urls[:limit]:
        slug = u.rstrip("/").rsplit("/", 1)[-1]
        h = _get(u); t = re.search(r"<title>(.*?)</title>", h, re.S)
        lines = article_text(h); words = sum(len(l.split()) for l in lines)
        res = dict(status="ok", file=f"{slug}.txt", words=words, lines=len(lines)) if words >= 150 else dict(status="too_short", words=words)
        if res["status"] == "ok": (d / f"{slug}.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
        append(cid, dict(id=slug, title=html.unescape(t.group(1)).strip() if t else slug, url=u, priority=score(slug.replace("-", " ")),
                         source="blog", author=meta["author"], licence_status=meta["licence_status"], ingested=time.strftime("%Y-%m-%dT%H:%M:%S%z"), **res))
        n_ok += res["status"] == "ok"; log(f"{cid}: {slug} {res['status']} {words}")
        time.sleep(sleep)
    return n_ok

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("corpus"); ap.add_argument("--limit", type=int, default=40); ap.add_argument("--sleep", type=float, default=4)
    a = ap.parse_args()
    (Path(config.DATA_DIR) / "logs").mkdir(parents=True, exist_ok=True)
    try:
        src = kb_sources.CORPORA[a.corpus]["source"]
        n = ingest_youtube(a.corpus, a.limit, a.sleep) if src == "youtube" else ingest_blog(a.corpus, a.limit, a.sleep)
        log(f"{a.corpus}: batch finished, {n} ok")
    except Blocked as e:
        Path(config.KB_DIR).mkdir(parents=True, exist_ok=True)
        (Path(config.KB_DIR) / "BLOCKED").write_text(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {a.corpus}: {e}\n")
        log(f"{a.corpus}: BLOCKED, stopping (not routing around it): {e}"); sys.exit(3)
