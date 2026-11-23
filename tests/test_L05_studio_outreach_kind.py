"""LAUNCH_TODAY L-05 (NEW-23): the Studio outreach draft was gated and labelled as an image (kind image, cost 140) at 0 credits.
It writes two short messages, so it's the follow-up message kind and price. CONTROLLED: a member workspace drained to 0."""
from operator_ai import api_v4, credits, price_book, tenancy
from tests.test_api_exec import app, owner  # noqa: F401
from tests.test_edge_cases import boss  # noqa: F401


def test_L05_studio_outreach_kind(app, boss, monkeypatch):
    monkeypatch.delenv("OPERATOR_PAID_PLANS_OPEN", raising=False)
    monkeypatch.setattr(credits, "_STATE_TTL", 0)
    c, ten = owner(app)
    with tenancy.use(ten):
        credits.grant(-credits.balance()["balance"], why="TEST DELETE ME drain")
    assert api_v4.studio_kind("outreach") == "followup_message" and api_v4.studio_kind("ads") == "image"
    r = c.post("/api/studio/outreach", json={"brief": {"prospect": "QA TEST prospect"}})
    assert r.status_code == 402, r.text[:200]
    j = r.json(); d = j.get("detail") if isinstance(j.get("detail"), dict) else j
    assert d.get("kind") == "followup_message", d
    assert float(d.get("cost") or d.get("need") or 0) == float(price_book.action_credits("followup_message")) <= 30
