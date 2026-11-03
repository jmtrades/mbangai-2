"""Ingest public material into the extended KB (SPEC_MBANG_v2.md section 3). Local/offline processing only: no AI calls, no paid APIs.

  YouTube: only ORIGINAL English captions are fetched (en-orig, or uploader en-GB/en-US). Machine-translated tracks are never
           requested: YouTube rate-limits them (HTTP 429), and a 429 stops the run.
  YouTube: yt-dlp lists the channel, ranks titles by webinar/funnel/ads relevance, downloads ONLY the auto-subtitles
           (no video/audio), cleans them to text lines + a timestamp sidecar.
  Blog:    reads the public sitemaps (posts, glossary, skills), honours robots.txt Crawl-delay, extracts article text.
           Email-gated content (the Agent Skills SKILL.md files) is never unlocked: only the public summary is kept.
  Podcast: reads the public RSS feed; ingests each episode's show notes (summary + chapter list). No audio is downloaded here.
Stops the whole run on any sign of a block (HTTP 429, bot check, 403). It never retries around a block.
Usage: PYTHONPATH=. .venv/bin/python scripts/kb_ingest.py <corpus_id> [--limit N] [--sleep S]"""
import argparse, html, json, re, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path
from operator_ai import throttle
from operator_ai import config, kb_sources

YTDLP = "/home/box/.local/bin/yt-dlp"
UA = "Mozilla/5.0 (X11; Linux x86_64) OperatorAI-KB/1.0 (research, low rate)"
PRIORITY = [(r"webinar|webinarmath|presentation|pitch", 6), (r"funnel|vsl|landing|registration|replay|show[- ]?(up|rate)", 5),
            (r"\bads?\b|advertis|creative|meta|facebook|retarget|hook", 4), (r"offer|high[- ]ticket|launch|close|closes|sales|objection", 3),
            (r"growth operat|rev[- ]?share|client|agency|info product|scale|scaling", 2), (r"email|sms|book(ed|ing)? calls?|appointment", 2)]
BLOCK = re.compile(r"HTTP Error 429|Sign in to confirm|not a bot|HTTP Error 403|Too Many Requests", re.I)

BOILER = re.compile(r"^(I hope you enjoy reading|Author:|Earnings Disclaimer|Get my content first|Add jeremyhaynes\.com|Owner and CEO|Do you have questions\?"
                    r"|Enter your email|Copy SKILL\.md|Part of the Jeremy Haynes Agent Skills)|is the founder of Megalodon|click here|unlock the full skill library", re.I)
MIN_WORDS = {"post": 150, "glossary": 40, "skill": 15, "show_notes": 40, "reading": 150}

class Blocked(Exception): pass

def score(title):
    t = title.lower(); return sum(w for rx, w in PRIORITY if re.search(rx, t))

def log(msg):
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}"; print(line, flush=True)
    with open(Path(config.DATA_DIR) / "logs" / "kb_ingest.log", "a") as f: f.write(line + "\n")

def done_ids(cid): return {m["id"] for m in kb_sources.read_manifest(cid, source=True)}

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

def article_text(h, kind="post"):
    m = re.search(r"<article.*?</article>", h, re.S) or re.search(r"<main.*?</main>", h, re.S)
    if kind == "glossary":                     # glossary pages: the first <article> is a related-post card; the entry is in <main>
        m = re.search(r"<main.*?</main>", h, re.S) or m
    body = m.group(0) if m else h
    body = re.sub(r"<(script|style|nav|footer|form|aside)[^>]*>.*?</\1>", " ", body, flags=re.S)
    blocks = re.findall(r"<(?:p|h[1-4]|li)[^>]*>(.*?)</(?:p|h[1-4]|li)>", body, re.S)
    lines = [re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", b))).strip() for b in blocks]
    out = [l for l in lines if len(l.split()) >= 4 and not BOILER.search(l)]
    if kind == "glossary" and sum(len(l.split()) for l in out) < 120:
        # glossary-style pages keep their text in <div>s: split on block-level tags instead, stop at the related-links footer
        parts = re.split(r"</?(?:div|section|p|h[1-6]|li|ul|ol|br)[^>]*>", body)
        alt = []
        for b in parts:
            t = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", b))).strip()
            if re.match(r"^(Back to glossary|Related Articles)", t, re.I): break
            if len(t.split()) >= 4 and not BOILER.search(t) and not re.match(r"^(Skip to content|Toggle menu)", t): alt.append(t)
        if sum(len(l.split()) for l in alt) > sum(len(l.split()) for l in out): out = alt
    return out

def doc_kind(u):
    path = u.split("://", 1)[-1].split("/", 1)[-1]
    return "glossary" if path.startswith("glossary/") else "skill" if path.startswith("skills/") else "post"

def blog_id(u):
    slug = u.rstrip("/").rsplit("/", 1)[-1]; k = doc_kind(u)
    return slug if k == "post" else f"{k[0]}-{slug}"          # g-<slug> / s-<slug>: glossary and skill slugs can repeat post slugs

def ingest_blog(cid, limit, sleep):
    meta = kb_sources.CORPORA[cid]; have = done_ids(cid)
    robots = _get("https://jeremyhaynes.com/robots.txt")
    m = re.search(r"Crawl-delay:\s*(\d+)", robots); sleep = max(sleep, int(m.group(1)) if m else 0)
    urls = []
    for sm in meta["urls"]:
        urls += re.findall(r"<loc>([^<]+)</loc>", _get(sm)); time.sleep(sleep)
    # section index pages (/skills/, /glossary/) are listings, not documents
    urls = [u for u in dict.fromkeys(urls) if u.rstrip("/").rsplit("/", 1)[-1] not in ("skills", "glossary") and blog_id(u) not in have]
    urls.sort(key=lambda u: -score(u.replace("-", " ")))
    log(f"{cid}: {len(urls)} pages not yet ingested; taking {min(limit, len(urls))}; crawl-delay {sleep}s")
    d = Path(config.KB_DIR) / cid; d.mkdir(parents=True, exist_ok=True); n_ok = 0
    for u in urls[:limit]:
        throttle.wait()
        did, kind = blog_id(u), doc_kind(u)
        h = _get(u); t = re.search(r"<title>(.*?)</title>", h, re.S)
        lines = article_text(h, kind); words = sum(len(l.split()) for l in lines)
        res = dict(status="ok", file=f"{did}.txt", words=words, lines=len(lines)) if words >= MIN_WORDS[kind] else dict(status="too_short", words=words)
        if kind == "skill": res["note"] = "public summary only; full SKILL.md is email-gated (not unlocked)"
        if res["status"] == "ok": (d / f"{did}.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
        append(cid, dict(id=did, title=html.unescape(t.group(1)).strip() if t else did, url=u, priority=score(did.replace("-", " ")), doc_type=kind,
                         source="blog", author=meta["author"], licence_status=meta["licence_status"], ingested=time.strftime("%Y-%m-%dT%H:%M:%S%z"), **res))
        n_ok += res["status"] == "ok"; log(f"{cid}: {did} {res['status']} {words}")
        time.sleep(sleep)
    return n_ok

def _cdata(x): return re.sub(r"<!\[CDATA\[|\]\]>", "", x or "")

def notes_lines(desc):
    """Show notes HTML -> text lines (summary paragraphs + chapter list); chapter stamps feed the timestamp sidecar."""
    out = []
    for b in re.findall(r"<(?:p|li)[^>]*>(.*?)</(?:p|li)>", desc, re.S) or [desc]:
        t = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", b))).strip()
        if t and not re.match(r"^(follow|subscribe|listen|watch|connect|---)", t, re.I): out.append(t)
    return out

def ingest_podcast(cid, limit, sleep):
    meta = kb_sources.CORPORA[cid]; have = done_ids(cid)
    x = _get(meta["urls"][0]); items = re.findall(r"<item>(.*?)</item>", x, re.S)
    d = Path(config.KB_DIR) / cid; d.mkdir(parents=True, exist_ok=True); n_ok = 0
    todo = []
    for it in items:
        g = re.search(r"<guid[^>]*>(.*?)</guid>", it, re.S); gid = re.sub(r"[^A-Za-z0-9_-]", "", _cdata(g.group(1)) if g else "")[:40]
        if gid and gid not in have: todo.append((gid, it))
    log(f"{cid}: {len(todo)} episodes not yet ingested (of {len(items)}); taking {min(limit, len(todo))}")
    for gid, it in todo[:limit]:
        throttle.wait()
        tt = html.unescape(_cdata((re.search(r"<title>(.*?)</title>", it, re.S) or [None, ""])[1])).strip()
        link = _cdata((re.search(r"<link>(.*?)</link>", it, re.S) or [None, ""])[1]).strip()
        pub = _cdata((re.search(r"<pubDate>(.*?)</pubDate>", it, re.S) or [None, ""])[1]).strip()
        desc = html.unescape(_cdata((re.search(r"<description>(.*?)</description>", it, re.S) or [None, ""])[1])) if "<description>" in it else ""
        lines = [tt] + notes_lines(desc); words = sum(len(l.split()) for l in lines)
        times = []
        for l in lines:
            mm = re.match(r"^(\d{1,2}):(\d\d)(?::(\d\d))?\b", l)
            times.append((int(mm.group(1)) * 60 + int(mm.group(2)) if not mm.group(3) else int(mm.group(1)) * 3600 + int(mm.group(2)) * 60 + int(mm.group(3))) if mm else (times[-1] if times else 0))
        res = dict(status="ok", file=f"{gid}.txt", words=words, lines=len(lines)) if words >= MIN_WORDS["show_notes"] else dict(status="too_short", words=words)
        if res["status"] == "ok":
            (d / f"{gid}.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
            if any(times): (d / f"{gid}.times.json").write_text(json.dumps(times))
        append(cid, dict(id=gid, title=tt, url=link, published=pub, priority=score(tt), doc_type="show_notes", source="podcast",
                         author=meta["author"], licence_status=meta["licence_status"], ingested=time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                         note="show notes only (the feed publishes no transcript)", **res))
        n_ok += res["status"] == "ok"
    log(f"{cid}: {n_ok} show-notes docs written"); time.sleep(sleep)
    return n_ok

# Free public texts from the 20 Oct 1-1 study list, each from the rights holder's own free site (robots.txt crawl-delay respected).
READING = [dict(id=f"boron-{i:02d}", url=f"https://thegaryhalbertletter.com/Boron/" + (f"BoronLetterCh{i}.htm" if i <= 3 else f"TChapter{i}.htm"), author="Gary Halbert",
                title=f"The Boron Letters, chapter {i}", robots="https://thegaryhalbertletter.com/robots.txt") for i in range(1, 26)] + [
    dict(id="copywriter-club-432-webinars", url="https://thecopywriterclub.com/webinars-jason-fladlien/", author="Jason Fladlien",
         title="Copywriter Club podcast #432 (webinars): transcript", robots="https://thecopywriterclub.com/robots.txt")]

def _get_bytes(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=30) as r: raw = r.read()
    except urllib.error.HTTPError as e:
        if e.code in (403, 429): raise Blocked(f"HTTP {e.code} on {url}")
        if e.code == 404: return None
        raise
    for enc in ("utf-8", "cp1252", "latin-1"):
        try: return raw.decode(enc)
        except UnicodeDecodeError: pass

def page_lines(h):
    """Old-style HTML (font/br layout) or modern article -> text lines; keeps paragraphs of 4+ words."""
    out = article_text(h)
    if sum(len(l.split()) for l in out) >= 400: return out
    body = re.sub(r"<(script|style|nav|footer|form|head)[^>]*>.*?</\1>", " ", h, flags=re.S | re.I)
    parts = re.split(r"(?i)<br\s*/?>\s*<br\s*/?>|</?(?:p|div|td|tr|h[1-6]|li|blockquote)[^>]*>", body)
    lines = [re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", b))).strip() for b in parts]
    return [l for l in lines if len(l.split()) >= 4 and not BOILER.search(l) and not re.search(r"(?i)all rights reserved|sign ?up|newsletter archives", l)]

def ingest_reading(cid, limit, sleep):
    meta = kb_sources.CORPORA[cid]; have = done_ids(cid); delays = {}
    d = Path(config.KB_DIR) / cid; d.mkdir(parents=True, exist_ok=True); n_ok = 0
    todo = [r for r in READING if r["id"] not in have][:limit]
    log(f"{cid}: {len(todo)} texts not yet ingested")
    for r in todo:
        throttle.wait()
        if r["robots"] not in delays:
            rb = _get_bytes(r["robots"]) or ""; m = re.search(r"Crawl-delay:\s*(\d+)", rb); delays[r["robots"]] = max(sleep, int(m.group(1)) if m else 0)
            time.sleep(delays[r["robots"]])
        h = _get_bytes(r["url"])
        lines = page_lines(h) if h else []; words = sum(len(l.split()) for l in lines)
        res = dict(status="ok", file=f"{r['id']}.txt", words=words, lines=len(lines)) if words >= 300 else dict(status="not_found" if h is None else "too_short", words=words)
        if res["status"] == "ok": (d / f"{r['id']}.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
        append(cid, dict(id=r["id"], title=r["title"], url=r["url"], priority=score(r["title"]), doc_type="reading", source="web",
                         author=r["author"], licence_status=meta["licence_status"], ingested=time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                         note="free on the rights holder's own site; copyright reserved, licence_pending", **res))
        n_ok += res["status"] == "ok"; log(f"{cid}: {r['id']} {res['status']} {words}")
        time.sleep(delays[r["robots"]])
    return n_ok

def ingest_newsletter(cid, limit, sleep):
    """Substack public archive: lists posts via the public archive endpoint and keeps only audience == "everyone".
    Subscriber-only or paid posts are recorded as skipped and never fetched (no sign-up, no paywall)."""
    meta = kb_sources.CORPORA[cid]; have = done_ids(cid); base = meta["urls"][0]
    posts, off = [], 0
    while True:
        page = json.loads(_get(f"{base}?sort=new&offset={off}&limit=25"))
        if not page: break
        posts += page; off += len(page); time.sleep(sleep)
    todo = [p for p in posts if p["slug"] not in have][:limit]
    log(f"{cid}: {len(posts)} posts in the public archive; {len(todo)} not yet ingested")
    d = Path(config.KB_DIR) / cid; d.mkdir(parents=True, exist_ok=True); n_ok = 0
    host = base.split("/api/")[0]
    for p in todo:
        throttle.wait()
        url = p.get("canonical_url") or f"{host}/p/{p['slug']}"
        if p.get("audience") != "everyone":
            res = dict(status="skipped_gated", words=0)
        else:
            full = json.loads(_get(f"{host}/api/v1/posts/{p['slug']}"))
            body = full.get("body_html") or ""
            blocks = re.findall(r"<(?:p|h[1-4]|li|blockquote)[^>]*>(.*?)</(?:p|h[1-4]|li|blockquote)>", body, re.S)
            lines = [re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", b))).strip() for b in blocks]
            lines = [l for l in lines if len(l.split()) >= 3 and not re.match(r"^(Subscribe|Share|Leave a comment)", l)]
            if full.get("subtitle"): lines.insert(0, full["subtitle"].strip())
            words = sum(len(l.split()) for l in lines)
            res = dict(status="ok", file=f"{p['slug']}.txt", words=words, lines=len(lines)) if words >= 150 else dict(status="too_short", words=words)
            if res["status"] == "ok": (d / f"{p['slug']}.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
            time.sleep(sleep)
        append(cid, dict(id=p["slug"], title=html.unescape(p.get("title") or p["slug"]).strip(), url=url, priority=score(p.get("title") or ""),
                         doc_type="newsletter", source="newsletter", author=meta["author"], licence_status=meta["licence_status"],
                         published=p.get("post_date"), ingested=time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                         note="public post on the author's own newsletter; copyright reserved, licence_pending", **res))
        n_ok += res["status"] == "ok"; log(f"{cid}: {p['slug']} {res['status']} {res['words']}")
    return n_ok

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("corpus"); ap.add_argument("--limit", type=int, default=40); ap.add_argument("--sleep", type=float, default=4)
    a = ap.parse_args()
    (Path(config.DATA_DIR) / "logs").mkdir(parents=True, exist_ok=True)
    try:
        src = kb_sources.CORPORA[a.corpus]["source"]
        n = (ingest_youtube if src == "youtube" else ingest_podcast if src == "podcast" else ingest_newsletter if src == "newsletter" else ingest_reading if a.corpus == "ref_reading" else ingest_blog)(a.corpus, a.limit, a.sleep)
        log(f"{a.corpus}: batch finished, {n} ok")
    except Blocked as e:
        Path(config.KB_DIR).mkdir(parents=True, exist_ok=True)
        (Path(config.KB_DIR) / "BLOCKED").write_text(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {a.corpus}: {e}\n")
        log(f"{a.corpus}: BLOCKED, stopping (not routing around it): {e}"); sys.exit(3)
