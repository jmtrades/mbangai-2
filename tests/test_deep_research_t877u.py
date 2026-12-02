"""deep-research (t877u-t880u): built-in live web, multi-hop reading, PDFs, public profiles, the deep research brief and chat routing.
All offline: every network call is a fake."""
import json
import uuid

import pytest

from operator_ai import browser_service as bs
from operator_ai import grok_web, public_profiles as pp, deep_research as DR, agent_deep_research as ADR, research


# ---------------------------------------------------------------- live web (provider's own web_search + x_search)
RESP = {"output": [{"type": "web_search_call", "status": "completed"}, {"type": "web_search_call", "status": "completed"},
                   {"type": "message", "content": [{"type": "output_text", "text": "Acme sells a £997 programme [[1]](https://acme.com/pricing). "
                    "Reviews are mixed [[2]](https://trustpilot.com/review/acme.com) [[1]](https://acme.com/pricing).",
                    "annotations": [{"type": "url_citation", "url": "https://acme.com/pricing", "title": "Acme pricing"}]}]}],
        "citations": ["https://acme.com/pricing", "https://trustpilot.com/review/acme.com", "https://x.com/acme/status/1"],
        "usage": {"input_tokens": 12000, "output_tokens": 400, "server_side_tool_usage_details": {"web_search_calls": 2, "x_posts_fetched": 3}}}


def test_parse_turns_inline_links_into_numbered_sources():
    p = grok_web.parse(RESP)
    assert "[1]" in p["text"] and "[2]" in p["text"] and "](http" not in p["text"]
    assert [s["url"] for s in p["sources"]] == ["https://acme.com/pricing", "https://trustpilot.com/review/acme.com", "https://x.com/acme/status/1"]
    assert p["sources"][0]["title"] == "Acme pricing"
    assert p["counts"]["web_search"] == 2 and p["counts"]["x_posts"] == 3
    assert grok_web.tool_fee_usd(p["counts"]) == pytest.approx(2 * 0.005 + 3 * 0.005)


class _R:
    def __init__(self, status, j): self.status_code, self._j, self.text = status, j, json.dumps(j)
    def json(self): return self._j


def _ledger(monkeypatch):
    from operator_ai import ai_ledger
    rec = {}
    monkeypatch.setattr(ai_ledger, "reserve", lambda *a, **k: rec.setdefault("hold", k.get("hold_usd")) and "rid1")
    monkeypatch.setattr(ai_ledger, "commit", lambda rid, cost, usage=None: rec.update(commit=(rid, cost, usage)))
    monkeypatch.setattr(ai_ledger, "failed", lambda rid, *a, **k: rec.update(failed=(rid, a)))
    monkeypatch.setattr(ai_ledger, "cost_from_usage", lambda m, u: 0.01)
    return rec


def test_ask_sends_both_tools_and_commits_tokens_plus_tool_fees(monkeypatch):
    rec, sent = _ledger(monkeypatch), {}
    def post(url, body, headers, timeout):
        sent.update(url=url, body=body); return _R(200, RESP)
    r = grok_web.ask("latest on Acme", post=post)
    assert sent["url"].endswith("/responses")
    assert [t["type"] for t in sent["body"]["tools"]] == ["web_search", "x_search"]
    assert "Today is" in sent["body"]["input"][0]["content"] and "never log in" in sent["body"]["input"][0]["content"]
    assert rec["hold"] == grok_web.HOLD_USD
    assert rec["commit"][1] == pytest.approx(0.01 + 0.025) and rec["commit"][2]["web_search_calls"] == 2
    assert r["mode"] == "live_web" and len(r["sources"]) == 3


def test_ask_failure_releases_through_the_ledger_and_raises(monkeypatch):
    rec = _ledger(monkeypatch)
    with pytest.raises(grok_web.WebAskError):
        grok_web.ask("x", post=lambda *a: _R(429, {"error": "slow down"}))
    assert rec["failed"][0] == "rid1"


def test_live_web_is_off_when_ai_is_off_or_switched_off(monkeypatch):
    assert grok_web.enabled() is False   # the suite runs with OPERATOR_DISABLE_LLM=1
    monkeypatch.setenv("OPERATOR_GROK_WEB", "0")
    assert grok_web.enabled() is False
    assert "OPERATOR_GROK_WEB" in grok_web.status()["switch"]


# ---------------------------------------------------------------- search provider order, multi-hop, PDFs
def test_search_uses_the_configured_api_first_then_keyless(monkeypatch):
    from operator_ai import lead_search, browse
    monkeypatch.setattr(bs, "SEARCH_GAP_S", 0)
    monkeypatch.setattr(lead_search, "connected", lambda: True)
    monkeypatch.setattr(lead_search, "provider", lambda: ("brave", "BRAVE_SEARCH_API_KEY"))
    monkeypatch.setattr(lead_search, "search", lambda q, n: [{"title": "api", "url": "https://a.example/", "snippet": ""}])
    # B-06f: the API step now lives in browse.search (one place); the keyless engines run only with OPERATOR_KEYLESS_SEARCH=1
    monkeypatch.setattr(browse, "enabled", lambda: True); browse._SCACHE.clear()
    monkeypatch.setattr(browse, "_ddg_html", lambda q, n, hx: [{"title": "ddg", "url": "https://d.example/", "snippet": ""}])
    assert bs.search("anything")[0]["title"] == "api"
    monkeypatch.setattr(lead_search, "connected", lambda: False)
    monkeypatch.delenv("OPERATOR_KEYLESS_SEARCH", raising=False)
    with pytest.raises(bs.BrowseError): bs.search("anything else")          # no API, no opt-in: no scraping
    monkeypatch.setenv("OPERATOR_KEYLESS_SEARCH", "1")
    assert bs.search("anything else again")[0]["title"] == "ddg"
    browse._SCACHE.clear()


def test_research_follows_links_on_the_pages_it_read(monkeypatch):
    pages = {"https://one.example/": {"title": "Pricing guide", "text": "intro " * 120, "final_url": "https://one.example/",
                                      "links": [["coaching pricing plans compared", "https://two.example/plans"], ["About us", "https://one.example/about"]]},
             "https://two.example/plans": {"title": "Plans", "text": "coaching pricing plans " * 60, "final_url": "https://two.example/plans", "links": []}}
    monkeypatch.setattr(research, "_plain", lambda u, tenant: pages[u])
    r = research.run("coaching pricing plans", max_sources=1, per_query=3, shots=False,
                     search=lambda q, n: [{"title": "one", "url": "https://one.example/", "snippet": ""}], hops=1)
    assert [s["url"] for s in r["sources"]] == ["https://one.example/", "https://two.example/plans"]
    assert all("links" not in s for s in r["sources"])


MINI_PDF = (b"%PDF-1.1\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
            b"3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 300 100]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>endobj\n"
            b"4 0 obj<</Length 44>>stream\nBT /F1 12 Tf 10 50 Td (Price list 997) Tj ET\nendstream endobj\n"
            b"5 0 obj<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF")


def test_fetch_reads_a_public_pdf_as_text(monkeypatch):
    monkeypatch.setattr(bs, "_charge", lambda *a: None)
    monkeypatch.setattr(bs, "_meter", lambda *a, **k: None)
    monkeypatch.setattr(bs, "_get", lambda url, **k: {"url": url, "final_url": url, "status": 200, "text": "", "raw": MINI_PDF, "hops": 0})
    p = bs.fetch("https://acmecoach.co.uk/prices.pdf")
    assert p["pdf"] is True and "Price list 997" in p["text"]


# ---------------------------------------------------------------- public profiles
TIKTOK = '<html><title>TikTok</title><script>{"followerCount":9500000,"followingCount":10,"heartCount":51600000,"videoCount":1133,"signature":"Just do it"}</script></html>'
YT = '<html><head><meta property="og:title" content="Acme"><meta property="og:description" content="Coaching videos"></head><body>"externalId":"UCabcdefghijklmnopqrstuv" 3.01 million subscribers</body></html>'
FEED = '<feed><entry><title>How we got 100 calls</title><link rel="alternate" href="https://youtube.com/watch?v=1"/><published>2026-11-30</published><media:statistics views="5400"/></entry></feed>'


def test_tiktok_and_youtube_public_counts_and_recent_videos():
    t = pp.read_profile("https://www.tiktok.com/@acme", fetch_raw=lambda u: {"text": TIKTOK, "final_url": u}, search=lambda q, n: [])
    labels = {f["label"]: f["value"] for f in t["facts"]}
    assert t["seen"] == "page" and labels["Followers"] == 9500000 and labels["Videos"] == 1133
    y = pp.read_profile("https://www.youtube.com/@acme", fetch_raw=lambda u: {"text": FEED if "feeds" in u else YT, "final_url": u}, search=lambda q, n: [])
    assert {f["label"]: f["value"] for f in y["facts"]}["Subscribers"] == 3010000
    assert y["posts"][0]["caption"] == "How we got 100 calls" and y["posts"][0]["views"] == 5400


def test_instagram_wall_degrades_honestly_to_snippets(monkeypatch):
    from operator_ai import connections
    monkeypatch.setattr(connections, "get", lambda *a, **k: {})
    wall = '<html><title>Instagram</title><body>Log in to see photos. Profile isn\'t available</body></html>'
    snip = [{"title": "Acme (@acme) • Instagram", "url": "https://www.instagram.com/acme/", "snippet": "12.5K Followers, 300 Following, 410 Posts - See Instagram photos"}]
    r = pp.read_profile("@acme", fetch_raw=lambda u: {"text": wall, "final_url": u}, search=lambda q, n: snip)
    vals = {f["label"]: f["value"] for f in r["facts"]}
    assert r["seen"] == "snippets" and vals["Followers"] == 12500 and vals["Posts"] == 410
    assert any("Couldn't see the instagram page" in x for x in r["limits"]) and any("Couldn't see posts" in x for x in r["limits"])
    assert any("Connect Instagram" in x for x in r["limits"])


def test_instagram_business_discovery_through_the_members_connection(monkeypatch):
    from operator_ai import connections
    monkeypatch.setattr(connections, "get", lambda *a, **k: {"ig_user_id": "1784", "page_access_token": "tok"})
    asked = {}
    def g(url, params):
        asked.update(url=url, params=params)
        return {"business_discovery": {"username": "acme", "name": "Acme", "biography": "We coach coaches", "followers_count": 1000, "follows_count": 5, "media_count": 40,
                                       "media": {"data": [{"caption": "Reel 1", "like_count": 40, "comments_count": 10, "media_type": "VIDEO", "permalink": "https://instagram.com/p/1"}]}}}
    r = pp.read_profile("@acme", graph_get=g, fetch_raw=lambda u: pytest.fail("no page fetch when the API answered"))
    vals = {f["label"]: f["value"] for f in r["facts"]}
    assert r["seen"] == "api" and vals["Followers"] == 1000 and vals["Avg engagement % (last posts)"] == 5.0
    assert "business_discovery.username(acme)" in asked["params"]["fields"] and "tok" not in json.dumps(r)


def test_x_linkedin_facebook_are_never_fetched():
    for u in ("https://x.com/acme", "https://www.linkedin.com/company/acme", "https://www.facebook.com/acme"):
        r = pp.read_profile(u, fetch_raw=lambda _u: pytest.fail("robots.txt says no"), search=lambda q, n, u=u: [{"title": "Acme", "url": u, "snippet": "5,000 followers"}])
        assert r["seen"] == "snippets" and any("robots.txt" in x for x in r["limits"])


def test_find_socials_on_a_site():
    links = [["Insta", "https://instagram.com/acme"], ["share", "https://facebook.com/sharer/sharer.php?u=x"], ["YT", "https://www.youtube.com/@acmeyt"], ["TT", "https://www.tiktok.com/@acme"]]
    s = pp.find_socials(links)
    assert set(s) == {"instagram", "youtube", "tiktok"}


# ---------------------------------------------------------------- the deep research run (fakes for every source)
SITE = ('<html><head><title>Acme Coaching</title><meta name="description" content="We help coaches get booked calls"></head><body>'
        '<a href="https://acmecoach.co.uk/pricing">Pricing</a><a href="https://acmecoach.co.uk/free-guide">Free guide</a><a href="https://instagram.com/acmecoach">IG</a>'
        '<form><input type="email"></form><script src="https://js.stripe.com/v3"></script><script src="https://assets.kajabi-cdn.com/x.js"></script>'
        '<script>fbq("init")</script></body></html>')


def test_deep_research_run_offline_builds_a_cited_fact_brief(monkeypatch):
    from operator_ai import connections
    monkeypatch.setattr(connections, "get", lambda *a, **k: {})
    def fetch_raw(u):
        if u.startswith("https://acmecoach.co.uk"): return {"text": SITE, "final_url": "https://acmecoach.co.uk/"}
        if "itunes" in u: return {"text": json.dumps({"results": [{"collectionName": "Acme Coaching Show", "artistName": "Acme", "trackCount": 42, "collectionViewUrl": "https://podcasts.apple.com/acme"}]})}
        if "rdap" in u: return {"text": json.dumps({"events": [{"eventAction": "registration", "eventDate": "2019-04-01T00:00:00Z"}]}), "final_url": u}
        if "instagram" in u: return {"text": "<title>Instagram</title>Log in to see", "final_url": u}
        raise bs.BrowseError("nope")
    fetched = []
    def fetch(u):
        fetched.append(u); return {"title": "Pricing" if "pricing" in u else "Free guide", "final_url": u, "text": "Coaching programme £997 or £97/month. Download the free guide."}
    searched = []
    def search(q, n):
        searched.append(q); return [{"title": f"r {q[:20]}", "url": f"https://s.example/{len(searched)}", "snippet": "4.2 stars on Trustpilot"}]
    steps = []
    r = DR.run("research acmecoach.co.uk before my call", step=lambda l, d="": steps.append(l), search=search, fetch=fetch, fetch_raw=fetch_raw,
               kb=lambda who, f: [{"ref": "S1", "title": "Offer diagnosis", "kind": "lesson", "file": "x", "lines": "1-2", "quality": "good", "quote": "q"}])
    w = r["facts"]["website"]
    assert {"Stripe", "Kajabi", "Meta Pixel"} <= set(w["tech"]) and w["email_capture"] == 1
    assert set(fetched) == {"https://acmecoach.co.uk/pricing", "https://acmecoach.co.uk/free-guide"}
    assert any(p["prices"] and "£997" in p["prices"] for p in r["facts"]["pages"])
    assert r["facts"]["domain"]["registered"] == "2019-04-01" and r["facts"]["podcasts"]
    assert "facebook.com/ads/library" in r["facts"]["ad_library_link"]
    assert any(p["platform"] == "instagram" for p in r["profiles"])
    assert any("site:reddit.com" in q for q in searched) and any("competitors" in q for q in searched) and len(searched) <= DR.MAX_SEARCHES
    assert r["mode"] == "facts" and "[1]" in r["brief"] and "S1" in r["brief"]
    assert "Reading their website" in steps and "Writing the brief through the course lens" in steps


def test_deep_research_merges_the_live_web_sources(monkeypatch):
    from operator_ai import connections
    monkeypatch.setattr(connections, "get", lambda *a, **k: {})
    live = lambda q: {"text": "They run 14 active ads [1].", "sources": [{"n": 1, "title": "Ad library", "url": "https://facebook.com/ads/library/?id=1"}]}
    got = {}
    def synth(target, sources, facts, profiles, live_text, lessons, limits):
        got.update(live_text=live_text, urls=[s["url"] for s in sources]); return "brief", "llm"
    r = DR.run("research @acmecoach", search=lambda q, n: [], fetch_raw=lambda u: (_ for _ in ()).throw(bs.BrowseError("x")), live=live, kb=lambda *a: [], synth=synth)
    n = got["urls"].index("https://facebook.com/ads/library/?id=1") + 1
    assert f"[{n}]" in got["live_text"] and r["counts"]["live"] is True


def test_parse_target():
    t = DR.parse_target("deep dive on @fitwithsam and https://fitwithsam.co.uk before my call")
    assert t["domain"] == "fitwithsam.co.uk" and t["handles"][0][1] == "fitwithsam"
    assert DR.parse_target("research the client Glow Dental before my call")["name"].lower() == "glow dental"


def test_deep_research_has_a_price_shown_up_front():
    from operator_ai import price_book, usage
    assert "deep_research" in usage.ACTIONS and price_book.DEFAULT_BOOK["actions"]["deep_research"]["credits"] > 0
    assert "deep_research" not in price_book.floor_check(book=price_book.DEFAULT_BOOK)["below"]


# ---------------------------------------------------------------- routing: the web is built in
@pytest.mark.parametrize("t,deep,web", [
    ("research @fitwithsam before my call", True, True), ("Deep dive on acmecoaching.co.uk", True, True),
    ("research the client Glow Dental before my call", True, False), ("what's the latest news on Meta ads policy?", False, True),
    ("who is Alex Hormozi?", False, True), ("search the web for the best CRM for coaches", False, True), ("compare Kajabi vs Skool", False, True),
    ("what is the weather in London today", False, True), ("write my webinar script", False, False), ("how do I handle the price objection?", False, False),
    ("what is my plan this month", False, False), ("make my offer better", False, False), ("hi", False, False)])
def test_routing_heuristics(t, deep, web):
    assert ADR.wants_deep(t) is deep and ADR.needs_web(t) is web


@pytest.fixture
def member():
    from tests.test_parity_v3 import client
    client("owner")
    return {"username": f"dr.{uuid.uuid4().hex[:6]}@example.invalid", "role": "owner"}


def test_chat_plan_routes_to_web_and_deep_research_on_its_own(member):
    from operator_ai import agent
    p, _ = agent.plan("research @fitwithsam before my call", None, member)
    assert p["calls"][0]["tool"] == "deep_research"
    p, _ = agent.plan("what's the latest news on Meta's ad policy?", None, member)
    assert p["calls"][0]["tool"] == "research"
    assert "deep_research" in agent.TOOLS and agent.TOOLS["research"].__module__ == "operator_ai.agent_web"


class _Turn:
    def __init__(self, text): self.user_text, self.events, self.said, self.q = text, [], [], None
    def step(self, sid, **k): self.events.append(("step", k))
    def emit(self, ev, save=True): self.events.append(("emit", ev))
    def say(self, t): self.said.append(t)
    def question(self, t, s): self.q = (t, s)


def test_deep_research_asks_first_with_the_cost_then_runs_on_yes(monkeypatch, member):
    from operator_ai import agent
    tr = _Turn("research acmecoach.co.uk before my call")
    out = ADR.t_deep_research(tr, "s1", {"target": tr.user_text}, member)
    assert out["needs"] == "confirm" and "credits" in tr.q[0] and "no logins" in tr.q[0].lower()
    offer = [e for k, e in tr.events if k == "emit" and e.get("t") == "offer_build"][0]
    assert offer["calls"][0] == {"tool": "deep_research", "target": tr.user_text, "confirmed": True}
    fake = {"target": DR.parse_target(tr.user_text), "brief": "## Snapshot\n- Acme [1]", "mode": "llm", "sources": [{"n": 1, "title": "Acme", "url": "https://acmecoach.co.uk/", "snippet": "", "kind": "site"}],
            "facts": {"ad_library_link": "https://www.facebook.com/ads/library/?q=acme"}, "profiles": [], "lessons": [], "limits": [], "secs": 3.0, "counts": {"sources": 1, "live": False}}
    monkeypatch.setattr(DR, "run", lambda *a, **k: fake)
    tr2 = _Turn("yes")
    out2 = ADR.t_deep_research(tr2, "s2", offer["calls"][0], member)
    assert out2["final"] and "Sources:" in tr2.said[0] and "ads/library" in tr2.said[0]
    assert agent.GO_BUILD.match("Yes, start the research")


def test_snippets_keep_only_hits_on_that_platform():
    hits = [{"title": "Acme", "url": "https://acme.com/", "snippet": ""}, {"title": "Acme IG", "url": "https://www.instagram.com/acme/", "snippet": "1K followers"},
            {"title": "Old tweet", "url": "https://twitter.com/acme", "snippet": ""}]
    assert [h["url"] for h in pp.snippets("instagram", "acme", search=lambda q, n: hits)] == ["https://www.instagram.com/acme/"]
    assert [h["url"] for h in pp.snippets("x", "acme", search=lambda q, n: hits)] == ["https://twitter.com/acme"]


@pytest.mark.parametrize("q", ["Send an email to sam@example.com about the workshop", "Publish my funnel to netlify", "Draft a reply to jo@acme.co.uk", "email sam@example.com the invoice"])
def test_tasks_with_emails_or_action_verbs_are_not_web_lookups(q):
    assert not ADR.needs_web(q) and not ADR.wants_deep(q)


def test_tech_stack_needs_real_asset_not_a_mention_in_copy():
    import re as _re
    seen = lambda h: [n for n, rx in DR.TECH if _re.search(rx, h, _re.I)]
    assert seen("We integrate with Shopify, Mailchimp, HubSpot, Webflow and Kajabi") == []
    assert {"Shopify", "HubSpot"} <= set(seen('<script src="https://cdn.shopify.com/x.js"></script><script src="//js.hs-scripts.com/1.js"></script>'))
