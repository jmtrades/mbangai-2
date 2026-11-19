"""discover(): run the research routes that are available, in order, and say plainly which ran and why others didn't.
Order: member links (B) -> Meta Ad Library API (A) -> licensed provider (C, only when budgeted) -> house library (D).
If the member's niche gives fewer than MIN_FUNNELS funnels, the search widens to analogous niches before the house library fills in."""
from . import ranking
from .providers import ProviderError, meta_api, member_links, foreplay, house

MIN_FUNNELS = 3


def _keywords(niche, offer=""):
    try:
        from .. import ad_research
        k = ad_research.keywords(niche, offer)
        if k: return k
    except Exception: pass
    return [w for w in [(niche or "").strip()[:60]] if w]


def discover(niche, offer="", ftype="", countries=("GB",), links_text="", now=None):
    used, skipped, notes, recs = [], [], [], []
    if links_text:
        r, n = member_links.records(links_text, countries)
        recs += r; notes += n
        if r: used.append("member_links")
    kws = _keywords(niche, offer)
    ok, why = meta_api.available()
    if ok:
        cov = meta_api.coverage_note(countries)
        if cov: notes.append(cov)
        try:
            recs += meta_api.search(kws, countries); used.append("meta_api")
            if len(ranking.group(recs)) < MIN_FUNNELS:
                alt = ranking.analogous(niche)
                if alt:
                    recs += meta_api.search(alt[:3], countries)
                    notes.append(f"Few funnels in your exact niche, so we also looked at close ones: {', '.join(alt[:3])}.")
        except ProviderError as e:
            skipped.append(("meta_api", str(e)))
    else:
        skipped.append(("meta_api", why))
    ok, why = foreplay.available()
    if ok:
        try: recs += foreplay.search(kws, countries); used.append("foreplay")
        except ProviderError as e: skipped.append(("foreplay", str(e)))
    else:
        skipped.append(("foreplay", why))
    ranked = ranking.rank(recs, niche, ftype, now=now)
    if len(ranked) < MIN_FUNNELS:
        recs += house.search([niche], ftype=ftype); used.append("house")
        ranked = ranking.rank(recs, niche, ftype, now=now)
        notes.append("We added a reference funnel from the MBang AI library so you have a proven structure to start from.")
    return {"niche": niche, "keywords": kws, "countries": list(countries), "providers_used": used, "providers_skipped": skipped,
            "notes": notes, "funnels": ranked, "ads_seen": len(recs)}
