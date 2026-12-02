"""deep-research (t877u, t878u): read a PUBLIC social profile the honest way. Instagram, TikTok, YouTube, X, LinkedIn, Facebook, Threads.

Order (Instagram): (a) Meta's official Business Discovery API through the member's own connected Instagram (social_meta: ig_user_id +
Page token), which returns bio, follower / post counts and recent posts with captions, likes and comments for public business and
creator accounts; (b) the public profile page through the guarded reader (robots.txt honoured, no login, no bot-check bypass; Instagram
often shows a login wall or "profile isn't available" to servers, and that is reported as such); (c) web-search snippets of the profile.
Other platforms: public page (TikTok and YouTube embed their public counts; YouTube's public RSS feed lists recent videos), then
snippets. X, LinkedIn and Facebook ask bots not to read their pages (robots.txt), so they are never fetched: snippets only (and the
model's own live web when it is on). Nothing private is read, nothing is posted, no account is logged into."""
from __future__ import annotations
import html as _html
import re
import urllib.parse

from . import browser_service as bs

PLATFORMS = {
    "instagram": (r"instagram\.com", "https://www.instagram.com/{h}/"),
    "tiktok": (r"tiktok\.com", "https://www.tiktok.com/@{h}"),
    "youtube": (r"youtube\.com|youtu\.be", "https://www.youtube.com/@{h}"),
    "x": (r"(?:^|\.)x\.com|twitter\.com", "https://x.com/{h}"),
    "linkedin": (r"linkedin\.com", "https://www.linkedin.com/company/{h}"),
    "facebook": (r"facebook\.com|fb\.com", "https://www.facebook.com/{h}"),
    "threads": (r"threads\.(?:net|com)", "https://www.threads.net/@{h}"),
}
NO_FETCH = {"x", "linkedin", "facebook", "threads"}   # their robots.txt refuses bots: snippets / live web only
GRAPH = "https://graph.facebook.com/v21.0"
_RESERVED = {"p", "reel", "reels", "explore", "stories", "tv", "watch", "channel", "c", "user", "share", "hashtag", "company", "in", "pages", "groups", "i", "home"}


def platform_of(url):
    host = (urllib.parse.urlsplit(url).hostname or "").lower()
    return next((p for p, (rx, _) in PLATFORMS.items() if re.search(rx, host)), None)


def handle_of(url):
    p = platform_of(url)
    parts = [x for x in urllib.parse.urlsplit(url).path.split("/") if x]
    if p in ("linkedin",) and len(parts) >= 2 and parts[0] in ("company", "in", "school"): return parts[1]
    if p == "youtube" and len(parts) >= 2 and parts[0] in ("c", "user", "channel"): return parts[1]
    for x in parts:
        x = x.lstrip("@")
        if x.lower() not in _RESERVED and re.fullmatch(r"[A-Za-z0-9_.\-]{2,60}", x): return x
    return ""


def canonical(platform, handle):
    return PLATFORMS[platform][1].format(h=handle.lstrip("@"))


def num(s):
    """'12.5K' / '1,234' / '3.01 million' -> int; None when it isn't a count."""
    if s is None: return None
    t = str(s).strip().lower().replace(",", "")
    m = re.match(r"([\d.]+)\s*(k|m|b|thousand|million|billion)?", t)
    if not m: return None
    try: v = float(m.group(1))
    except ValueError: return None
    mult = {"k": 1e3, "thousand": 1e3, "m": 1e6, "million": 1e6, "b": 1e9, "billion": 1e9}.get(m.group(2) or "", 1)
    return int(round(v * mult))


COUNT_RX = re.compile(r"([\d.,]+\s*(?:[KMB]|thousand|million|billion)?)\s+(followers|following|posts|likes|subscribers|videos|connections|employees)\b", re.I)


def counts_from_text(text):
    out = {}
    for n, k in COUNT_RX.findall(text or ""):
        k = k.lower()
        if k not in out and num(n) is not None: out[k] = num(n)
    return out


def _fact(label, value, url, how):
    return {"label": label, "value": value, "url": url, "how": how}


# ---------------------------------------------------------------- (a) Instagram Business Discovery (member's own connected account)
def business_discovery(handle, get=None):
    """Official Graph API read of another PUBLIC business/creator account through the member's connected Instagram. None when the
    member hasn't connected Instagram or the account isn't a business/creator account. The token is never logged or returned."""
    try:
        from . import connections
        c = connections.get("social_meta") or {}
    except Exception: c = {}
    ig, tok = c.get("ig_user_id"), c.get("page_access_token")
    if not (ig and tok): return None
    h = re.sub(r"[^A-Za-z0-9_.]", "", handle)
    fields = (f"business_discovery.username({h}){{username,name,biography,website,followers_count,follows_count,media_count,"
              "media.limit(12){caption,like_count,comments_count,timestamp,media_type,permalink}}")
    try:
        if get is None:
            import httpx
            r = httpx.get(f"{GRAPH}/{ig}", params={"fields": fields, "access_token": tok}, timeout=20)
            if r.status_code != 200: return {"error": f"Instagram API answered {r.status_code}"}
            j = r.json()
        else: j = get(f"{GRAPH}/{ig}", {"fields": fields})
    except Exception as e: return {"error": type(e).__name__}
    bd = j.get("business_discovery") or {}
    if not bd: return {"error": "not a public business or creator account"}
    posts = [{"caption": (m.get("caption") or "")[:400], "likes": m.get("like_count"), "comments": m.get("comments_count"), "when": m.get("timestamp"),
              "type": m.get("media_type"), "url": m.get("permalink")} for m in ((bd.get("media") or {}).get("data") or [])]
    fol = bd.get("followers_count")
    eng = None
    liked = [p for p in posts if isinstance(p.get("likes"), int)]
    if fol and liked: eng = round(100 * sum((p["likes"] or 0) + (p["comments"] or 0) for p in liked) / len(liked) / fol, 2)
    return {"name": bd.get("name"), "bio": bd.get("biography"), "website": bd.get("website"), "followers": fol, "following": bd.get("follows_count"),
            "posts_count": bd.get("media_count"), "posts": posts, "engagement_pct": eng}


# ---------------------------------------------------------------- (b) public page
def _yt_feed(channel_id, fetch_raw):
    try:
        r = fetch_raw(f"https://www.youtube.com/feeds/videos.xml?channel_id={channel_id}")
        out = []
        for e in re.findall(r"<entry>(.*?)</entry>", r.get("text") or "", re.S)[:10]:
            t = re.search(r"<title>(.*?)</title>", e, re.S); u = re.search(r'<link rel="alternate" href="([^"]+)"', e)
            d = re.search(r"<published>(.*?)</published>", e); v = re.search(r'<media:statistics views="(\d+)"', e)
            out.append({"caption": _html.unescape(t.group(1)) if t else "", "url": u.group(1) if u else "", "when": d.group(1) if d else "",
                        "views": int(v.group(1)) if v else None, "type": "VIDEO"})
        return out
    except Exception: return []


def public_page(platform, url, fetch_raw=None):
    """-> {status:'read'|'wall'|'refused'|'error', title, bio, counts{}, posts[], why}. Plain guarded fetch (robots honoured)."""
    fetch_raw = fetch_raw or (lambda u: bs._get(u, max_bytes=2_500_000, timeout=15))
    if platform in NO_FETCH: return {"status": "refused", "why": f"{platform} asks bots not to read its pages (robots.txt), so I used search results instead"}
    try: r = fetch_raw(url)
    except bs.BrowseError as e: return {"status": "refused" if e.kind == "robots" else "error", "why": str(e)}
    raw = r.get("text") or ""
    title, text, meta, _ = bs.parse_html(raw, r.get("final_url") or url)
    wall = bs.wall_kind(title, text, r.get("final_url") or url)
    if re.search(r"profile isn.t available|page isn.t available|couldn.t find this account", text[:2000], re.I): wall = wall or "not_shown"
    out = {"status": "read", "title": meta.get("og:title") or title, "bio": meta.get("og:description") or meta.get("description") or "", "counts": {}, "posts": []}
    out["counts"].update(counts_from_text(out["bio"]))
    if platform == "tiktok":
        for k, lab in (("followerCount", "followers"), ("followingCount", "following"), ("heartCount", "likes"), ("videoCount", "videos")):
            m = re.search(r'"%s"\s*:\s*(\d+)' % k, raw)
            if m: out["counts"][lab] = int(m.group(1))
        m = re.search(r'"signature"\s*:\s*"((?:[^"\\]|\\.)*)"', raw)
        if m and not out["bio"]: out["bio"] = m.group(1).encode().decode("unicode_escape", "ignore")[:400]
    if platform == "youtube":
        m = re.search(r"([\d.,]+\s*(?:[KMB]|thousand|million|billion)?)\s+subscribers", raw, re.I)
        if m: out["counts"]["subscribers"] = num(m.group(1))
        cid = re.search(r'"(?:externalId|channelId)"\s*:\s*"(UC[\w-]{20,})"', raw) or re.search(r"/channel/(UC[\w-]{20,})", meta.get("og:url", ""))
        if cid: out["posts"] = _yt_feed(cid.group(1), fetch_raw)
    if wall and not out["counts"]: return {"status": "wall", "why": {"login_wall": "a login wall", "bot_check": "a bot check", "not_shown": "a 'profile isn't available' page (shown to servers)"}.get(wall, wall), "title": out["title"]}
    return out


# ---------------------------------------------------------------- (c) search snippets
def snippets(platform, handle, search=None, n=6):
    search = search or bs.search
    host = {"instagram": "instagram.com", "tiktok": "tiktok.com", "youtube": "youtube.com", "x": "x.com", "linkedin": "linkedin.com",
            "facebook": "facebook.com", "threads": "threads.net"}[platform]
    try: hits = search(f"site:{host} {handle}", n)
    except Exception: hits = []
    if platform == "x" and not hits:
        try: hits = search(f"twitter.com {handle}", n)
        except Exception: hits = []
    hosts = (host, "twitter.com") if platform == "x" else (host,)
    def on_platform(u):
        hn = (urllib.parse.urlsplit(u or "").hostname or "").lower()
        return any(hn == x or hn.endswith("." + x) for x in hosts)
    return [h for h in hits if on_platform(h.get("url"))][:n]


def read_profile(url_or_handle, platform=None, search=None, fetch_raw=None, graph_get=None):
    """One profile, every honest route. -> {platform, handle, url, facts[], posts[], seen:'api'|'page'|'snippets'|'none', limits[], sources[]}"""
    s = (url_or_handle or "").strip()
    if s.startswith("http"):
        platform = platform or platform_of(s); handle = handle_of(s); url = s
    else:
        handle = s.lstrip("@"); platform = platform or "instagram"; url = canonical(platform, handle) if platform in PLATFORMS else ""
    if platform not in PLATFORMS or not handle: return {"platform": platform, "handle": handle, "url": url, "facts": [], "posts": [], "seen": "none", "limits": ["not a profile link I recognise"], "sources": []}
    if platform in ("instagram", "tiktok", "x", "threads"): url = canonical(platform, handle)   # a post / reel link -> the profile
    res = {"platform": platform, "handle": handle, "url": url, "facts": [], "posts": [], "seen": "none", "limits": [], "sources": []}
    if platform == "instagram":
        bd = business_discovery(handle, get=graph_get)
        if bd and not bd.get("error"):
            res["seen"] = "api"; res["posts"] = bd["posts"]; res["sources"].append({"title": f"@{handle} on Instagram (official API)", "url": url})
            for lab, k in (("Name", "name"), ("Bio", "bio"), ("Website", "website"), ("Followers", "followers"), ("Following", "following"), ("Posts", "posts_count"), ("Avg engagement % (last posts)", "engagement_pct")):
                if bd.get(k) not in (None, ""): res["facts"].append(_fact(lab, bd[k], url, "Instagram API (your connected account)"))
            return res
        if bd and bd.get("error"): res["limits"].append(f"Instagram API: {bd['error']}")
        elif bd is None: res["limits"].append("Connect Instagram (Connections) to read full public business profiles and recent posts through Instagram's own API")
    pg = public_page(platform, url, fetch_raw=fetch_raw)
    if pg["status"] == "read" and (pg["counts"] or pg["bio"] or pg["posts"]):
        res["seen"] = "page"; res["posts"] = pg["posts"]; res["sources"].append({"title": pg.get("title") or url, "url": url})
        if pg.get("bio"): res["facts"].append(_fact("Bio / description", pg["bio"][:400], url, "public page"))
        for k, v in pg["counts"].items(): res["facts"].append(_fact(k.capitalize(), v, url, "public page"))
    else:
        res["limits"].append(f"Couldn't see the {platform} page itself: {pg.get('why') or 'nothing readable'}. Here's what's public in search results.")
    if res["seen"] != "page" or not res["posts"]:
        sn = snippets(platform, handle, search=search)
        for h in sn:
            res["sources"].append({"title": h.get("title") or h["url"], "url": h["url"], "snippet": h.get("snippet", "")})
            c = counts_from_text(f"{h.get('title', '')} {h.get('snippet', '')}")
            for k, v in c.items():
                if not any(f["label"].lower() == k for f in res["facts"]): res["facts"].append(_fact(k.capitalize(), v, h["url"], "search snippet (may be out of date)"))
        if sn and res["seen"] == "none": res["seen"] = "snippets"
    if platform == "instagram" and not res["posts"]: res["limits"].append("Couldn't see posts (Instagram shows posts to logged-in users). Paste or drop screenshots of posts/reels and I'll read them.")
    return res


def find_socials(links, text=""):
    """Social profile links on a site (header/footer icons) -> {platform: url}, first per platform."""
    out = {}
    for item in links or []:
        u = item[1] if isinstance(item, (list, tuple)) else str(item)
        p = platform_of(u)
        if p and p not in out and handle_of(u) and not re.search(r"/(?:sharer|share|intent|dialog|plugins|embed|watch\?|p/|reel/|status/)", u): out[p] = u
    for m in re.finditer(r"https?://(?:www\.)?(?:instagram|tiktok|youtube|x|twitter|linkedin|facebook)\.com/[^\s\"'<>)]+", text or ""):
        p = platform_of(m.group(0))
        if p and p not in out and handle_of(m.group(0)): out[p] = m.group(0)
    return out
