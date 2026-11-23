"""CLAUDE_JUNIOR_ITEMS_d108d5db JI-11 (NJ-25, P2-5): each signed-in user sets their own name (GET/POST /api/me/name, 1-60 chars, letters,
spaces, ' and -; audited). The greeting uses the user's own name, then (owner only) the workspace owner display name, then no name at all
("Good morning."), never "Live", "Owner" or "there"."""
from operator_ai import db, office, console
from tests.test_v2 import client


def test_post_saves_and_the_greeting_uses_it():
    c = client("owner")
    r = c.post("/api/me/name", json={"name": "Junior"})
    assert r.status_code == 200 and r.json()["greeting_name"] == "Junior"
    assert c.get("/api/me/name").json()["name"] == "Junior"
    u = db.q("SELECT * FROM users WHERE username='owner_demo'", one=True)
    assert office.greeting(dict(u), now=1763888400).startswith("Good morning, Junior")   # 23 Nov 2025 09:00 UTC
    assert db.q("SELECT 1 FROM audit WHERE action='display_name_changed'", one=True)


def test_invalid_names_are_422():
    c = client("owner")
    for bad in ("", "x" * 61, "Jun1or", "<b>J</b>", "a@b.com", "   "):
        assert c.post("/api/me/name", json={"name": bad}).status_code == 422, bad


def test_another_user_cannot_change_it():
    c = client("setter")
    r = c.post("/api/me/name", json={"name": "Mallory", "username": "owner_demo"})
    assert r.status_code == 403


def test_no_name_means_no_name_in_the_greeting(monkeypatch):
    monkeypatch.setattr(console, "owner_name", lambda: "")
    for display in ("", "Live", "Owner", "owner_demo", "TEST"):
        g = office.greeting({"username": "x", "role": "owner", "display": display}, now=1763888400)
        assert g.rstrip(".") == "Good morning", (display, g)
        assert "Live" not in g and "Owner" not in g and "there" not in g


def test_owner_falls_back_to_the_workspace_owner_display_name(monkeypatch):
    monkeypatch.setattr(console, "owner_name", lambda: "Junior Mbang")
    assert office.greeting({"username": "x", "role": "owner", "display": ""}, now=1763888400) .startswith("Good morning, Junior")
    assert office.greeting({"username": "y", "role": "setter", "display": ""}, now=1763888400).rstrip(".") == "Good morning"
