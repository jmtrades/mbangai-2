"""Route B: links the member pastes. Accepted:
  facebook.com/ads/library/?id=<ad id>                 -> one ad (resolved through the official API when the token is set)
  facebook.com/ads/library/?view_all_page_id=<page id> -> all of that page's ads (official API)
  any other http(s) URL                                -> a landing page the member saw (captured later, never the Ad Library page itself)
We never open facebook.com/ads/library pages ourselves; only the ids are read out of the link."""
from ... import plurals as _pl
import re
from urllib.parse import urlparse, parse_qs
from ..records import AdRecord
from . import ProviderError

_URL = re.compile(r"https?://[^\s<>\"')]+", re.I)


def parse(text):
    """-> {"ad_ids": [...], "page_ids": [...], "landing_urls": [...], "ignored": [...]}"""
    out = {"ad_ids": [], "page_ids": [], "landing_urls": [], "ignored": []}
    for raw in _URL.findall(text or "")[:40]:
        u = raw.rstrip(".,;")
        p = urlparse(u)
        host = (p.hostname or "").lower()
        q = parse_qs(p.query)
        if (host.endswith("facebook.com") or host in ("fb.com", "www.fb.com", "meta.com", "www.meta.com")) and p.path.startswith("/ads/library"):
            if (q.get("id") or [""])[0].isdigit(): out["ad_ids"].append(q["id"][0])
            elif (q.get("view_all_page_id") or [""])[0].isdigit(): out["page_ids"].append(q["view_all_page_id"][0])
            else: out["ignored"].append(u)
        elif host and p.scheme in ("http", "https") and not re.search(r"(?:^|\.)(?:facebook|instagram|fb)\.(?:com|me)$", host):
            out["landing_urls"].append(u)
        else:
            out["ignored"].append(u)
    for k in ("ad_ids", "page_ids", "landing_urls"):
        out[k] = list(dict.fromkeys(out[k]))
    return out


def records(text, countries=("GB",)):
    """Turn pasted links into AdRecords. Page ids go through the official API when its token is set; otherwise
    they are kept as bare records so the member still sees them listed."""
    from . import meta_api
    p = parse(text)
    recs, notes = [], []
    for pid in p["page_ids"]:
        if meta_api.available()[0]:
            try: recs.extend(meta_api.ads_for_page(pid, countries)); continue
            except ProviderError as e: notes.append(str(e))
        recs.append(AdRecord(provider="member_link", page_id=pid, active=True))
    for aid in p["ad_ids"]:
        recs.append(AdRecord(provider="member_link", library_id=aid, active=True))
    for u in p["landing_urls"]:
        recs.append(AdRecord(provider="member_link", link_url=u, active=True))
    if p["ignored"]: notes.append(f"{_pl.n(len(p['ignored']), 'link')} {_pl.verb(len(p['ignored']), "wasn't an ad or landing-page link and was", "weren't ad or landing-page links and were")} skipped.")
    return recs, notes
