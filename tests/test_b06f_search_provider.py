"""B-06f (MASTER_LAUNCH_PROMPT_20261202): the all-agentic run's network check ("no outbound host other than api.x.ai") saw web
research try html.duckduckgo.com, lite.duckduckgo.com and www.bing.com. Decision (2 Dec 2026): research uses
  1. the built-in live web under the existing AI key (grok_web, api.x.ai), then
  2. the configured search API when its key is set (OPERATOR_SEARCH_PROVIDER=brave|serpapi: api.search.brave.com / serpapi.com).
Merged with master 46129fd5 (2 Dec 2026): the engine is decided once from settings (browse.search_provider), never by falling through
after a failure. With a search API set it is the only engine; with none, keyless DuckDuckGo / Bing runs unless OPERATOR_KEYLESS_SEARCH=0
(then search says it isn't set up). Junior: to pass the harness's "only api.x.ai" check on live, set the search API or KEYLESS=0."""
import pytest
from operator_ai import browse


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    browse._SCACHE.clear()
    monkeypatch.setattr(browse, "enabled", lambda: True)
    for n in ("OPERATOR_KEYLESS_SEARCH", "OPERATOR_SEARCH_PROVIDER", "BRAVE_SEARCH_API_KEY", "SERPAPI_API_KEY"): monkeypatch.delenv(n, raising=False)
    hit = []
    for eng in ("_ddg_html", "_ddg_lite", "_bing"):
        monkeypatch.setattr(browse, eng, lambda q, n, hx, _e=eng: hit.append(_e) or [{"title": "t", "url": "https://example.com/" + _e, "snippet": ""}])
    yield hit
    browse._SCACHE.clear()


def test_b06f_keyless_off_says_search_is_not_set_up(_clean, monkeypatch):
    monkeypatch.setenv("OPERATOR_KEYLESS_SEARCH", "0")
    with pytest.raises(browse.BrowseError) as e: browse.search("busy dads training")
    assert _clean == [], _clean                                    # DuckDuckGo / Bing never called
    assert "isn't set up" in str(e.value) and "duckduckgo" not in str(e.value).lower()


def test_b06f_configured_search_api_is_used_and_only_it(_clean, monkeypatch):
    from operator_ai import lead_search
    monkeypatch.setenv("OPERATOR_SEARCH_PROVIDER", "brave"); monkeypatch.setenv("BRAVE_SEARCH_API_KEY", "MBANG-TEST-not-a-key")
    urls = []
    monkeypatch.setattr(lead_search, "_get", lambda url, headers=None, timeout=15: urls.append(url) or {"web": {"results": [{"title": "T", "url": "https://example.com/a", "description": "d"}]}})
    out = browse.search("busy dads training")
    assert out[0]["url"] == "https://example.com/a" and _clean == []
    assert len(urls) == 1 and urls[0].startswith("https://api.search.brave.com/"), urls


def test_b06f_search_api_failure_does_not_fall_back_to_scraping(_clean, monkeypatch):
    from operator_ai import lead_search
    monkeypatch.setenv("OPERATOR_SEARCH_PROVIDER", "brave"); monkeypatch.setenv("BRAVE_SEARCH_API_KEY", "MBANG-TEST-not-a-key")
    monkeypatch.setattr(lead_search, "_get", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("429")))
    with pytest.raises(browse.BrowseError, match="didn't answer"): browse.search("busy dads training")
    assert _clean == []


def test_b06f_keyless_is_the_engine_only_when_no_search_api_is_set(_clean, monkeypatch):
    assert browse.search_provider() == "keyless"
    assert browse.search("busy dads training")[0]["url"] == "https://example.com/_ddg_html" and _clean == ["_ddg_html"]


def test_b06f_setting_is_documented():
    from pathlib import Path
    doc = (Path(__file__).resolve().parents[1] / "docs" / "ENV_VARS.md").read_text(encoding="utf-8")
    assert "OPERATOR_KEYLESS_SEARCH" in doc
