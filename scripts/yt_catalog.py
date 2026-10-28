"""Complete public video lists for the reference YouTube channels (Haynes main + clips, Fladlien), built ONLY from public pages:
the channel's own /videos, /shorts and /streams tabs rendered in a normal headless browser (no cookies, no proxy, no login, no
retries around a bot check: if YouTube shows a bot check or a consent wall the channel is recorded as blocked and we stop), plus
the channel RSS feed. Writes data/kb/youtube_catalog/<corpus>.json: {channel, tabs: {tab: [ids]}, videos: [{id,title,tab}], status}.
Then marks which videos already have a transcript by a legitimate route (captions fetched before the 10:14 block, or a written
version the creator published on his own site, see scripts/haynes_video_map.py). Throttled: nice + operator_ai.throttle.wait()."""
import json, re, sys, time, urllib.request
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))
from operator_ai import throttle
OUT = ROOT / "data" / "kb" / "youtube_catalog"; OUT.mkdir(parents=True, exist_ok=True)
CHANNELS = {"ref_ads_funnels": "https://www.youtube.com/@JeremyHaynesTraining", "ref_ads_funnels_clips": "https://www.youtube.com/@TheHaynesFeed",
            "ref_webinars": "https://www.youtube.com/channel/UCP6_pxA7BZ0h3vn39syGzAQ"}
BOT = re.compile(r"confirm you.?re not a bot|unusual traffic|Sign in to confirm", re.I)
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"

def tab_ids(pg, url, max_scrolls=400):
    pg.goto(url, wait_until="domcontentloaded", timeout=90000); pg.wait_for_timeout(5000)
    if BOT.search(pg.content()[:200000]): return None, "bot_check"
    seen, stall = {}, 0
    for _ in range(max_scrolls):
        items = pg.eval_on_selector_all("a[href*='/watch?v='], a[href*='/shorts/']",
            "els=>els.map(e=>[e.getAttribute('href'), (e.getAttribute('title')||e.getAttribute('aria-label')||e.innerText||'').trim()])")
        n = len(seen)
        for href, title in items:
            m = re.search(r"(?:v=|/shorts/)([A-Za-z0-9_-]{11})", href or "")
            t = "" if re.fullmatch(r"[\d:\s]+|SHORTS|Now playing", title or "", re.I) else re.sub(r"\s+", " ", title or "")
            t = re.sub(r"\s+\d+ (?:minutes?|seconds?|hours?).*$|\s*-\s*play Short$", "", t)
            if m and (m.group(1) not in seen or len(t) > len(seen[m.group(1)])): seen[m.group(1)] = t[:200]
        stall = stall + 1 if len(seen) == n else 0
        if stall >= 6: break
        pg.mouse.wheel(0, 6000); pg.wait_for_timeout(1200)
        if BOT.search(pg.content()[:50000]): return seen, "bot_check_midway"
    return seen, "ok"

def header_count(html):
    m = re.search(r'"content":"([0-9.,K]+) videos"', html); return m.group(1) if m else None

def rss(cid_url, html):
    m = re.search(r'"externalId":"(UC[^"]+)"', html) or re.search(r"channel/(UC[A-Za-z0-9_-]+)", cid_url)
    if not m: return None, []
    ch = m.group(1)
    try:
        x = urllib.request.urlopen(urllib.request.Request(f"https://www.youtube.com/feeds/videos.xml?channel_id={ch}", headers={"User-Agent": UA}), timeout=30).read().decode()
        return ch, re.findall(r"<yt:videoId>([^<]+)</yt:videoId>", x)
    except Exception: return ch, []

def main(only=None):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox", "--renderer-process-limit=2", "--disable-gpu"])
        for corpus, base in CHANNELS.items():
            if only and corpus not in only: continue
            throttle.wait()
            ctx = b.new_context(user_agent=UA, locale="en-GB"); pg = ctx.new_page()
            rec = {"channel": base, "fetched": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "tabs": {}, "status": "ok"}
            pg.goto(base + "/videos", wait_until="domcontentloaded", timeout=90000); pg.wait_for_timeout(4000)
            html = pg.content(); rec["header_count"] = header_count(html)
            rec["channel_id"], rec["rss_latest"] = rss(base, html)
            titles = {}
            for tab in ("videos", "shorts", "streams"):
                ids, st = tab_ids(pg, f"{base}/{tab}")
                rec["tabs"][tab] = {"status": st, "count": len(ids or {})}
                if st.startswith("bot_check"): rec["status"] = "blocked_bot_check"
                for k, v in (ids or {}).items(): titles.setdefault(k, (v, tab))
                if st.startswith("bot_check"): break
                throttle.wait()
            rec["videos"] = [{"id": k, "title": v[0], "tab": v[1]} for k, v in titles.items()]
            for v in rec["rss_latest"]:
                if v not in titles: rec["videos"].append({"id": v, "title": "", "tab": "rss"})
            rec["total"] = len(rec["videos"])
            (OUT / f"{corpus}.json").write_text(json.dumps(rec, indent=1))
            print(corpus, rec["status"], rec["header_count"], {t: r["count"] for t, r in rec["tabs"].items()}, "total", rec["total"], flush=True)
            ctx.close()
        b.close()

if __name__ == "__main__":
    main(sys.argv[1:] or None)
