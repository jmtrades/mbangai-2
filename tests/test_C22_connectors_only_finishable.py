"""CORRECTIONS C-22: /api/connectors listed social_meta with capability "unsupported" but state "available", and twilio/whatsapp as
"available" while A2P isn't approved. A member list shows only what can be finished today: connected, or a connect path that works
(one-click supported, or a typed key that is all it takes). Messaging that needs a carrier registration (A2P) is not listed until the
owner has recorded it approved. CONTROLLED: no network."""
from tests.test_api_meta import app, env, owner  # noqa: F401  (fixtures)

NEEDS_A2P = ("twilio", "whatsapp", "voice")


def _rows(c):
    for path in ("/api/connectors", "/api/oauth/inventory"):
        r = c.get(path, follow_redirects=True)
        assert r.status_code == 200, (path, r.status_code, r.text[:200])
        body = r.json()
        yield path, (body.get("integrations") if isinstance(body, dict) else body) or []


def test_C22_member_lists_only_finishable(app):  # noqa: F811
    c, _ = owner(app)
    for path, rows in _rows(c):
        for r in rows:
            st = r.get("member_status") or r.get("state")
            if st == "connected": continue
            assert r.get("capability") != "unsupported" or r.get("oneclick") == "supported" or r.get("provider") == "manual", (path, r["id"], r)
            assert r["id"] not in NEEDS_A2P, (path, r["id"], "A2P not approved")
