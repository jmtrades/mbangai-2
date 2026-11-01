"""10/10 agentic pass: office features reachable from one plain-English chat message (offline: LLM stubbed)."""
import json, pytest
from operator_ai import db, office, office_chat as oc, settings, llm

OWNER = {"username": "owner", "role": "owner"}

@pytest.fixture(autouse=True)
def _db():
    db.init()
    from operator_ai import workers; workers.init()

class T:
    def __init__(self): self.events, self.text = [], ""
    def emit(self, ev): self.events.append(ev); return ev
    def step(self, sid, **kw): return self.emit({"t": "step", "id": sid, **kw})
    def say(self, t, pace=True): self.text += t + "\n"
    def cards(self, kind): return [e for e in self.events if e.get("t") == "card" and e.get("kind") == kind]

def run(text):
    t = T(); r = office.chat_turn(t, text, OWNER, 1); return r, t

def test_routing_matrix():
    yes = {"How many credits do I have left and what have I spent them on?": "credits", "What's waiting for my approval?": "waiting",
           "Give me a summary of my pipeline and revenue numbers.": "pipe", "Write my monthly investor update / board pack.": "board",
           "Who's on my team and who's off this week?": "team"}
    for q in yes:
        r, t = run(q); assert r is True and t.text.strip(), q
    for q in ["Add my credit card", "How do I build a pipeline of leads?", "build me a pipeline tracker", "Every Monday at 8am send me my credit usage"]:
        t = T(); assert oc.route(t, q, OWNER) is None, q

def test_waiting_never_says_nothing_when_drafts_pending():
    db.x("INSERT INTO queue(kind, channel, recipient, subject, body, status, created, demo) VALUES('email','email','sam@example.com','Quick question','hi','pending',?,0)", (__import__("time").time(),))
    r, t = run("What's waiting for my approval?")
    assert "Nothing is waiting" not in t.text and "sam@example.com" in t.text and "Approvals" in t.text

def test_board_pack_facts_only(monkeypatch):
    monkeypatch.setattr(llm, "chat", lambda *a, **k: ({"markdown": "### Headline\nSteady month.\n### Key numbers\n- New leads: 0\n### Asks\n- [add: intros]", "subject": "May update"}, {}))
    r, t = run("Write my monthly investor update")
    assert t.cards("files") and "[add" in t.text and "don't send" in t.text
    data, fname, mt = office.export("board", "pdf", OWNER); assert data[:4] == b"%PDF" and fname.startswith("board-pack")
    data, _, _ = office.export("board", "csv", OWNER); assert b"Headline" in data or b"Key numbers" in data

def test_team_directory_chat_and_off(monkeypatch):
    monkeypatch.setattr(llm, "chat", lambda s, u, **k: ({"name": "Sam Patel", "title": "Setter", "owns": "Instagram DMs"}, {}) if "add" in u.lower() else ({"name": "Sam Patel", "off_from": "2099-01-05", "off_to": "2099-01-07"}, {}))
    r, t = run("add Sam Patel to my team directory as setter, handles Instagram DMs"); assert "Added **Sam Patel**" in t.text
    r, t = run("Sam Patel is off 5 to 7 Jan"); assert "is off" in t.text
    p = next(x for x in oc.directory(OWNER) if x["name"] == "Sam Patel"); assert p["owns"] == "Instagram DMs" and p["off"][0]["from"] == "2099-01-05"
    r, t = run("Who handles Instagram DMs?"); assert "Sam Patel" in t.text
    r, t = run("Who's on my team?"); assert t.cards("ex_table")

def test_business_profile_from_one_message(monkeypatch):
    from operator_ai import workers, tenancy
    biz = {"name": "Dad Fit", "offer": "6-week fat loss coaching for busy dads", "icp": "dads 35-50 with desk jobs", "price": "£497", "goal": ""}
    monkeypatch.setattr(llm, "chat", lambda s, *a, **k: (biz, {}) if k.get("json_mode") else ("**Your first win, ready to post today**\n1) Hook one", {}))
    r, t = run("My business: I coach busy dads 35-50 with desk jobs to lose fat in 6 weeks, £497. Save that as my business profile.")
    p = workers.get_profile("owner")["data"]
    assert r is True and p["business_name"] == "Dad Fit" and p["price"] == 497 and "Saved" in t.text and "first win" in t.text
    assert not settings.get("business")   # not a buyer workspace: a member/owner chat never rewrites the workspace profile
    assert any(e.get("t") == "suggest" for e in t.events)
    monkeypatch.setattr(tenancy, "is_client", lambda: True)
    r, t = run("My business: I coach busy dads 35-50 with desk jobs to lose fat in 6 weeks, £497.")
    assert settings.get("business")["price"] == "£497"


def test_student_logins_never_see_workspace_numbers():
    from operator_ai import api_office  # noqa: F401  registers office roles
    t = T()
    for q in ("How many credits do I have left?", "What's waiting for my approval?", "Who's on my team?", "Write my monthly investor update"):
        assert oc.route(t, q, {"username": "stu", "role": "student"}) is None, q
