"""Ingest remaining FREE public pages: Haynes calculators + 4 missing blog URLs, Fladlien SPA overview, Rapid Crush public pages.
No gated/login/opt-in unlock. licence_pending. Usage: PYTHONPATH=. .venv/bin/python scripts/kb_ingest_free_pages.py
"""
import html, json, re, sys, time, urllib.request
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent; sys.path.insert(0, str(ROOT))
from operator_ai import config, kb_sources, throttle

UA = "Mozilla/5.0 (X11; Linux x86_64) OperatorAI-KB/1.0 (research, low rate)"
BOILER = re.compile(
    r"^(Skip to content|Toggle menu|Enter your email|Subscribe|Share|Leave a comment|All rights reserved|"
    r"Request an Assessment|RAPID CRUSH Request)", re.I)

HAYNES_EXTRA = [
    dict(id="webinar-calculator", url="https://jeremyhaynes.com/webinar-calculator/",
         doc_type="calculator", corpus="ref_ads_funnels_web",
         title="Webinar Financial Model Calculator"),
    dict(id="vsl-calculator", url="https://jeremyhaynes.com/vsl-calculator/",
         doc_type="calculator", corpus="ref_ads_funnels_web",
         title="VSL / Call Funnel Financial Model Calculator"),
    # 4 sitemap pages not yet in manifest (checked 23 Oct)
    dict(id="funnel-plan-change-results", url="https://jeremyhaynes.com/funnel-plan-change-results/",
         doc_type="post", corpus="ref_ads_funnels_web"),
    dict(id="defending-funnel-numbers", url="https://jeremyhaynes.com/defending-funnel-numbers/",
         doc_type="post", corpus="ref_ads_funnels_web"),
    dict(id="tax-strategy-business-funnel-cleanup", url="https://jeremyhaynes.com/tax-strategy-business-funnel-cleanup/",
         doc_type="post", corpus="ref_ads_funnels_web"),
    dict(id="meta-cost-cap-vs-bid-cap", url="https://jeremyhaynes.com/meta-cost-cap-vs-bid-cap/",
         doc_type="post", corpus="ref_ads_funnels_web"),
]

# Rapid Crush public overview pages (no form submit; assessment page = marketing copy only).
RC_PAGES = [
    dict(id="rc-home", url="https://rapidcrush.com/", path="/"),
    dict(id="rc-webinars", url="https://rapidcrush.com/webinars/", path="/webinars/"),
    dict(id="rc-services", url="https://rapidcrush.com/services/", path="/services/"),
    dict(id="rc-samples", url="https://rapidcrush.com/samples/", path="/samples/"),
    dict(id="rc-about", url="https://rapidcrush.com/about/", path="/about/"),
    dict(id="rc-contact", url="https://rapidcrush.com/contact/", path="/contact/"),
    dict(id="rc-assessment-overview", url="https://rapidcrush.com/assessment/", path="/assessment/",
         note="public marketing/overview copy only; assessment form never submitted"),
    dict(id="rc-sample-regen-clinic", url="https://rapidcrush.com/samples/regenerative-medicine-clinic/",
         path="/samples/regenerative-medicine-clinic/",
         note="public sample assessment published on the site"),
]

MIN = {"post": 150, "calculator": 80, "site": 40, "spa": 80}

def log(m):
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} free_pages: {m}"; print(line, flush=True)
    with open(Path(config.DATA_DIR) / "logs" / "kb_ingest.log", "a") as f: f.write(line + "\n")

def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=45) as r:
        return r.read().decode("utf-8", "ignore")

def done(cid):
    return {m["id"] for m in kb_sources.read_manifest(cid, source=True)}

def append(cid, rec):
    p = kb_sources.manifest_path(cid); p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "a", encoding="utf-8") as f: f.write(json.dumps(rec) + "\n")

def article_lines(h, kind="post"):
    """Extract readable lines. For Rapid Crush-style pages (div-heavy), split on block tags."""
    m = re.search(r"<main.*?</main>", h, re.S) or re.search(r"<article.*?</article>", h, re.S)
    body = m.group(0) if m else h
    body = re.sub(r"<(script|style|nav|footer|noscript)[^>]*>.*?</\1>", " ", body, flags=re.S | re.I)
    if kind in ("site", "calculator"):
        body = re.sub(r"<(input|button|select|textarea|svg|path|img)[^>]*>", " ", body, flags=re.I)
        parts = re.split(r"</?(?:div|section|p|h[1-6]|li|ul|ol|br|td|tr|blockquote|label)[^>]*>", body)
        lines = [re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", b))).strip() for b in parts]
        out = [l for l in lines if len(l.split()) >= 3 and not BOILER.search(l)]
    else:
        body = re.sub(r"<(form|aside)[^>]*>.*?</\1>", " ", body, flags=re.S | re.I)
        blocks = re.findall(r"<(?:p|h[1-4]|li|label|th|td)[^>]*>(.*?)</(?:p|h[1-4]|li|label|th|td)>", body, re.S)
        lines = [re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", b))).strip() for b in blocks]
        out = [l for l in lines if len(l.split()) >= 3 and not BOILER.search(l)]
    seen, clean = set(), []
    for l in out:
        k = l.lower()[:60]
        if k in seen: continue
        seen.add(k); clean.append(l)
    return clean

def spa_lines_from_js(js):
    strs = re.findall(r'["`]([^"`]{30,500})["`]', js)
    out, seen = [], set()
    skip = re.compile(r"[{}<>;=]|function|https?://|webpack|node_modules|React\.|mousedown|forceFrameRate|className|px-|flex |container mx", re.I)
    for s in strs:
        s = html.unescape(s.replace("\\n", " ").replace("\\t", " "))
        s = re.sub(r"\s+", " ", s).strip()
        if s.count(" ") < 5 or not re.search(r"[A-Za-z]{4}", s) or skip.search(s): continue
        k = s[:70]
        if k in seen: continue
        seen.add(k); out.append(s)
    return out

def write_doc(cid, did, title, url, doc_type, author, lines, note="", extra=None):
    d = Path(config.KB_DIR) / cid; d.mkdir(parents=True, exist_ok=True)
    words = sum(len(l.split()) for l in lines)
    min_w = MIN.get(doc_type, 80)
    meta = kb_sources.CORPORA[cid]
    rec = dict(id=did, title=title, url=url, doc_type=doc_type, source="web",
               author=author, licence_status=meta["licence_status"],
               ingested=time.strftime("%Y-%m-%dT%H:%M:%S%z"),
               note=note or "free public page; copyright reserved, licence_pending",
               provenance=dict(method="public_http_get", licence="copyright reserved; licence_pending"))
    if extra: rec.update(extra)
    if words >= min_w:
        (d / f"{did}.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
        rec.update(status="ok", file=f"{did}.txt", words=words, lines=len(lines))
    else:
        rec.update(status="too_short", words=words)
    append(cid, rec)
    log(f"{cid}: {did} {rec['status']} {words}")
    return rec["status"] == "ok"

def ingest_haynes(sleep=10):
    have = done("ref_ads_funnels_web"); n = 0
    # honour crawl-delay
    try:
        robots = get("https://jeremyhaynes.com/robots.txt")
        m = re.search(r"Crawl-delay:\s*(\d+)", robots)
        sleep = max(sleep, int(m.group(1)) if m else 0)
    except Exception: pass
    for item in HAYNES_EXTRA:
        if item["id"] in have:
            log(f"skip {item['id']} (have)"); continue
        throttle.wait()
        h = get(item["url"]); time.sleep(sleep)
        t = re.search(r"<title>(.*?)</title>", h, re.S)
        title = item.get("title") or (html.unescape(t.group(1)).strip() if t else item["id"])
        lines = article_lines(h, item["doc_type"])
        # calculators: keep field labels + how-to copy
        if item["doc_type"] == "calculator" and sum(len(l.split()) for l in lines) < 80:
            lines = article_lines(h, "post")
        note = "free public calculator page (formulas/labels/copy only; no gated unlock)" if item["doc_type"] == "calculator" else ""
        if write_doc("ref_ads_funnels_web", item["id"], title, item["url"], item["doc_type"],
                     "Jeremy Haynes", lines, note=note):
            n += 1
    return n

def ingest_fladlien_spa():
    cid = "ref_webinars_web"
    if "jf-home" in done(cid):
        log("skip jf-home"); return 0
    throttle.wait()
    h = get("https://jasonfladlien.com/")
    js_path = (re.search(r'src="(/assets/index-[^"]+\.js)"', h) or [None, None])[1]
    lines = []
    if js_path:
        js = get("https://jasonfladlien.com" + js_path)
        lines = spa_lines_from_js(js)
        time.sleep(2)
    # keep only substantive marketing copy (drop React internals that slipped through)
    keep = [l for l in lines if re.search(
        r"webinar|customer|business|position|marketing|pitch|Fladlien|product|transform|strategic|shark|Zoom|quarter.?billion",
        l, re.I)]
    if not keep: keep = lines[:40]
    return 1 if write_doc(cid, "jf-home", "Jason Fladlien — site overview (SPA copy)",
                          "https://jasonfladlien.com/", "spa", "Jason Fladlien", keep,
                          note="public SPA marketing copy extracted from published JS bundle; no gated content") else 0

def ingest_rapidcrush(sleep=2):
    cid = "ref_webinars_web"; have = done(cid); n = 0
    for item in RC_PAGES:
        if item["id"] in have:
            log(f"skip {item['id']}"); continue
        throttle.wait()
        h = get(item["url"]); time.sleep(sleep)
        t = re.search(r"<title>(.*?)</title>", h, re.S)
        title = html.unescape(t.group(1)).strip() if t else item["id"]
        lines = article_lines(h, "site")
        if write_doc(cid, item["id"], title, item["url"], "site", "Jason Fladlien / Rapid Crush",
                     lines, note=item.get("note", "public Rapid Crush overview page")):
            n += 1
    return n

def main():
    (Path(config.DATA_DIR) / "logs").mkdir(parents=True, exist_ok=True)
    n1 = ingest_haynes()
    n2 = ingest_fladlien_spa()
    n3 = ingest_rapidcrush()
    log(f"done: haynes_extra={n1} fladlien_spa={n2} rapidcrush={n3}")
    print(json.dumps(dict(haynes_extra=n1, fladlien_spa=n2, rapidcrush=n3)))

if __name__ == "__main__":
    main()
