"""'Show the work' for agentic asks (Junior, 29 Oct 03:11): ads, media buying and outreach get a visible research -> angles -> creatives ->
audience/campaign -> prospects -> deliverable trail in the run timeline, and the work itself is appended to the deliverable.

Real where no keys are needed: a public web page the user names in the request (their site or a client's) is fetched and read; the
research and angle picking are real model calls. Honest where keys are needed: image creatives are written as labelled image briefs (no
image model is wired in), the campaign is a PRACTICE build on the mock ad account, and the prospect list is a search plan with fit
criteria, because keyless public search from this server is blocked (DuckDuckGo bot check, Overpass timeouts, checked 29 Oct 03:30).
Nothing is sent, scraped from behind a login, or bought."""
import ipaddress, re, socket
from urllib.parse import urlparse, urljoin
from . import llm, voice_style

SKILLS = {"ads", "media_buying", "outreach"}
URL = re.compile(r"https?://[^\s)>\]]+|\b(?:www\.)?[a-z0-9-]+\.(?:com|co\.uk|uk|io|co|net|org|ai)(?:/[^\s)]*)?\b", re.I)

_FAKE_DNS = ipaddress.ip_network("198.18.0.0/15")
def _public(host):
    try:
        for fam, *_rest, sa in socket.getaddrinfo(host, 443):
            ip = ipaddress.ip_address(sa[0])
            if ip in _FAKE_DNS: continue   # this box's egress proxy resolves public names to 198.18/15; real internal ranges stay blocked
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast: return False
        return True
    except Exception:
        return False

def fetch_page(url, limit=3500, *, reader=None):
    """Read one public page (no login, no bot-check bypass). Returns {url, title, text} or None."""
    import httpx
    url = str(url or "").strip()
    # Review of 5f971863, item 12: a scheme that is not http(s) (file:, ftp:, gopher:, data:, javascript:, mailto: ...) is refused BEFORE
    # any name lookup or socket call. It used to get "https://" put in front, which turned file:///etc/passwd into a connect to host "file".
    # "example.com:8080/x" (host:port, digits after the colon) is still a bare host and still gets https://.
    if not url or re.match(r"(?i)[a-z][a-z0-9+.\-]*:(?!\d)", url) and not re.match(r"(?i)https?://", url): return None
    if not re.match(r"(?i)https?://", url): url = "https://" + url
    u = urlparse(url)
    if u.scheme not in ("http", "https") or not u.hostname or not _public(u.hostname): return None
    try:
        # launch48 security: follow redirects by hand so every hop gets the same public-address check (a public page that 302s to
        # 127.0.0.1 / 169.254.169.254 / a private range is refused, not fetched)
        for _hop in range(6):
            # security-audit S-01: pinned through pin_proxy (one checked lookup per hop, no DNS rebinding); no environment proxies
            from . import pin_proxy
            r = httpx.get(url, timeout=6, follow_redirects=False, proxy=pin_proxy.url(), trust_env=False, headers={"User-Agent": "Mozilla/5.0 (OperatorAI research; read-only)"})
            if r.status_code not in (301, 302, 303, 307, 308): break
            nxt = urljoin(url, r.headers.get("location", "")); nu = urlparse(nxt)
            if nu.scheme not in ("http", "https") or not nu.hostname or not _public(nu.hostname): return None
            url = nxt
        else: return None
        if r.status_code != 200 or "html" not in r.headers.get("content-type", ""): return None
        h = r.text[:400000]
        if reader: return reader(h, str(r.url), limit)
        title = re.sub(r"\s+", " ", (re.search(r"<title[^>]*>(.*?)</title>", h, re.S | re.I) or [None, ""])[1]).strip()[:120]
        h = re.sub(r"<(script|style|noscript|svg)[^>]*>.*?</\1>", " ", h, flags=re.S | re.I)
        t = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", h)).strip()
        return {"url": str(r.url), "title": title, "text": t[:limit]} if len(t) > 80 else None
    except Exception:
        return None

PROMPT = """You are the research desk for a growth-operator coach's AI assistant. Before any {kind} work gets written, do the homework.
Use the REQUEST, THEIR BUSINESS line and (if present) the PUBLIC PAGE text. Never invent facts about a named company: anything not in
the page or request is a hypothesis and must say "(to confirm)". No income claims, no fake scarcity, no named real people, no before/after body or results imagery (ad policy), no testimonials you weren't given.
Write every text field like the coach types: short, direct, to "you". No em dashes. JSON:
{{"client": "<who this is for, 1 line>", "market": "<market + buyer in 2 lines>", "pains": ["3-5 buyer pains"],
 "angles": [{{"angle": "...", "why": "<1 line>"}} x3], "chosen": <index 0-2 of the strongest angle>, "why_chosen": "<1 line>",
 "image_briefs": [{{"ad": "Ad 1", "format": "static|video|carousel", "visual": "<what's on screen>", "first_3s": "<hook moment>", "text_overlay": "<max 8 words>"}} x3],
 "audience": {{"core": "<interests/behaviours>", "exclusions": "<who to exclude>", "lookalike": "<seed to use once there's data>", "geo_age": "<geo + age>"}},
 "prospects": {{"fit": ["4 fit criteria"], "where": ["4 public places to find them"], "searches": ["4 exact search strings to run"], "disqualify": ["3 red flags"]}}}}"""

_SHAPE = {"client": str, "market": str, "pains": list, "angles": list, "why_chosen": str, "image_briefs": list, "audience": dict, "prospects": dict}
def _shaped(out, prof=None):
    """14 Dec real-user round: the reply was trusted to be the JSON object asked for. A list or a string crashed the build step, and a
    missing field printed "Who it's for: None" in the member's document. Anything that is not the object is refused (the caller falls
    back to the profile); a field of the wrong kind is dropped; who it's for and the market fall back to the member's own profile."""
    if not isinstance(out, dict): raise llm.LLMError("research reply was not the object asked for")
    w = {k: v for k, v in out.items() if k not in _SHAPE or isinstance(v, _SHAPE[k])}
    w["angles"] = [a for a in (w.get("angles") or []) if isinstance(a, dict) and str(a.get("angle") or "").strip()]
    w["pains"] = [str(p) for p in (w.get("pains") or []) if isinstance(p, str) and p.strip()]
    w["image_briefs"] = [b for b in (w.get("image_briefs") or []) if isinstance(b, dict)]
    pf = prof or {}
    if not str(w.get("client") or "").strip(): w["client"] = (pf.get("avatar") or "").strip() or "Add who it's for in Business profile"
    if not str(w.get("market") or "").strip():
        w["market"] = " \u00b7 ".join(x for x in ((pf.get("niche") or "").strip(), (pf.get("avatar") or "").strip()) if x) or "Add your niche and who it's for in Business profile"
    w.setdefault("why_chosen", "")
    return w

def research(skill_key, request, ctx_line, prof=None):
    """Returns (work dict, ai_used). Rules fallback keeps the structure, filled from the member's profile (prof), never [placeholders]."""
    m = URL.search(request or "")
    page = fetch_page(m.group(0).rstrip(".,")) if m else None
    kind = {"ads": "ad creative", "media_buying": "media buying", "outreach": "outreach/prospecting"}.get(skill_key, skill_key)
    if llm.available() or llm._proxied():
        try:
            out, _ = llm.chat(PROMPT.format(kind=kind), f"REQUEST: {request}\nTHEIR BUSINESS: {ctx_line or 'not given'}\n"
                              + (f"PUBLIC PAGE ({page['url']}, title '{page['title']}'):\n{page['text']}" if page else "PUBLIC PAGE: none given"),
                              json_mode=True, max_tokens=1400, temperature=0.4)
            from . import offer_scope
            if offer_scope.conflicts(str(out), offer_scope.CURRENT.get()):
                raise llm.LLMError("market mismatch")
            out = _shaped(out, prof)
            out["page"] = {k: page[k] for k in ("url", "title")} if page else None
            return _tidy(out), True
        except llm.LLMError:
            pass
    # P9 addendum L1: no AI -> the member's own profile fills the structure (never "[your client]" / "[pain 1]"); what the profile
    # doesn't have says plainly what to add in Business profile.
    from . import fallback as _fb
    pf = prof or {}
    pains = _fb._pains(pf)[:3] or ["Add what your buyer wants to avoid in Business profile (the 'What they want to avoid' field)"]
    who = (pf.get("avatar") or "").strip() or "Add who it's for in Business profile"
    mkt = " · ".join(x for x in ((pf.get("niche") or "").strip(), (pf.get("avatar") or "").strip()) if x) or "Add your niche and who it's for in Business profile"
    return _tidy({"client": who, "market": mkt, "pains": pains,
                  "angles": [{"angle": "Pain-first", "why": "Call out the problem they feel today."}, {"angle": "Mechanism", "why": "Show the new way it works."},
                             {"angle": "Proof", "why": "Lead with a real, permissioned result."}], "chosen": 0, "why_chosen": "Pain lands fastest cold.",
                  "image_briefs": [], "audience": {}, "prospects": {}, "page": {k: page[k] for k in ("url", "title")} if page else None}), False

def _tidy(w):
    def h(x):
        if isinstance(x, str): return voice_style.human(x)
        if isinstance(x, list): return [h(i) for i in x]
        if isinstance(x, dict): return {k: h(v) for k, v in x.items()}
        return x
    page = w.pop("page", None); w = h(w); w["page"] = page
    try: w["chosen"] = max(0, min(int(w.get("chosen") or 0), len(w.get("angles") or [1]) - 1))
    except Exception: w["chosen"] = 0
    return w

def angle(w):
    a = (w.get("angles") or [{}])[w.get("chosen", 0)] if w.get("angles") else {}
    return a.get("angle") or ""

def context_line(w):
    """Feeds the research into the writer so the deliverable is personalised to it."""
    return (f"RESEARCH: client {w.get('client')}; market {w.get('market')}; pains {'; '.join(w.get('pains') or [])}; "
            f"LEAD ANGLE: {angle(w)} ({w.get('why_chosen')}).")[:900]

def image_renderer_on():
    """True when this server can turn a brief into an ad image: the professional renderer, AI images, or the in-house designer."""
    try:
        from . import media_providers as M
        if M.configured() or M.xai_image_on(): return True
    except Exception: pass
    try:
        import importlib.util
        from . import inhouse_ad
        return bool(inhouse_ad.chrome_ok()) or importlib.util.find_spec("PIL") is not None   # no Chrome: the simple layout still renders
    except Exception:
        return False

def section(skill_key, w):
    """Markdown appended to the deliverable: the work behind it, labelled."""
    md = ["## The work behind this", ""]
    if w.get("page"): md += [f"**Read:** {w['page'].get('title') or 'public page'} ({w['page']['url']}), public page, read-only.", ""]
    md += [f"**Who it's for:** {w.get('client')}", "", f"**Market:** {w.get('market')}", ""]
    if w.get("pains"): md += ["**Pains we're hitting:**", ""] + [f"- {p}" for p in w["pains"][:5]] + [""]
    if w.get("angles"):
        md += ["**Angles tested on paper:**", ""] + [f"{i+1}. {a.get('angle')}: {a.get('why')}" + ("  ← picked" if i == w.get("chosen") else "") for i, a in enumerate(w["angles"][:3])]
        md += ["", f"Why that one: {w.get('why_chosen')}", ""]
    if skill_key in ("ads", "media_buying") and w.get("image_briefs"):
        # Only say "not generated" when nothing here can render: with a renderer on, the ad set's images are made from these briefs.
        md += ["**Image creatives (briefs):** the briefs behind each ad image.", ""] if image_renderer_on() else \
              ["**Image creatives (briefs, not generated):** no image model is connected, so these are the briefs your designer or image tool runs.", ""]
        for b in w["image_briefs"][:3]:
            md += ["- " + " · ".join(x for x in (f"**{b.get('ad')}**", str(b.get('format') or ''), f"Visual: {b.get('visual')}" if b.get('visual') else "",
                                                  f"First 3s: {b.get('first_3s')}" if b.get('first_3s') else "", f"Overlay: \"{b.get('text_overlay')}\"" if b.get('text_overlay') else "") if x)]
        md += [""]
    a = w.get("audience") or {}
    if skill_key in ("ads", "media_buying") and a:
        md += ["**Audience build (practice):**", ""] + [f"- {k.replace('_', ' / ').title()}: {v}" for k, v in a.items() if v] + [""]
    p = w.get("prospects") or {}
    if skill_key == "outreach" and p:
        md += ["**Prospect list plan (practice, nothing sent):** live prospect pulls need a data source this workspace doesn't have connected, so here's exactly who and where.", ""]
        for k, lab in (("fit", "Fit"), ("where", "Where to find them"), ("searches", "Searches to run"), ("disqualify", "Walk away if")):
            if p.get(k): md += [f"- **{lab}:** " + "; ".join(str(x) for x in p[k][:5])]
        md += [""]
    return "\n".join(md)
