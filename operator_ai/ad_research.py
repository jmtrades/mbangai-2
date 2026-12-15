"""Research-first ads (w3): before writing an ad, look at what is already winning in the user's market, then borrow the STRUCTURE.

Sources (public, read-only, logged-out; never a login, never a user's ad account):
  - Meta Ad Library public search page (facebook.com/ads/library). The token API needs a user token, so we read the public page.
  - TikTok Creative Center Top Ads (public preview: a handful of cards; the rest is behind a login we never use).
  - Competitor landing pages found by public web search (DuckDuckGo HTML), read with the read-only browser.

Each winner -> hook type, angle, format, length, offer, CTA, visual style and longevity (days running: the best public proxy that an ad is
working, because advertisers rarely keep paying for a loser; it is a signal, not proof). We then write FRESH copy for the user's offer in
the same structure (originality check: no shared 5-word run, no competitor brand, advertiser or domain), run the claims guard, render via
the in-house studio / Higgsfield path, and queue the launch behind the one-tap approval. Never copied verbatim, never their assets.
Buyer tenants: neutral principles, never a programme author's name; owner tenant: principles from the course/SOP KB (read-only)."""
import datetime as _dt, hashlib, json, os, re, threading, time, urllib.parse
from pathlib import Path

from . import config

TTL = 24 * 3600
META_URL = ("https://www.facebook.com/ads/library/?active_status=active&ad_type=all&country={country}&content_languages[0]=en"
            "&q={q}&search_type=keyword_unordered&media_type=all")
TIKTOK_URL = "https://ads.tiktok.com/business/creativecenter/inspiration/topads/pc/en?period=30&region={country}"
LABEL = "Public, read-only research: Meta Ad Library and TikTok Creative Center as anyone can see them logged out, plus public landing pages. No logins, no ad accounts touched."
BLOCK_HINT = re.compile(r"(?:log ?in to continue|you must log in|checkpoint|captcha|unusual traffic|temporarily blocked|access denied|are you a robot|"
                        r"content isn't available|this page isn't available)", re.I)

# ---------------- Meta Ad Library page parser ----------------
_MON = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
_DATE = r"([A-Z][a-z]{2,8})\s+(\d{1,2}),\s+(\d{4})"
CTAS = ("learn more", "sign up", "book now", "apply now", "download", "shop now", "watch more", "get offer", "send whatsapp message", "send message",
        "contact us", "subscribe", "register now", "get quote", "get started", "listen now", "see more", "request time", "get access", "call now",
        "order now", "get showtimes", "play game", "install now", "use app", "donate now", "send instagram message", "apply", "learn more ")
_NOISE = {"platforms", "eu transparency", "open dropdown", "see ad details", "sponsored", "this ad has multiple versions", "see summary details", ""}
_VIDEO = re.compile(r"sorry, we're having trouble playing this video|^\d{1,2}:\d{2}\s*/\s*\d{1,2}:\d{2}$", re.I)
_DOMAIN = re.compile(r"^(?:https?://)?(?:www\.)?([A-Z0-9][A-Z0-9-]*(?:\.[A-Z0-9-]+)*\.[A-Z]{2,})(?:/\S*)?$")

def _date(s):
    m = re.search(_DATE, s or "")
    if not m: return None
    mon = _MON.get(m.group(1)[:3].lower())
    try: return _dt.date(int(m.group(3)), mon, int(m.group(2))) if mon else None
    except ValueError: return None

_DATE_ANY = re.compile(r"([A-Z][a-z]{2,8})\.?\s+(\d{1,2}),?\s+(\d{4})|(\d{1,2})\s+([A-Z][a-z]{2,8})\.?,?\s+(\d{4})")
def _dates(l):
    """Every date in a line, US ('May 14, 2025') or UK ('14 May 2025') order: the GB page renders either way."""
    out = []
    for m in _DATE_ANY.finditer(l or ""):
        mon, day, yr = (m.group(1), m.group(2), m.group(3)) if m.group(1) else (m.group(5), m.group(4), m.group(6))
        k = _MON.get(mon[:3].lower())
        try:
            if k: out.append(_dt.date(int(yr), k, int(day)))
        except ValueError: pass
    return out

def _clean_line(s): return re.sub(r"[\u200b\u200e\u200f\ufeff]", "", s or "").strip()

def parse_adlib(text, today=None):
    """Meta Ad Library page text -> [{library_id, advertiser, started, ended, days, multi_versions, copies, body, video, domain, headline, cta}]."""
    today = today or _dt.date.today()
    lines = [_clean_line(x) for x in (text or "").split("\n")]
    idx = [i for i, l in enumerate(lines) if re.match(r"^Library ID:\s*\d+", l)]
    ads = []
    for n, i in enumerate(idx):
        end = idx[n + 1] - 1 if n + 1 < len(idx) else len(lines)
        blk = lines[i:end]
        while blk and blk[-1].lower() in ("active", "inactive", ""): blk = blk[:-1]
        lid = re.search(r"\d+", blk[0]).group(0)
        status = lines[i - 1].lower() if i > 0 and lines[i - 1].lower() in ("active", "inactive") else "active"
        started = ended = None; multi = False; copies = 1
        for l in blk[1:8]:
            ds = _dates(l)
            if ds and (l.lower().startswith("started running") or len(ds) > 1 and re.search(r"[-–]", l)):
                started = ds[0]
                if len(ds) > 1: ended = ds[1]
                break
        if any(l.lower() == "this ad has multiple versions" for l in blk): multi = True
        for l in blk:
            m = re.match(r"^(\d+)\s+ads? use this creative and text", l, re.I)
            if m: copies = int(m.group(1))
        try: k = next(j for j, l in enumerate(blk) if l.lower() == "see ad details")
        except StopIteration: continue
        rest = [l for l in blk[k + 1:]]
        rest = [l for l in rest if l]
        if not rest: continue
        adv = rest[0]; rest = rest[1:]
        if rest and rest[0].lower() == "sponsored": rest = rest[1:]
        video = any(_VIDEO.search(l) for l in rest)
        rest = [l for l in rest if not _VIDEO.search(l) and l.lower() not in _NOISE]
        cta = ""
        if rest and rest[-1].lower().strip() in CTAS: cta = rest.pop()
        domain = headline = ""
        # tail: DOMAIN.COM / headline [/ description] just before the CTA
        for j in range(len(rest) - 1, max(-1, len(rest) - 5), -1):
            m = _DOMAIN.match(rest[j])
            if m and rest[j] == rest[j].upper():
                domain = m.group(1).lower(); tail = rest[j + 1:]; headline = tail[0] if tail else ""
                rest = rest[:j]; break
        body = "\n".join(rest).strip()
        if not body: continue
        d_end = ended or today
        days = (d_end - started).days if started else None
        ads.append({"library_id": lid, "status": status, "advertiser": adv[:80], "started": started.isoformat() if started else None,
                    "ended": ended.isoformat() if ended else None, "days": days, "multi_versions": multi, "copies": copies, "body": body[:2500],
                    "video": video, "domain": domain, "headline": headline[:140], "cta": cta,
                    "url": f"https://www.facebook.com/ads/library/?id={lid}"})
    return ads

# ---------------- structure extraction (deterministic; the LLM can refine the angle) ----------------
HOOK_TYPES = [
    ("question", re.compile(r"^[^.!\n]{4,160}\?")),
    ("call-out", re.compile(r"^(?:attention|calling all|if you(?:'|’)?re|if you are|are you a|to (?:every|all) |for (?:coaches|consultants|founders|busy|anyone)|hey\b|[A-Z][a-z]+ (?:coaches|owners|founders|consultants)[:,!])", re.I)),
    ("contrarian", re.compile(r"^(?:don(?:'|’)?t|do not|stop|never|quit|forget|why most|most \w+ (?:are|get|fail)|unpopular opinion|the truth about|it(?:'|’)?s not|you don(?:'|’)?t need)", re.I)),
    ("how-to", re.compile(r"^(?:how (?:to|i|we|you)|here(?:'|’)?s how|the (?:simple|easy|fastest|only) way)", re.I)),
    ("list", re.compile(r"^(?:\d+|three|five|seven|ten)\s+(?:ways|steps|mistakes|reasons|things|signs|secrets|tips|rules)", re.I)),
    ("story", re.compile(r"^(?:i |i(?:'|’)m |i(?:'|’)ve |when i |my |last (?:year|month|week)|(?:\d+|two|three) years ago|a (?:client|student) )", re.I)),
    ("curiosity", re.compile(r"\b(?:secret|hint:|nobody tells|no one tells|the real reason|what (?:nobody|no one)|weird|little-known|underused)\b", re.I)),
    ("offer-led", re.compile(r"^(?:free|get (?:your|the|a)|join|download|book|claim|new:|grab|register|watch (?:the|this|my) free)", re.I)),
]
OFFER_TYPES = [("free training video", r"\b(?:free )?(?:training|masterclass|class|video (?:below|training)|watch (?:this|the) video)\b"),
               ("webinar / live event", r"\b(?:webinar|live (?:event|session|workshop|training)|workshop|summit|bootcamp)\b"),
               ("call / consultation", r"\b(?:book (?:a|your)|strategy call|discovery call|consultation|free call|audit)\b"),
               ("guide / download", r"\b(?:guide|ebook|e-book|pdf|checklist|template|playbook|blueprint|download)\b"),
               ("course / programme", r"\b(?:course|programme|program|academy|certification|coaching programme|mentorship)\b"),
               ("challenge", r"\bchallenge\b"), ("app / trial", r"\b(?:free trial|app|sign up free)\b"),
               ("chat / DM", r"\b(?:whatsapp|dm me|message (?:us|me)|send (?:us|me) a message)\b")]
ANGLES = [("positioning / stand out", r"\b(?:position|stand out|unique|different|commodit|dime a dozen|premium|top 1%|authority)\b"),
          ("pain / problem", r"\b(?:struggl|tired of|stuck|frustrat|dread|fear|hate|overwhelm|burn(?:ed|t)? out|no leads|not enough)\b"),
          ("mechanism / method", r"\b(?:method|system|framework|technique|process|step[- ]by[- ]step|formula|model)\b"),
          ("identity / who it's for", r"\b(?:coaches|consultants|founders|owners|experts|professionals|mums|dads|women|men)\b"),
          ("objection-busting", r"\b(?:even if|without|no need to|regardless|doesn(?:'|’)?t matter|anyone can)\b"),
          ("social proof", r"\b(?:thousands|clients|students|members|reviews|trusted by|joined)\b"),
          ("aspiration / outcome", r"\b(?:freedom|grow|scale|more (?:clients|calls|leads|sales)|effortless|confident)\b")]
_FIRST_PERSON = re.compile(r"\b(?:I|I'm|I’m|I've|I’ve|my|me)\b")
_EMOJI = re.compile("[\U0001F300-\U0001FAFF\u2600-\u27BF]")

def first_line(body):
    b = _EMOJI.sub("", (body or "").strip().split("\n")[0]).lstrip(" \ufe0f\U0001F1E6-\U0001F1FF")
    b = re.sub(r"^[^\w\"'“‘(]+", "", b)
    m = re.match(r"^(.{8,170}?[.!?])(?:\s|$)", b)
    return (m.group(1) if m else b[:170]).strip()

def hook_type(hook):
    h = (hook or "").strip()
    for name, rx in HOOK_TYPES:
        if rx.search(h): return name
    return "bold statement"

def _pick(rx_list, text, default):
    t = text or ""; hits = [(len(re.findall(rx, t, re.I)), name) for name, rx in rx_list]
    hits = [h for h in hits if h[0]]
    return max(hits)[1] if hits else default

def structure(ad):
    body = ad.get("body") or ""
    words = len(re.findall(r"\w+", body))
    hook = first_line(body)
    fmt = "video" if ad.get("video") else "image / carousel"
    if ad.get("multi_versions"): fmt += " · several versions (testing)"
    vis = ("founder-led talking-head video (inferred: first-person script)" if ad.get("video") and _FIRST_PERSON.search(body)
           else "video with on-screen text (inferred)" if ad.get("video")
           else "emoji-led text-heavy post" if len(_EMOJI.findall(body)) >= 4 else "clean single image with headline (inferred)")
    cta_line = ""
    for s in reversed(re.split(r"(?<=[.!?])\s+|\n", body)):
        if re.match(r"^\s*(?:\(?\s*)?(?:watch|click|book|join|download|register|apply|grab|get|tap|sign up|message|send|learn|find|start|check)", s.strip(), re.I):
            cta_line = s.strip()[:140]; break
    return {"hook": hook, "hook_type": hook_type(hook), "angle": _pick(ANGLES, body, "direct offer"),
            "format": fmt, "length": f"{'short' if words < 45 else 'medium' if words < 130 else 'long-form'} ({words} words)", "words": words,
            "offer": _pick(OFFER_TYPES, body + " " + (ad.get("headline") or ""), "not stated in the ad (on the landing page)"),
            "cta": ad.get("cta") or "", "cta_line": cta_line, "visual_style": vis,
            "longevity": (f"running {ad['days']} days (since {ad['started']})" if ad.get("days") is not None else "start date not shown")}

def _norm(s): return re.sub(r"[^a-z0-9 ]+", " ", (s or "").lower())

def score(ad):
    d = ad.get("days") or 0
    return min(d, 730) / 730 * 60 + (15 if ad.get("multi_versions") else 0) + min(ad.get("copies", 1) - 1, 10) * 2 + min(ad.get("dupes", 0), 5) * 4

def relevance(ad, niche):
    ws = {w for w in _norm(niche).split() if len(w) > 2 and w not in _STOP}
    if not ws: return 1
    t = _norm(ad.get("advertiser", "") + " " + ad.get("body", "") + " " + ad.get("headline", ""))
    stems = {w.rstrip("s") for w in ws}
    return sum(1 for w in stems if re.search(rf"\b{re.escape(w)}", t))

_STOP = set("the and for with who want wants that this your you are from into help helps people their them busy more less get".split())

_EN_W = set("the and you your to for of in is it with this on are get not be can what how my we our just if all now".split())
_FX_W = set("der die das und ist nicht mit für dein deine deinen ein eine zu auf sich von le la les et des une pour avec vous votre est el los las del por para con tu tus una que het een voor je jouw og er til af på il di della per che non".split())
EN_COUNTRIES = {"GB", "UK", "US", "IE", "AU", "NZ", "CA"}
def foreign(text):
    """True when an ad's copy is clearly not English (more common foreign function words than English ones)."""
    ws = re.findall(r"[a-zà-ÿäöüß]+", (text or "").lower())
    en, fx = sum(w in _EN_W for w in ws), sum(w in _FX_W for w in ws)
    return fx >= 2 and fx > en

def winners(ads, niche, n=5, country="GB"):
    """Collapse duplicates (same advertiser + same opening), score on longevity / versions / duplicates, keep the relevant ones first."""
    groups = {}
    for a in ads:
        k = (a["advertiser"].lower(), _norm(first_line(a["body"]))[:80])
        g = groups.get(k)
        if g: g["dupes"] = g.get("dupes", 0) + 1; g["days"] = max(g.get("days") or 0, a.get("days") or 0); g["multi_versions"] |= a["multi_versions"]
        else: groups[k] = {**a, "dupes": 0}
    adv = {}
    for g in groups.values(): adv[g["advertiser"].lower()] = adv.get(g["advertiser"].lower(), 0) + 1
    out = []
    for g in groups.values():
        g["advertiser_ads"] = adv[g["advertiser"].lower()]
        g["relevance"] = relevance(g, niche); g["score"] = round(score(g), 1)
        out.append(g)
    en = (country or "GB").upper() in EN_COUNTRIES
    for g in out: g["foreign"] = bool(en and foreign(g.get("body", "") + " " + g.get("headline", "")))
    out.sort(key=lambda g: (not g["foreign"], min(g["relevance"], 2), g["score"]), reverse=True)   # English copy first for an English market, then niche match, then longevity
    per, kept = {}, []
    for g in out:
        a = g["advertiser"].lower()
        if per.get(a, 0) >= 2: continue      # variety: at most 2 per advertiser
        per[a] = per.get(a, 0) + 1; kept.append(g)
        if len(kept) >= n: break
    rel = [g for g in kept if g["relevance"] > 0 and not g["foreign"]]
    return rel if len(rel) >= 3 else kept    # off-niche ads only pad a thin market, never crowd out on-niche ones

def why(ad):
    r = []
    if ad.get("days") is not None:
        r.append(f"Running {ad['days']} days since {ad['started']}" + (": a strong signal it pays, because advertisers stop paying for losers (a signal, not proof)" if ad["days"] >= 30 else ": recent, so a weaker signal"))
    if ad.get("multi_versions"): r.append("Has several versions, so the advertiser is testing and scaling it")
    if ad.get("dupes"): r.append(f"The same opening runs in {ad['dupes'] + 1} separate ads")
    if ad.get("copies", 1) > 1: r.append(f"{ad['copies']} ads use this creative and text")
    if ad.get("advertiser_ads", 1) > 1: r.append(f"The advertiser has {ad['advertiser_ads']} live ads on this search")
    return r or ["Currently active in this market"]

# ---------------- TikTok Creative Center (public preview) ----------------
def parse_tiktok(text):
    L = [_clean_line(x) for x in (text or "").split("\n")]
    out = []
    for i, l in enumerate(L):
        if l != "See analytics" or i < 7: continue
        w = L[i - 8:i]
        if len(w) == 8 and w[3] == "Likes" and w[5] == "CTR" and w[7] == "Budget":
            obj, ind = w[0], w[1]
            out.append({"objective": obj, "industry": ind, "likes": w[2], "ctr": w[4], "budget": w[6]})
        elif len(w) == 8 and w[4] == "Likes" and w[6] == "CTR":
            pass
        else:
            w = L[i - 7:i]
            if len(w) == 7 and w[2] == "Likes" and w[4] == "CTR" and w[6] == "Budget":
                out.append({"objective": w[0], "industry": "", "likes": w[1], "ctr": w[3], "budget": w[5]})
    return out

_IND = {"education": r"coach|consult|course|teach|tutor|train|education|mentor|learn|school",
        "business": r"business|agency|b2b|saas|marketing|consult|coach|finance|service",
        "health": r"fitness|health|gym|weight|diet|nutrition|wellness|yoga|therap",
        "beauty": r"beauty|skin|hair|salon|makeup|cosmetic", "property": r"property|real estate|home|mortgage"}
def tiktok_relevant(card, niche):
    ind = (card.get("industry") or "").lower()
    for k, rx in _IND.items():
        if re.search(rx, niche or "", re.I) and (k in ind or re.search(rx, ind)): return True
    return False

# ---------------- landing pages ----------------
_SKIP_HOSTS = re.compile(r"(?:facebook|instagram|youtube|tiktok|linkedin|twitter|x|reddit|wikipedia|amazon|indeed|glassdoor|quora|pinterest|medium|trustpilot)\.", re.I)
def parse_landing(r):
    text = (r or {}).get("text") or ""
    L = [x.strip() for x in text.split("\n") if x.strip()]
    head = next((x for x in L if 4 <= len(x.split()) <= 18 and not re.search(r"cookie|accept all|consent|menu|log ?in|sign ?in|sign up|privacy|skip to", x, re.I)), (r or {}).get("title", ""))
    ctas = [x for x in L if len(x) <= 40 and re.match(r"^(?:watch|get|book|apply|register|join|start|claim|download|reserve|save my|yes)", x, re.I) and not re.search(r"\bapp\b|cookie", x, re.I)]
    return {"title": ((r or {}).get("title") or "")[:140], "headline": head[:160], "offer": _pick(OFFER_TYPES, text[:6000], "not clear"),
            "cta": ctas[0] if ctas else "", "words": len(text.split()), "has_video": bool((r or {}).get("videos")), "has_form": bool((r or {}).get("forms"))}

# ---------------- cache ----------------
def _dir():
    try:
        from .agent_memory import scope_dir; d = Path(scope_dir("ad_research"))
    except Exception: d = Path(config.DATA_DIR) / "ad_research"
    d.mkdir(parents=True, exist_ok=True); return d
def _key(niche, country): return hashlib.sha1(f"v2|{(niche or '').lower().strip()}|{country}".encode()).hexdigest()[:16]   # v2: English-first ranking
def cache_get(niche, country="GB", ttl=TTL):
    p = _dir() / f"{_key(niche, country)}.json"
    try:
        d = json.loads(p.read_text())
        return d if time.time() - d.get("at", 0) < ttl else None
    except Exception: return None
def cache_put(res):
    try: (_dir() / f"{_key(res['niche'], res['country'])}.json").write_text(json.dumps(res)); (_dir() / "latest.json").write_text(json.dumps(res))
    except Exception: pass
def latest(max_age=7 * 24 * 3600):
    try:
        d = json.loads((_dir() / "latest.json").read_text()); return d if time.time() - d.get("at", 0) < max_age else None
    except Exception: return None

# ---------------- keyword ----------------
def keywords(niche, offer=""):
    """The Ad Library matches ad text, so a 2-3 word market phrase beats a long niche description."""
    n = re.sub(r"\s+", " ", re.sub(r"[^\w\s'-]", " ", niche or "")).strip()
    roles = re.findall(r"\b(\w+\s+(?:coach|coaches|coaching|consultant|consultants|agency|agencies|trainer|trainers|course|mentor|mentoring|therapist|clinic))\b", f"{n} {offer}", re.I)
    out = []
    if roles: out.append(re.sub(r"(coach)es\b|(consultant|trainer|mentor|therapist|agenc)(?:s|ies)\b", lambda m: (m.group(1) or m.group(2) + ("y" if m.group(2) == "agenc" else "")), roles[0].lower()))
    ws = [w for w in n.lower().split() if w not in _STOP and len(w) > 2]
    if ws: out.append(" ".join(ws[:3]))
    if ws and len(ws) > 1: out.append(ws[-1])
    seen, res = set(), []
    for k in out:
        k = k.strip()
        if k and k not in seen: seen.add(k); res.append(k)
    return res[:3] or ["business coach"]

# ---------------- research ----------------
def _read(url, shots, timeout_s):
    from . import browse
    return browse.read(url, shots=shots, timeout_s=timeout_s)

def _src(name, status, detail="", url=""): return {"source": name, "status": status, "detail": detail[:220], "url": url}

def _timed(fn, secs):
    box = {}
    def run():
        try: box["r"] = fn()
        except Exception as e: box["e"] = e
    import contextvars
    ctx = contextvars.copy_context()   # keep the workspace binding: a member's landing-page shots land in (and are served from) their own folder
    t = threading.Thread(target=lambda: ctx.run(run), daemon=True); t.start(); t.join(secs)
    if t.is_alive(): raise TimeoutError(f"no answer within {secs}s")
    if "e" in box: raise box["e"]
    return box.get("r")

def _retry(fn, left):
    """One quiet retry for a transient browser failure (e.g. Chrome failed to start under memory pressure); never retries a timeout."""
    try: return fn()
    except TimeoutError: raise
    except Exception:
        if left() < 25: raise
        time.sleep(2); return fn()

def research(niche, offer="", country="GB", step=None, use_cache=True, budget_s=110, reader=None, searcher=None, buyer=False):
    """Run the public sources with per-source timeouts. Never raises: each source reports ok / empty / blocked / timeout / error."""
    step = step or (lambda *a, **k: None)
    if use_cache:
        c = cache_get(niche, country)
        if c: step("Using today's research for this niche (cached)", "done", f"{len(c.get('winners') or [])} winners · {c.get('when', '')}"); return {**c, "cached": True}
    reader = reader or _read
    t0 = time.time(); left = lambda: max(5, budget_s - (time.time() - t0))
    sources, ws, shot, tt, pages = [], [], None, [], []
    kws = keywords(niche, offer); used_kw = None
    # 1) Meta Ad Library. Automated reading of facebook.com/ads/library breaks Meta's terms without written permission, so it is
    # OFF unless OPERATOR_ADLIB_WEB_SCRAPE=1 (master prompt hard rule 8 / Appendix F R11). Member-pasted links and the official API
    # (OPERATOR_META_AD_LIBRARY_TOKEN) are the supported routes.
    if os.environ.get("OPERATOR_ADLIB_WEB_SCRAPE", "0").strip() != "1":
        sources.append(_src("Meta Ad Library", "off", "Automatic reading of the Ad Library website is off (Meta's terms). Paste Ad Library links, or use the official API route."))
    meta_kws = kws if os.environ.get("OPERATOR_ADLIB_WEB_SCRAPE", "0").strip() == "1" else []
    for kw in meta_kws:
        url = META_URL.format(country=country, q=urllib.parse.quote(kw))
        step(f"Reading the Meta Ad Library for '{kw}' ({country}, active ads)", "running", url)
        try:
            r = _retry(lambda url=url: _timed(lambda: reader(url, True, 35), min(45, left())), left)
            text = (r or {}).get("text") or ""
            ads = parse_adlib(text)
            if not ads and BLOCK_HINT.search(text[:3000]):
                sources.append(_src("Meta Ad Library", "blocked", "The public page asked for a login or check, so I stopped (no logged-in scraping).", url)); break
            if not ads:
                sources.append(_src("Meta Ad Library", "empty", f"No active ads matched '{kw}'.", url)); continue
            if buyer:
                from .inhouse_ad import _NAMES
                ads = [a for a in ads if not _NAMES.search(a["advertiser"] + " " + a["body"])]
            ws = winners(ads, niche, country=country); used_kw = kw
            shot = ((r or {}).get("shots") or {}).get("desk")
            sources.append(_src("Meta Ad Library", "ok", f"{len(ads)} active ads read for '{kw}', {len(ws)} kept as winners", url)); break
        except TimeoutError as e:
            sources.append(_src("Meta Ad Library", "timeout", f"'{kw}': {e}", url)); break
        except Exception as e:
            sources.append(_src("Meta Ad Library", "error", f"'{kw}': {str(e)[:160]}", url)); break
        if time.time() - t0 > budget_s * 0.6: break
    # 2) TikTok Creative Center (public preview)
    turl = TIKTOK_URL.format(country=country)
    if left() > 20:
        step("Checking TikTok Creative Center top ads (public preview)", "running", turl)
        try:
            r = _retry(lambda: _timed(lambda: reader(turl, False, 30), min(40, left())), left)
            cards = parse_tiktok((r or {}).get("text") or "")
            tt = [c for c in cards if tiktok_relevant(c, f"{niche} {offer}")]
            if not cards: sources.append(_src("TikTok Creative Center", "blocked" if BLOCK_HINT.search((r or {}).get("text", "")[:3000]) else "empty", "No public top-ad cards were shown.", turl))
            else: sources.append(_src("TikTok Creative Center", "ok" if tt else "empty", f"{len(cards)} public top-ad cards (the rest needs a login I don't use); {len(tt)} in an industry like yours", turl))
        except TimeoutError as e: sources.append(_src("TikTok Creative Center", "timeout", str(e), turl))
        except Exception as e: sources.append(_src("TikTok Creative Center", "error", str(e)[:160], turl))
    else: sources.append(_src("TikTok Creative Center", "timeout", "Skipped: research time budget used up", turl))
    # 3) competitor landing pages: the winners' domains first, then a public search
    urls = []
    for w in ws:
        if w.get("domain") and not _SKIP_HOSTS.search(w["domain"] + ".") and "whatsapp" not in w["domain"] and all(w["domain"].lower() not in u.lower() for u, _ in urls):
            urls.append((f"https://{w['domain']}", w["advertiser"]))
    if len(urls) < 2 and left() > 25:
        try:
            from . import browse
            q = f"{used_kw or kws[0]} free training"
            res = _timed(lambda: (searcher or browse.search)(q), 20) or []
            for x in res:
                h = urllib.parse.urlsplit(x["url"]).hostname or ""
                if not _SKIP_HOSTS.search(h + ".") and all(h not in u for u, _ in urls): urls.append((x["url"], h))
        except Exception as e: sources.append(_src("Web search", "timeout" if isinstance(e, TimeoutError) else "error", str(e)[:160]))
    for u, who in urls[:2]:
        if left() < 15: sources.append(_src("Landing page", "timeout", "Skipped: research time budget used up", u)); break
        step("Reading a competitor landing page (public, read-only)", "running", u)
        try:
            r = _timed(lambda u=u: reader(u, True, 20), min(28, left()))
            lp = parse_landing(r); lp.update(url=(r or {}).get("final_url") or u, who=who, shot=((r or {}).get("shots") or {}).get("desk"))
            pages.append(lp); sources.append(_src("Landing page", "ok", lp["title"] or u, u))
        except TimeoutError as e: sources.append(_src("Landing page", "timeout", str(e), u))
        except Exception as e: sources.append(_src("Landing page", "error", str(e)[:160], u))
    for w in ws: w["structure"] = structure(w); w["why"] = why(w)
    res = {"niche": niche, "offer": offer, "country": country, "keyword": used_kw or kws[0], "keywords": kws, "at": time.time(),
           "when": time.strftime("%d %b %Y %H:%M"), "sources": sources, "winners": ws, "tiktok": tt, "pages": pages, "shot": shot,
           "patterns": patterns(ws), "label": LABEL, "secs": round(time.time() - t0, 1)}
    if ws or tt or pages: cache_put(res)
    return res

def patterns(ws):
    if not ws: return {}
    from collections import Counter
    c = lambda k: Counter(w["structure"][k] for w in ws).most_common(2)
    fm = Counter("video" if w.get("video") else "image" for w in ws).most_common()
    days = sorted(w["days"] for w in ws if w.get("days") is not None)
    return {"hook_types": c("hook_type"), "angles": c("angle"), "offers": c("offer"), "formats": fm,
            "ctas": Counter(w["structure"]["cta"] or "—" for w in ws).most_common(2),
            "lengths": Counter(w["structure"]["length"].split(" ")[0] for w in ws).most_common(2),
            "median_days": days[len(days) // 2] if days else None}

# ---------------- principles (owner: course/SOP KB, read-only; buyer: neutral) ----------------
NEUTRAL_PRINCIPLES = ["Call out who it's for in the first line, so the right person stops scrolling.",
                      "One idea per ad: one problem, one mechanism, one next step.",
                      "Lead with the reader's problem in their own words, not with your credentials.",
                      "Give a reason to act now that is true (a free training they can watch today), never fake scarcity.",
                      "Test several hooks on the same body: the hook decides most of the result."]
_CHATTY = re.compile(r"^(?:so|and|but|um|uh|okay|ok|yeah|right|like|now|well|that'?s why|what is it|when i|i was|i'm|we were)\b|\?$|\b(?:i was|i'm|i think|you know|kind of|sort of|pretty easy|literally|obviously|aka|let's say|like|that's why|you might)\b|^(?:if|obviously|that)\b|\d\.\d", re.I)
def _principle_ok(x):
    """A usable principle: a self-contained, declarative or imperative sentence about ads, not spoken filler from a transcript."""
    x = x.strip().replace("’", "'")
    return 50 < len(x) < 200 and bool(re.search(r"\b(?:hook|ads?|angle|offer|creative|call[- ]out)\b", x, re.I)) and not _CHATTY.search(x) and x[:1].isupper()

def principles(user=None, k=3):
    from .agent import client
    if client(): return [{"text": p, "source": "Ad principles"} for p in NEUTRAL_PRINCIPLES[:4]]
    try:
        from . import retrieval
        hits = retrieval.bm25_only("ad hook angle creative winning ads call out offer", k=12)
        out = []
        for h in hits:
            ch = h["chunk"] if isinstance(h, dict) else h[1] if isinstance(h, tuple) else h
            if getattr(ch, "corpus", "course") not in ("course", "sop", "sops") and getattr(ch, "kind", "") not in ("transcript", "sop"): continue
            s = re.sub(r"\s+", " ", ch.text).strip()
            sent = next((x for x in re.split(r"(?<=[.!?])\s+", s) if _principle_ok(x)), "")
            if sent: out.append({"text": sent, "source": ch.title[:80], "ref": ch.id})
            if len(out) >= k: break
        return out or [{"text": p, "source": "Programme method"} for p in NEUTRAL_PRINCIPLES[:3]]
    except Exception:
        return [{"text": p, "source": "Programme method"} for p in NEUTRAL_PRINCIPLES[:3]]

# ---------------- adapt: same structure, fresh words ----------------
def shingles(t, n=5):
    w = _norm(t).split(); return {" ".join(w[i:i + n]) for i in range(max(0, len(w) - n + 1))}

def originality(copy_text, research_res):
    """Problems if the new copy shares any 5-word run with a source ad or names a competitor brand, advertiser or domain."""
    mine = shingles(copy_text); probs = []
    low = _norm(copy_text)
    for w in research_res.get("winners") or []:
        common = mine & shingles(w.get("body", "") + " " + w.get("headline", ""))
        if common: probs.append(f"shares the words '{sorted(common)[0]}' with {w['advertiser']}'s ad")
        adv = _norm(w.get("advertiser"))
        if len(adv) >= 3 and re.search(rf"\b{re.escape(adv)}\b", low): probs.append(f"names the advertiser {w['advertiser']}")
        dom = (w.get("domain") or "").split(".")[0]
        if len(dom) >= 4 and re.search(rf"\b{re.escape(dom)}\b", low.replace(" ", "")) and dom not in ("www", "http", "https"): probs.append(f"names the domain {w['domain']}")
    for p in research_res.get("pages") or []:
        if mine & shingles(p.get("headline", "")): probs.append(f"shares the words with the landing page {p.get('url')}")
    return probs

def preflight(copy):
    """Claims guard on the full ad text: money/income, results, testimonials, guarantees, scarcity, banned names. Returns (ok, reasons)."""
    from . import guardrails
    from .inhouse_ad import _CLAIMS, _NAMES
    text = " \n".join([str(copy.get(k) or "") for k in ("eyebrow", "headline", "sub", "cta", "primary_text", "vo")] + list(copy.get("bullets") or []) + list(copy.get("hook_lines") or []))
    rs = []
    m = _CLAIMS.search(text)
    if m: rs.append(f"claim: '{m.group(0)[:40]}'")
    if _NAMES.search(text): rs.append("names a programme author")
    if re.search(r"money[- ]back|risk[- ]free|or your money|refund", text, re.I): rs.append("a guarantee the business hasn't made")
    if re.search(r"[\"“][^\"”]{8,}[\"”]\s*[-–—]\s*[A-Z][a-z]+|\b(?:said|says) (?:one of )?(?:my|our) (?:client|student)s?\b|\bhere'?s what .{0,20}(?:clients|students) (?:say|said)\b", text, re.I): rs.append("a testimonial")
    try:
        g = guardrails.check(text, client_asset=True)
        rs += [f"{f['group']}: {f.get('label') or f.get('rule') or f.get('match', '')}"[:80] for f in g["flags"] if f["group"] in ("claims", "identity")]
    except Exception: pass
    return (not rs), rs

def _template(st, offer, niche, i):
    """Deterministic copy in the winner's structure (used when the LLM is off, or as the rewrite after a failed originality check)."""
    o = offer or "the programme"; who = niche or "business owners"
    ht = st.get("hook_type")
    hooks = {"question": f"Why do good {who} still struggle to get booked?", "call-out": f"For {who} who are tired of guessing:",
             "contrarian": f"Stop chasing more followers, {who}.", "how-to": f"How {who} turn one clear offer into booked calls",
             "list": f"3 quiet mistakes keeping {who} invisible", "story": "I used to think more content was the answer. It wasn't.",
             "curiosity": f"The overlooked step most {who} skip", "offer-led": f"New free training for {who}", "bold statement": f"Being good at the work isn't enough on its own."}
    h = hooks.get(ht, hooks["bold statement"])
    alt = ["Here's the step-by-step fix", "One offer, one message, one next step", "Watch the free walkthrough"]
    body = {"short": f"{h} {o} shows you the plan, step by step. {alt[i % 3]}.",
            "medium": f"{h}\nMost people in your spot work hard and still feel invisible. The problem usually isn't effort, it's a muddled offer and message.\n{o} walks you through fixing both, one step at a time.\n{alt[i % 3]} below.",
            "long-form": f"{h}\nYou know your stuff. Clients who work with you are glad they did. But the right people aren't finding you often enough.\nThat's rarely about talent. It's usually three things: an offer that's hard to explain, a message that sounds like everyone else's, and no simple path from 'interested' to 'booked'.\n{o} takes you through each one in plain steps, so your next ad, post and conversation all point the same way.\n{alt[i % 3]} below and see if it fits."}
    ln = (st.get("length") or "medium").split(" ")[0]
    cta = {"Learn more": "Watch the free training", "Sign up": "Save your seat", "Book now": "Book a call", "Send WhatsApp message": "Message us"}.get(st.get("cta"), "Watch the free training")
    return {"eyebrow": f"For {who}"[:48], "headline": h[:90], "sub": f"{o}: the offer, the message and the next step, made simple."[:150],
            "bullets": ["A clear offer people get", "A message that stands out", "A simple path to a call"], "cta": cta, "offer": o,
            "hook_lines": [h[:46], "Effort isn't the problem.", "Your message is.", "Here's the fix:", o[:46], cta],
            "vo": f"{h} The problem isn't effort, it's your message. {o} shows you the fix, step by step. {cta}.", "primary_text": body.get(ln, body["medium"])}

def adapt(res, offer, niche, profile_ctx="", n=3, principles_=None):
    """Borrow each top winner's structure for the user's offer. Returns concepts with copy, what was borrowed and what changed."""
    from . import llm
    from .inhouse_ad import norm_copy, default_copy
    ws = (res.get("winners") or [])[:n]
    base = default_copy(offer, niche)
    if not ws:   # no public winners: build from principles, clearly said so
        st = {"hook_type": "call-out", "length": "medium (80 words)", "angle": "pain / problem", "format": "image", "cta": "Learn more", "offer": "", "hook": ""}   # 15 Dec: with no winners found the adapt step read st['offer'] and crashed
        ws = [{"advertiser": "", "structure": st, "url": "", "library_id": ""}]
    out = []
    for i, w in enumerate(ws):
        st = w["structure"]; cp = None; ai = False
        if llm.available() or llm._proxied():
            sysm = ("You adapt the STRUCTURE of a proven ad to a different business. Never reuse the source's wording (no run of 4+ identical words), "
                    "brand, product names, people, numbers or claims. Keep: the hook TYPE, the angle, the length band, the offer type and the CTA style. "
                    "British spelling. Rules: no income figures or money amounts, no results or before/after, no testimonials or quotes from clients, "
                    "no guarantees, no scarcity, no real person's name, no emoji spam. Return JSON: {\"headline\": \"the hook, max 9 words\", "
                    "\"primary_text\": \"the ad body in the same length band and rhythm\", \"eyebrow\": \"max 5 words\", \"sub\": \"max 16 words\", "
                    "\"bullets\": [\"3 items, max 6 words\"], \"cta\": \"max 4 words\", \"hook_lines\": [\"5-6 lines, max 6 words each, last is the CTA\"], "
                    "\"vo\": \"max 32 words\", \"changed\": \"one sentence on what you changed\"}")
            src = f"HOOK TYPE: {st['hook_type']}\nANGLE: {st['angle']}\nLENGTH: {st['length']}\nOFFER TYPE: {st.get('offer') or 'not stated'}\nCTA: {st['cta']}\nFORMAT: {st['format']}\n" \
                  f"SOURCE OPENING (structure only, do not copy): {str(st.get('hook') or '')[:160]}"
            pr = "\n".join(p["text"] for p in (principles_ or []))[:600]
            try:
                o, _ = llm.chat(sysm, f"{src}\n\nOUR OFFER: {offer}\nOUR AUDIENCE: {niche}\nOUR PROFILE: {str(profile_ctx)[:900]}\nAD PRINCIPLES: {pr}",
                                json_mode=True, max_tokens=700, temperature=0.8)
                if isinstance(o, dict) and o.get("headline"): cp = o; ai = True
            except Exception: cp = None
        if not cp: cp = _template(st, offer, niche, i)
        full = norm_copy(cp, base); full["primary_text"] = re.sub(r"\n{3,}", "\n\n", str(cp.get("primary_text") or full["sub"]))[:1500]
        from .inhouse_ad import clean as _c
        full["primary_text"] = "\n".join(_c(x, 400) for x in full["primary_text"].split("\n") if _c(x, 400))
        probs = originality(json.dumps(full), res)
        if probs:
            full = {**norm_copy(_template(st, offer, niche, i), base)}; t = _template(st, offer, niche, i); full["primary_text"] = t["primary_text"]; ai = False
            probs2 = originality(json.dumps(full), res)
            if probs2: continue
        ok, why_bad = preflight(full)
        if not ok:
            t = _template(st, offer, niche, i); full = {**norm_copy(t, base), "primary_text": t["primary_text"]}
            ok, why_bad = preflight(full)
            if not ok: out.append({"blocked": True, "reasons": why_bad, "from": w.get("advertiser")}); continue
        out.append({"copy": full, "ai": ai, "kind": "video" if w.get("video") else "image",
                    "from": {"advertiser": w.get("advertiser"), "url": w.get("url"), "library_id": w.get("library_id"), "days": w.get("days")},
                    "borrowed": [f"{st['hook_type']} hook", st["angle"], st["length"].split(" (")[0] + " body", f"CTA style: {st['cta'] or 'soft'}", st["format"].split(" ·")[0]],
                    "changed": str(cp.get("changed") or "New words, your offer and your audience; none of their brand, wording, people or claims.")[:200],
                    "claims_check": "passed", "originality": "passed: no shared 5-word run, no competitor names"})
    return out
