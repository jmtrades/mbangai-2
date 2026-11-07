"""Package 29: book funnel creative brief, fulfilment states and ascension (operator_ai/book_funnel.py). Offline, CONTROLLED: DEMO image
files in tmp_path, labelled fake readbacks; nothing is published, shipped, charged or sent."""
import pytest
from operator_ai import book_funnel as B

def _assets(tmp_path, n, scene="clinic owner at the front desk with the appointment book open"):
    out = []
    for i in range(n):
        p = tmp_path / f"ctx{i}.jpg"; p.write_bytes(b"\xff\xd8DEMO image")
        out.append({"id": f"a{i}", "path": str(p), "scene": f"{scene} #{i}"})
    return out

def _member(tmp_path, fmt="physical", n=6, **kw):
    book = {"title": "The Full Diary", "format": fmt}
    if fmt == "physical": book["fulfilment"] = {"provider": "DEMO print partner", "ships_to": ["UK"]}
    else: book["delivery"] = "email link right after checkout"
    m = {"book": book, "offer": {"name": "Clinic Growth Programme", "price": "GBP 6,000"},
         "audience": {"who": "clinic owners", "pain": "have empty slots midweek", "outcome": "a full diary", "belief_error": "they discount instead of fixing follow-up"},
         "context_assets": _assets(tmp_path, n), "proof": [{"claim": "Used with 12 clinics in our own programme", "evidence": "DEMO client list"}],
         "has_sales_follow_up": True}
    m.update(kw)
    return m

def test_not_applicable_without_book_or_real_offer(tmp_path):
    r = B.creative_brief({"offer": {"name": "X", "price": 5000}})
    assert r["applicable"] is False and any("title" in x for x in r["missing"])
    r = B.creative_brief(dict(_member(tmp_path), offer={}))
    assert r["applicable"] is False and any("high-ticket offer" in x for x in r["missing"])

def test_brief_deliverables_physical(tmp_path):
    r = B.creative_brief(_member(tmp_path, n=12))
    assert r["state"] == "ready_for_review", r.get("problems")
    d = r["deliverables"]
    assert 5 <= len(d["image_ads"]) <= 10 and len(d["image_ads"]) == 10
    assert all(a["formats"] == ["1:1", "4:5"] and a["buttons"] is False and a["outgoing"] and a["approval_required"] for a in d["image_ads"])
    assert len(d["headlines"]) == 10 and all(len(h["text"]) <= B.HEADLINE_MAX for h in d["headlines"])
    texts = d["primary_texts"]
    assert len(texts) == 10 and r["counts"]["by_length"] == {"short": 4, "mid": 3, "long": 3}
    for t in texts:
        lo, hi = B.LENGTHS[t["length"]]
        assert lo <= len(t["text"].split("\n")) <= hi
        assert "clinic owners" in t["text"] or "The Full Diary" in t["text"]
        assert not B.DOWNLOAD_RX.search(t["text"]) and "SaaS" not in t["text"]
    assert any("We ship the physical copy" in t["text"] for t in texts)
    assert any("12 clinics" in t["text"] for t in texts)               # proof only from evidenced member proof
    assert "not followed" in r["policy"]

def test_digital_delivery_is_truthful(tmp_path):
    r = B.creative_brief(_member(tmp_path, fmt="digital"))
    assert r["state"] == "ready_for_review", r.get("problems")
    allt = " ".join(t["text"] for t in r["deliverables"]["primary_texts"])
    assert "digital edition by email link" in allt and not B.PHYSICAL_ONLY.search(allt)
    assert B.check_copy("We'll ship the physical copy to you.", "digital") == ["physical-delivery claim on a digital book"]
    assert "download wording on a physical book" in B.check_copy("Download now", "physical")

def test_physical_without_fulfilment_or_audience_needs_input(tmp_path):
    m = _member(tmp_path); m["book"].pop("fulfilment")
    r = B.creative_brief(m)
    assert r["state"] == "needs_input" and any("fulfilment" in x for x in r["missing"])
    m = _member(tmp_path); m["audience"] = {}
    assert any("audience who" in x for x in B.creative_brief(m)["missing"])

def test_assets_must_be_members_own_real_files(tmp_path):
    r = B.creative_brief(_member(tmp_path, n=3))
    assert r["state"] == "needs_input" and any("2 more real context images" in x for x in r["missing"])
    m = _member(tmp_path, n=6)
    m["context_assets"] = _assets(tmp_path, 6, scene="founder desk with Stripe dashboard")
    assert B.creative_brief(m)["state"] == "needs_input"                 # the source's SaaS scenes are not this member's context
    m = _member(tmp_path, n=5); m["context_assets"][0]["path"] = str(tmp_path / "missing.jpg")
    assert B.creative_brief(m)["state"] == "needs_input"

def test_contrasting_members_get_different_copy(tmp_path):
    a = B.creative_brief(_member(tmp_path))
    b = B.creative_brief(_member(tmp_path, audience={"who": "solo accountants", "pain": "work every weekend", "outcome": "free weekends"},
                                 book={"title": "Close The Books", "format": "digital", "delivery": "the member portal"}, proof=[]))
    ta = {t["text"] for t in a["deliverables"]["primary_texts"]}; tb = {t["text"] for t in b["deliverables"]["primary_texts"]}
    assert not ta & tb and all("clinic" not in t for t in tb)
    assert not any("12 clinics" in t for t in tb)                       # no borrowed proof

def test_copy_checks_refuse_deal_and_unverified_claims():
    assert "deal / free+shipping / gimmick framing" in B.check_copy("Free + shipping, today only", "physical")
    assert "unverified status/scale claim" in B.check_copy("We coach clients doing 7- and 8-figures", "physical")
    assert any(p.startswith("prohibited") for p in B.check_copy("Guaranteed results or your money back income", "digital"))

def _paid(o):
    o.advance("paid", {"payment_readback": {"id": "pi_1", "status": "succeeded", "amount_minor": o.amount_minor, "currency": "gbp", "label": "DEMO"}})

def test_physical_fulfilment_needs_evidence_at_every_step():
    o = B.BookOrder("o1", "buyer@example.test", "physical", 2900, "gbp", contact_consent=True)
    with pytest.raises(B.FulfilmentError): o.advance("shipped", {"carrier": "DEMO", "tracking": "T1"})
    with pytest.raises(B.FulfilmentError): o.advance("paid", {"payment_readback": {"id": "pi_1", "status": "pending", "amount_minor": 2900, "currency": "gbp"}})
    _paid(o)
    with pytest.raises(B.FulfilmentError): o.advance("shipped", {"carrier": "DEMO"})
    o.advance("shipped", {"carrier": "DEMO post", "tracking": "T1"})
    with pytest.raises(B.FulfilmentError): o.advance("delivered", {"carrier_readback": {"status": "delivered", "tracking": "OTHER"}})
    assert B.ascension_proposal(o, {"name": "P", "price": "GBP 6,000", "terms": "x", "next_step": "y"})["state"] == "blocked"
    o.advance("delivered", {"carrier_readback": {"status": "delivered", "tracking": "T1"}})
    assert o.delivered and [h[0] for h in o.history] == ["ordered", "paid", "shipped", "delivered"]
    with pytest.raises(B.FulfilmentError): o.cancel()

def test_digital_fulfilment_and_ascension_rules():
    o = B.BookOrder("o2", "reader@example.test", "digital", 1900, "gbp", contact_consent=True)
    _paid(o)
    with pytest.raises(B.FulfilmentError): o.advance("digital_delivered", {"access_readback": {"event": "download", "at": "2026-05-01T10:00Z", "order_id": "other"}})
    o.advance("digital_delivered", {"access_readback": {"event": "download", "at": "2026-05-01T10:00Z", "order_id": "o2"}})
    offer = {"name": "Clinic Growth Programme", "price": "GBP 6,000", "terms": "14-day refund window", "next_step": "book a call with Priya"}
    p = B.ascension_proposal(o, offer)
    assert p["state"] == "ready_for_review" and p["proposal"]["outgoing"] and p["proposal"]["approval_required"]
    assert "Clinic Growth Programme" in p["proposal"]["body"] and "digital edition" in p["proposal"]["body"]
    assert B.ascension_proposal(o, {"name": "X"})["state"] == "needs_input"            # no invented offer details
    no = B.BookOrder("o3", "r2@example.test", "digital", 1900, "gbp", contact_consent=False); _paid(no)
    no.advance("digital_delivered", {"access_readback": {"event": "portal_open", "at": "x", "order_id": "o3"}})
    assert B.ascension_proposal(no, offer)["state"] == "blocked"
    o.refund({"id": "re_1", "status": "succeeded", "label": "DEMO"})
    assert B.ascension_proposal(o, offer)["state"] == "refused"
