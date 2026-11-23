"""CLAUDE_MASTER_COMPLETE_f630ce8f LB-12 (F-18) + LP1-03 (F-13): a goal-style search returning a supply store, a gym chain and two coaches
inserts only the coaches; every opener carries the opt-out line; a prospect replying "no" is suppressed and never re-added; the Leads API
row says where it was found and why it fits; the price book lists lead search at 0. NEW-04 has its own file."""
import json, uuid
import pytest
from operator_ai import tenancy, db, lead_search, prospect_finder, price_book, member_context, public_pages
pytestmark = pytest.mark.usefixtures("lead_auto_add_on")   # JI-04: these tests cover leads already in Leads (owner auto-add on); the default is tests/test_ji04_lead_auto_add_off.py

PW = "correct-horse-battery-1"
ROWS = [
    {"name": "Yes Supply Co | Fitness equipment", "handle": "yessupply", "platform": "web", "url": "https://yessupply.co", "fit": 70, "niche_match": True, "reasons": ["fitness"]},
    {"name": "PureGym chain", "handle": "puregyms", "platform": "instagram", "url": "https://instagram.com/puregyms", "fit": 65, "niche_match": True, "reasons": ["fitness"]},
    {"name": "Coach Ana | Online Fitness Coach", "handle": "coachana", "platform": "instagram", "url": "https://instagram.com/coachana", "fit": 70, "niche_match": True, "reasons": ["online fitness coach, posts client wins"]},
    {"name": "Coach Ben | Online Fitness Coach", "handle": "coachben", "platform": "instagram", "url": "https://instagram.com/coachben", "fit": 66, "niche_match": True, "reasons": ["online fitness coach"]},
]
PROFILE = {"offer": "12-week strength coaching for busy parents", "audience": "online fitness coaches", "what_you_sell": "coaching",
           "who_for": "online fitness coaches"}


@pytest.fixture
def ws(monkeypatch):
    with db.use(db.DB): db.init()
    t = f"l12{uuid.uuid4().hex[:8]}"
    tenancy.provision(t, "LB12 Co (TEST DELETE ME)", "client", owner_username="boss", owner_password=PW)
    monkeypatch.setattr(prospect_finder, "find", lambda icp, plats, limit=10, enrich_pages=False, search=None: [dict(r) for r in ROWS])
    with tenancy.use(t):
        yield t


def _find(): return lead_search.find("find 4 online fitness coaches", n=4, user={"username": "boss"}, save=True, search_fn=lambda *a, **k: [])


def test_only_the_coaches_are_inserted(ws):
    out = _find()
    names = sorted(s["name"] for s in out["saved"])
    assert names == ["Coach Ana | Online Fitness Coach", "Coach Ben | Online Fitness Coach"], names
    assert "business page" in out["message"]


# CORRECTIONS_d108d5db item 2 (NEW-05): real coaches are kept. Only the NAME can make a row a business, never the URL's TLD / path or the
# handle, and not when the name also carries the person word (coach, trainer...).
COACHES = [
    {"name": "Sarah Jones Coaching", "handle": "sarahjonescoaching", "platform": "web", "url": "https://sarahjonescoaching.co.uk", "fit": 70, "niche_match": True, "reasons": ["online fitness coach"]},
    {"name": "Mike | Fitness Coach | Founder of Strong Co", "handle": "mikefit", "platform": "instagram", "url": "https://instagram.com/mikefit", "fit": 70, "niche_match": True, "reasons": ["online fitness coach"]},
    {"name": "Coach Dee", "handle": "coachdee", "platform": "web", "url": "https://coachdee.com/shop", "fit": 70, "niche_match": True, "reasons": ["online fitness coach"]},
    {"name": "Lee - online fitness coach", "handle": "lee_store", "platform": "instagram", "url": "https://instagram.com/lee_store", "fit": 70, "niche_match": True, "reasons": ["online fitness coach"]},
]


def test_real_coaches_with_shop_like_urls_or_handles_are_kept():
    icp = {"niche": "online fitness coaches"}
    kept, notes = lead_search.qualify([dict(r) for r in COACHES + ROWS], icp, 20)
    names = sorted(r["name"] for r in kept)
    assert names == sorted(r["name"] for r in COACHES + ROWS[2:]), names     # the supply store and the gym chain still drop
    assert any("2 business pages" in n for n in notes), notes


def test_every_opener_carries_the_opt_out_line(ws, monkeypatch):
    monkeypatch.setattr(lead_search, "opener_text", lambda r, prof, mt="": f"Hi {r.get('handle')}, saw your client wins.")
    monkeypatch.setattr(member_context, "profile", lambda *a, **k: PROFILE)
    out = _find()
    assert out["openers"], out["message"]
    for qid in out["openers"]:
        q = db.q("SELECT body, status FROM queue WHERE id=?", (qid,), one=True)
        assert q["body"].rstrip().endswith(lead_search.OPT_OUT) and q["status"] == "pending", q


def test_a_no_reply_suppresses_and_is_never_re_added(ws):
    _find()
    assert lead_search.on_reply("https://instagram.com/coachana", "No thanks") is True
    assert lead_search.on_reply("https://instagram.com/coachben", "Sounds interesting, tell me more") is False
    db.x("DELETE FROM leads")                         # a later search starts from an empty list
    names = [s["name"] for s in _find()["saved"]]
    assert not any("Ana" in n for n in names) and any("Ben" in n for n in names), names


def test_leads_api_row_says_found_on_and_why(ws):
    _find()
    from operator_ai import app as A
    rows = A.leads(limit=10, offset=0, q="", u={"username": "boss", "role": "owner"})["rows"]
    ana = [r for r in rows if "Ana" in r["name"]][0]
    assert ana["found_on"] == "Found on Instagram" and ana["why"].startswith("online fitness coach") and ana["found_at"] > 0, ana


def test_price_book_and_pricing_list_lead_search_at_zero():
    assert price_book.current()["free_tools"]["lead_search"]["credits"] == 0
    page = public_pages.pricing(); body = page.body.decode() if hasattr(page, "body") else str(page)
    assert "Always free (0 credits): Lead search" in body
