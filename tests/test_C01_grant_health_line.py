"""CORRECTIONS C-01 (E-11 / L-41): on live no grant existed, so members couldn't afford a funnel or webinar build. Creating the grant is
the platform owner's click (credits cost real AI money; docs/launch/RUNBOOK.md has the exact click). This is the health line that says,
without signing in as a member, whether a brand-new member could afford one funnel and one webinar build today. Owner only.
CONTROLLED: no network."""
import pytest

from operator_ai import credit_grants as G, credits, price_book
from tests.test_api_exec import app, owner  # noqa: F401
from tests.test_edge_cases import boss  # noqa: F401


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    # Exercise the shortfall with an explicitly small plan now that the Free
    # default itself covers both builds. Keep all three grant scenarios.
    book = price_book.current()
    book["plans"]["free"]["monthly_credits"] = 500
    book["free"].update(monthly_credits=500, open_signup_monthly=500)
    monkeypatch.setattr(price_book, "view", lambda: book)
    monkeypatch.setattr(credits, "_STATE_TTL", 0)
    G.init(); G._reg("UPDATE credit_grants SET active=0", write=True)
    yield
    G._reg("UPDATE credit_grants SET active=0", write=True)


def test_C01_health_line_says_whether_new_members_are_covered(app, boss):  # noqa: F811
    c, _ten = owner(app)
    assert c.get("/api/owner/credit-grants/health").status_code == 403
    need = price_book.action_credits("funnel_build") + price_book.action_credits("webinar_build")
    h = boss.get("/api/owner/credit-grants/health").json()
    assert h["new_member_covered"] is False and h["needed"] == need and "No active grant" in h["line"], h
    g = G.create("TEST DELETE ME launch", need, applies_to="new_members", expires_days=30, by="test")
    h = boss.get("/api/owner/credit-grants/health").json()
    assert h["new_member_covered"] is True and h["grants"] and "covers" in h["line"], h
    G.set_active(g["id"], False)
    g = G.create("TEST DELETE ME small", need - h["plan_credits"] - 1, applies_to="new_members", expires_days=30, by="test")
    h = boss.get("/api/owner/credit-grants/health").json()
    assert h["new_member_covered"] is False and "short" in h["line"], h
