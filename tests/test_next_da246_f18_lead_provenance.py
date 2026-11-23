"""CLAUDE_NEXT_da246b4c F-18: lead search never inserts an erased / suppressed prospect, drops an off-niche business, and every inserted
row records its source URL, when it was found and the lawful basis. Openers are queued, never sent. Offline: the search is a fixture."""
import json, uuid
import pytest
from operator_ai import tenancy, db, lead_search, erasure, prospect_finder

PW = "correct-horse-battery-1"
ROWS = [
    {"name": "Coach Ana | Online Fitness Coach", "handle": "coachana", "platform": "instagram", "url": "https://www.instagram.com/coachana/", "fit": 70, "niche_match": True, "reasons": ["online fitness coach"]},
    {"name": "Coach Ben | Online Fitness Coach", "handle": "coachben", "platform": "instagram", "url": "https://instagram.com/coachben", "fit": 65, "niche_match": True, "reasons": ["online fitness coach"]},
    {"name": "Erased Eve | Fitness Coach", "handle": "erasedeve", "platform": "instagram", "url": "https://instagram.com/erasedeve", "fit": 80, "niche_match": True, "reasons": ["fitness coach"]},
    {"name": "Yes Supply Co", "handle": "yessupply", "platform": "web", "url": "https://yessupply.co", "fit": 30, "niche_match": False, "reasons": ["supply store"]},
]


@pytest.fixture
def ws(monkeypatch):
    with db.use(db.DB): db.init()
    t = f"f18{uuid.uuid4().hex[:8]}"
    tenancy.provision(t, "F18 Co (TEST DELETE ME)", "client", owner_username="boss", owner_password=PW)
    monkeypatch.setattr(prospect_finder, "find", lambda icp, plats, limit=10, enrich_pages=False, search=None: [dict(r) for r in ROWS])
    with tenancy.use(t):
        yield t


def test_erased_and_off_niche_prospects_are_never_inserted_and_rows_carry_provenance(ws):
    erasure.suppress_profile("instagram.com/erasedeve", "test")
    assert erasure.is_profile_erased("https://www.instagram.com/erasedeve/") and erasure.is_profile_erased("http://m.instagram.com/erasedeve")
    out = lead_search.find("online fitness coaches", n=4, user={"username": "boss"}, save=True, search_fn=lambda *a, **k: [])
    names = [s["name"] for s in out["saved"]]
    assert not any("Eve" in n for n in names) and not any("Supply" in n for n in names), names
    rows = db.q("SELECT * FROM leads WHERE source LIKE 'Lead search:%'")
    assert len(rows) == 2
    for r in rows:
        p = json.loads(r["answers"])["prospect"]
        assert p["source_url"].startswith("https://") and p["found_at"] > 0 and p["basis"].startswith("legitimate interest"), p
        assert p["contacted"] is False
    assert not db.q("SELECT 1 FROM queue WHERE status='sent'")      # openers (if any) are drafts, never sent


def test_f30_greeting_before_5am_uk_is_hello():
    """F-30: 04:45 Europe/London is not 'Good evening'."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from operator_ai import office
    t = datetime(2026, 11, 23, 4, 45, tzinfo=ZoneInfo("Europe/London")).timestamp()
    assert office.greeting({"username": "boss"}, now=t).startswith("Hello")
    t9 = datetime(2026, 11, 23, 9, 0, tzinfo=ZoneInfo("Europe/London")).timestamp()
    assert office.greeting({"username": "boss"}, now=t9).startswith("Good morning")
