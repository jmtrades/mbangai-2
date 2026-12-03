"""ui-search-fixes (2 Dec 2026 signed-in live check, item 2): a programme member asked "In two sentences, what is the first step to land
a growth partner client?" and got "The programme doesn't cover this, and there are no screenshots of it in your library." with no
citations (quick_answer path, 1 tool).

Root cause: for a member workspace, quick_answer's retrieve() and the coach's coverage judge both searched only the member's OWN
(empty) workspace index, so every course question was judged "coverage: none" before the training was consulted. The licensed
training was only reached through the coach's last-resort writer (_best_practice), and a draft that said "the programme teaches..."
or "the course..." tripped the member wording guard twice; the five lesson passages it was built on were then thrown away for the
bare honesty line (whose screenshots clause made no sense for a text question).

Fixed: quick_answer answers programme members from the licensed training with lesson citations; attribution wording is reworded,
not a reason to drop the lessons; when lessons were found but the writer fails, the member is told the playbook covers it (no
"not covered", no charge); the screenshots clause only appears for "what does it look like" questions; one provenance line.
Everything is offline: the model and the course index are fixtures (the real knowledge store is never read)."""
import re

import pytest

from operator_ai import (
    agent,
    agent_memory,
    agent_plus,
    index,
    library_licences,
    llm,
    member_method,
    tenancy,
)
from operator_ai.agents import coach
from tests.test_fixall_core_topics_cited import TOPICS, TX, FakeIx, _wire, ws  # noqa: F401

Q = "In two sentences, what is the first step to land a growth partner client?"
NOTES = [("Prospecting, pricing flexibility to get deals going & client delivery",
          "The first thing to do to land a client is to pick one niche and one offer, then go and prospect those business owners directly. "
          "Book the calls yourself; do not wait for inbound before you have your first clients."),
         ("Unique Mechanism Mastery", "Name the mechanism behind your offer so the prospect understands why it works when other things failed.")]


# ------------------------------------------------------------------ the honesty line
def test_plain_text_question_gets_no_screenshots_clause():
    a = coach.honest_not_covered("", None, Q)
    assert a == "The programme doesn't cover this." and "screenshot" not in a.lower()

def test_visual_question_keeps_the_screenshots_clause():
    a = coach.honest_not_covered("", "TikTok Shop", "What does the TikTok Shop seller dashboard look like?")
    assert a.startswith("The programme doesn't cover TikTok Shop, and there are no screenshots of it in your library.")


# ------------------------------------------------------------------ attribution wording is reworded, never a reason to drop the lessons
@pytest.mark.parametrize("raw, want", [
    ("The programme teaches that your first step is to pick one niche [S1].", "Your first step is to pick one niche [S1]."),
    ("According to the course, book the calls yourself [S1].", "Book the calls yourself [S1]."),
    ("As the lessons say, name your mechanism.", "Name your mechanism."),
    ("This is covered in the course module on prospecting.", "This is covered in your playbook module on prospecting."),
])
def test_deattribute(raw, want):
    out = coach.deattribute(raw)
    assert out == want
    assert not coach._CLIENT_BP_BAD.search(re.sub(r"\[S\d+\]", "", out)) and not coach._BP_BAD.search(re.sub(r"\[S\d+\]", "", out))

def test_draft_that_says_the_programme_teaches_is_answered_and_cited(ws, monkeypatch):
    ans = ("The programme teaches that you should choose a single niche and a single offer first, then contact those owners yourself [S1]. "
           "According to the course, get calls booked by reaching out rather than sitting on inbound [S1].")
    _wire(monkeypatch, NOTES, ans, True)
    out = coach.run(Q, [], "priya")
    a = out["answer"]
    assert "doesn't cover" not in a and "screenshot" not in a.lower(), a
    assert not re.search(r"programme teaches|according to the course|\bthe course\b", a, re.IGNORECASE), a
    assert out["covered"] != "no" and out["citations"], out
    assert all("From your playbook" in c.get("label", "") for c in out["citations"])

def test_lessons_found_but_writer_failed_never_says_not_covered(ws, monkeypatch):
    _wire(monkeypatch, NOTES, "unused", True)
    def boom(*a, **k): raise llm.LLMError("provider down")
    monkeypatch.setattr(llm, "chat", boom)
    out = coach.run(Q, [], "priya")
    a = out["answer"]
    assert coach.WRITER_FAILED in a and "Related lessons" not in a and "Prospecting" not in a, a   # live-fixes-4: found, but never named
    assert "doesn't cover" not in a and "screenshot" not in a.lower()
    assert not out["citations"] and out.get("cost_credits", 0) == 0   # nothing invented, nothing charged

def test_no_provenance_line_under_a_member_answer(ws, monkeypatch):
    """live-fixes-4 (was: exactly one provenance line): a member is never told which lessons an answer rests on."""
    q, notes, ans = TOPICS["offer"]
    _wire(monkeypatch, notes, ans, True)
    out = coach.run(q, [], "priya")
    a = out["answer"]
    assert not re.search(r"(?m)^_(?:From your (?:playbook|programme)|Related lessons)\b", a), a
    assert out["citations"]   # the evidence is still there for the owner

def test_really_uncovered_topic_keeps_the_honest_line(ws, monkeypatch):
    from tests.test_fixall_core_topics_cited import TIKTOK_ANS, TIKTOK_NOTES, TIKTOK_Q
    _wire(monkeypatch, TIKTOK_NOTES, TIKTOK_ANS, True)
    out = coach.run(TIKTOK_Q, [], "priya")
    assert out["answer"].startswith("The programme doesn't cover TikTok Shop") and not out["citations"]


# ------------------------------------------------------------------ quick_answer for programme members
class FakeTurn:
    def __init__(self, user_text, answer):
        self.user_text, self.text, self._answer, self.emitted, self.tid = user_text, "", answer, [], 1
    def step(self, *a, **k): pass
    def say(self, x, **k): self.text += x
    def emit(self, ev): self.emitted.append(ev)
    def stream(self, system, user, prefix="", post=None, **k):
        self.system, self.prompt = system, user
        x = post(self._answer) if post else self._answer
        self.text += x
        return x

def _quick(monkeypatch, programme=True):
    monkeypatch.setattr(tenancy, "is_client", lambda: True)
    monkeypatch.setattr(tenancy, "is_programme", lambda: programme)
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(index, "get_index", lambda *a, **k: type("E", (), {"search": lambda *a, **k: []})())   # the member's own, empty
    monkeypatch.setattr(index, "course_index", lambda *a, **k: FakeIx(NOTES))
    monkeypatch.setattr(member_method, "_roots", lambda: (TX + "/",))
    monkeypatch.setattr(library_licences, "roots", lambda: (TX + "/",))
    monkeypatch.setattr(agent_memory, "block", lambda u, q: "")
    monkeypatch.setattr(agent, "append_build_offer", lambda turn, q: None)
    agent_plus._CACHE.clear()

def test_programme_retrieve_reads_the_licensed_training(monkeypatch):
    _quick(monkeypatch)
    r = agent_plus.programme_retrieve(Q)
    assert r["covered"] and r["programme"] and [e["ref"] for e in r["ev"]][:1] == ["S1"]
    assert r["ev"][0]["title"].startswith("Prospecting")
    out, cached = agent_plus.retrieve(Q)
    assert out["covered"] and out.get("programme") and not cached

def test_programme_retrieve_is_open_for_every_member_workspace(monkeypatch):
    """live-fixes-4: was off for a workspace without the programme switch; the training is not behind the switch any more."""
    _quick(monkeypatch, programme=False)
    r = agent_plus.programme_retrieve(Q)
    assert r is not None and r["covered"] and r["ev"]

def test_quick_answer_gives_a_member_a_grounded_answer_with_no_lesson_line(monkeypatch):
    _quick(monkeypatch)
    monkeypatch.setattr(agent, "t_coach", lambda *a, **k: pytest.fail("quick answer fell back to the coach"))
    t = FakeTurn(Q, "The programme teaches that your first step is to pick one niche and one offer, then prospect those owners directly [S1]. "
                    "Book the calls yourself instead of waiting for inbound [S1].\n\nYour move today: list 20 owners in your niche.")
    out = agent_plus.t_quick_answer(t, "s1", {}, {"username": "member1"})
    assert out["answered"] and out["sources"] >= 1
    assert "programme teaches" not in t.text.lower() and "screenshot" not in t.text.lower()
    assert "From your playbook" not in t.text and "Prospecting" not in t.text   # live-fixes-4: no provenance line for a member
    card = next(e for e in t.emitted if e.get("kind") == "sources")   # still emitted for the owner log; Turn._emit drops it for a member
    assert card["items"] and all(i["label"].startswith("From your playbook: ") for i in card["items"])
    assert "never quote" in t.system and "SOURCES:" in t.prompt

def test_quick_answer_falls_back_to_the_coach_when_the_training_does_not_cover_it(monkeypatch):
    _quick(monkeypatch)
    monkeypatch.setattr(index, "course_index", lambda *a, **k: FakeIx([]))
    seen = {}
    monkeypatch.setattr(agent, "t_coach", lambda turn, sid, c, user: seen.setdefault("coach", True) and {"tool": "coach"})
    agent_plus.t_quick_answer(FakeTurn("What's the capital of a good webinar?", ""), "s1", {}, {"username": "member1"})
    assert seen.get("coach")


# ---- Item 3: Connections page (one row per provider; Google sensitive areas say Coming soon while unverified) ----------------
from tests.test_api_exec import app, owner  # noqa: F401
from tests.test_oauth_connect import creds  # noqa: F401

GOOGLE_SENSITIVE_CARDS = ("google_calendar", "email_send", "sheets", "google_ads")


def _cards(member=False):
    from operator_ai import connections
    return {x["id"]: x for x in connections.status(for_member=member)}


def test_google_sensitive_rows_are_coming_soon_with_a_reason_while_scopes_are_off(creds, monkeypatch):
    from operator_ai import connector_states as cs
    monkeypatch.setenv("OPERATOR_PROVIDERS_READY", "google")       # live today: Google ready, sensitive scopes not verified yet
    monkeypatch.delenv("OPERATOR_GOOGLE_SENSITIVE_SCOPES", raising=False)
    for member in (False, True):
        st = _cards(member)
        for cid in GOOGLE_SENSITIVE_CARDS:
            if cid not in st: continue
            k = st[cid]["connect"]
            assert k["provider"] == "google" and not k["available"], (cid, member)   # no Connect button that would 409
            assert k["status_text"] == cs.COMING_SOON and k["rolling_out"], (cid, member)
            assert "verify" in k["reason"].lower() and "OPERATOR_" not in k["reason"] and "\n" not in k["reason"], (cid, member)
    monkeypatch.setenv("OPERATOR_GOOGLE_SENSITIVE_SCOPES", "1")      # once Google verifies the app the same rows offer Connect
    st = _cards(False)
    for cid in GOOGLE_SENSITIVE_CARDS:
        if cid in st:
            k = st[cid]["connect"]
            assert k["available"] and k["button"] == "Connect with Google" and "reason" not in k and not k.get("rolling_out"), cid


def test_google_start_still_409s_while_rolling_out_so_the_row_must_not_offer_it(app, creds, monkeypatch):
    monkeypatch.delenv("OPERATOR_GOOGLE_SENSITIVE_SCOPES", raising=False)
    c, _ = owner(app)
    from operator_ai import oauth_connect as oc
    assert oc.google_rolling_out("sheets")                                        # api_oauth turns start's "rolling_out" into a 409
    r = c.post("/api/oauth/google/start", json={"area": "sheets"})
    assert r.status_code in (404, 409), r.text                                    # never a consent URL
    card = {x["id"]: x for x in c.get("/api/owner/connections").json()["connections"]}["sheets"]
    assert not card["connect"]["available"] and card["connect"]["reason"]


def test_every_unavailable_oauth_row_has_one_line_reason(creds, monkeypatch):
    monkeypatch.delenv("OPERATOR_META_APP_ID", raising=False)
    for member in (False, True):
        for cid, x in _cards(member).items():
            k = x.get("connect") or {}
            if k.get("kind") == "oauth" and not k.get("available"):
                assert k.get("reason") and "\n" not in k["reason"] and "OPERATOR_" not in k["reason"], cid


def test_providers_list_each_provider_once_with_what_it_unlocks():
    from operator_ai import connections
    cards = connections.status(for_member=None)
    provs = connections.providers(cards)
    keys = [p["key"] for p in provs]
    assert len(keys) == len(set(keys))
    by = {p["key"]: p for p in provs}
    seen = [i for p in provs for i in p["ids"]]
    assert sorted(seen) == sorted(c["id"] for c in cards)                     # every card still reachable, exactly once
    for prov, ids in {"pinterest": {"pinterest", "pinterest_ads"}, "linkedin": {"linkedin", "linkedin_ads"},
                      "microsoft": {"microsoft_mail", "microsoft_calendar", "microsoft_files", "microsoft_teams"}}.items():
        p = by[f"oauth:{prov}"]
        assert set(p["ids"]) == ids and len(p["unlocks"]) == len(p["ids"]) and all(p["unlocks"]), prov
    assert by["oauth:microsoft"]["title"] == "Microsoft 365"
    assert set(by["oauth:pinterest"]["unlocks"]) == {"Pins and boards", "Pinterest ads"}
    titles = [p["title"] for p in provs]
    assert titles.count("Microsoft 365") == 1 and titles.count("Pinterest") == 1 and titles.count("LinkedIn") == 1


def test_connections_api_returns_providers_and_ui_renders_one_row_each(app, creds):
    from pathlib import Path
    c, _ = owner(app)
    j = c.get("/api/owner/connections").json()
    assert j["providers"] and {i for p in j["providers"] for i in p["ids"]} == {x["id"] for x in j["connections"]}
    ui = (Path(__file__).resolve().parents[1] / "web" / "src" / "components" / "connections.tsx").read_text(encoding="utf-8")
    assert "ProviderRow" in ui and "Unlocks:" in ui and "k.reason" in ui
    assert '"Opening sign-in…" : "Connect"' in ui                              # one Connect label everywhere
    assert "type=\"password\"" not in ui.split("function ProviderRow", 1)[1].split("function Row", 1)[0]   # no new key forms
