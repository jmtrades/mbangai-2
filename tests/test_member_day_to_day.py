"""A paying member's ordinary actions either finish or refuse with a clear message. Nothing becomes a 500.
Empty and oversized asks, a saved client the next request can still see, and two researches at once."""
from operator_ai import client_memory as CM, tenancy
from tests.exec_fakes import tenant, OWNER
from tests.test_client_memory import app, owner  # noqa: F401


def test_empty_and_oversized_asks_say_why(app):
    c = owner(app)
    empty = c.post("/api/mbang/ask", json={"text": "   "})
    assert empty.status_code == 400 and "Type what you want" in empty.text
    huge = c.post("/api/mbang/ask", json={"text": "x" * 2001})
    assert huge.status_code == 400 and "too long" in huge.text
    bad = c.post("/api/mbang/ask", json={"text": ["not", "text"]})
    assert bad.status_code == 422 and "must be text" in bad.text


def test_a_client_dossier_is_still_there_on_the_next_request(monkeypatch):
    monkeypatch.setattr(CM, "SYNC", True)
    monkeypatch.setattr(CM, "SEARCH", lambda q: [])
    monkeypatch.setattr(CM, "FETCH", lambda u: None)
    with tenancy.use(tenant()):
        CM.add(OWNER, "Kept Clinic", website="https://kept.example", research=True)
        again = CM.get(OWNER, "Kept Clinic")
    assert again["research_status"] == "done"
    assert again["profile"]["dossier"]["note"]
    assert again["website"] == "https://kept.example"


def test_two_clients_can_be_researched_back_to_back(monkeypatch):
    monkeypatch.setattr(CM, "SYNC", True)
    monkeypatch.setattr(CM, "SEARCH", lambda q: [])
    monkeypatch.setattr(CM, "FETCH", lambda u: {"url": u, "title": "Page", "text": "Coaching for busy owners. Book a call. £500."})
    with tenancy.use(tenant()):
        CM.add(OWNER, "Alpha Co", website="https://alpha.example", research=True)
        CM.add(OWNER, "Beta Co", website="https://beta.example", research=True)
        a, b = CM.get(OWNER, "Alpha Co"), CM.get(OWNER, "Beta Co")
    assert a["research_status"] == b["research_status"] == "done"
    assert a["profile"]["offer"]["web"]["summary"] and b["profile"]["offer"]["web"]["summary"]
    assert a["id"] != b["id"]
