"""P8 #5: a signed-in member never gets a raw 403 from the webinar chain or the Coaching kinds list.
- POST /api/chain/webinar (and the deck's 'to webinar chain') answer with one honest note: the chain runs on the platform owner's own
  offer, so it is not part of a member workspace; nothing runs, nothing is queued, no owner data is returned.
- GET /api/coaching/demo gives a member the kinds list only (no owner examples, no live data).
- 'chain' is not in a member's feature list, so no button for it is shown."""
from tests.exec_fakes import net  # noqa: F401
from tests.test_api_exec import app, owner  # noqa: F401


def test_chain_webinar_is_an_honest_note_not_a_403(app, net):
    c, _ = owner(app)
    for path, body in (("/api/chain/webinar", {}), ("/api/deck/to-webinar-chain", {"outline": "x"})):
        r = c.post(path, json=body)
        assert r.status_code == 200, (path, r.status_code, r.text[:200])
        j = r.json()
        assert j["available"] is False and "Plan my webinar" in j["message"] and "run_id" not in j
        assert "Not available in your workspace" not in r.text
    assert net.calls == []


def test_coaching_demo_gives_members_kinds_only(app, net):
    c, _ = owner(app)
    r = c.get("/api/coaching/demo")
    assert r.status_code == 200, r.text[:200]
    j = r.json()
    assert j["kinds"] and j["examples"] == [] and j.get("demo") is not True
    assert "live data" not in r.text.lower()


def test_chain_is_not_offered_to_members(app, net):
    c, _ = owner(app)
    feats = c.get("/api/me").json()["features"]
    assert "chain" not in feats and "coaching" in feats
