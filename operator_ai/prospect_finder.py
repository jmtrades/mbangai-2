"""w5 (D) Prospect finding from PUBLIC pages: ICP -> platform-scoped web search (IG/FB/TikTok/X/YouTube/websites) -> enrich from the
public page where robots.txt allows and no login wall stands in the way -> score fit with reasons -> save (labelled real, public, not contacted) to the
CRM -> draft a personalised opener that is queued for approval and NEVER sent.

Rules baked in: public business info only (emails/phones stripped), no logged-in scraping, login walls and bot checks are reported
not bypassed, robots.txt + pacing + page budget via browser_service, every row labelled as real public data, not contacted, drafts use public facts only,
carry no figures/results/testimonials, never claim to be anyone, and sign off with a placeholder the owner fills in."""
import json
import re
import time
import urllib.parse
from . import browser_service as bs, db
from .prospect_scan import clean
LABEL = "REAL public profiles from a live search · not contacted"

PLATFORMS = {
    "instagram": ("site:instagram.com", re.compile(r"^https?://(?:www\.)?instagram\.com/([A-Za-z0-9_.]{2,30})/?$")),
    "tiktok": ("site:tiktok.com", re.compile(r"^https?://(?:www\.)?tiktok\.com/@([A-Za-z0-9_.]{2,30})/?$")),
    "youtube": ("site:youtube.com", re.compile(r"^https?://(?:www\.)?youtube\.com/(?:@([A-Za-z0-9_.-]{2,40})|c/([A-Za-z0-9_.-]{2,40})|channel/([A-Za-z0-9_-]{10,40}))/?$")),
    "x": ("site:x.com", re.compile(r"^https?://(?:www\.)?(?:x|twitter)\.com/([A-Za-z0-9_]{2,15})/?$")),
    "facebook": ("site:facebook.com", re.compile(r"^https?://(?:www\.|m\.)?facebook\.com/([A-Za-z0-9.]{3,50})/?$")),
    "website": ("", None),
}
NOT_PROFILES = {"p", "reel", "reels", "explore", "accounts", "stories", "watch", "results", "hashtag", "search", "home", "share", "groups", "events",
                "login", "i", "intent", "privacy", "about", "help", "legal", "tos", "policies", "pages", "marketplace", "playlist", "shorts", "tag", "discover"}
SKIP_SITES = re.compile(r"(?:^|\.)(?:wikipedia\.org|reddit\.com|quora\.com|amazon\.|linkedin\.com|pinterest\.|medium\.com|forbes\.com|indeed\.|glassdoor\.|"
                        r"influencers\.club|feedspot\.com|duckduckgo\.com|google\.|bing\.com|yelp\.)", re.I)
OFFER = re.compile(r"stan\.store|linktr\.ee|beacons\.ai|calendly\.com|kajabi|skool\.com|teachable|thinkific|podia|systeme\.io|clickfunnels|"
                   r"\bapply\b|book a call|free (?:call|guide|training)|coaching program|1:1|join (?:my|the) (?:program|community)", re.I)
FOLLOW = re.compile(r"([\d.,]+)\s*([KkMm])?\+?\s*(?:Followers|followers|subscribers|Subscribers|likes)")

def _search(q, n): return bs.search(q, n)

def parse_count(s):
    m = FOLLOW.search(s or "")
    if not m: return None
    try: v = float(m.group(1).replace(",", ""))
    except ValueError: return None
    return int(v * {"k": 1e3, "m": 1e6}.get((m.group(2) or "").lower(), 1))

def profile_of(url, platform=None):
    """(platform, handle, canonical url) for a profile URL, or None for posts/search pages/directories."""
    u = url.split("?")[0].split("#")[0]
    for name, (_, rx) in PLATFORMS.items():
        if platform and name != platform and not (platform == "website" and name == "website"): continue
        if rx is None: continue
        m = rx.match(u)
        if m:
            h = next(g for g in m.groups() if g)
            if h.lower() in NOT_PROFILES: return None
            return name, h, u.rstrip("/") + "/"
    if platform in (None, "website"):
        host = urllib.parse.urlsplit(u).hostname or ""
        if not host or SKIP_SITES.search(host) or any(d in host for d in ("instagram.com", "tiktok.com", "youtube.com", "facebook.com", "x.com", "twitter.com")): return None
        return "website", host.removeprefix("www."), f"https://{host}/"
    return None

def build_queries(icp, platforms):
    niche = re.sub(r"\s+", " ", icp.get("niche") or "online coach").strip()[:80]
    extra = " ".join(icp.get("keywords") or [])[:60]
    out = []
    for p in platforms:
        site = PLATFORMS[p][0]
        base = f"{niche} {'coach' if 'coach' not in niche.lower() and 'creator' not in niche.lower() else ''} {extra}".strip()
        out.append((p, re.sub(r"\s+", " ", f"{base} {site}").strip()))
    return out

def score(icp, c):
    """0-100 fit score with human-readable reasons. Only public signals; nothing is guessed."""
    blob = " ".join(str(c.get(k) or "") for k in ("name", "title", "snippet", "bio")).lower()
    pts, why = 0, []
    terms = [t for t in re.findall(r"[a-z]{3,}", (icp.get("niche") or "").lower()) if t not in ("coach", "coaches", "online", "the", "and", "for")]
    terms += [k.lower() for k in icp.get("keywords") or []]
    hit = sorted({t for t in terms if t in blob})
    if hit: pts += min(40, 15 * len(hit)); why.append(f"matches niche: {', '.join(hit[:4])}")
    else: why.append("niche match not confirmed from public text")
    if re.search(r"\bcoach|coaching|mentor|program|course|creator\b", blob): pts += 15; why.append("describes a coaching/creator business")
    if c.get("offer"): pts += 20; why.append(f"public offer link ({c['offer']})")
    f, lo, hi = c.get("followers"), icp.get("min_followers"), icp.get("max_followers")
    if f is not None:
        if (lo is None or f >= lo) and (hi is None or f <= hi): pts += 15; why.append(f"audience {f:,} in range")
        else: pts -= 10; why.append(f"audience {f:,} outside range")
    if c.get("verified"): pts += 10; why.append("public page read and confirmed")
    else: why.append("search snippet only (page not read: login wall/robots)")
    return max(0, min(100, pts)), why

def enrich(c, session=None):
    """Read the public page if allowed. Login walls / bot checks / robots refusals leave the row snippet-only (unverified)."""
    try:
        p = bs.fetch(c["url"]) if session is None else session.read(c["url"], shots=False)
    except bs.BrowseError as e:
        c["verified"] = False; c["enrich_note"] = str(e)[:120]; return c
    if not p.get("wall") and re.search(r"instagram\.com|tiktok\.com|facebook\.com|x\.com|twitter\.com", c["url"]):
        h = c["url"].rstrip("/").rsplit("/", 1)[-1].lstrip("@").lower()
        if h not in (p.get("title") or "").lower() and h not in json.dumps(p.get("meta") or {}).lower(): p["wall"] = "login_wall"   # generic shell, not the profile
    if p.get("wall"):
        c["verified"] = False; c["enrich_note"] = f"{p['wall']} (not bypassed)"; return c
    meta = p.get("meta") or {}
    bio = meta.get("og:description") or meta.get("description") or meta.get("twitter:description") or p.get("text", "")[:300]
    c["bio"] = _PRIV.sub("[removed]", bio)[:400]; c["page_title"] = p.get("title", "")[:200]; c["verified"] = True
    c.update(public_fields(p, c["url"], bio))
    if c.get("followers") is None: c["followers"] = c.get("public_counts", {}).get("followers") or c.get("public_counts", {}).get("subscribers") or parse_count(bio)
    if not c.get("offer"):
        for l in p.get("links") or []:
            href = l["url"] if isinstance(l, dict) else (l[1] if isinstance(l, (list, tuple)) else l)
            if OFFER.search(href): c["offer"] = href[:200]; break
    return c

COUNT = re.compile(r"([\d][\d.,]*)\s*([KkMmBb])?\+?\s*(followers|following|subscribers|likes|posts|videos|members|students|reviews)\b", re.I)
SOCIAL_HOSTS = re.compile(r"(?:^|\.)(?:instagram|tiktok|youtube|youtu|facebook|fb|x|twitter|threads|linkedin|pinterest|snapchat)\.(?:com|net|be)$", re.I)
NOISE_HOSTS = re.compile(r"(?:^|\.)(?:google|apple|gstatic|cloudflare|w3|schema|cdninstagram|fbcdn|ytimg|ggpht|tiktokcdn\w*|twimg|doubleclick)\.", re.I)
def _priv():
    from .prospect_scan import _PRIVATE
    return _PRIVATE
_PRIV = _priv()

def _num(v, unit):
    try: x = float(v.replace(",", ""))
    except ValueError: return None
    return int(x * {"k": 1e3, "m": 1e6, "b": 1e9}.get((unit or "").lower(), 1))

def public_fields(p, url, bio=""):
    """Extra fields a public page already shows without login: display name, counts in its meta/visible header, category/keywords,
    and outbound links (link-in-bio, own site, other socials). Read from the page we already fetched; no extra requests, emails/phones stripped."""
    meta = p.get("meta") or {}; out, read = {}, []
    nm = meta.get("og:title") or meta.get("twitter:title") or ""
    nm = re.sub(r"\s*[(\[]@?[\w.]+[)\]]|\s*[•|·\-–]\s*(?:Instagram|TikTok|YouTube|Facebook|X|Twitter|Threads)\b.*$|\s+on (?:Instagram|TikTok|X)\b.*$", "", nm).strip(" |-•")
    if nm: out["display_name"] = _PRIV.sub("[removed]", nm)[:80]; read.append("display name")
    counts = {}
    for src in (bio or "", meta.get("description") or "", (p.get("text") or "")[:1500]):
        for m in COUNT.finditer(src):
            k = m.group(3).lower(); v = _num(m.group(1), m.group(2))
            if v is not None and k not in counts: counts[k] = v
    if counts: out["public_counts"] = counts; read.append("counts (" + ", ".join(counts) + ")")
    kw = meta.get("keywords") or meta.get("og:type") or ""
    if kw and kw.lower() not in ("website", "profile", "article"): out["category"] = kw[:120]; read.append("category")
    host = (urllib.parse.urlsplit(url).hostname or "").lower().removeprefix("www.")
    ext, socials = [], []
    for l in p.get("links") or []:
        href = l["url"] if isinstance(l, dict) else (l[1] if isinstance(l, (list, tuple)) else l)
        if not isinstance(href, str) or not href.startswith("http") or "mailto:" in href: continue
        h = (urllib.parse.urlsplit(href).hostname or "").lower().removeprefix("www.")
        if not h or h == host or h.endswith("." + host) or NOISE_HOSTS.search(h): continue
        if href.startswith(("https://l.instagram.com", "https://www.youtube.com/redirect")): continue
        if SOCIAL_HOSTS.search(h):
            if h.split(".")[-2] not in host and href not in socials and len(socials) < 5: socials.append(href[:200])
        elif href not in ext and len(ext) < 5: ext.append(href[:200])
    if ext: out["links"] = ext; out.setdefault("website", ext[0]); read.append("links")
    if socials: out["other_socials"] = socials; read.append("other socials")
    out["fields_read"] = read; out["read_note"] = "public page only, no login"
    return out

def _ensure():
    db.x("""CREATE TABLE IF NOT EXISTS w5_prospects(id INTEGER PRIMARY KEY, ts REAL, run TEXT, platform TEXT, handle TEXT, name TEXT, url TEXT UNIQUE,
            niche TEXT, followers INTEGER, offer TEXT, score INTEGER, reasons TEXT, verified INTEGER, crm TEXT, queue_id INTEGER, label TEXT)""")

def find(icp, platforms=None, limit=8, enrich_pages=True, search=None, on_step=None):
    """ICP: {niche, keywords[], min_followers, max_followers}. Returns ranked, cleaned, labelled rows."""
    step = on_step or (lambda *a: None); search = search or _search
    platforms = [p for p in (platforms or ["instagram", "tiktok", "youtube", "website"]) if p in PLATFORMS] or ["instagram"]
    seen, rows = set(), []
    for plat, q in build_queries(icp, platforms):
        step("search", f"Searching {plat}: {q}")
        try: hits = search(q, max(6, limit))
        except Exception as e: step("search", f"{plat} search failed: {e}"); continue
        for h in hits:
            pr = profile_of(h["url"], plat)
            if not pr or pr[2] in seen: continue
            seen.add(pr[2])
            title = re.sub(r"\s*[•|·-]\s*(Instagram|TikTok|YouTube|Facebook|X)\b.*$", "", h.get("title") or "").strip()
            name = re.sub(r"\(@?[\w.]+\)", "", title).strip(" |-•") or pr[1]
            rows.append({"label": LABEL, "platform": pr[0], "handle": pr[1] if pr[0] != "website" else "", "name": name[:80], "url": pr[2],
                         "title": h.get("title", "")[:200], "snippet": h.get("snippet", "")[:300], "followers": parse_count(h.get("snippet", "") + " " + h.get("title", "")),
                         "offer": (OFFER.search(h.get("snippet", "")) or [None])[0], "niche": icp.get("niche", ""), "found_via": q})
    if enrich_pages:
        for r in rows[: limit * 2]:
            step("read", f"Checking public page {r['url'][:80]}"); enrich(r)
    for r in rows:
        r["fit"], r["reasons"] = score(icp, r)
    rows.sort(key=lambda r: -r["fit"])
    return [clean({**r, "reasons": "; ".join(r["reasons"])}) for r in rows[:limit]]

def draft_opener(r, pitch="", sender="[your name]"):
    """House-style no-figure opener (guardrail: 'Let me help [Brand] grow through ..., starting with ....'), personalised from public
    facts only. No figures, results claims or testimonials, no pretending to know them, no claiming to be anyone; owner signs it."""
    lead = re.split(r"\s+[-|•·:]\s+|\s*\|\s*", (r.get("name") or "").strip())[0].strip()
    brand = (lead if lead and len(lead) <= 40 else "") or (r.get("handle") and f"@{r['handle']}") or "your brand"
    brand = re.sub(r"[$?\n]", "", brand)
    where = {"website": "site", "x": "X profile", "youtube": "YouTube channel"}.get(r.get("platform"), f"{(r.get('platform') or '').title()} profile".strip())
    aud = ""
    for src in (r.get("bio"), r.get("title"), r.get("snippet"), r.get("niche")):
        m = re.search(r"\b(?:help(?:s|ing)?|for)\s+((?:busy\s+)?[a-z][^.!|•()@,\n$?]{3,50})", src or "", re.I)
        if m and not re.search(r"instagram|tiktok|photos|videos|everyone", m.group(1), re.I): aud = m.group(1).strip().lower(); break
    through = re.sub(r"[$?\n.]", "", (pitch or "").strip()) or f"the {where.split()[0] if where != 'site' else 'content'} content you already post"
    start = f"a simple path from your posts for {aud} to booked calls" if aud else "a simple path from your posts to booked calls"
    line2 = f"I came across your {where} and like that you're focused on {aud}." if aud else f"I came across your {where} while looking at coaches in {r.get('niche') or 'your space'}."
    body = (f"Let me help {brand} grow through {through}, starting with {start}.\n\n{line2}\n\n"
            f"Open to a quick chat to see if it's a fit? If not, no worries at all.\n\n{sender}")
    return re.sub(r"\$\s?\d[\d,.]*\s*[kKmM]?|\b\d+\s?%|\d[\d,]*\s*(?:clients|leads|sales)\b", "", body)

def save(rows, user, run=None, pitch="", channel=None, crm=True, queue=True):
    """CRM write (mock in practice workspaces; live CRM is proposed to approvals by crm_write) + opener draft queued for approval. Nothing is sent."""
    _ensure(); run = run or f"pf{int(time.time())}"; out = []
    for r in rows:
        crm_res = None
        if crm:
            try:
                from .agent_ops import crm_write
                crm_res = crm_write(user, r['name'][:90], stage="new",
                                    note=f"{LABEL}. {r['platform']} {r['url']} fit {r['fit']}: {r['reasons']}"[:500], source="prospect_finder")
            except Exception as e: crm_res = {"error": str(e)[:120]}
        qid = None
        if queue:
            body = draft_opener(r, pitch)
            ch = channel or {"instagram": "instagram_dm", "tiktok": "tiktok_dm", "x": "x_dm", "facebook": "facebook_dm", "youtube": "email", "website": "email"}[r["platform"]]
            qid = db.enqueue(run, "prospect_finder", "outreach", f"{ch} (draft, not sent)", r.get("handle") and f"@{r['handle']}" or r["url"],
                             f"[DRAFT] Opener for {r['name']}"[:120], body,
                             {"label": LABEL, "source_url": r["url"], "fit": r["fit"], "reasons": r["reasons"], "public_facts_only": True})
        try:
            db.x("""INSERT INTO w5_prospects(ts,run,platform,handle,name,url,niche,followers,offer,score,reasons,verified,crm,queue_id,label)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(url) DO UPDATE SET ts=excluded.ts, score=excluded.score, reasons=excluded.reasons,
                    queue_id=COALESCE(excluded.queue_id, queue_id), crm=excluded.crm""",
                 (time.time(), run, r["platform"], r.get("handle"), r["name"], r["url"], r.get("niche"), r.get("followers"), r.get("offer"), r["fit"],
                  r["reasons"], int(bool(r.get("verified"))), json.dumps(crm_res)[:400], qid, LABEL))
        except Exception: pass
        out.append({**r, "crm": crm_res, "queue_id": qid})
    return out

def recent(limit=20):
    _ensure()
    return db.q("SELECT * FROM w5_prospects ORDER BY score DESC, ts DESC LIMIT ?", (limit,))
