"""agentic-v1 audit fixes: lead qualify does real pipeline work (all outgoing queued, nothing sent), pasted funnel/VSL reviews reach the reviewer,
and a context-only message is saved to memory instead of triggering builds."""
from operator_ai import agent_lead as L
from tests.test_parity_v3 import client, _no_ai
from tests.test_agent import turn

FUNNEL = ("Review my funnel page: Headline: Get 30 new patients a month without discounting. Sub: For private dental clinics in Leeds. "
          "Book a free 15 minute call. We run Facebook ads and a follow-up system for clinics, and you only pay the retainer once it works. Book now.")
VSL = ("Review my VSL script: Hi, I'm Sam. If you own a dental clinic and your diary has gaps, this video is for you. In the next five minutes I'll show "
       "you the three step system we use to fill chairs with patients who pay full price, without discounts or vouchers. Click below to book a call.")

def test_route_helpers():
    assert L.review_kind(FUNNEL) == "landing" and L.review_kind(VSL) == "vsl"
    assert L.review_kind("Review my funnel") is None   # nothing pasted: the planner asks / opens their page
    assert L.LEAD_Q.search("Qualify this lead: Dr Patel, owner of Smile Leeds, spends £2k a month on ads")
    assert L.context_only("My niche is dental clinics in Leeds. My goal is to sign 5 clinics by January.")
    assert not L.context_only("My niche is dental clinics. Write me 3 hooks.")
    assert not L.context_only("Remember my niche is dentists and my goal is 5 clinics")
    p = L.parse_lead("Qualify this lead: Dr Patel, owner of Smile Leeds, patel@example.com, spends £2k a month on ads, ready to start in 2 weeks, wants more implant patients.")
    assert p["email"] == "patel@example.com" and p["answers"]["decision"] == "yes" and p["answers"]["timeline"] == "now" and p["answers"]["capital"] == "yes"

def test_lead_qualify_creates_lead_and_queues_drafts_only(monkeypatch):
    _no_ai(monkeypatch); c = client("owner")
    from operator_ai import db
    n0 = db.q("SELECT COUNT(*) n FROM leads", one=True)["n"]
    q0 = db.q("SELECT COUNT(*) n FROM queue", one=True)["n"]
    tid, m = turn(c, "Qualify this lead and book them in: Dr Patel, owner of Smile Leeds, patel@example.com, spends £2k a month on ads, ready to start in 2 weeks, wants more implant patients.")
    assert m["meta"]["status"] == "done"
    cards = [e for e in m["meta"]["events"] if e.get("kind") == "lead"]
    assert cards and cards[0]["tier"] in ("hot", "warm", "cold") and cards[0]["queued"]
    assert db.q("SELECT COUNT(*) n FROM leads", one=True)["n"] == n0 + 1
    new = db.q("SELECT status, kind FROM queue ORDER BY id DESC LIMIT ?", (db.q("SELECT COUNT(*) n FROM queue", one=True)["n"] - q0,))
    assert new and all(r["status"] in ("pending", "draft", "needs_approval", "awaiting") for r in new), [r["status"] for r in new]
    assert "approv" in m["text"].lower() and "nothing has been sent" in m["text"].lower()

def test_funnel_and_vsl_reviews_reach_reviewer_and_context_only_saves(monkeypatch):
    _no_ai(monkeypatch); c = client("owner")
    for text, label in ((FUNNEL, "landing"), (VSL, "vsl")):
        _, m = turn(c, text)
        rv = [e for e in m["meta"]["events"] if e.get("kind") == "review"]
        assert rv, (label, m["text"][:200])
        assert ("funnel" in rv[0]["type_label"].lower() or "page" in rv[0]["type_label"].lower()) if label == "landing" else "vsl" in rv[0]["type_label"].lower(), rv[0]["type_label"]
    _, m = turn(c, "My niche is dental clinics in Leeds. My goal is to sign 5 clinics by January.")
    assert "saved to your memory" in m["text"].lower()
    assert not [e for e in m["meta"]["events"] if e.get("t") == "deliverable"]
