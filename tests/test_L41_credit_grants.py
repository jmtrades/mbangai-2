"""LAUNCH_TODAY L-41 (sweep E-11 / NEW-35), option B: owner-set launch credit grants (no env flip; Junior decides A / B / both).

At 062cbe0b the free plan's 500 credits couldn't pay for a funnel build (1,100) or a webinar build (1,650) and paid plans were closed,
so no member could build either. CONTROLLED: temp registry and tenants, billing v2 (test default), no network, no Stripe."""
import threading
import time

import pytest

from operator_ai import credit_grants as G, credits, price_book, tenancy
from tests.test_api_exec import app, owner  # noqa: F401
from tests.test_edge_cases import boss  # noqa: F401


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    monkeypatch.delenv("OPERATOR_PAID_PLANS_OPEN", raising=False)
    monkeypatch.setattr(credits, "_STATE_TTL", 0)
    G.init()
    G._reg("UPDATE credit_grants SET active=0", write=True)   # earlier tests' grants never leak into this one
    yield
    G._reg("UPDATE credit_grants SET active=0", write=True)


def _owner_client(app):
    from tests.test_edge_cases import boss as _b  # noqa: F401
    from tests.test_api_exec import owner as _o
    return _o


def test_L41_grant_owner_only(app, boss):
    c, ten = owner(app)   # a member workspace owner: role "owner" in their own workspace, but not the platform owner
    assert c.post("/api/owner/credit-grants", json={"name": "x", "amount": 3000}).status_code == 403
    assert c.get("/api/owner/credit-grants").status_code == 403
    assert c.patch("/api/owner/credit-grants/1", json={"active": False}).status_code in (403, 404)
    r = boss.post("/api/owner/credit-grants", json={"name": "TEST DELETE ME launch", "amount": 3000, "applies_to": "list", "members": [ten], "expires_days": 30})
    assert r.status_code == 200, r.text[:300]
    g = r.json()["grant"]
    assert g["exposure"]["eligible_now"] == 1 and g["exposure"]["credits_now"] == 3000
    assert any(x["id"] == g["id"] for x in boss.get("/api/owner/credit-grants").json()["grants"])


def test_L41_no_grant_by_default_and_honest_message(app, boss):
    c, ten = owner(app)
    with tenancy.use(ten):
        credits.grant(-29_500, by="test", why="DEMO leave 500 credits for the insufficient-balance case")
        assert credits.balance()["balance"] == 500
    j = c.get("/api/credits").json()
    assert not j.get("launch_grant")
    need = j.get("build_needs") or {}
    f = price_book.action_credits("funnel_build"); w = price_book.action_credits("webinar_build")
    assert f"This build needs {f:,.0f} credits" in need.get("funnel_build", "") and "Paid plans open soon" in need["funnel_build"]
    assert f"{w:,.0f}" in need.get("webinar_build", "")


def test_L41_credits_page_shows_grant_and_builds_affordable(app, boss):
    c, ten = owner(app)
    g = G.create("TEST DELETE ME launch", 3000, applies_to="list", members=[ten], expires_days=30, by="test")
    j = c.get("/api/credits").json()
    lg = j.get("launch_grant") or {}
    assert lg.get("amount") == 3000 and lg["label"].startswith("Launch credits: 3,000 (until")
    assert lg["covers"] == "Enough for one funnel build and one webinar build."
    with tenancy.use(ten):
        assert credits.balance()["balance"] >= price_book.action_credits("funnel_build") + price_book.action_credits("webinar_build")
    assert not (j.get("build_needs") or {}).get("funnel_build")
    G.set_active(g["id"], False)


def test_L41_grant_applies_once_even_concurrently(app, boss):
    c, ten = owner(app)
    with tenancy.use(ten): b0 = credits.balance()["balance"]
    g = G.create("TEST DELETE ME once", 500, applies_to="list", members=[ten], expires_days=30, by="test")
    out = []
    ts = [threading.Thread(target=lambda: out.append(G.apply_for(ten))) for _ in range(20)]
    [t.start() for t in ts]; [t.join() for t in ts]
    assert sum(out) == 500 and G.apply_for(ten) == 0
    with tenancy.use(ten): assert abs(credits.balance()["balance"] - (b0 + 500)) < 0.01
    G.set_active(g["id"], False)


def test_L41_paused_grant_stops_new_applications(app, boss):
    c1, t1 = owner(app); c2, t2 = owner(app)
    g = G.create("TEST DELETE ME pause", 100, applies_to="list", members=[t1, t2], expires_days=30, by="test")
    assert G.apply_for(t1) == 100
    G.set_active(g["id"], False)
    assert G.apply_for(t2) == 0


def test_L41_grant_spent_first_and_expires(app, boss):
    if not credits._v2(): pytest.skip("lot expiry and spend order are billing v2 features")
    c, ten = owner(app)
    from operator_ai import credit_lots as L
    now = time.time()
    g = G.create("TEST DELETE ME expiry", 200, applies_to="list", members=[ten], starts_at=now - 10, expires_at=now + 3600, by="test")
    assert G.apply_for(ten) == 200
    with tenancy.use(ten):
        credits._v2_grant(50, by="test", why="TEST DELETE ME paid", source="topup", eid="t-paid-1")
        with L.txn() as cx:
            lots = L._open_lots(cx, time.time())
            first = lots[0]["source"]
        assert first in ("launch", "rollover", "allowance")   # launch credits are spent before paid (top-up) credits
        assert [x["source"] for x in lots].index("launch") < [x["source"] for x in lots].index("topup")
        with L.txn() as cx:
            later = now + 7200
            assert not any(x["source"] == "launch" for x in L._open_lots(cx, later))   # past its end date it can't be spent
    assert G.member_view(ten, now=now + 7200) is None
    G.set_active(g["id"], False)


def test_L41_new_members_grant_only_for_sign_ups_after_start(app, boss):
    c_old, t_old = owner(app)
    g = G.create("TEST DELETE ME new", 300, applies_to="new_members", expires_days=30, by="test")
    assert G.apply_for(t_old) == 0
    c_new, t_new = owner(app)   # sign-up applies it
    assert G.apply_for(t_new) == 0   # already applied at sign-up
    assert G.member_view(t_new)["amount"] == 300
    G.set_active(g["id"], False)


def test_L41_stripe_test_mode_topup_path(app, boss, monkeypatch):
    """Option A stays a single owner step: the top-up path exists and runs in Stripe TEST mode only (no live key, no network)."""
    from operator_ai import oauth_connect
    monkeypatch.setattr(oauth_connect, "env", lambda k, *a, **kw: {"OPERATOR_STRIPE_PLATFORM_SECRET_KEY": "sk_test_FAKE"}.get(k, ""))
    assert credits.stripe_mode() == "test"
    monkeypatch.setattr(oauth_connect, "env", lambda k, *a, **kw: {"OPERATOR_STRIPE_PLATFORM_SECRET_KEY": "sk_live_FAKE"}.get(k, ""))
    assert credits.stripe_mode() == "blocked"   # a live key without the owner's live switch never sells
    assert callable(credits.checkout)
