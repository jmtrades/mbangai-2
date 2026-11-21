"""w5 (D) prospects from public pages: parsing, scoring, PII stripping, honest labels, CRM save, opener queued (never sent)."""
import json, re, pytest
from operator_ai import prospect_finder as pf, db

USER = {"username": "owner", "role": "owner", "display": "Owner"}
ICP = {"niche": "fitness coach for busy dads", "min_followers": 1000, "max_followers": 200000}
HITS = {
    "instagram": [{"title": "Sam | Online Coach To Busy Dads (@dadcoach_sam) • Instagram", "url": "https://www.instagram.com/dadcoach_sam/",
                   "snippet": "12K Followers. Fitness coach for busy dads. Apply: stan.store/sam. Email sam@example.com or call +44 7700 900123"},
                  {"title": "post", "url": "https://www.instagram.com/p/AbC123/", "snippet": "a post"},
                  {"title": "Reels", "url": "https://www.instagram.com/reels/", "snippet": ""},
                  {"title": "Yoga Gal (@yoga.gal)", "url": "https://www.instagram.com/yoga.gal/", "snippet": "900K followers yoga for everyone"}],
    "website": [{"title": "Dads Camp | Fitness coaching for busy dads", "url": "https://joindadscamp.example/plans?x=1", "snippet": "Fitness coaching for busy dads. Book a call."},
                {"title": "Wiki", "url": "https://en.wikipedia.org/wiki/Fitness", "snippet": ""}],
}

@pytest.fixture(autouse=True, scope="module")
def _db(): db.init()

def fake_search(q, n): return HITS["instagram" if "instagram" in q else "website"]

def test_profile_parsing():
    assert pf.profile_of("https://www.instagram.com/dadcoach_sam/?hl=en", "instagram")[1] == "dadcoach_sam"
    assert pf.profile_of("https://www.instagram.com/p/AbC/", "instagram") is None
    assert pf.profile_of("https://www.tiktok.com/@coach.k", "tiktok")[1] == "coach.k"
    assert pf.profile_of("https://www.youtube.com/@FitDad", "youtube")[1] == "FitDad"
    assert pf.profile_of("https://x.com/home", "x") is None
    assert pf.profile_of("https://en.wikipedia.org/wiki/X", "website") is None
    assert pf.profile_of("https://coach.example/a/b", "website") == ("website", "coach.example", "https://coach.example/")

def test_counts():
    assert pf.parse_count("12K Followers") == 12000 and pf.parse_count("1.2M followers") == 1200000 and pf.parse_count("3,400 subscribers") == 3400

def test_find_ranks_cleans_and_labels():
    rows = pf.find(ICP, ["instagram", "website"], limit=5, enrich_pages=False, search=fake_search)
    urls = [r["url"] for r in rows]
    assert "https://www.instagram.com/dadcoach_sam/" in urls and "https://joindadscamp.example/" in urls
    assert not any("/p/" in u or "reels" in u or "wikipedia" in u for u in urls)
    top = rows[0]; assert top["handle"] == "dadcoach_sam" and top["fit"] >= 60 and "matches niche" in top["reasons"]
    yoga = next(r for r in rows if r["handle"] == "yoga.gal"); assert yoga["fit"] < top["fit"] and "outside range" in yoga["reasons"]
    blob = json.dumps(rows)
    assert "sam@example.com" not in blob and "7700 900123" not in blob and all(r["label"].startswith("REAL public") for r in rows)
    assert "snippet only" in top["reasons"]   # honest: page not read

def test_opener_public_facts_no_figures():
    r = {"platform": "instagram", "handle": "dadcoach_sam", "name": "Sam", "snippet": "Fitness coach for busy dads", "niche": "x"}
    body = pf.draft_opener(r)
    assert body.startswith("Let me help Sam grow through")
    from operator_ai.guardrails import check_item
    assert not check_item({"prospect_facing": True, "opener": True}, "[DRAFT] Opener", body)["blocked"]
    body = pf.draft_opener(r, pitch="I help coaches get $50k months and 300% more leads, 40 clients")
    assert "Sam" in body and "busy dads" in body and "[your name]" not in body and "?" not in body   # fix-all P0-5: no merge field, no question
    assert not re.search(r"\$|\d+\s?%|\b40 clients", body)
    assert not re.search(r"m-?bang|haynes|fladlien|devin", body, re.I)

def test_save_crm_and_queue_never_sent():
    rows = pf.find(ICP, ["instagram"], limit=2, enrich_pages=False, search=fake_search)
    out = pf.save(rows, USER, run="t-pf")
    assert all(o["queue_id"] for o in out) and all((o["crm"] or {}).get("mode") == "mock" for o in out)
    for o in out:
        q = db.q("SELECT * FROM queue WHERE id=?", (o["queue_id"],), one=True)
        assert q["status"] in ("pending", "blocked_guardrail") and q["demo"] == 0 and "not sent" in q["channel"] and q["subject"].startswith("[DRAFT]")
        assert json.loads(q["meta"])["label"].startswith("REAL public")
    assert db.q("SELECT status FROM queue WHERE id=?", (out[0]["queue_id"],), one=True)["status"] == "pending"
    assert not db.q("SELECT 1 FROM queue WHERE run_id='t-pf' AND status IN ('sent','approved')")
    saved = pf.recent(); assert any(s["handle"] == "dadcoach_sam" and s["label"].startswith("REAL") for s in saved)
    pf.save(rows, USER, run="t-pf2", queue=False)   # idempotent on url
    assert len([s for s in pf.recent(50) if s["handle"] == "dadcoach_sam"]) == 1

def test_enrich_reads_public_fields(monkeypatch):
    from operator_ai import browser_service as bs
    htm = """<html><head><title>Dad Strong (@dadstrong) • Instagram photos and videos</title>
    <meta property="og:title" content="Dad Strong (@dadstrong) • Instagram photos and videos">
    <meta property="og:description" content="12.5K Followers, 310 Following, 820 Posts - Fitness for busy dads. Email dad@strong.com">
    </head><body><a href="https://linktr.ee/dadstrong">link</a><a href="https://www.youtube.com/@dadstrong">yt</a>
    <a href="https://www.instagram.com/explore/">x</a><a href="mailto:a@b.com">m</a></body></html>"""
    def fake_fetch(url, *a, **k):
        t, body, meta, links = bs.parse_html(htm, url)
        return {"url": url, "final_url": url, "status": 200, "title": t, "text": body, "meta": meta, "links": links}
    monkeypatch.setattr(bs, "fetch", fake_fetch)
    c = pf.enrich({"url": "https://www.instagram.com/dadstrong/", "handle": "dadstrong"})
    assert c["verified"] and c["display_name"] == "Dad Strong"
    assert c["public_counts"] == {"followers": 12500, "following": 310, "posts": 820} and c["followers"] == 12500
    assert c["links"] == ["https://linktr.ee/dadstrong"] and c["other_socials"] == ["https://www.youtube.com/@dadstrong"]
    assert "dad@strong.com" not in c["bio"] and c["read_note"] == "public page only, no login"

def test_enrich_login_wall_reads_nothing(monkeypatch):
    from operator_ai import browser_service as bs
    monkeypatch.setattr(bs, "fetch", lambda url, *a, **k: {"title": "Instagram", "text": "Log in", "meta": {"og:title": "Instagram"}, "links": []})
    c = pf.enrich({"url": "https://www.instagram.com/dadstrong/", "handle": "dadstrong"})
    assert c["verified"] is False and "display_name" not in c and "not bypassed" in c["enrich_note"]
