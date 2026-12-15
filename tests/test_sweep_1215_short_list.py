"""Fix + sweep round, 15 Dec 2026, section 1 bug 2 (seen live on the owner account).

"Give me 3 hook ideas for a fitness coach's Instagram reel" ran the ideas builder and saved a "Ranked campaign + offer ideas" report.
A request for a short list of ideas or examples is now answered in the chat (a numbered list, nothing built or saved); tips and
questions go to the coach; only an explicit build / make / create / save / write ask, or a named file, builds something. A piece
asked for by its own name ("5 hooks") keeps its own tool, exactly as before."""
import json, time
import pytest
from operator_ai import agent, short_list as SL
from operator_ai.roles import core

from tests.test_buyer_isolation import env, signup  # noqa: F401
from tests.test_live_fixes_2 import member  # noqa: F401
from tests.test_roles import tenant
from operator_ai import tenancy

LIVE = "Give me 3 hook ideas for a fitness coach's Instagram reel"
U = {"username": "boss", "role": "owner"}
A = "/api/assistant/agent"

CHAT = [  # (ask, how many, what)
    (LIVE, 3, "hook ideas"),
    ("give me 3 hook ideas for a gym", 3, "hook ideas"),
    ("Can you give me five content ideas for a yoga studio", 5, "content ideas"),
    ("give me a few examples of good cold DM openers", 3, "examples"),
    ("3 name ideas for my coaching programme", 3, "name ideas"),
    ("brainstorm 5 angle ideas for my offer", 5, "angle ideas"),
    ("list 5 lead magnet ideas for accountants", 5, "lead magnet ideas"),
    ("I need a couple of offer ideas", 2, "offer ideas"),
    ("Give me 3 headline ideas for my landing page", 3, "headline ideas"),
    ("share some examples of a good guarantee", 5, "examples"),
    ("hey, could you suggest 4 reel ideas for a dog groomer? thanks", 4, "reel ideas"),
    ("I run a small gym. Give me one idea for a January offer.", 1, "idea"),
    ("please give me 10 quick post ideas for a bakery", 10, "post ideas"),
]
NOT_CHAT = [  # an explicit build, a named file, a later time, a long list, a piece asked for by name, or no ask at all
    "create 3 hook ideas and save them", "make me 5 hook ideas", "build me a hook bank", "write me 3 hook ideas for my reel",
    "give me 3 hook ideas and then build the landing page", "give me 5 ideas as a ranked report", "give me 3 ideas in a document",
    "give me 20 hook ideas for my offer", "give me 50 ideas", "on Friday at 10am give me 3 hook ideas", "every Monday give me 3 content ideas",
    "campaign ideas for my offer", "ideation: offer ideas", "I have 3 ideas for my launch, which is best?", "my last 3 ideas flopped",
    "give me 3 hook ideas for https://example.com/page", "hello there", "",
]


@pytest.mark.parametrize("ask,n,thing", CHAT)
def test_a_short_list_ask_is_read_as_one(ask, n, thing):
    w = SL.wants(ask)
    assert w and w["n"] == n and w["thing"] == thing, (ask, w)


@pytest.mark.parametrize("ask", NOT_CHAT)
def test_an_explicit_build_a_file_a_later_time_or_a_long_list_is_not_a_chat_list(ask):
    assert SL.wants(ask) is None, (ask, SL.wants(ask))


def test_the_live_ask_goes_to_the_chat_answer_and_named_pieces_keep_their_tools():
    with tenancy.use(tenant()):
        tool = lambda t: [c.get("tool") for c in (agent.plan(t, None, U)[0].get("calls") or [])]
        assert tool(LIVE) == ["short_list"]
        assert agent.plan(LIVE, None, U)[1] == "short_list"
        for t in ("give me a few examples of good cold DM openers", "list 5 lead magnet ideas for accountants", "brainstorm 5 angle ideas for my offer", "I need a couple of offer ideas"):
            assert tool(t) == ["short_list"], (t, tool(t))
        # unchanged: a piece asked for by its name, an explicit build, a keyword command, a long list
        assert tool("Give me 5 scroll-stopping hooks for my ads.") == ["hooks"]
        assert tool("give me 3 hooks for a gym owner reel") == ["hooks"]
        assert tool("make me 5 hooks") == ["hooks"]
        assert tool("create 3 hook ideas and save them") == ["ideation"]
        assert tool("campaign ideas for my offer") == ["ideation"]
        assert tool("give me 20 hook ideas for my offer") == ["ideation"]
        assert "short_list" not in tool("build me a hook bank")
        # tips are coaching: the coach answers, nothing is built
        assert tool("Give me 3 tips for closing on a sales call") == ["coach"]


def test_a_question_about_ideas_is_answered_never_built():
    from operator_ai import question_gate as QG
    q = "What are some hook ideas for my reel?"
    assert QG.coach_question(q)
    p = QG.to_coach({"action": "tools", "calls": [{"tool": "ideation", "request": q}]}, q)
    assert [c["tool"] for c in p["calls"]] == ["coach"]
    assert "ideation" in QG.BUILD_TOOLS


class T:
    def __init__(self, text): self.user_text = text; self.said = []; self.events = []; self.deliverables = []; self.steps = []
    def step(self, *a, **k): self.steps.append(k)
    def say(self, s, **k): self.said.append(s)
    def emit(self, e, *a, **k): self.events.append(e)


@pytest.fixture
def ai(monkeypatch):
    from operator_ai import llm
    calls = []
    monkeypatch.setattr(llm, "available", lambda: True)
    def stub(replies):
        it = iter(replies)
        def fake(system, prompt, max_tokens=0):
            calls.append((system, prompt)); return next(it, None)
        monkeypatch.setattr(core, "ai_json", fake)
        return calls
    # nothing may be saved by a chat list: any save is a failure
    def no_save(*a, **k): raise AssertionError("a short list saved a file")
    monkeypatch.setattr(core, "save", no_save)
    from operator_ai import mbang
    monkeypatch.setattr(mbang, "save", no_save)
    return stub


def _numbered(text): return [ln.split(". ", 1)[1] for ln in text.splitlines() if ln[:1].isdigit() and ". " in ln]


def test_the_reply_is_exactly_the_count_in_chat_with_nothing_saved(ai):
    calls = ai([{"items": ["Your warm-up is why your squat stalls", "Three things I would never do in a cut", "Stop doing sit-ups for abs, do this"]}])
    t = T(LIVE); r = SL.t_short_list(t, 1, {}, U)
    assert r == {"tool": "short_list", "final": True, "count": 3}
    lines = _numbered(t.said[-1])
    assert len(lines) == 3 and t.said[-1].startswith("Here are 3 hook ideas:"), t.said
    assert not t.deliverables and not [e for e in t.events if isinstance(e, dict) and e.get("t") in ("deliverable", "card")], t.events
    assert "exactly 3 hook ideas" in calls[0][0] and LIVE in calls[0][1]
    assert "Ranked" not in t.said[-1] and "Saved" not in t.said[-1] and "|" not in t.said[-1]


def test_repeats_and_cut_off_lines_are_dropped_and_topped_up_once(ai):
    calls = ai([{"items": ["1. 7-day reel series for busy parents", "7-Day Reel Series for Busy Parents.", "Fitness coach:", "", "- **What I eat before a 6am client**"]},
                {"items": ["7-day reel series for busy parents", "The stretch every desk worker skips"]}])
    t = T(LIVE); r = SL.t_short_list(t, 1, {}, U)
    lines = _numbered(t.said[-1])
    assert r["count"] == 3 and lines == ["7-day reel series for busy parents", "What I eat before a 6am client", "The stretch every desk worker skips"], lines
    assert len(calls) == 2 and "ALREADY WRITTEN" in calls[1][1] and "exactly 1 hook ideas" in calls[1][0]


def test_fewer_good_lines_than_asked_says_so_and_never_pads(ai):
    ai([{"items": ["One whole and usable hook idea", "Fitness coach:", "One whole and usable hook idea"]}, {"items": ["Hook:", ""]}])
    t = T(LIVE); r = SL.t_short_list(t, 1, {}, U)
    assert r["count"] == 1 and _numbered(t.said[-1]) == ["One whole and usable hook idea"]
    assert t.said[-1].startswith("Here is 1 hook idea (the others didn't pass my checks")


def test_claims_and_banned_names_never_reach_the_reply(ai):
    ai([{"items": ["Guaranteed to make you $10k per month with reels", "How I plan a week of reels in one sitting", "Why your first three seconds decide the view",
                   "What to film when you have nothing to say"]}])
    t = T(LIVE); SL.t_short_list(t, 1, {}, U)
    lines = _numbered(t.said[-1])
    assert len(lines) == 3 and not any("10k" in x or "uaranteed" in x for x in lines), lines


def test_short_names_are_allowed_for_name_ideas(ai):
    ai([{"items": ["Ironclad", "The Reset", "Peak Twelve"]}])
    t = T("3 name ideas for my coaching programme"); r = SL.t_short_list(t, 1, {}, U)
    assert r["count"] == 3 and _numbered(t.said[-1]) == ["Ironclad", "The Reset", "Peak Twelve"]


def test_with_the_model_unavailable_it_says_so_and_makes_nothing(monkeypatch):
    from operator_ai import llm
    monkeypatch.setattr(llm, "available", lambda: False); monkeypatch.setattr(llm, "_proxied", lambda: False)
    monkeypatch.setattr(core, "save", lambda *a, **k: (_ for _ in ()).throw(AssertionError("saved")))
    t = T(LIVE); r = SL.t_short_list(t, 1, {}, U)
    assert r["count"] == 0 and t.said == [SL.UNAVAILABLE] and "Template" not in t.said[0] and not t.deliverables


def test_the_switch_puts_the_old_routing_back(monkeypatch):
    monkeypatch.setattr(SL, "SHORT_LIST_IN_CHAT", False)
    assert SL.wants(LIVE) is None and SL.route(LIVE, None, U) is None


def test_registered_as_a_tool_that_never_builds():
    from operator_ai import untrusted
    assert agent.TOOLS.get("short_list") is SL.t_short_list and "short_list" in agent.NON_BUILD_TOOLS and "short_list" in untrusted.READ_ONLY
    assert agent.LABELS["short_list"] == "Quick list"


def test_a_member_turn_answers_in_chat_and_files_nothing(member):
    """The whole turn over HTTP as a member (model off in this fixture): the chat tool runs, the reply is plain, and nothing lands in
    the Library. Before the fix this ask saved a "Ranked campaign + offer ideas" file."""
    c, _tn = member
    before = len(c.get("/api/mbang/deliverables").json().get("deliverables", c.get("/api/mbang/deliverables").json()) or [])
    j = c.post(f"{A}/threads", json={"text": LIVE}).json()
    tid, mid = j["id"], j["message_id"]
    for _ in range(600):
        m = c.get(f"{A}/threads/{tid}/messages/{mid}").json()
        if m["meta"].get("status") != "running": break
        time.sleep(0.1)
    assert m["meta"].get("status") != "running" and m["text"].strip() == SL.UNAVAILABLE, m["text"][:300]
    blob = json.dumps(m)
    assert "Ranked campaign" not in blob and "Template fallback" not in blob
    assert not (m["meta"].get("deliverables") or []), m["meta"].get("deliverables")
    d = c.get("/api/mbang/deliverables").json()
    after = len(d.get("deliverables", d) or [])
    assert after == before, d
