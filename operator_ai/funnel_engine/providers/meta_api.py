"""Route A: Meta Ad Library API (graph.facebook.com/<ver>/ads_archive) with the platform token OPERATOR_META_AD_LIBRARY_TOKEN.
Coverage, stated to the member: ads of any type delivered to the UK or the EU in the past year, plus political/issue ads worldwide.
US-only commercial ads are NOT in the API, so a US-only search can come back thin, and we say why instead of scraping.
Rate limit (error 613 / code 4 / 17) -> back off and retry; bad or expired token (190) -> a clear owner message."""
import json, os, time
import requests
from ..records import AdRecord
from . import ProviderError

# 15 Nov 2026: Graph v26.0 is Meta's latest (released 29 Jul 2026; v23.0 expires 8 Oct 2027). Same switch and default as meta_graph.VERSION,
# so the Ad Library client and the Marketing API client always call the same version.
VERSION = os.environ.get("OPERATOR_META_GRAPH_VERSION", "v26.0")
FIELDS = ("id,page_id,page_name,ad_creative_bodies,ad_creative_link_captions,ad_creative_link_titles,ad_creative_link_descriptions,"
          "ad_delivery_start_time,ad_delivery_stop_time,ad_snapshot_url")
EU_UK = {"GB", "AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR", "DE", "GR", "HU", "IE", "IT", "LV", "LT", "LU", "MT", "NL", "PL", "PT", "RO",
         "SK", "SI", "ES", "SE"}
SLEEP = time.sleep
MAX_PAGES = 4


def _env(n):
    from ... import oauth_connect
    return oauth_connect.env(n)


def token(): return _env("OPERATOR_META_AD_LIBRARY_TOKEN")


def available():
    return (True, "") if token() else (False, "The Meta Ad Library token isn't set (OPERATOR_META_AD_LIBRARY_TOKEN).")


def coverage_note(countries):
    c = {x.upper() for x in countries or []}
    if c and not (c & EU_UK):
        return ("Meta's Ad Library API only covers ads shown in the UK and EU (plus political ads). US-only commercial ads aren't in it, "
                "so results for these countries may be thin. Paste links to ads you've seen, or we'll widen to the UK.")
    return ""


def _ts(s):
    if not s: return None
    from datetime import datetime, timezone
    for fmt in ("%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%d"):
        try:
            d = datetime.strptime(s if "T" in s else s[:10], fmt)
            return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).timestamp()
        except ValueError: continue
    return None


def _record(a, countries):
    first = lambda k: ((a.get(k) or [""])[0] or "")
    stop = _ts(a.get("ad_delivery_stop_time"))
    return AdRecord(provider="meta_api", library_id=str(a.get("id") or ""), page_id=str(a.get("page_id") or ""), advertiser=a.get("page_name") or "",
                    body=first("ad_creative_bodies")[:2000], link_url=first("ad_creative_link_captions").lower()[:300], headline=first("ad_creative_link_titles")[:300],
                    started=_ts(a.get("ad_delivery_start_time")), stopped=stop, active=stop is None, countries=list(countries),
                    creatives_count=max(1, len(a.get("ad_creative_bodies") or [])), snapshot_url=a.get("ad_snapshot_url") or "")


def _get(url, params):
    for i in range(4):
        r = requests.request("GET", url, params=params, timeout=30)
        try: j = r.json()
        except ValueError: j = {}
        err = (j or {}).get("error") or {}
        if r.status_code < 400 and not err: return j
        code = err.get("code")
        if code == 190: raise ProviderError("The Meta Ad Library token was rejected or has expired. The owner needs to renew OPERATOR_META_AD_LIBRARY_TOKEN.", "auth")
        if code in (4, 17, 613) or r.status_code == 429:
            SLEEP(min(60, 5 * 2 ** i)); continue
        if code == 10 or err.get("error_subcode") == 2332002:
            raise ProviderError("Meta hasn't confirmed access to the Ad Library API for this app (identity confirmation needed).", "setup")
        raise ProviderError(f"Meta Ad Library refused the search ({str(err.get('message') or r.status_code)[:140]}).")
    raise ProviderError("Meta Ad Library is rate-limiting us; try again in a few minutes.", "rate_limit")


def search(keywords, countries=("GB",), since_days=365, limit=50):
    if not token(): raise ProviderError(available()[1], "setup")
    countries = [c.upper() for c in (countries or ["GB"])][:10]
    out, seen = [], set()
    since = time.strftime("%Y-%m-%d", time.gmtime(time.time() - since_days * 86400))
    for kw in [k for k in keywords if k][:4]:
        params = {"access_token": token(), "search_terms": kw[:100], "ad_reached_countries": json.dumps(countries), "ad_type": "ALL",
                  "ad_active_status": "ALL", "ad_delivery_date_min": since, "fields": FIELDS, "limit": limit}
        url = f"https://graph.facebook.com/{VERSION}/ads_archive"
        for _ in range(MAX_PAGES):
            j = _get(url, params)
            for a in j.get("data") or []:
                if a.get("id") in seen: continue
                seen.add(a.get("id")); out.append(_record(a, countries))
            nxt = (j.get("paging") or {}).get("next")
            if not nxt: break
            url, params = nxt, None
    return out


def ads_for_page(page_id, countries=("GB",)):
    if not token(): raise ProviderError(available()[1], "setup")
    params = {"access_token": token(), "search_page_ids": str(page_id), "ad_reached_countries": json.dumps([c.upper() for c in countries]), "ad_type": "ALL",
              "ad_active_status": "ALL", "fields": FIELDS, "limit": 50}
    return [_record(a, countries) for a in (_get(f"https://graph.facebook.com/{VERSION}/ads_archive", params).get("data") or [])]
