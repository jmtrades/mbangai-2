"""Rank funnels, not single ads (Appendix F5.4). Ads are grouped by landing host; a funnel that has run for a long time,
is backed by many ads, is still live, matches the member's niche and matches the funnel type ranks highest.
  score = w_days*min(days,365)/365 + w_ads*log(1+ads)/log(51) + w_active*active + w_niche*niche + w_type*type"""
import math, re
from urllib.parse import urlparse

W = {"days": 0.35, "ads": 0.25, "active": 0.15, "niche": 0.15, "type": 0.10}
TOP = 8
_SKIP = re.compile(r"(?:^|\.)(?:facebook|instagram|youtube|tiktok|linkedin|twitter|x|reddit|wikipedia|amazon|indeed|glassdoor|quora|pinterest|medium|trustpilot|fb)\.", re.I)
TYPE_WORDS = {
    "webinar": r"webinar|masterclass|live training|free training|workshop|class",
    "vsl": r"\bvideo\b|watch|case study|\bvsl\b",
    "application": r"apply|application|qualify|book a call|strategy call|consult",
    "lead_magnet": r"free guide|download|checklist|ebook|pdf|template|cheat ?sheet",
    "challenge": r"challenge|\d+[- ]day",
}
# Close niches to fall back to when the member's own niche has too few funnels.
ANALOGOUS = {
    "trading": ["forex", "crypto", "investing", "stock"], "fitness": ["weight loss", "nutrition", "personal training"],
    "coaching": ["consulting", "mentoring", "course"], "agency": ["marketing", "lead generation", "consulting"],
    "real estate": ["property", "mortgage", "investing"], "ecommerce": ["shopify", "amazon fba", "dropshipping"],
}


def host(u):
    u = (u or "").strip()
    if u.startswith("house://"): return u
    u = u.lower()
    if not u: return ""
    if "://" not in u: u = "https://" + u
    h = (urlparse(u).hostname or "").removeprefix("www.")
    return h


def analogous(niche):
    n = (niche or "").lower()
    for k, v in ANALOGOUS.items():
        if k in n or any(x in n for x in v): return [k] + [x for x in v if x not in n]
    return []


def _niche_hit(text, niche):
    words = [w for w in re.findall(r"[a-z]{4,}", (niche or "").lower())]
    return 1.0 if words and any(w in text for w in words) else 0.0


def _type_hit(text, ftype):
    pat = TYPE_WORDS.get(ftype or "")
    return 1.0 if pat and re.search(pat, text, re.I) else 0.0


def group(records):
    g = {}
    for r in records:
        h = host(r.link_url)
        if not h or _SKIP.search(h + "."): continue
        g.setdefault(h, []).append(r)
    return g


def rank(records, niche="", ftype="", now=None, top=TOP):
    out = []
    for h, rs in group(records).items():
        days = max(r.days_active(now) for r in rs)
        ads = sum(max(1, r.creatives_count) for r in rs)
        active = 1.0 if any(r.active for r in rs) else 0.0
        text = " ".join(f"{r.body} {r.headline} {r.link_url}" for r in rs).lower()
        parts = {"days": min(days, 365) / 365, "ads": min(1.0, math.log(1 + ads) / math.log(51)), "active": active,
                 "niche": _niche_hit(text, niche), "type": _type_hit(text, ftype)}
        score = round(sum(W[k] * parts[k] for k in W), 4)
        out.append({"host": h, "score": score, "days_active": days, "ads": ads, "active": bool(active), "advertisers": sorted({r.advertiser for r in rs if r.advertiser})[:3],
                    "providers": sorted({r.provider for r in rs}), "library_ids": [r.library_id for r in rs if r.library_id][:5], "parts": parts})
    out.sort(key=lambda x: (-x["score"], -x["days_active"], x["host"]))
    return out[:top]
