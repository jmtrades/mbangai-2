"""Master prompt I-2/I-3: a light webinar's register/confirm pages are real pages (never the "check back soon" stub), it is unscheduled until
the member picks a time, it can be scheduled by its page slug, the page then shows the picked date, and unpublish hides it and its reminders."""
import time
from fastapi.testclient import TestClient
from operator_ai import copy_gate, sites
from tests.exec_fakes import net  # noqa: F401
from tests.test_api_exec import app, owner  # noqa: F401


def _make(c):
    r = c.post("/api/webinar/create", json={"request": "Webinar for busy dads who want to lose 10kg without giving up beer"})
    assert r.status_code == 200, r.text
    return r.json()


def test_rules_copy_has_no_held_phrase():
    c = sites._rules_copy("webinar", "# Dad fit\n\nLose 10kg without giving up beer", {}, {}, "Dad fit")
    blob = " ".join(str(v) for v in c.values())
    assert "a predictable way to win clients" not in blob and "lose 10kg without giving up beer" in blob
    assert not copy_gate.HOLD_RX.search(blob)


def test_no_date_until_picked_then_schedule_by_slug(app, net):
    c, _ = owner(app)
    j = _make(c)
    assert j["status"] == "unscheduled" and j["when"]["picked"] is False and "starts" not in j["when"] and j["next_step"] == "Pick a date and time."
    slug = j["site"]["slug"]
    assert "November 2026" not in c.get(f"/s/{slug}/register").text.split("<body", 1)[-1] or "to be announced" in c.get(f"/s/{slug}/register").text
    lst = c.get("/api/mbang/webinarrun").json()["webinars"]
    assert any(w.get("depth") == "light" and w["id"] == j["id"] and w["when"]["picked"] is False for w in lst)
    assert c.post(f"/api/webinar/{slug}/schedule", json={"text": "soon"}).status_code == 400
    st = time.time() + 9 * 86400
    r = c.post(f"/api/webinar/{slug}/schedule", json={"starts": st, "tz": "Europe/London", "variant": "recorded"})
    assert r.status_code == 200, r.text
    k = r.json(); assert k["status"] == "scheduled" and k["when"]["picked"] is True and k["drafts_sent"] == 0 and "not live" in k["message"]
    assert "approval queue" in k["message"] and "nothing is sent" in k["message"]
    assert sites._meta(slug)["copy"]["when_label"] in c.get(f"/s/{slug}/register").text   # the page shows the picked date
    assert c.post(f"/api/webinar/{slug}/schedule", json={"starts": time.time() - 10}).status_code == 400
    assert c.post(f"/api/webinar/{slug}/schedule", json={"starts": st, "variant": "made-up"}).status_code == 400


def test_unpublish_stops_reminders(app, net, monkeypatch):
    from operator_ai import webinar_system as W
    c, _ = owner(app)
    j = _make(c); slug = j["site"]["slug"]
    c.post(f"/api/webinar/{slug}/schedule", json={"starts": time.time() + 9 * 86400})
    ev = W.load(j["id"]); assert W.suppress_reason(ev, {}) is None
    assert c.post(f"/api/mbang/sites/{slug}/unpublish").status_code == 200
    assert W.suppress_reason(W.load(j["id"]), {}) == "page unpublished"
    monkeypatch.delenv("OPERATOR_DRAFT_PREVIEW_OPEN", raising=False)
    assert TestClient(app).get(f"/s/{slug}/register").status_code == 404      # visitors: gone
    assert c.get(f"/s/{slug}/register").status_code == 200                     # owner preview stays


def test_publish_refuses_a_held_page(app, net, monkeypatch):
    c, _ = owner(app)
    j = _make(c); slug = j["site"]["slug"]
    monkeypatch.setattr(copy_gate, "fallback_allowed", lambda: False)
    monkeypatch.setattr(copy_gate, "held", lambda h: "Registration" in h or True)
    r = c.post(f"/api/mbang/sites/{slug}/publish")
    assert r.status_code == 400 and "isn't built, so I can't put this live" in r.text
    assert not (sites._meta(slug).get("published") or {}).get("url")
