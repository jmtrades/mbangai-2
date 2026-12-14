"""Replays from the 14 Dec 2026 real-user round: a generator typed about a million member messages (every persona, business type, job,
message style and timing) into the real chat path, and each root cause it found is replayed here, word for word, the way a member hits it.

1. A question about a thing was built instead of answered ("what should my follow up cadence be" switched a follow-up system on,
   "do I need a CRM" built a web app, "what is a weekly report" set a recurring report up).
2. Progress lines read "Finding the right" and showed internal trace notes.
3. The rule-check review said "Heuristic review only (AI unavailable) ... read the cited course passages".
4. The reply chip "Plan my client fulfilment" was shown as "Plan the programme's client fulfilment".
5. The same clarifying question came back word for word, turn after turn.
6. A browser that failed to start showed the launcher's raw error.
7. A research reply of the wrong shape crashed the build or printed "Who it's for: None".
8. The planner's unknown file kind crashed the file build and the step showed "KeyError".
9. "What did we do last time" listed a raw, broken address and "score None/100".
10. Removing a client with no name said "I can't find a client called None"."""
import contextlib
import json
import shutil
import subprocess
import sys
import types
from pathlib import Path

import pytest

from tests.exec_fakes import OWNER, tenant
from tests.test_replay_1214 import banned_in

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def _no_leftover_turns():
    from operator_ai import agent
    yield
    with agent._BL:
        for k in [k for k, t in agent._BUS.items() if t.done]: agent._BUS.pop(k, None)


@pytest.fixture
def chat(monkeypatch):
    """A member workspace (a paying member who owns it) and a function that types one message into a chat and returns the reply row."""
    from operator_ai import agent, db, schema, tenancy, threads, usage
    monkeypatch.setattr(usage, "billed", lambda *a, **k: contextlib.nullcontext())
    t = tenant(practice=False)
    U = dict(OWNER)
    with tenancy.use(t):
        schema.init_bound(); threads.init()

        def say(tid, text):
            threads.add_message(tid, "user", text); mid = threads.add_message(tid, "assistant", "", meta={"agent": 1, "status": "running"})
            agent.run_turn(tid, mid, U, text)
            r = db.q("SELECT text, meta FROM messages WHERE id=?", (mid,), one=True)
            meta = json.loads(r["meta"] or "{}")
            ev = [e for e in (meta.get("events") or meta.get("blocks") or []) if isinstance(e, dict)]
            return {"text": r["text"] or "", "meta": meta, "raw": str(r["meta"]), "events": ev, "cards": [e for e in ev if e.get("t") == "card"],
                    "tools": {e.get("tool") for e in ev if e.get("tool")}, "question": next((e for e in ev if e.get("t") == "question"), None)}

        say.new = lambda title="chat": threads.create(U, title)
        say.user = U
        yield say


# ------------------------------------------------------------------ 1. a question is answered, never built
BUILT_TOOLS = {"build", "site_build", "schedule", "creative", "followup_system", "content", "system_build", "ops_content_calendar", "growth_task", "webapp"}
BUILT_CARDS = {"webapp", "ex_connect", "schedule", "site", "queue", "deliverable", "funnel"}
QUESTIONS = ["what should my follow up cadence be", "is a client portal worth it?", "any tips on my content calendar", "what is a weekly report",
             "can you explain what a weekly report is", "how often should I do a loom video", "do I need a CRM", "do I need a client portal",
             "what would you change about a typical content calendar?", "wat shud my follow up cadence be", "what do you think about using a weekly report",
             "quick question - is a follow up system better than a weekly report"]


@pytest.mark.parametrize("q", QUESTIONS)
def test_a_question_about_a_thing_is_answered_not_built(chat, q):
    r = chat(chat.new(), q)
    assert r["text"].strip(), "empty reply"
    assert not (r["tools"] & BUILT_TOOLS), (q, r["tools"])
    assert not [c["kind"] for c in r["cards"] if c.get("kind") in BUILT_CARDS], (q, [c.get("kind") for c in r["cards"]])
    assert not [e for e in r["events"] if e.get("t") == "deliverable"], q
    low = r["text"].lower()
    for claim in ("switched on", "i've built", "is built and", "scheduled", "days of content for"): assert claim not in low, (q, r["text"][:200])


@pytest.mark.parametrize("q", QUESTIONS)
def test_the_question_gate_reads_each_as_a_question(q):
    from operator_ai import question_gate as G
    assert G.coach_question(q), q


@pytest.mark.parametrize("ask", ["build my follow-up system", "make me a content calendar", "can you build me a client portal", "what did you make today",
                                 "what can you do for me", "what would you recommend, just build it for me", "set up a weekly report every Monday",
                                 "what do you know about my business", "what should you build first for me"])
def test_an_order_or_an_app_question_is_not_rerouted_to_the_coach(ask):
    from operator_ai import question_gate as G
    assert not G.coach_question(ask), ask


@pytest.mark.parametrize("tool", ["schedule", "creative", "ops_content_calendar", "ops_creative_brief", "ops_referrals", "ops_lead_magnets", "site_build", "build"])
def test_a_planned_build_for_a_question_becomes_the_answer(tool):
    from operator_ai import question_gate as G
    q = "what is a weekly report"
    p = G.to_coach({"action": "tools", "calls": [{"tool": tool, "request": q}]}, q)
    assert [c["tool"] for c in p["calls"]] == ["coach"] and p["calls"][0]["question"] == q
    order = "set up a weekly report every Monday"
    p2 = {"action": "tools", "calls": [{"tool": tool, "request": order}]}
    assert G.to_coach(p2, order) is p2                                       # the order itself is still built


def test_an_explicit_order_for_a_web_app_still_builds_it(chat):
    r = chat(chat.new(), "build me a client portal app")
    assert [c for c in r["cards"] if c.get("kind") == "webapp"] or "app" in r["text"].lower(), r["text"][:300]


# ------------------------------------------------------------------ 2. progress lines (the screen's own filter, run in node)
def test_member_progress_lines_are_plain_words():
    node = shutil.which("node")
    if not node: pytest.skip("node is not installed")
    r = subprocess.run([node, "--test", str(ROOT / "web/scripts/progress.test.mjs")], capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-1500:]


def test_the_steps_list_drops_a_note_the_filter_emptied():
    agent_tsx = (ROOT / "web/src/views/Agent.tsx").read_text(encoding="utf-8")
    assert ".map((n) => say(String(n))).filter(Boolean).slice(-2)" in agent_tsx
    watch = (ROOT / "web/src/views/Watch.tsx").read_text(encoding="utf-8")
    assert '.filter((x) => x.detail)' in watch


# ------------------------------------------------------------------ 3. the rule-check review
AD = ("is this ad any good\n\nTired of chasing clients? Our simple three step system helps local service businesses book more jobs without cold calling. "
      "We set up one page, one follow-up message and one weekly check so you always know what to do next. Book a free call today and see how it works.")


def test_the_rule_check_review_names_nothing_internal(chat):
    r = chat(chat.new(), AD)
    cards = [c for c in r["cards"] if c.get("kind") == "review"]
    assert cards, (r["tools"], r["text"][:300])
    c = cards[0]
    shown = " ".join([str(c.get("verdict") or ""), str(c.get("summary") or ""), " ".join(map(str, c.get("top_fixes") or [])),
                      " ".join(str(x.get("fix") or "") for x in c.get("criteria") or []), r["text"]])
    assert not banned_in(shown), banned_in(shown)
    assert "AI unavailable" not in shown and "Heuristic review" not in shown and "course rule" not in shown


# ------------------------------------------------------------------ 4 + 5. the fallback question
def test_a_reply_chip_keeps_the_members_own_words_and_the_question_is_not_repeated(chat):
    tid = chat.new()
    r1 = chat(tid, "blorp fnarg wibble")
    q1 = r1["question"]
    assert q1 and q1["options"], r1["text"]
    assert "Plan my client fulfilment" in q1["options"], q1["options"]
    assert not [o for o in q1["options"] if "the programme" in o.lower()], q1["options"]
    r2 = chat(tid, "zorp quibble flanx")
    q2 = r2["question"]
    assert q2 and q2["text"] != q1["text"], (q1["text"], q2 and q2["text"])
    assert "one line" in q2["text"] and q2["options"] == q1["options"]


def test_member_voice_only_switches_the_first_person_rewrite_off():
    from operator_ai import agent, voice_style
    assert voice_style.depersonalise("My clients pay monthly.") != "My clients pay monthly."        # the assistant's own voice is still rewritten
    with voice_style.member_voice():
        assert agent.safe("Plan my client fulfilment") == "Plan my client fulfilment"
        assert "[REDACTED]" in agent.safe("my key is xai-ABCDEFGH12345678")                          # every other scrub still runs on a chip
    assert voice_style.depersonalise("My clients pay monthly.") != "My clients pay monthly."        # and it is back on afterwards


# ------------------------------------------------------------------ 6. a browser that cannot start
RAW = "BrowserType.launch_persistent_context: Chromium distribution 'msedge' is not found at undefined\\Program Files\\Microsoft\\Edge\\Application\\msedge.exe"


def test_a_browser_that_cannot_start_tells_the_member_in_plain_words(monkeypatch, tmp_path, caplog):
    from operator_ai.agentpc import browser_session as B

    def boom(): raise RuntimeError("no browser could be launched (msedge: " + RAW + ")")
    monkeypatch.setitem(sys.modules, "playwright.sync_api", types.SimpleNamespace(sync_playwright=boom))
    d = B.PlaywrightDriver.__new__(B.PlaywrightDriver)
    import queue, threading
    d.profile, d.viewport = tmp_path, B.VIEWPORT
    d._q = queue.Queue(); d._ready = threading.Event(); d._err = None; d.page = None; d.ctx = None
    d.channel = None; d.blocked = []; d.errors = []; d.closed = False; d.dead = False; d.tag = ""
    with caplog.at_level("ERROR"):
        d._loop()
    assert d._ready.is_set() and d._err
    for raw in ("BrowserType", "msedge", "undefined", "Program Files", "launch_persistent_context", "Chromium"): assert raw not in d._err, d._err
    assert "couldn't start" in d._err
    assert "msedge" in caplog.text                                            # the detail is kept for us, in the server log


# ------------------------------------------------------------------ 7. the research reply's shape
def test_a_research_reply_of_the_wrong_shape_never_crashes_or_prints_none(monkeypatch):
    from operator_ai import llm, showwork
    prof = {"avatar": "busy dads 35 to 50", "niche": "fitness coaching"}
    monkeypatch.setattr(llm, "available", lambda: True)
    for bad in (["not", "an", "object"], "just words", None, 7):
        monkeypatch.setattr(llm, "chat", lambda *a, _b=bad, **k: (_b, 0.1))
        w, ai = showwork.research("ads", "write me ads", "fitness coaching for busy dads", prof)
        assert ai is False and w["client"].lower() == "busy dads 35 to 50"           # refused: the member's own profile fills it
    thin = {"client": None, "market": None, "pains": "none", "angles": [{"angle": "Pain-first", "why": "x"}, "junk", {"why": "no name"}], "chosen": "2",
            "image_briefs": ["junk"], "audience": [], "prospects": None}
    monkeypatch.setattr(llm, "chat", lambda *a, **k: (dict(thin), 0.1))
    w, ai = showwork.research("ads", "write me ads", "fitness coaching for busy dads", prof)
    assert ai is True and w["client"].lower() == "busy dads 35 to 50" and "fitness coaching" in w["market"].lower()
    assert w["pains"] == [] and [a["angle"] for a in w["angles"]] == ["Pain-first"] and w["image_briefs"] == []
    md = showwork.section("ads", w) + showwork.context_line(w)
    assert "None" not in md, md
    w2, _ = showwork.research("ads", "write me ads", "", {})                 # nothing in the profile either: it says what to add
    assert "None" not in showwork.section("ads", w2) and "Business profile" in w2["client"]


# ------------------------------------------------------------------ 8. the planner's unknown file kind
@pytest.mark.parametrize("kind", ["website", "auto", "", None, "PDF"])
def test_an_unknown_file_kind_from_the_planner_still_builds_a_file(monkeypatch, kind):
    from operator_ai import system_builder as SB
    seen = {}

    def fake_build(user, text, k, turn=None, sid=None):
        seen["kind"] = k; return {"status": "done", "title": "Doc", "files": [], "text": "Here it is."}
    monkeypatch.setattr(SB, "build", fake_build)

    class T:
        raw_text = ""; said = []; steps = []
        def step(self, sid, **k): self.steps.append(k)
        def say(self, t, **k): self.said.append(t)
        def emit(self, e, **k): pass
    t = T()
    SB.t_system_build(t, "s1", {"kind": kind, "request": "a one page summary of my offer"}, dict(OWNER))
    assert seen["kind"] in SB.KINDS, seen
    assert not [s for s in t.steps if "Error" in str(s.get("detail") or "")]


def test_a_failed_file_build_never_shows_the_error_name(monkeypatch):
    from operator_ai import system_builder as SB

    def boom(*a, **k): raise KeyError("website")
    monkeypatch.setattr(SB, "build", boom)

    class T:
        raw_text = ""; said = []; steps = []
        def step(self, sid, **k): self.steps.append(k)
        def say(self, t, **k): self.said.append(t)
        def emit(self, e, **k): pass
    t = T()
    SB.t_system_build(t, "s1", {"kind": "docx", "request": "a one page summary of my offer"}, dict(OWNER))
    shown = json.dumps(t.steps) + " ".join(t.said)
    assert "KeyError" not in shown and "Error" not in shown, shown
    assert "didn't finish" in shown


# ------------------------------------------------------------------ 9. "what did we do last time"
def test_the_recap_links_each_piece_and_never_says_score_none():
    from operator_ai import member_memory as M
    got = M._shown("Ad pack for busy dads (deliverable #12, /api/mbang/deliverables/12)")
    assert got == "Ad pack for busy dads ([open it](#/deliverables?id=12))"
    assert M._shown("Ad pack (deliverable #3, /api/the programme/deliverables/3)") == "Ad pack ([open it](#/deliverables?id=3))"   # a row the scrub already broke
    old = M._shown("Review of your VSL script: score None/100. Passes 1 of 2 rules.")
    assert "None" not in old and "no score" in old
    assert M._shown("Review of your ad: score 72/100. Good hook.") == "Review of your ad: score 72/100. Good hook."


def test_the_recap_a_member_reads_has_no_raw_address(chat):
    from operator_ai import member_memory as M
    M.ensure()
    M.save(chat.user["username"], "deliverable", "Ad pack for busy dads (deliverable #12, /api/mbang/deliverables/12)", "auto", None, key="dl:12")
    M.save(chat.user["username"], "deliverable", "Review of your VSL script: score None/100. Passes 1 of 2 rules.", "auto", None)
    txt = M.recall_answer(chat.user["username"])
    assert txt and "/api/" not in txt and "None" not in txt, txt
    assert "[open it](#/deliverables?id=12)" in txt


# ------------------------------------------------------------------ 10. removing a client with no name
def test_removing_a_client_with_no_name_asks_which_one(chat):
    from operator_ai import agent

    class T:
        raw_text = "remove the client"; user_text = "remove the client"; tid = None; said = []; cards = []
        def step(self, sid, **k): pass
        def say(self, t, **k): self.said.append(t)
        def emit(self, e, **k): self.cards.append(e)
    t = T()
    out = agent.TOOLS["client_remove"](t, "s1", {"tool": "client_remove"}, chat.user)
    said = " ".join(t.said)
    assert "None" not in said and "Which client" in said, said
    assert out.get("final")
