"""LAUNCH_TODAY L-08 (NEW-24 / sweep E-04): connections a member sees work; the rest are not listed.

On 062cbe0b /api/oauth/meta_ads/start was 404 "Unknown provider", Google and Calendly starts were 409 "coming soon", and the connection
lists showed "Coming soon" plus raw platform states (manual_only, pending_provider_review...) to members. Now: the old Meta Ads link is
a 303 into the working Meta sign-in; one callback pattern /api/oauth/callback/<p> works for Meta (the older paths still work); Google,
Calendly, HighLevel and TikTok are hidden from members until proven on live (member_features), so they are never listed and their start
is a plain 404; members see only connected / available. Fake Graph at the network boundary (tests/test_api_meta fixtures), no network."""
import json, urllib.parse

from tests.test_api_meta import app, env, owner, TOKEN, SECRET, P  # noqa: F401  (fixtures)

HIDDEN = ("google", "calendly", "ghl", "tiktok")


def test_L08_oauth_visible_ones_work(app, monkeypatch):  # noqa: F811
    monkeypatch.setenv("OPERATOR_META_APP_ID", "123"); monkeypatch.setenv("OPERATOR_META_APP_SECRET", SECRET)
    c, _ = owner(app)
    r = c.get("/api/oauth/meta_ads/start", follow_redirects=False)                  # the old Meta Ads link
    assert r.status_code == 303 and r.headers["location"].startswith("https://www.facebook.com/"), (r.status_code, r.text[:200])
    q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(r.headers["location"]).query))
    r = c.get("/api/oauth/callback/meta", params={"code": "c1", "state": q["state"]}, follow_redirects=False)   # the unified callback
    assert r.status_code == 303 and r.headers["location"].endswith("meta=connected"), r.headers.get("location")
    s = c.get(P + "/status").json()
    assert s["connected"] and s["token_source"] == "oauth" and TOKEN not in json.dumps(s)      # token stored, never shown
    assert c.get(P + "/assets").json()["accounts"][0]["id"] == "act_111"                         # account read back


def test_L08_hidden_not_listed(app):  # noqa: F811
    c, _ = owner(app)
    for p in HIDDEN + ("google_calendar", "google_ads"):
        r = c.post(f"/api/oauth/{p}/start", json={})
        assert r.status_code == 404, (p, r.status_code, r.text[:200])
        assert "coming soon" not in r.text.lower()
    inv = c.get("/api/oauth/inventory").json()["integrations"]
    assert {r["member_status"] for r in inv} <= {"connected", "available"}, {r["id"]: r["member_status"] for r in inv}
    for r in inv:
        assert not any(h in r["id"] for h in HIDDEN), r["id"]
        assert r.get("launch_state", r["member_status"]) in ("connected", "available"), r
    areas = c.get("/api/mbang/exec/areas").json()["areas"]
    assert all((a.get("connector") or {}).get("status") != "coming_soon" for a in areas), [a["id"] for a in areas]
    ch = c.get("/api/channels/status").json()
    assert "coming soon" not in json.dumps(ch).lower(), ch
