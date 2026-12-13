"""Adding a client researches more than the homepage: socials, reviews, competitors, pricing and ads.
A failed search is written on the profile. It is not a silent empty row. Network is mocked."""
from operator_ai import client_memory as CM, tenancy
from tests.exec_fakes import tenant, OWNER


def _install(monkeypatch, search, fetch):
    monkeypatch.setattr(CM, "SYNC", True)
    monkeypatch.setattr(CM, "SEARCH", search)
    monkeypatch.setattr(CM, "FETCH", fetch)


def test_research_reads_the_site_socials_reviews_and_names_gaps(monkeypatch):
    calls = []
    pages = {
        "https://northside.example": {"url": "https://northside.example/", "title": "Northside Coaching",
                                      "text": "Coaching for busy clinic owners. Book a free strategy call. From £2,000."},
        "https://northside.example/pricing": {"url": "https://northside.example/pricing", "title": "Pricing",
                                              "text": "12-week programme £2,000. Book a call."},
    }
    hits = {
        '"Northside"': [
            {"title": "Northside Coaching", "url": "https://northside.example/pricing", "snippet": "Coaching for busy clinic owners."},
            {"title": "Northside on Instagram", "url": "https://instagram.com/northside", "snippet": "Clinic owners"},
        ],
        '"Northside" reviews': [
            {"title": "Northside reviews", "url": "https://www.trustpilot.com/review/northside.example", "snippet": "Rated 4.6"},
        ],
        '"Northside" competitors': [
            {"title": "Alternative to Northside", "url": "https://other-clinic.example/", "snippet": "A competitor for clinic owners"},
        ],
    }

    def search(q):
        calls.append(("search", q))
        return hits.get(q, [])

    def fetch(u):
        calls.append(("fetch", u))
        return pages.get(u.rstrip("/"))

    _install(monkeypatch, search, fetch)
    with tenancy.use(tenant()):
        CM.add(OWNER, "Northside", research=True)
        c = CM.get(OWNER, "Northside")
    assert c["research_status"] == "done"
    assert c["website"] == "https://northside.example"
    d = c["profile"]["dossier"]
    kinds = {s.get("kind") for s in c["sources"]}
    assert "page" in kinds and "social" in kinds and "review" in kinds
    assert d["pages_read"] >= 1 and d["socials"] and d["reviews"] and d["competitors"]
    assert "£2,000" in c["profile"]["offer"]["web"]["prices_seen"] or "£2000" in "".join(c["profile"]["offer"]["web"]["prices_seen"])
    assert "clinic owners" in c["profile"]["audience"]["web"]["summary"]
    assert any(k == "search" for k, _ in calls) and len([k for k, _ in calls if k == "search"]) >= 4
    assert c["profile"]["ads"]["web"]["ad_library"].startswith("https://www.facebook.com/ads/library/")
    assert "Missing" in d["note"] or "turned up something" in d["note"]


def test_a_failed_search_is_saved_as_a_gap_not_an_empty_profile(monkeypatch):
    def search(q):
        raise TimeoutError("search timed out")

    def fetch(u):
        raise AssertionError("no page fetch when search never returned a site")

    _install(monkeypatch, search, fetch)
    with tenancy.use(tenant()):
        CM.add(OWNER, "Quiet Co", research=True)
        c = CM.get(OWNER, "Quiet Co")
    assert c["research_status"] == "done"
    assert any(s.get("kind") == "search" and s.get("error") for s in c["sources"])
    assert "search" in c["profile"]["dossier"]["gaps"]
    assert "didn't answer" in c["profile"]["offer"]["web"]["summary"] or "Nothing public" in c["profile"]["offer"]["web"]["summary"]
    assert c["profile"]["research"]["read_only"] is True
