"""P6 step 1: funnel-engine research layer. No network: the Meta Ad Library API is mocked."""
import json, time
import pytest
from operator_ai.funnel_engine import discovery, ranking
from operator_ai.funnel_engine.records import AdRecord
from operator_ai.funnel_engine.providers import ProviderError, meta_api, member_links, house, foreplay

NOW = 1_790_000_000.0
DAY = 86400


class R:
    def __init__(self, code, body): self.status_code, self._b = code, body
    def json(self): return self._b


@pytest.fixture
def token(monkeypatch):
    monkeypatch.setenv("OPERATOR_META_AD_LIBRARY_TOKEN", "test-token")
    monkeypatch.setattr(meta_api, "SLEEP", lambda s: None)


def _ad(i, page="p1", name="Acme Coaching", cap="acmecoaching.com", body="Free webinar for business coaches", start="2026-01-01T00:00:00+0000", stop=None):
    a = {"id": str(i), "page_id": page, "page_name": name, "ad_creative_bodies": [body], "ad_creative_link_captions": [cap],
         "ad_creative_link_titles": ["Watch the free training"], "ad_delivery_start_time": start, "ad_snapshot_url": f"https://www.facebook.com/ads/archive/render_ad/?id={i}"}
    if stop: a["ad_delivery_stop_time"] = stop
    return a


# ---- Route A: Meta Ad Library API ----

def test_meta_api_unavailable_without_token(monkeypatch):
    monkeypatch.delenv("OPERATOR_META_AD_LIBRARY_TOKEN", raising=False)
    ok, why = meta_api.available()
    assert not ok and "OPERATOR_META_AD_LIBRARY_TOKEN" in why
    with pytest.raises(ProviderError) as e: meta_api.search(["coach"])
    assert e.value.kind == "setup"


def test_meta_api_search_params_paging_and_records(token, monkeypatch):
    calls = []
    pages = [R(200, {"data": [_ad(1), _ad(2, stop="2026-03-01")], "paging": {"next": "https://graph.facebook.com/v23.0/ads_archive?after=x"}}),
             R(200, {"data": [_ad(2), _ad(3, cap="other.io")]})]
    def req(method, url, params=None, timeout=None):
        calls.append((method, url, params)); return pages.pop(0)
    monkeypatch.setattr(meta_api.requests, "request", req)
    recs = meta_api.search(["business coach"], countries=["gb"])
    assert [r.library_id for r in recs] == ["1", "2", "3"]        # duplicate id 2 dropped
    m, url, p = calls[0]
    assert m == "GET" and url.endswith("/ads_archive")
    assert p["ad_type"] == "ALL" and json.loads(p["ad_reached_countries"]) == ["GB"] and p["search_terms"] == "business coach"
    assert "ad_delivery_start_time" in p["fields"] and p["access_token"] == "test-token"
    assert calls[1][2] is None                                    # next-page URL carries its own params
    r1, r2 = recs[0], recs[1]
    assert r1.active and r1.stopped is None and r1.link_url == "acmecoaching.com" and r1.advertiser == "Acme Coaching"
    assert not r2.active and r2.stopped and r2.days_active() == 59


def test_meta_api_rate_limit_backs_off_then_succeeds(token, monkeypatch):
    seq = [R(400, {"error": {"code": 613, "message": "rate"}}), R(400, {"error": {"code": 4}}), R(200, {"data": [_ad(9)]})]
    slept = []
    monkeypatch.setattr(meta_api, "SLEEP", slept.append)
    monkeypatch.setattr(meta_api.requests, "request", lambda *a, **k: seq.pop(0))
    assert [r.library_id for r in meta_api.search(["x"])] == ["9"]
    assert slept == [5, 10]


def test_meta_api_rate_limit_gives_up(token, monkeypatch):
    monkeypatch.setattr(meta_api.requests, "request", lambda *a, **k: R(400, {"error": {"code": 613}}))
    with pytest.raises(ProviderError) as e: meta_api.search(["x"])
    assert e.value.kind == "rate_limit"


def test_meta_api_bad_token_is_clear(token, monkeypatch):
    monkeypatch.setattr(meta_api.requests, "request", lambda *a, **k: R(400, {"error": {"code": 190, "message": "Invalid OAuth access token"}}))
    with pytest.raises(ProviderError) as e: meta_api.search(["x"])
    assert e.value.kind == "auth" and "renew" in str(e.value) and "test-token" not in str(e.value)


def test_meta_api_identity_not_confirmed(token, monkeypatch):
    monkeypatch.setattr(meta_api.requests, "request", lambda *a, **k: R(400, {"error": {"code": 10, "error_subcode": 2332002}}))
    with pytest.raises(ProviderError) as e: meta_api.search(["x"])
    assert e.value.kind == "setup"


def test_coverage_note_us_only():
    assert "UK and EU" in meta_api.coverage_note(["US"])
    assert meta_api.coverage_note(["GB", "US"]) == "" and meta_api.coverage_note(["de"]) == ""


# ---- Route B: member links ----

def test_member_links_parse():
    text = ("look: https://www.facebook.com/ads/library/?id=1234567890, and https://www.facebook.com/ads/library/?active_status=all&view_all_page_id=55555 "
            "plus https://acme.com/webinar?utm=1. Also https://instagram.com/acme and https://www.facebook.com/ads/library/?q=coach "
            "and again https://acme.com/webinar?utm=1")
    p = member_links.parse(text)
    assert p["ad_ids"] == ["1234567890"] and p["page_ids"] == ["55555"]
    assert p["landing_urls"] == ["https://acme.com/webinar?utm=1"]
    assert len(p["ignored"]) == 2


def test_member_links_records_without_token(monkeypatch):
    monkeypatch.delenv("OPERATOR_META_AD_LIBRARY_TOKEN", raising=False)
    recs, notes = member_links.records("https://www.facebook.com/ads/library/?view_all_page_id=77 https://lp.example.com/x")
    assert {r.provider for r in recs} == {"member_link"} and recs[0].page_id == "77" and recs[1].link_url == "https://lp.example.com/x"


def test_member_links_page_id_uses_official_api(token, monkeypatch):
    seen = []
    def req(method, url, params=None, timeout=None):
        seen.append(params); return R(200, {"data": [_ad(1, page="77")]})
    monkeypatch.setattr(meta_api.requests, "request", req)
    recs, _ = member_links.records("https://www.facebook.com/ads/library/?view_all_page_id=77")
    assert seen[0]["search_page_ids"] == "77" and recs[0].provider == "meta_api"


# ---- Ranking ----

def _rec(host, days, n=1, active=True, body="", provider="meta_api", adv="A"):
    return AdRecord(provider=provider, link_url=host, started=NOW - days * DAY, active=active, stopped=None if active else NOW, creatives_count=n, body=body, advertiser=adv)


def test_ranking_groups_by_host_and_orders():
    recs = [_rec("long.com", 300, 3, body="free webinar for coaches"), _rec("www.long.com", 200, 2),
            _rec("short.com", 10, 1, body="free webinar"), _rec("dead.com", 400, 1, active=False),
            _rec("facebook.com", 999, 50), _rec("", 999)]
    out = ranking.rank(recs, niche="business coaches", ftype="webinar", now=NOW)
    hosts = [x["host"] for x in out]
    assert "facebook.com" not in hosts and "" not in hosts
    assert hosts[0] == "long.com" and out[0]["ads"] == 5 and out[0]["days_active"] == 300
    assert out[0]["parts"]["niche"] == 1.0 and out[0]["parts"]["type"] == 1.0
    assert hosts.index("short.com") < len(hosts)


def test_ranking_top_cap():
    recs = [_rec(f"h{i}.com", i * 10) for i in range(20)]
    assert len(ranking.rank(recs, now=NOW)) == ranking.TOP == 8


def test_analogous():
    assert ranking.analogous("forex trading mentorship")[0] == "trading"
    assert ranking.analogous("underwater basket weaving") == []


# ---- Route C: licensed provider stays off ----

def test_foreplay_off_by_default(monkeypatch):
    for k in ("OPERATOR_FOREPLAY_API_KEY", "OPERATOR_FUNNEL_PAID_RESEARCH", "OPERATOR_FUNNEL_RESEARCH_BUDGET_USD"):
        monkeypatch.delenv(k, raising=False)
    assert foreplay.available()[0] is False
    monkeypatch.setenv("OPERATOR_FOREPLAY_API_KEY", "k"); monkeypatch.setenv("OPERATOR_FUNNEL_PAID_RESEARCH", "1"); monkeypatch.setenv("OPERATOR_FUNNEL_RESEARCH_BUDGET_USD", "50")
    assert foreplay.available()[0] is False                      # not wired until the owner confirms terms
    with pytest.raises(ProviderError): foreplay.search(["x"])


# ---- Route D: house library, R-001 fixture ----

def test_r001_fixture_shape():
    r = house.get("R-001")["registration"]
    assert r["sequence"] == ["hero", "learn", "host", "proof_dashboard", "proof_wall", "challenge_close", "final_cta", "disclaimer"]
    assert r["hero_parts"] == ["authority", "countdown"] and r["cta_total"] == 4
    assert r["form"]["type"] == "two_step_modal" and len(r["form"]["fields"]) == 4
    assert r["style"] == {"mode": "dark", "font": "Inter", "weight": 800, "emphasis": "chrome_gradient"}
    ty = house.get("R-001")["thank_you"]
    assert set(ty["sequence"]) >= {"steps", "countdown", "progress"} and ty["steps"] == 3


def test_house_library_stores_no_copy():
    blob = json.dumps(house.LIBRARY).lower()
    assert "mbang" not in blob and "joël" not in blob and "jeremy" not in blob


# ---- Discovery ----

def test_discover_without_token_falls_back_to_house(monkeypatch):
    monkeypatch.delenv("OPERATOR_META_AD_LIBRARY_TOKEN", raising=False)
    d = discovery.discover("business coaching", ftype="webinar", now=NOW)
    assert "house" in d["providers_used"] and "meta_api" not in d["providers_used"]
    assert dict(d["providers_skipped"])["meta_api"].startswith("The Meta Ad Library token")
    assert d["funnels"] and d["funnels"][0]["host"] == "house://R-001"


def test_discover_with_api_and_member_links(token, monkeypatch):
    def req(method, url, params=None, timeout=None):
        return R(200, {"data": [_ad(1, cap="a.com"), _ad(2, cap="b.com", page="p2"), _ad(3, cap="c.com", page="p3")]})
    monkeypatch.setattr(meta_api.requests, "request", req)
    d = discovery.discover("business coaching", ftype="webinar", countries=["GB"], links_text="https://mine.example.com/lp", now=NOW)
    assert d["providers_used"][:2] == ["member_links", "meta_api"] and "house" not in d["providers_used"]
    hosts = {f["host"] for f in d["funnels"]}
    assert {"a.com", "b.com", "c.com", "mine.example.com"} <= hosts


def test_discover_widens_to_analogous_niche(token, monkeypatch):
    seen = []
    def req(method, url, params=None, timeout=None):
        seen.append((params or {}).get("search_terms"))
        return R(200, {"data": [_ad(len(seen), cap="only.com")]})
    monkeypatch.setattr(meta_api.requests, "request", req)
    d = discovery.discover("forex trading", now=NOW)
    assert "trading" in seen or "forex" in seen[1:]
    assert any("close ones" in n for n in d["notes"])


def test_discover_api_error_is_reported_not_raised(token, monkeypatch):
    monkeypatch.setattr(meta_api.requests, "request", lambda *a, **k: R(400, {"error": {"code": 190}}))
    d = discovery.discover("coaching", now=NOW)
    assert "renew" in dict(d["providers_skipped"])["meta_api"] and "house" in d["providers_used"]


def test_us_only_search_gets_coverage_note(token, monkeypatch):
    monkeypatch.setattr(meta_api.requests, "request", lambda *a, **k: R(200, {"data": []}))
    d = discovery.discover("coaching", countries=["US"], now=NOW)
    assert any("UK and EU" in n for n in d["notes"])
