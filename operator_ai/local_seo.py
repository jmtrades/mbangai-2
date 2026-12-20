"""local_seo (Package 55): an ethical local-SEO / service-area page workflow that produces APPROVAL-READY DRAFTS and nothing else.

What it does
  research(facts, pairs)        -> one brief per (location, service) built ONLY from the member's own service / coverage facts: the
                                   evidence for that place, stated demand, fulfilment capacity and offer fit, each labelled 'unknown'
                                   when the member has not said (never guessed).
  plan(user, facts, pairs, existing_pages, domain, gate=False)
                                -> a typed per-tenant draft manifest: one PageDraft per pair with location, service, evidence, target
                                   URL, canonical / indexability policy, contextual internal links (only to pages that exist) and the
                                   proposed measurement; plus the duplicate (shingle-overlap) report. Saved under the caller's tenant.
  render(draft)                 -> sanitised preview HTML (every string escaped, <meta name=robots noindex>, links only to existing pages).
  production_policy(domain, paths, gate)
                                -> robots.txt / canonical / sitemap. Without the publishing gate: Disallow all, no canonical, no sitemap.
                                   With the gate: the three agree (Allow, canonical per page, sitemap listing those canonicals).

What it refuses (fails closed with LocalSeoError, nothing is drafted)
  a location that is not in the member's coverage; a service not in the member's service list; an address that is not the member's
  verified one; reviews / ratings / 'trusted by' proof that the member has not supplied with a source and consent; a ranking promise or
  a fixed number of days to a result (from the member's facts OR anything written here); a doorway network (two pages whose only real
  difference is the place name, or a coverage entry with no distinct evidence); link spam (a link to anything that is not an existing
  page, or more than MAX_LINKS internal links).

Nothing here publishes, crawls, calls a provider or spends. The 'measurement' block is a proposal of what to measure later and how to
read it (observation vs projection); it is not a measurement. Deterministic: no LLM call (the copy is assembled from the facts)."""
from __future__ import annotations
import html, json, re, secrets, time
from dataclasses import dataclass, field, asdict
from pathlib import Path
from . import config, tenancy

MAX_LINKS = 5
DUP_THRESHOLD = 0.5   # Jaccard of 5-word shingles (place names masked) at or above this = duplicate / doorway

class LocalSeoError(ValueError):
    """Fail closed: the request names something the member's facts do not support, or the copy would break policy."""

# ---------------------------------------------------------------- policy scanners
RANK_PROMISE = re.compile(
    r"(?<!\w)(?:rank(?:s|ed|ing)?\s+(?:you\s+)?(?:#\s?1|no\.?\s?1|number\s+one|first|top|higher|on\s+(?:page\s+one|the\s+first\s+page|google))"
    r"|(?:page\s+one|first\s+page|top\s+(?:3|three|5|five|spot|result|of\s+google))\s+(?:in|within|on|guaranteed|results?)"
    r"|guarantee[sd]?\s+(?:a\s+|your\s+|the\s+)?(?:rank\w*|result|first|top|page|position|traffic|leads|calls)"
    r"|#\s?1\s+(?:on|in)\s+google|dominate\s+(?:google|search|local|the\s+map)|beat\s+(?:your\s+)?competitors\s+on\s+google"
    r"|(?:rank\w*|google|search|page\s+one|first\s+page|position|traffic|leads|results?)\b[^.!?\n]{0,40}\b(?:within|in)\s+(?:\d+|a|one|two|three|four|five|six|seven|ten|thirty|sixty|ninety)\s+(?:days?|weeks?)"
    r"|(?:within|in)\s+(?:\d+|a|one|two|three|four|five|six|seven|ten|thirty|sixty|ninety)\s+(?:days?|weeks?)\b[^.!?\n]{0,40}\b(?:rank\w*|google|page\s+one|first\s+page|position|traffic|leads))(?!\w)", re.I)
FAKE_PROOF = re.compile(r"\b(?:\d(?:\.\d)?\s*(?:stars?|★)|rated\s+\d|\d+\+?\s+(?:five|5)[- ]star|\d{2,}\+?\s+(?:happy\s+)?(?:customers|clients|reviews|installs|jobs)\b|award[- ]winning|#\s?1\s+rated"
                        r"|best\s+(?:in|rated|\w+\s+in)\s+\w+|trusted\s+by\s+\d|as\s+seen\s+(?:in|on)|certified|accredited|\d+\s+years?['’]?\s+experience|established\s+(?:in\s+)?\d{4})\b", re.I)
_TAG = re.compile(r"<[^>]*>")
_WS = re.compile(r"\s+")

def _txt(s, n=400):
    """A member fact as plain text: tags stripped (then escaped at render), whitespace folded, length-capped."""
    return _WS.sub(" ", _TAG.sub(" ", str(s or ""))).strip()[:n]
def _slug(s):
    return re.sub(r"-{2,}", "-", re.sub(r"[^a-z0-9]+", "-", _txt(s).lower())).strip("-")[:60] or "page"
def _norm_name(s): return re.sub(r"[^a-z0-9]+", " ", str(s or "").lower()).strip()

# ---------------------------------------------------------------- facts (member-supplied, never inferred)
def _coverage(facts):
    """facts['coverage']: list of place names or {name, evidence:[...], demand, travel_note, address?}. -> {normalised name: entry}."""
    out = {}
    for c in facts.get("coverage") or []:
        e = {"name": _txt(c, 80)} if isinstance(c, str) else dict(c or {})
        if not e.get("name"): continue
        e["name"] = _txt(e["name"], 80)
        e["evidence"] = [_txt(x) for x in (e.get("evidence") or []) if _txt(x)]
        out[_norm_name(e["name"])] = e
    return out
def _services(facts):
    out = {}
    for s in facts.get("services") or []:
        e = {"name": _txt(s, 80)} if isinstance(s, str) else dict(s or {})
        if e.get("name"): e["name"] = _txt(e["name"], 80); out[_norm_name(e["name"])] = e
    return out
def _address(facts, location):
    """The member's own verified address when it is IN this location; anything unverified / unsourced is refused (a fake local address
    is the classic service-area abuse). No address -> the page says honestly that the place is served from elsewhere."""
    a = facts.get("address")
    if not a: return None
    if not isinstance(a, dict) or not a.get("line") or not a.get("verified") or not a.get("source"):
        raise LocalSeoError("address rejected: only the member's own verified address (with its source) can appear on a page")
    return _txt(a["line"], 160) if _norm_name(a.get("location") or "") == _norm_name(location) else None
def _proof(facts):
    """Only proof the member supplied WITH a source and consent is usable; anything else is refused (fake reviews / invented proof)."""
    out = []
    for p in facts.get("proof") or []:
        if not isinstance(p, dict) or not p.get("text") or not p.get("source") or not p.get("consent"):
            raise LocalSeoError("proof rejected: a review or result needs the member's source and the person's consent; none is invented")
        out.append({"text": _txt(p["text"]), "source": _txt(p["source"], 160)})
    return out

def _scan_policy(text, where):
    if RANK_PROMISE.search(text or ""): raise LocalSeoError(f"ranking promise rejected in {where}: no page promises a position, 'page one' or a number of days")
    return text

# ---------------------------------------------------------------- brief
def research(facts, pairs):
    """One brief per (location, service) from the member's facts. Fails closed on an unknown place or service, a bare coverage entry
    (no distinct evidence = a doorway page), unverified proof / address, or a ranking promise inside the facts."""
    facts = facts or {}; cov = _coverage(facts); svcs = _services(facts)
    if not cov: raise LocalSeoError("no coverage facts: list the places you genuinely serve before any location page is drafted")
    if not svcs: raise LocalSeoError("no service list: a page is only drafted for a service you actually provide")
    for k in ("business_name", "capacity", "offer_fit", "hours"):
        _scan_policy(str(facts.get(k) or ""), f"facts.{k}")
    proof = _proof(facts)
    out = []
    for location, service in pairs:
        c = cov.get(_norm_name(location)); s = svcs.get(_norm_name(service))
        if not c: raise LocalSeoError(f"location not in your coverage: {_txt(location, 80)!r} (nothing drafted)")
        if not s: raise LocalSeoError(f"service not in your service list: {_txt(service, 80)!r} (nothing drafted)")
        if not c["evidence"]: raise LocalSeoError(f"no distinct evidence for {c['name']}: a page with only the place name swapped is a doorway page (nothing drafted)")
        for ev in c["evidence"]: _scan_policy(ev, f"evidence for {c['name']}")
        fit = (s.get("fit") or {}).get(_norm_name(c["name"])) if isinstance(s.get("fit"), dict) else None
        out.append({"location": c["name"], "service": s["name"], "evidence": list(c["evidence"]),
                    "service_detail": _txt(s.get("detail") or ""), "address": _address(facts, c["name"]),
                    "demand": _txt(c.get("demand") or "") or "unknown: not measured yet (no enquiry data for this place was given)",
                    "capacity": _txt(facts.get("capacity") or "") or "unknown: fulfilment capacity not given",
                    "offer_fit": _txt(fit or facts.get("offer_fit") or "") or f"{s['name']} is on the service list and {c['name']} is in the stated coverage; no further fit note given",
                    "travel_note": _txt(c.get("travel_note") or ""), "proof": proof, "hours": _txt(facts.get("hours") or "")})
    return out

# ---------------------------------------------------------------- draft manifest
@dataclass
class PageDraft:
    id: str
    tenant: str
    username: str
    business: str
    location: str
    service: str
    path: str
    target_url: str
    evidence: list = field(default_factory=list)
    demand: str = ""
    capacity: str = ""
    offer_fit: str = ""
    internal_links: list = field(default_factory=list)
    indexability: dict = field(default_factory=dict)
    canonical: str | None = None
    measurement: dict = field(default_factory=dict)
    status: str = "approval_ready"
    copy: dict = field(default_factory=dict)
    created: float = 0.0
    def to_dict(self): return asdict(self)

def _links(brief, existing_pages, want=None):
    """Contextual internal links: only to pages that exist (path -> title). A requested target that does not exist is link spam and refused."""
    ex = {str(k): _txt(v, 80) for k, v in (existing_pages or {}).items()}
    picks = []
    for p in (want or []):
        if p not in ex: raise LocalSeoError(f"link rejected: {p!r} is not an existing page (no links to pages that do not exist, no external link blocks)")
        picks.append(p)
    if not want:
        sv = _norm_name(brief["service"])
        for p, t in ex.items():   # the service's own hub page, then a contact / enquiry page, then home
            if _norm_name(t) == sv or _norm_name(p).strip() == sv or sv in _norm_name(t): picks.append(p)
        for p, t in ex.items():
            if re.search(r"contact|enquir|quote|book", p + " " + t, re.I) and p not in picks: picks.append(p)
        if "/" in ex and "/" not in picks: picks.append("/")
    picks = list(dict.fromkeys(picks))
    if len(picks) > MAX_LINKS: raise LocalSeoError(f"link spam rejected: more than {MAX_LINKS} internal links on one page")
    why = lambda p, t: ("the service page" if _norm_name(brief["service"]) in _norm_name(t) else "how to get in touch" if re.search(r"contact|enquir|quote|book", p + " " + t, re.I) else "the home page")
    return [{"href": p, "text": ex[p], "context": why(p, ex[p])} for p in picks]

def _copy(brief, business, links):
    loc, svc = brief["location"], brief["service"]
    served_from = f"{business} provides {svc} in {loc}" + (f", working from {brief['address']}" if brief.get("address") else f" as part of its stated service area" + (f" ({brief['travel_note']})" if brief.get("travel_note") else ""))
    body = [served_from + "."]
    if brief.get("service_detail"): body.append(brief["service_detail"])
    why = list(brief["evidence"])
    avail = [f"Availability: {brief['capacity']}."] + ([f"Hours: {brief['hours']}."] if brief.get("hours") else [])
    proof = [f"{p['text']} (source: {p['source']})" for p in brief.get("proof") or []]
    c = {"title": f"{svc} in {loc} | {business}", "h1": f"{svc} in {loc}", "intro": " ".join(body), "why_head": f"About our work in {loc}", "why": why,
         "avail_head": "Availability and area", "avail": avail, "proof_head": "What clients have said" if proof else "", "proof": proof,
         "cta_head": "Next step", "cta": f"Ask about {svc} in {loc}", "links": links,
         "disclosure": "Service-area page drafted from the business's own stated facts. Draft for approval; not live."}
    for k, v in c.items():
        for t in (v if isinstance(v, list) else [v]):
            if isinstance(t, str): _scan_policy(t, f"copy.{k}")
    return c

def _measurement(brief, path):
    return {"metric": f"enquiries that arrive from {path} (form submissions and calls tagged with this page)", "denominator": "sessions on this page",
            "baseline": "none yet: there is no observation for this page until it is live and tagged", "window": "review after 8 weeks or 100 sessions, whichever comes later",
            "compare_against": f"stated demand for {brief['location']}: {brief['demand']}", "status": "proposal (what to measure), not a measurement or a projection",
            "no_promise": "no ranking position, traffic figure or number of days is promised; results are read from the data when there is enough of it"}

def _tid(): return (tenancy.current() or {}).get("id") or "main"

def plan(user, facts, pairs, existing_pages=None, domain="", gate=False, want_links=None, save=True):
    """The typed per-tenant draft manifest for these (location, service) pairs. Raises LocalSeoError (nothing saved) on any refusal.
    gate=False (the default): every draft is preview-only (noindex, no canonical); production indexing is 'blocked until the publishing
    gate is approved'. gate=True records that the explicit publishing approval has been given; even then nothing is published here."""
    facts = facts or {}; business = _txt(facts.get("business_name") or (user or {}).get("business") or "The business", 80)
    briefs = research(facts, pairs)
    drafts, seen = [], set()
    for b in briefs:
        path = f"/{_slug(b['service'])}/{_slug(b['location'])}/"
        if path in seen: raise LocalSeoError(f"duplicate target: {path} drafted twice")
        seen.add(path)
        links = _links(b, existing_pages, want_links)
        c = _copy(b, business, links)
        d = PageDraft(id=secrets.token_hex(6), tenant=_tid(), username=str((user or {}).get("username") or ""), business=business, location=b["location"], service=b["service"],
                      path=path, target_url=(f"https://{domain}{path}" if domain else path), evidence=b["evidence"], demand=b["demand"], capacity=b["capacity"],
                      offer_fit=b["offer_fit"], internal_links=links, canonical=(f"https://{domain}{path}" if (gate and domain) else None),
                      indexability={"preview": "noindex (meta robots + X-Robots-Tag on every preview)",
                                    "production": ("index, canonical set, listed in sitemap" if gate else "blocked until the publishing gate is approved (no robots allow, no canonical, no sitemap entry)"),
                                    "gate_approved": bool(gate)},
                      measurement=_measurement(b, path), copy=c, created=time.time())
        drafts.append(d)
    dups = duplicates(drafts)
    manifest = {"id": secrets.token_hex(6), "tenant": _tid(), "username": str((user or {}).get("username") or ""), "business": business, "domain": domain,
                "gate_approved": bool(gate), "created": time.time(), "drafts": [d.to_dict() for d in drafts], "duplicates": dups,
                "status": "rejected: duplicate / doorway pages" if dups else "approval_ready",
                "production": production_policy(domain, [d.path for d in drafts], gate) if domain else {"status": "no domain given: preview only"},
                "note": "Drafts for the member's approval. Nothing is published, crawled or submitted; the measurement block is a proposal."}
    if dups: raise LocalSeoError("duplicate pages rejected: " + "; ".join(f"{a} ~ {b} ({o:.0%} shared)" for a, b, o in dups))
    if save: _save(manifest)
    return manifest

# ---------------------------------------------------------------- duplicate / doorway detection
def _shingles(text, k=5, mask=()):
    t = _norm_name(text)
    for m in mask: t = re.sub(r"\b" + re.escape(_norm_name(m)) + r"\b", " place ", t) if m else t
    w = t.split()
    return {" ".join(w[i:i + k]) for i in range(max(0, len(w) - k + 1))} if len(w) >= k else {" ".join(w)}
def shingle_overlap(a, b, k=5, mask=()):
    """Jaccard overlap of k-word shingles, with the place names in `mask` replaced by a token first (so two pages that differ only by
    the place name score as identical)."""
    sa, sb = _shingles(a, k, mask), _shingles(b, k, mask)
    return len(sa & sb) / len(sa | sb) if (sa | sb) else 0.0
def page_text(d):
    c = d.copy if isinstance(d, PageDraft) else d["copy"]
    parts = [c["h1"], c["intro"], c["why_head"], *c["why"], *c["avail"], *c["proof"]]
    return " ".join(parts)
def duplicates(drafts, threshold=DUP_THRESHOLD):
    """Pairs of drafts whose body text overlaps at or above `threshold` once the place names are masked."""
    out = []
    for i in range(len(drafts)):
        for j in range(i + 1, len(drafts)):
            a, b = drafts[i], drafts[j]
            la, lb = (a.location, a.service) if isinstance(a, PageDraft) else (a["location"], a["service"]), (b.location, b.service) if isinstance(b, PageDraft) else (b["location"], b["service"])
            o = shingle_overlap(page_text(a), page_text(b), mask=(la[0], lb[0]))
            if o >= threshold: out.append((a.path if isinstance(a, PageDraft) else a["path"], b.path if isinstance(b, PageDraft) else b["path"], round(o, 3)))
    return out

# ---------------------------------------------------------------- render
def e(s): return html.escape(str(s or ""), quote=True)

def _cta_block(c, dd):
    from . import cta_dest
    href = cta_dest.html_href(explicit=c.get("cta_url") or dd.get("cta_url") or dd.get("booking_url"))
    label = c.get("cta") or "Ask about this"
    if href and href != "#cta-form":
        return f'<p><a class="btn" href="{e(href)}">{e(label)}</a></p>'
    return cta_dest.lead_form(label, action="", heading=c.get("cta_head") or "Next step")
CSS = "body{font:16px/1.6 system-ui,sans-serif;max-width:760px;margin:0 auto;padding:24px;color:#111}h1{font-size:34px;line-height:1.1}h2{font-size:22px;margin-top:32px}.draft{background:#fff6e0;border:1px solid #f1dfb0;padding:6px 10px;border-radius:8px;font-size:13px;display:inline-block}ul{padding-left:20px}.btn{display:inline-block;padding:12px 18px;border-radius:10px;background:#111;color:#fff;text-decoration:none;font-weight:700;border:0;cursor:pointer}.cta-form{margin-top:16px;display:grid;gap:10px}.cta-form label{display:grid;gap:4px}.cta-form input{padding:10px;border:1px solid #ccc;border-radius:8px}"
def render(d, production=False):
    """Preview HTML for one draft: every string escaped; links only to the existing pages recorded on the draft; noindex unless the draft
    was planned with the publishing gate approved AND production=True (then index + canonical, which agree with production_policy)."""
    dd = d.to_dict() if isinstance(d, PageDraft) else d; c = dd["copy"]
    for l in dd["internal_links"]:
        if not re.fullmatch(r"/[A-Za-z0-9/_.-]*", l["href"]): raise LocalSeoError(f"link rejected at render: {l['href']!r} is not a site-relative path")
    live = bool(production and dd["indexability"].get("gate_approved") and dd.get("canonical"))
    robots = ('<meta name="robots" content="index,follow"><link rel="canonical" href="' + e(dd["canonical"]) + '">') if live else '<meta name="robots" content="noindex">'
    why = "".join(f"<li>{e(x)}</li>" for x in c["why"]); avail = "".join(f"<li>{e(x)}</li>" for x in c["avail"])
    proof = (f'<h2>{e(c["proof_head"])}</h2><ul>' + "".join(f"<li>{e(x)}</li>" for x in c["proof"]) + "</ul>") if c["proof"] else ""
    links = "".join(f'<li><a href="{e(l["href"])}">{e(l["text"])}</a> <small>({e(l["context"])})</small></li>' for l in dd["internal_links"])
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">{robots}'
            f'<title>{e(c["title"])}</title><style>{CSS}</style></head><body>'
            + ("" if live else f'<p class="draft">Draft for approval · not live · {e(dd["business"])}</p>')
            + f'<h1>{e(c["h1"])}</h1><p>{e(c["intro"])}</p><h2>{e(c["why_head"])}</h2><ul>{why}</ul><h2>{e(c["avail_head"])}</h2><ul>{avail}</ul>{proof}'
            f'<h2>{e(c["cta_head"])}</h2>' + _cta_block(c, dd) + (f"<h2>Related pages</h2><ul>{links}</ul>" if links else "")
            + f'<footer><small>{e(c["disclosure"]) if not live else e("Page content from the business's own stated facts.")}</small></footer></body></html>')

# ---------------------------------------------------------------- production robots / canonical / sitemap (gate-bound)
def production_policy(domain, paths, gate):
    """Without the gate: Disallow everything, no canonical, no sitemap (the preview noindex stands). With the gate: robots Allow + Sitemap
    line, one canonical per path, a sitemap of exactly those canonicals. The three always agree with each other."""
    d = str(domain or "").strip().lower()
    if not gate or not d:
        return {"status": "blocked", "reason": "publishing gate not approved: preview stays noindex; no robots allow, canonical or sitemap is proposed",
                "robots": "User-agent: *\nDisallow: /\n", "canonical": {}, "sitemap": None}
    canon = {p: f"https://{d}{p}" for p in paths}
    return {"status": "approved", "robots": f"User-agent: *\nAllow: /\nSitemap: https://{d}/sitemap.xml\n", "canonical": canon,
            "sitemap": '<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' + "".join(f"<url><loc>{e(u)}</loc></url>" for u in canon.values()) + "</urlset>"}
_NOINDEX = re.compile(r'<meta name="robots" content="noindex">')
def apply_indexability(h, canonical, gate):
    """A rendered page's robots meta made to agree with production_policy: index + canonical only behind the gate, else noindex stays."""
    if gate and canonical:
        tag = f'<meta name="robots" content="index,follow"><link rel="canonical" href="{e(canonical)}">'
        return _NOINDEX.sub(tag, h, count=1) if _NOINDEX.search(h) else h.replace("</head>", tag + "</head>", 1)
    return h if _NOINDEX.search(h) else h.replace("<head>", '<head><meta name="robots" content="noindex">', 1)

# ---------------------------------------------------------------- per-tenant storage
def root() -> Path:
    d = Path(config.DATA_DIR) / "local_seo"; d.mkdir(parents=True, exist_ok=True); return d
def _save(m):
    d = root() / re.sub(r"[^a-z0-9_-]", "_", str(m["tenant"]).lower()); d.mkdir(parents=True, exist_ok=True)
    (d / f"{m['id']}.json").write_text(json.dumps(m), encoding="utf-8")
def mine(user):
    """Manifests of the caller's own tenant (and, for a non-owner, their own username only). Other tenants are never read."""
    d = root() / re.sub(r"[^a-z0-9_-]", "_", _tid().lower()); u = (user or {}).get("username"); owner = (user or {}).get("role") == "owner"
    out = []
    for f in sorted(d.glob("*.json")) if d.is_dir() else []:
        try: m = json.loads(f.read_text(encoding="utf-8"))
        except Exception: continue
        if m.get("tenant") != _tid(): continue
        if owner or m.get("username") == u: out.append(m)
    return out
def get(mid, user):
    for m in mine(user):
        if m["id"] == mid: return m
    raise LocalSeoError("not found in your workspace")
