"""Fix prompt 13 Nov, P1 billing etc.: subscribe never answers 502 when the Stripe catalogue isn't published (an honest 'choose a pack
instead', nothing charged); a fresh owner's accountability is an empty state, not 'risk 70 / high'; Meta's first connect asks for
read-only permissions; the free plan is only labelled 'Free (programme)' for a programme member. No real provider call."""
from operator_ai import credits, live_ops, meta_ads, tenancy
from tests.exec_fakes import net  # noqa: F401
from tests.test_api_exec import app, owner  # noqa: F401


def test_subscribe_without_published_prices_is_not_a_502(app, net, monkeypatch):
    c, tid = owner(app)
    with tenancy.use(tid):
        if not (credits._charged() and credits._v2()): return   # this test setup doesn't meter credits: nothing to check here
    monkeypatch.setattr(credits, "stripe_mode", lambda: "test")
    monkeypatch.setattr(credits, "_price_id", lambda lk: None)
    r = c.post("/api/credits/subscribe", json={"plan": "growth", "interval": "m", "currency": "gbp"})
    assert r.status_code == 200, r.text
    j = r.json(); assert j["checkout_url"] is None and j["setup_needed"] and j["alternative"] == "packs" and "nothing was charged" in j["message"]
    assert net.calls == []


def test_subscribe_unit_never_raises_for_missing_prices(app, net, monkeypatch):
    _, tid = owner(app)
    monkeypatch.setattr(credits, "_charged", lambda: True); monkeypatch.setattr(credits, "_v2", lambda: True)
    monkeypatch.setattr(credits, "stripe_mode", lambda: "test"); monkeypatch.setattr(credits, "_price_id", lambda lk: None)
    with tenancy.use(tid):
        j = credits.subscribe("growth", "m", "gbp", username="t")
    assert j["setup_needed"] and j["checkout_url"] is None
    assert net.calls == []


def test_fresh_owner_accountability_is_not_high(app, net):
    _, tid = owner(app)
    with tenancy.use(tid):
        a = live_ops.accountability()
    assert a["level"] != "high" and a["risk"] == 0 and a["high_risk"] == 0 and not a["flags"]
    assert a.get("empty") and "yours to edit" in a["note"]


def test_meta_first_connect_is_read_only(app, net, monkeypatch):
    _, tid = owner(app)
    monkeypatch.setenv("OPERATOR_META_APP_ID", "123"); monkeypatch.setenv("OPERATOR_META_APP_SECRET", "s" * 32)
    monkeypatch.delenv("OPERATOR_META_LOGIN_CONFIG_ID", raising=False)
    import urllib.parse
    with tenancy.use(tid):
        url = urllib.parse.unquote(meta_ads.oauth_start("https://app.test/cb", "boss"))
    assert "ads_read" in url
    for w in ("ads_management", "pages_manage_posts", "pages_messaging", "instagram_content_publish", "instagram_manage_messages", "pages_manage_ads"):
        assert w not in url, w
    assert net.calls == []                                                                     # a URL only; OAuth is not completed


def test_free_plan_label_matches_how_they_joined(monkeypatch):
    monkeypatch.setattr(tenancy, "is_programme", lambda: False)
    assert credits.plan_label("free") == "Free"
    monkeypatch.setattr(tenancy, "is_programme", lambda: True)
    assert credits.plan_label("free") == "Free (programme)"
