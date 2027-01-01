"""w5 (D) Prospect finding from PUBLIC pages: ICP -> platform-scoped web search (IG/FB/TikTok/X/YouTube/websites) -> enrich from the
public page where robots.txt allows and no login wall stands in the way -> score fit with reasons -> save (labelled real, public, not contacted) to the
CRM -> draft a personalised opener that is queued for approval and NEVER sent.

Rules baked in: public business info only, no logged-in scraping, login walls and bot checks are reported not bypassed, robots.txt + pacing +
page budget via browser_service, every row labelled as real public data, not contacted, drafts use public facts only, carry no
figures/results/testimonials, never claim to be anyone, and sign off with a placeholder the owner fills in.

Package 08 (evidence shape). Every prospect row carries:
- identity: deduplicated {platform, handle, domain, key} (handle/domain normalised: case, www./m., twitter->x, trailing dots);
- facts: verifiable public facts, each {claim, value, source_url, fetched_at, source_limitation, basis}; a human can open source_url and check;
- source_limitation: None when the public page was read, else one of LIMITATIONS (search_snippet_only / login_wall / bot_check / blocked /
  robots_refusal / unreachable / refused_private_url);
- fit_evidence: one item per ICP field it was judged on ({icp_field, status, evidence, source_url}) - never generic;
- missing: explicit missing-data flags ([{field, note}]);
- public_contact: ONLY an email/phone literally present on a fetched public page, with that page's URL + fetch time. Search snippets are
  never a source of contact details (they are stripped). Nothing is guessed or pattern-generated.
find() is research mode: it reads, it never writes (no CRM row, no queue item, no send). save() is the separate explicit step.
"""
import json
import re
import time
import urllib.parse
from . import browser_service as bs, db
from .prospect_scan import clean
LABEL = "REAL public profiles from a live search · not contacted"
LIMITATIONS = ("search_snippet_only", "login_wall", "bot_check", "blocked", "robots_refusal", "unreachable", "refused_private_url", "stale_snapshot")
ICP_FIELDS = ("niche", "keywords", "platforms", "min_followers", "max_followers")

PLATFORMS = {
    "instagram": ("site:instagram.com", re.compile(r"^https?://(?:www\.|m\.)?instagram\.com/([A-Za-z0-9_.]{2,30})/?$", re.I)),
    "tiktok": ("site:tiktok.com", re.compile(r"^https?://(?:www\.|m\.)?tiktok\.com/@([A-Za-z0-9_.]{2,30})/?$", re.I)),
    "youtube": ("site:youtube.com", re.compile(r"^https?://(?:www\.|m\.)?youtube\.com/(?:@([A-Za-z0-9_.-]{2,40})|c/([A-Za-z0-9_.-]{2,40})|channel/([A-Za-z0-9_-]{10,40}))/?$", re.I)),
    "x": ("site:x.com", re.compile(r"^https?://(?:www\.|mobile\.)?(?:x|twitter)\.com/([A-Za-z0-9_]{2,15})/?$", re.I)),
    "facebook": ("site:facebook.com", re.compile(r"^https?://(?:www\.|m\.|mobile\.)?facebook\.com/([A-Za-z0-9.]{3,50})/?$", re.I)),
    "website": ("", None),
}
NOT_PROFILES = {"p", "reel", "reels", "explore", "accounts", "stories", "watch", "results", "hashtag", "search", "home", "share", "groups", "events",
                "login", "i", "intent", "privacy", "about", "help", "legal", "tos", "policies", "pages", "marketplace", "playlist", "shorts", "tag", "discover",
                "signin", "signup", "checkpoint", "authwall", "settings", "messages", "direct", "inbox"}
SKIP_SITES = re.compile(r"(?:^|\.)(?:wikipedia\.org|reddit\.com|quora\.com|amazon\.|linkedin\.com|pinterest\.|medium\.com|forbes\.com|indeed\.|glassdoor\.|"
                        r"influencers\.club|feedspot\.com|duckduckgo\.com|google\.|bing\.com|yelp\.)", re.I)
# addendum c87a9f85 P0-5: reference pages, institutions and chains are never a prospect ("Boulder university gym", "Crunch Fitness",
# a dictionary entry, "No relevant data found"). Hosts first, then the words an organisation or reference page uses about itself.
NOT_A_PERSON_HOST = re.compile(r"(?:\.edu|\.gov|\.ac\.[a-z]{2}|\.edu\.[a-z]{2}|\.gov\.[a-z]{2})$|(?:^|\.)(?:dictionary\.|merriam-webster\.|"
                               r"cambridge\.org|collinsdictionary\.|wiktionary\.|britannica\.|thefreedictionary\.|vocabulary\.com|crunch\.com|"
                               r"planetfitness\.|24hourfitness\.|lafitness\.|anytimefitness\.|puregym\.|thegymgroup\.|equinox\.com|goldsgym\.|"
                               r"orangetheory\.|f45training\.|ymca|bark\.com|thumbtack\.com|trustpilot\.|tripadvisor\.|groupon\.|eventbrite\.)", re.I)
NOT_A_PERSON_TEXT = re.compile(r"\b(?:no relevant data|no results found|page not found|dictionary|definition of|meaning of|thesaurus|"
                               r"university|college|campus|recreation cent(?:er|re)|student (?:rec|life)|athletics department|"
                               r"gym (?:near you|locations?)|find a (?:gym|club|location)|club locations?|membership (?:plans?|options?|fees?)|"
                               r"join (?:the|our) gym|franchise|locations near|jobs at|careers at|best \d+ |top \d+ |\d+ best )", re.I)


def not_a_person(c):
    """True when a search hit is a reference page, institution, chain or listicle, not one coach or creator's own profile."""
    host = urllib.parse.urlsplit(str(c.get("url") or "")).hostname or ""
    if NOT_A_PERSON_HOST.search(host): return True
    blob = " ".join(str(c.get(k) or "") for k in ("name", "title", "snippet"))
    return bool(NOT_A_PERSON_TEXT.search(blob))

OFFER = re.compile(r"stan\.store|linktr\.ee|beacons\.ai|calendly\.com|kajabi|skool\.com|teachable|thinkific|podia|systeme\.io|clickfunnels|"
                   r"\bapply\b|book a call|free (?:call|guide|training)|coaching program|1:1|join (?:my|the) (?:program|community)", re.I)
FOLLOW = re.compile(r"([\d.,]+)\s*([KkMm])?\+?\s*(?:Followers|followers|subscribers|Subscribers|likes)")
# URLs that are a login/sign-in surface by their path: never fetched, flagged as a login wall up front
LOGIN_PATH = re.compile(r"/(?:accounts/)?(?:login|signin|sign-in|signup|sign-up|authwall|checkpoint|auth|oauth|session)(?:/|$|\?)|[?&](?:next|redirect_to|return_to)=", re.I)
EMAIL_RX = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
# a phone is only taken when the page itself presents it as one (tel:/phone/call/whatsapp label right before it)
PHONE_RX = re.compile(r"(?:tel:|\b(?:phone|call(?: us)?|whatsapp|text(?: us)?)\s*[:\-]?\s*)(\+?\d[\d\s().-]{7,}\d)", re.I)

def _search(q, n):
    from . import lead_search   # G23: the sanctioned search API when it is connected (OPERATOR_SEARCH_PROVIDER); page scraping otherwise
    if lead_search.connected(): return lead_search.search(q, n)
    return bs.search(q, n)
def _now(): return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

def parse_count(s):
    m = FOLLOW.search(s or "")
    if not m: return None
    try: v = float(m.group(1).replace(",", ""))
    except ValueError: return None
    return int(v * {"k": 1e3, "m": 1e6}.get((m.group(2) or "").lower(), 1))

# ------------------------------------------------------------------ identity
def normalise_handle(h):
    return (h or "").strip().lstrip("@").rstrip(".").lower()

def normalise_domain(host):
    host = (host or "").strip().lower().rstrip(".")
    return re.sub(r"^(?:www|m|mobile)\d*\.", "", host)

def identity(platform, handle="", url=""):
    """Deduplicated identity for a prospect. Two URLs for the same account (case, www./m., twitter vs x, trailing slash or dot) share one key."""
    plat = "x" if platform in ("twitter", "x") else (platform or "website")
    if plat == "website":
        dom = normalise_domain(urllib.parse.urlsplit(url).hostname or handle)
        return {"platform": "website", "handle": "", "domain": dom, "key": f"website:{dom}"}
    h = normalise_handle(handle)
    return {"platform": plat, "handle": h, "domain": "", "key": f"{plat}:{h}"}

def profile_of(url, platform=None):
    """(platform, handle, canonical url) for a profile URL, or None for posts/search pages/directories/login surfaces."""
    u = url.split("?")[0].split("#")[0]
    if LOGIN_PATH.search(url): return None
    for name, (_, rx) in PLATFORMS.items():
        if platform and name != platform and not (platform == "website" and name == "website"): continue
        if rx is None: continue
        m = rx.match(u)
        if m:
            h = next(g for g in m.groups() if g)
            if h.lower() in NOT_PROFILES: return None
            if name == "youtube":
                path = urllib.parse.urlsplit(u).path.rstrip("/")
                return name, h, f"https://www.youtube.com{path}/"
            hl = normalise_handle(h)
            canon = {"instagram": f"https://www.instagram.com/{hl}/", "tiktok": f"https://www.tiktok.com/@{hl}/", "x": f"https://x.com/{hl}/",
                     "facebook": f"https://www.facebook.com/{hl}/"}[name]
            return name, h, canon
    if platform in (None, "website"):
        host = urllib.parse.urlsplit(u).hostname or ""
        if not host or SKIP_SITES.search(host) or any(d in host for d in ("instagram.com", "tiktok.com", "youtube.com", "facebook.com", "x.com", "twitter.com")): return None
        return "website", normalise_domain(host), f"https://{host.lower()}/"
    return None

def refusal(url):
    """(limitation, note) when a URL must NOT be fetched: login/sign-in surfaces and internal/private/tunnel hosts. No network is used
    to decide (guard_url without DNS). None when the URL is a plain public http(s) page we may try."""
    if LOGIN_PATH.search(url or ""): return "login_wall", "login/sign-in URL: not fetched, not bypassed"
    try: bs.guard_url(url, resolve=False)
    except bs.BrowseError as e: return "refused_private_url", f"refused, not fetched: {str(e)[:100]}"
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

# ------------------------------------------------------------------ facts + fit evidence
def fact(claim, value, source_url, fetched_at=None, limitation="search_snippet_only", basis="search_result"):
    """One human-checkable public fact. source_url is the page a person opens to check it; fetched_at is when we saw it;
    source_limitation says how far we got (None = the public page itself was read)."""
    v = _PRIV.sub("[removed]", value) if isinstance(value, str) else value
    return {"claim": claim, "value": v, "source_url": source_url, "fetched_at": fetched_at or _now(), "source_limitation": limitation, "basis": basis}

def _terms(icp):
    stop = ("coach", "coaches", "online", "the", "and", "for", "who", "with", "that", "from", "their", "they", "want", "need", "busy")
    niche = [t for t in re.findall(r"[a-z]{3,}", (icp.get("niche") or "").lower()) if t not in stop]
    return niche, [k.lower() for k in icp.get("keywords") or [] if k]

_ROLES = ((r"\bcoach", "coach", r"\b(?:coach|coaches|coaching|mentor|trainer|trainers|pt|programme|program)\b"),
          (r"\btrainer", "trainer", r"\b(?:trainer|trainers|coach|coaching|pt)\b"),
          (r"\bcreator", "creator", r"\b(?:creator|creators|influencer|youtuber|content)\b"),
          (r"\bconsultant", "consultant", r"\b(?:consultant|consultants|consulting|advisor|adviser)\b"))

def _role(icp):
    """(regex, word) for the kind of business the niche names ('fitness coaches' -> a coach), or None."""
    n = (icp.get("niche") or "").lower()
    for rx, word, need in _ROLES:
        if re.search(rx, n): return need, word
    return None

def _quote(blob, term, width=70):
    i = blob.find(term)
    if i < 0: return term
    s = max(0, i - width // 2); return ("..." if s else "") + blob[s:s + width].strip() + ("..." if s + width < len(blob) else "")

def assess(icp, c):
    """(score 0-100, reasons[], fit_evidence[], missing[]). Only public signals; every evidence item names the ICP field it answers,
    quotes the public text it rests on and carries the URL a person can open. Unknowns are stated, never scored as hits."""
    blob = " ".join(str(c.get(k) or "") for k in ("name", "title", "snippet", "bio", "display_name", "category", "page_title")).lower()
    url = c.get("url"); lim = None if c.get("verified") else (c.get("source_limitation") or "search_snippet_only")
    ev = lambda field, status, text: {"icp_field": field, "status": status, "evidence": text[:200], "source_url": url, "source_limitation": lim}
    pts, why, evidence, missing = 0, [], [], []
    niche_terms, kw = _terms(icp)
    hit = sorted({t for t in niche_terms if t in blob})
    role = _role(icp)   # P0-5: "fitness coaches" needs a COACH in the public text, not just the word "fitness" (a fitness brand isn't one)
    c["niche_match"] = None if not niche_terms else False
    if hit and role and not re.search(role[0], blob):
        why.append(f"niche words found, but the public text doesn't describe a {role[1]}")
        evidence.append(ev("niche", "unknown", f"the words {', '.join(hit[:4])} appear, but the public text doesn't describe a {role[1]}"))
        missing.append({"field": "niche", "note": "niche not confirmed from public text"})
    elif hit:
        c["niche_match"] = True
        full = 15 if set(hit) == set(niche_terms) else 0   # every niche word found: a full match counts for more than one stray word
        pts += min(40, 15 * len(hit) + full); why.append(f"matches niche: {', '.join(hit[:4])}"); evidence.append(ev("niche", "supported", f"public text says: \"{_quote(blob, hit[0])}\" (terms: {', '.join(hit[:4])})"))
    else:
        why.append("niche match not confirmed from public text"); evidence.append(ev("niche", "unknown", f"none of {', '.join(niche_terms[:5]) or 'the niche terms'} appear in the public text read"))
        missing.append({"field": "niche", "note": "niche not confirmed from public text"})
    if kw:
        khit = sorted({k for k in kw if k in blob})
        if khit: pts += min(20, 10 * len(khit)); why.append(f"matches keywords: {', '.join(khit[:3])}"); evidence.append(ev("keywords", "supported", f"public text says: \"{_quote(blob, khit[0])}\""))
        else: evidence.append(ev("keywords", "unknown", f"keywords {', '.join(kw[:4])} not found in the public text read")); missing.append({"field": "keywords", "note": "ICP keywords not seen in public text"})
    if re.search(r"\bcoach|coaching|mentor|program|course|creator\b", blob):
        pts += 15; why.append("describes a coaching/creator business")
        evidence.append(ev("niche", "supported", f"describes a coaching/creator business: \"{_quote(blob, re.search(r'coach|mentor|program|course|creator', blob).group(0))}\""))
    if c.get("offer"): pts += 20; why.append(f"public offer link ({c['offer']})"); evidence.append(ev("niche", "supported", f"sells to this audience: public offer link {c['offer']}"))
    else: missing.append({"field": "offer", "note": "no public offer/booking link found"})
    f, lo, hi = c.get("followers"), icp.get("min_followers"), icp.get("max_followers")
    if lo is not None or hi is not None:
        field = "min_followers" if hi is None else ("max_followers" if lo is None else "min_followers/max_followers")
        if f is not None:
            if (lo is None or f >= lo) and (hi is None or f <= hi): pts += 15; why.append(f"audience {f:,} in range"); evidence.append(ev(field, "supported", f"public count {f:,} within {lo or 0:,}-{hi if hi is not None else 'any'}"))
            else: pts -= 10; why.append(f"audience {f:,} outside range"); evidence.append(ev(field, "not_supported", f"public count {f:,} outside {lo or 0:,}-{hi if hi is not None else 'any'}"))
        else: evidence.append(ev(field, "unknown", "no public follower/subscriber count found")); missing.append({"field": "followers", "note": "no public follower/subscriber count found"})
    elif f is None: missing.append({"field": "followers", "note": "no public follower/subscriber count found"})
    want = icp.get("platforms")
    if want: evidence.append(ev("platforms", "supported" if c.get("platform") in want else "not_supported", f"found on {c.get('platform')}"))
    if c.get("verified"): pts += 10; why.append("public page read and confirmed")
    else:
        why.append("search snippet only (page not read: login wall/robots)" if lim in (None, "search_snippet_only") else f"search snippet only (page not read: {lim.replace('_', ' ')})")
        missing.append({"field": "page", "note": f"public page not read ({lim or 'search_snippet_only'}): facts rest on the search result only"})
    if not c.get("public_contact"):
        missing.append({"field": "contact", "note": "no contact details on the public page read; none guessed" if c.get("verified") else "contact unknown (page not read); none guessed"})
    return max(0, min(100, pts)), why, evidence, missing

def score(icp, c):
    """0-100 fit score with human-readable reasons (compat wrapper around assess; also stores fit_evidence + missing on the row)."""
    pts, why, evidence, missing = assess(icp, c)
    c["fit_evidence"], c["missing"] = evidence, missing
    return pts, why

# ------------------------------------------------------------------ enrichment (public page read, or an honest limitation)
_KIND = {"robots": "robots_refusal", "network": "unreachable", "blocked": "blocked", "redirects": "blocked"}

def _limited(c, limitation, note, when):
    c["verified"] = False; c["source_limitation"] = limitation; c["enrich_note"] = note[:160]; c["fetched_at"] = when
    c.setdefault("facts", []).append(fact("public page", f"not read: {note}", c["url"], when, limitation, "fetch_attempt"))
    return c

def public_contact(p, url, when):
    """Contact details ONLY as literally printed on the fetched public page (visible text / meta), each with the page URL and fetch time.
    Search snippets never reach here. Nothing is guessed, inferred or pattern-built from a name + domain."""
    out, seen = [], set()
    srcs = [p.get("text") or "", " ".join(str(v) for v in (p.get("meta") or {}).values())]
    for l in p.get("links") or []:
        href = l["url"] if isinstance(l, dict) else (l[1] if isinstance(l, (list, tuple)) else l)
        if isinstance(href, str) and href.lower().startswith(("mailto:", "tel:")): srcs.append(href)
    for s in srcs:
        for m in EMAIL_RX.finditer(s):
            v = m.group(0).lower()
            if v in seen or re.search(r"\.(?:png|jpg|jpeg|gif|svg|webp|css|js)$", v) or v.endswith(("@example.com", "@sentry.io", "@2x")): continue
            seen.add(v); out.append({"kind": "email", "value": v, "source_url": url, "fetched_at": when, "verbatim": True})
        for m in PHONE_RX.finditer(s):
            v = re.sub(r"\s+", " ", m.group(1)).strip()
            if v in seen or len(re.sub(r"\D", "", v)) < 8: continue
            seen.add(v); out.append({"kind": "phone", "value": v, "source_url": url, "fetched_at": when, "verbatim": True})
    return out[:4]

def enrich(c, session=None, fetch=None):
    """Read the public page if allowed. Login/sign-in URLs and private/internal hosts are refused BEFORE any fetch (flagged, never bypassed).
    Login walls / bot checks / robots refusals / network failures leave the row snippet-only with the limitation named. A read page adds
    timestamped facts, each pointing at the page URL."""
    when = _now(); c.setdefault("facts", [])
    ref = refusal(c["url"])
    if ref: return _limited(c, ref[0], ref[1], when)
    try:
        p = (fetch or bs.fetch)(c["url"]) if session is None else session.read(c["url"], shots=False)
    except bs.BrowseError as e:
        return _limited(c, _KIND.get(getattr(e, "kind", "blocked"), "blocked"), str(e), when)
    if not p.get("wall") and re.search(r"instagram\.com|tiktok\.com|facebook\.com|x\.com|twitter\.com", c["url"]):
        h = c["url"].rstrip("/").rsplit("/", 1)[-1].lstrip("@").lower()
        if h not in (p.get("title") or "").lower() and h not in json.dumps(p.get("meta") or {}).lower(): p["wall"] = "login_wall"   # generic shell, not the profile
    if p.get("wall"):
        return _limited(c, "login_wall" if p["wall"] == "login_wall" else "bot_check", f"{p['wall']} (not bypassed)", when)
    meta = p.get("meta") or {}
    bio = meta.get("og:description") or meta.get("description") or meta.get("twitter:description") or p.get("text", "")[:300]
    c["bio"] = _PRIV.sub("[removed]", bio)[:400]; c["page_title"] = p.get("title", "")[:200]; c["verified"] = True
    c["source_limitation"] = None; c["fetched_at"] = when; c["enrich_note"] = "public page read, no login"
    c.update(public_fields(p, c["url"], bio))
    if c.get("followers") is None: c["followers"] = c.get("public_counts", {}).get("followers") or c.get("public_counts", {}).get("subscribers") or parse_count(bio)
    if not c.get("offer"):
        for l in p.get("links") or []:
            href = l["url"] if isinstance(l, dict) else (l[1] if isinstance(l, (list, tuple)) else l)
            if OFFER.search(href): c["offer"] = href[:200]; break
    c["public_contact"] = public_contact(p, c["url"], when)
    u = c["url"]; F = lambda claim, value, basis="page_meta": fact(claim, value, u, when, None, basis)
    c["facts"].append(F("page title", c["page_title"]))
    if c.get("display_name"): c["facts"].append(F("display name", c["display_name"]))
    if c.get("bio"): c["facts"].append(F("public description", c["bio"][:300]))
    for k, v in (c.get("public_counts") or {}).items(): c["facts"].append(F(f"public {k} count", v, "page_text"))
    if c.get("category"): c["facts"].append(F("category", c["category"]))
    if c.get("offer"): c["facts"].append(F("public offer/booking link", c["offer"], "page_link"))
    for l in c.get("links") or []: c["facts"].append(F("outbound link", l, "page_link"))
    for l in c.get("other_socials") or []: c["facts"].append(F("other public profile", l, "page_link"))
    for pc in c["public_contact"]: c["facts"].append({**F(f"public {pc['kind']} (printed on the page)", pc["value"], "page_text"), "verbatim": True})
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
    and outbound links (link-in-bio, own site, other socials). Read from the page we already fetched; no extra requests, emails/phones stripped
    from free text (literal contact details are handled separately by public_contact, with their URL)."""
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
    for col in ("identity TEXT", "evidence TEXT", "fetched_at TEXT", "source_limitation TEXT"):
        try: db.x(f"ALTER TABLE w5_prospects ADD COLUMN {col}")
        except Exception: pass

def _snippet_facts(h, pr, q, when, followers, offer):
    u = pr[2]; S = lambda claim, value, basis="search_result": fact(claim, value, u, when, "search_snippet_only", basis)
    out = [S("search result title", (h.get("title") or "")[:200]), S("search result snippet", (h.get("snippet") or "")[:300])]
    out.append(S("found via search", q, "search_query"))
    if followers is not None: out.append(S("audience count (as shown in the search result)", followers))
    if offer: out.append(S("offer cue (as shown in the search result)", offer))
    return out

def find(icp, platforms=None, limit=8, enrich_pages=True, search=None, on_step=None, fetch=None, report=None):
    """RESEARCH MODE. ICP: {niche, keywords[], min_followers, max_followers}. Returns ranked, deduplicated, cleaned, labelled rows with
    facts/fit_evidence/missing/identity. Writes nothing (no CRM row, no queue item, no send). Login/private URLs are refused before any
    fetch and listed under report['refused'] when a dict is passed. `fetch` overrides the page fetcher (tests use fixture HTML)."""
    step = on_step or (lambda *a: None); search = search or _search
    platforms = [p for p in (platforms or ["instagram", "tiktok", "youtube", "website"]) if p in PLATFORMS] or ["instagram"]
    icp = {**icp, "platforms": list(platforms)}
    seen, rows, refused = {}, [], []
    for plat, q in build_queries(icp, platforms):
        step("search", f"Searching {plat}: {q}")
        try: hits = search(q, max(6, limit))
        except Exception as e: step("search", f"{plat} search failed: {e}"); continue
        when = _now()
        for h in hits:
            pr = profile_of(h["url"], plat)
            if not pr:
                if LOGIN_PATH.search(h.get("url") or ""): refused.append({"url": h["url"], "source_limitation": "login_wall", "note": "login/sign-in URL skipped, never fetched"})
                continue
            ref = refusal(pr[2])
            if ref: refused.append({"url": pr[2], "source_limitation": ref[0], "note": ref[1]}); step("refused", f"{pr[2][:80]}: {ref[1]}"); continue
            ident = identity(pr[0], pr[1], pr[2])
            if ident["key"] in seen:
                dup = seen[ident["key"]]; dup.setdefault("also_found_via", []).append(q)
                if h["url"] not in dup.setdefault("also_seen_as", []) and h["url"].split("?")[0] != dup["url"]: dup["also_seen_as"].append(h["url"][:200])
                continue
            if not_a_person({"url": pr[2], "title": h.get("title"), "snippet": h.get("snippet")}):   # addendum c87a9f85 P0-5
                refused.append({"url": pr[2], "source_limitation": "not_a_person", "note": "reference page, institution or chain: not a prospect"}); continue
            title = re.sub(r"\s*[•|·-]\s*(Instagram|TikTok|YouTube|Facebook|X)\b.*$", "", h.get("title") or "").strip()
            name = re.sub(r"\(@?[\w.]+\)", "", title).strip(" |-•") or pr[1]
            followers = parse_count(h.get("snippet", "") + " " + h.get("title", ""))
            offer = (OFFER.search(h.get("snippet", "")) or [None])[0]
            row = {"label": LABEL, "mode": "research", "contacted": False, "crm_written": False, "platform": pr[0], "handle": pr[1] if pr[0] != "website" else "",
                   "name": name[:80], "url": pr[2], "identity": ident, "title": h.get("title", "")[:200], "snippet": _PRIV.sub("[removed]", h.get("snippet", ""))[:300],
                   "followers": followers, "offer": offer, "niche": icp.get("niche", ""), "found_via": q, "fetched_at": when, "verified": False,
                   "source_limitation": "search_snippet_only", "public_contact": [], "facts": _snippet_facts(h, pr, q, when, followers, offer)}
            if h["url"].split("?")[0] != pr[2]: row["also_seen_as"] = [h["url"][:200]]   # the raw URL this account was first seen under
            seen[ident["key"]] = row; rows.append(row)
    if enrich_pages:
        for r in rows[: limit * 2]:
            step("read", f"Checking public page {r['url'][:80]}"); enrich(r, fetch=fetch)
    for r in rows:
        r["fit"], r["reasons"] = score(icp, r)
        if r.get("niche_match") is False: r["niche"] = ""   # P0-5: never labelled with the requested niche unless it matched
    rows.sort(key=lambda r: -r["fit"])
    if isinstance(report, dict): report["refused"] = refused; report["candidates"] = len(rows); report["mode"] = "research"; report["writes"] = 0
    return [clean({**r, "reasons": "; ".join(r["reasons"])}) for r in rows[:limit]]

def draft_opener(r, pitch="", sender=""):
    """P0-5 (fix-all 81b79317): the house opener, one statement. In a member workspace whose profile says what they sell and who for, it is
    outreach_loop._member_opener (the same template the lead search queues); otherwise the no-figure line 'Let me help <Brand> grow
    through …, starting with ….' from public facts only. Never a question, never a merge field such as '[your name]', never the
    requested niche echoed back ('coaches in fitness coaches doing /mo'), no figures. The P0-2 prospect guard runs last."""
    from . import outreach_loop as OL, lead_search as LS
    brand = re.sub(r"[$?\n\[\]]", "", LS.brand_of(r))
    brand = brand if len(brand) <= 40 else ((r.get("handle") and f"@{r['handle']}") or "your brand")
    prof = None
    try: prof = OL.member_profile()
    except Exception: prof = None
    if prof and not OL.member_voice(prof)["missing"]:
        body = OL._member_opener(brand, "", prof)["body"]
    else:
        where = {"website": "site", "x": "X profile", "youtube": "YouTube channel"}.get(r.get("platform"), f"{(r.get('platform') or '').title()} profile".strip())
        aud = ""
        for src in (r.get("bio"), r.get("title"), r.get("snippet")):   # their OWN public wording, never the niche we searched for
            m = re.search(r"\b(?:help(?:s|ing)?|for)\s+((?:busy\s+)?[a-z][^.!|•()@,\n$?/]{3,50})", src or "", re.I)
            if m and not re.search(r"instagram|tiktok|photos|videos|everyone|\d", m.group(1), re.I): aud = m.group(1).strip().lower(); break
        through = re.sub(r"\b\d+\s?%(?:\s+more)?|(?:[$£€]\s?)?\d[\d,.]*(?:\s?[kKmM])?\b(?:\s*/\s*mo(?:nth)?)?(?:\s+(?:months?|clients|leads|sales))?", "", (pitch or "").strip())
        through = re.sub(r"\s*,\s*(?=,|$)|\s+(?:and|or|,)\s*$", "", re.sub(r"\s{2,}", " ", re.sub(r"[$£€?\n.]", "", through))).strip(" ,") or f"the {where.split()[0] if where != 'site' else 'content'} content you already post"
        start = f"a simple path from your posts for {aud} to booked calls" if aud else "a simple path from your posts to booked calls"
        body = f"Let me help {brand} grow through {through}, starting with {start}."
    body = re.sub(r"\$\s?\d[\d,.]*(?:\s*[kKmM]\b)?|\b\d+\s?%|\d[\d,]*\s*(?:clients|leads|sales)\b", "", body).replace("?", ".")
    if sender and not re.search(r"\[[^\]]*\]", sender): body += f"\n\n{sender}"
    try:
        body, _gaps = OL.prospect_text(body, prof or {}, OL.member_words(prof))
    except Exception:
        pass
    return re.sub(r"[ \t]{2,}", " ", body).strip()

def save(rows, user, run=None, pitch="", channel=None, crm=True, queue=True):
    """The SEPARATE explicit step after research: CRM write (mock in practice workspaces; live CRM is proposed to approvals by crm_write)
    + opener draft queued for approval. Nothing is sent. Rows land in the bound tenant's own database (w5_prospects)."""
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
                             {"label": LABEL, "source_url": r["url"], "fit": r["fit"], "reasons": r["reasons"], "public_facts_only": True,
                              "source_urls": sorted({f.get("source_url") for f in r.get("facts") or [] if f.get("source_url")}), "source_limitation": r.get("source_limitation")})
        evidence = json.dumps({"facts": r.get("facts") or [], "fit_evidence": r.get("fit_evidence") or [], "missing": r.get("missing") or [],
                               "public_contact": r.get("public_contact") or []})[:20000]
        try:
            db.x("""INSERT INTO w5_prospects(ts,run,platform,handle,name,url,niche,followers,offer,score,reasons,verified,crm,queue_id,label,identity,evidence,fetched_at,source_limitation)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(url) DO UPDATE SET ts=excluded.ts, score=excluded.score, reasons=excluded.reasons,
                    queue_id=COALESCE(excluded.queue_id, queue_id), crm=excluded.crm, evidence=excluded.evidence, fetched_at=excluded.fetched_at,
                    source_limitation=excluded.source_limitation, identity=excluded.identity""",
                 (time.time(), run, r["platform"], r.get("handle"), r["name"], r["url"], r.get("niche"), r.get("followers"), r.get("offer"), r["fit"],
                  r["reasons"], int(bool(r.get("verified"))), json.dumps(crm_res)[:400], qid, LABEL, (r.get("identity") or {}).get("key"), evidence,
                  r.get("fetched_at"), r.get("source_limitation")))
        except Exception: pass
        out.append({**r, "crm": crm_res, "queue_id": qid, "crm_written": bool(crm and crm_res and not crm_res.get("error"))})
    return out

def recent(limit=20):
    """Saved shortlist of the CURRENTLY BOUND tenant only (the table lives in that tenant's database)."""
    _ensure()
    rows = db.q("SELECT * FROM w5_prospects ORDER BY score DESC, ts DESC LIMIT ?", (limit,))
    for r in rows:
        try: r["evidence"] = json.loads(r["evidence"]) if r.get("evidence") else None
        except (TypeError, ValueError): pass
    return rows
