"""Replays of the exact live conversations from 14 Dec 2026, through the real chat path (threads -> agent.run_turn -> intent -> tool).
The round before had unit tests that passed while the live site failed, so each test here types what the member typed, word for word,
into a real thread in a member workspace and reads what the member would see."""
import contextlib
import datetime as dt
import json

import pytest

from tests.exec_fakes import OWNER, tenant


@pytest.fixture(autouse=True)
def _no_leftover_turns():
    from operator_ai import agent
    yield
    with agent._BL:
        for k in [k for k, t in agent._BUS.items() if t.done]: agent._BUS.pop(k, None)


@pytest.fixture
def chat(monkeypatch):
    """A member workspace (a paying member who owns it) and a function that types one message into a chat and returns the reply row."""
    from operator_ai import agent, db, tenancy, threads, usage
    monkeypatch.setattr(usage, "billed", lambda *a, **k: contextlib.nullcontext())
    t = tenant(practice=False)
    U = dict(OWNER)
    with tenancy.use(t):
        threads.init()

        def say(tid, text):
            threads.add_message(tid, "user", text); mid = threads.add_message(tid, "assistant", "", meta={"agent": 1, "status": "running"})
            agent.run_turn(tid, mid, U, text)
            r = db.q("SELECT text, meta FROM messages WHERE id=?", (mid,), one=True)
            meta = json.loads(r["meta"] or "{}")
            return {"text": r["text"] or "", "meta": meta, "raw": str(r["meta"]), "cards": [e for e in (meta.get("events") or meta.get("blocks") or []) if isinstance(e, dict) and e.get("t") == "card"]}

        say.new = lambda title="chat": threads.create(U, title)
        say.user = U
        yield say


BANNED = ("claude", "gpt", "grok", "anthropic", "openai", "xai", "lesson", "module", "cited", "citation", "sop", "gohighlevel", "highlevel", "ghl", "haynes")
CLINIC = ("physio", "clinic", "injury", "pain_duration", "which area is bothering you")


def banned_in(text):
    import re
    low = str(text).lower()
    return [w for w in BANNED if re.search(r"(?<![a-z])" + re.escape(w) + r"(?![a-z])", low)]


def _goal_checks(chat, r, tid):
    from operator_ai import goal_engine as GE
    assert "Taken on as a goal" in r["text"], r["text"]
    assert "count as success" not in r["text"] and "By when" not in r["text"]
    card = next(c for c in r["cards"] if c["kind"] == "goal_engine")
    assert card["href"] == "#/goal-engine" and card["id"].startswith("ge_")
    assert card["intake"]["success_criteria"] == ["5 new clients"]                       # the member's own number, nothing invented
    when = dt.datetime.fromtimestamp(float(card["deadline"]), dt.timezone.utc)
    assert (when.year, when.month, when.day) == (2027, 1, 31)                          # the member's own date
    goals = GE.list_goals(chat.user)
    assert [g["id"] for g in goals] == [card["id"]]                                    # exactly one goal exists
    v = GE.view(chat.user, card["id"])                                                # what "Open in Goals" loads
    blob = (r["raw"] + json.dumps(v, default=str)).lower()
    assert "[object object]" not in blob and "undefined" not in blob
    assert not [w for w in CLINIC if w in blob], [w for w in CLINIC if w in blob]      # a non-clinic business never gets clinic fields
    assert not banned_in(r["text"])
    assert str((v["intake"].get("business_context") or {}).get("thread")) == str(tid)  # the goal belongs to the chat that made it
    return card


def test_bug1_goal_is_created_after_the_first_answer(chat):
    """Live: 'Can you get me more clients?' -> deadline question -> 'By 31 January 2027, 5 new clients.' -> asked for the number AGAIN."""
    tid = chat.new()
    r = chat(tid, "Can you get me more clients?")
    assert "By when" in r["text"] and not r["cards"]
    r = chat(tid, "By 31 January 2027, 5 new clients.")
    card = _goal_checks(chat, r, tid)
    # the member's third live message, sent after the goal exists, shows the same goal and never starts another or another builder
    r = chat(tid, "5 new clients in total by 31 January 2027.")
    assert "already recorded" in r["text"] and [c["id"] for c in r["cards"] if c["kind"] == "goal_engine"] == [card["id"]]
    from operator_ai import goal_engine as GE
    assert len(GE.list_goals(chat.user)) == 1


def test_bug1_goal_is_created_from_the_second_live_wording(chat):
    tid = chat.new()
    chat(tid, "Can you get me more clients?")
    r = chat(tid, "5 new clients in total by 31 January 2027.")
    _goal_checks(chat, r, tid)


def test_bug1_two_separate_answers_also_create_the_goal_and_nothing_is_invented(chat):
    from operator_ai import goal_engine as GE
    tid = chat.new()
    chat(tid, "Can you get me more clients?")
    r = chat(tid, "By 31 January 2027")
    assert "count as success" in r["text"] and not GE.list_goals(chat.user)             # no number yet: asked, not invented
    r = chat(tid, "5 new clients")
    _goal_checks(chat, r, tid)


def test_bug1_an_unrelated_number_is_never_taken_as_the_target(chat):
    from operator_ai import goal_engine as GE
    tid = chat.new()
    chat(tid, "Can you get me more clients?")
    r = chat(tid, "By 31 January 2027")
    assert not GE.list_goals(chat.user)
    other = chat.new("another chat")                                                   # the pending question stays in its own chat
    r = chat(other, "5 new clients")
    assert "Taken on as a goal" not in r["text"] and not GE.list_goals(chat.user)


def test_checklist_a_advice_question_gets_an_answer_and_no_goal(chat):
    from operator_ai import goal_engine as GE
    tid = chat.new()
    r = chat(tid, "What should I change first this week?")
    assert r["text"].strip() and not [c for c in r["cards"] if c["kind"] in ("goal_engine", "goal")]
    assert "By when" not in r["text"] and not GE.list_goals(chat.user)


NAME = "DEMO Zorblax Fictional Coaching Test Co"
STRANGERS = [
    {"title": "Jane Smith - Business Coach - Coaching Co | LinkedIn", "url": "https://www.linkedin.com/in/jane-smith-coach-1a2b3c", "snippet": "Business coach. Test and demo of coaching programmes."},
    {"title": "Mark Coach (@markcoach) / X", "url": "https://x.com/markcoach", "snippet": "Coaching founders. Fictional stories, real results."},
    {"title": "Top 10 coaching companies to watch", "url": "https://blog.example.org/top-coaching-companies", "snippet": "A test of the best coaching company demo days."},
    {"title": "Coach Dan (@coachdan) on Instagram", "url": "https://www.instagram.com/coachdan/", "snippet": "Coaching test co"},
]
ON_TARGET = [
    {"title": "Zorblax Fictional Coaching Test Co | Home", "url": "https://zorblax-demo.example.org/", "snippet": "DEMO Zorblax Fictional Coaching Test Co: a made-up coaching business used for testing."},
    {"title": "Zorblax Coaching reviews", "url": "https://reviews.example.org/zorblax-coaching", "snippet": "Reviews of Zorblax."},
]


@pytest.fixture
def fake_web(monkeypatch):
    """The open web as the live run saw it: a rare business name for which the search engine mostly returns strangers."""
    from operator_ai import browser_service as bs, client_memory as CM, grok_web, public_profiles as pp
    box = {"searches": [], "read_profiles": [], "raise": None}

    def search(q, n=6, retries=1):
        box["searches"].append(q)
        if box["raise"]: raise box["raise"]
        return [dict(x) for x in (ON_TARGET[:1] + STRANGERS[:2] + ON_TARGET[1:] + STRANGERS[2:])][: max(n, 6)]

    def get(url, **kw):
        raise bs.BrowseError("not reachable in the test", "fetch")

    def read_profile(url, platform=None, **kw):
        box["read_profiles"].append(url)
        return {"platform": platform, "handle": "x", "seen": "public page", "facts": [], "posts": [], "limits": [], "sources": [{"title": "profile", "url": url}]}

    monkeypatch.setattr(bs, "search", search); monkeypatch.setattr(bs, "_get", get)
    monkeypatch.setattr(bs, "fetch", lambda u, **kw: None); monkeypatch.setattr(pp, "read_profile", read_profile)
    monkeypatch.setattr(grok_web, "enabled", lambda: False)
    monkeypatch.setattr(CM, "SYNC", True); monkeypatch.setattr(CM, "SEARCH", lambda q: search(q)); monkeypatch.setattr(CM, "FETCH", lambda u: None)
    return box


def _client_checks(chat, r, fake_web):
    """Checklist c: exact name, status done, only relevant sources, on the Clients list, no banned words."""
    from operator_ai import client_memory as CM
    assert "hit a problem" not in r["text"] and "stopped" not in r["text"], r["text"]
    assert "prior context" not in r["raw"]
    listed = CM.list_clients(chat.user)
    assert [c["name"] for c in listed] == [NAME]                                       # the exact quoted name, once
    assert listed[0]["research_status"] == "done" and listed[0]["dossier"]
    full = CM.get(chat.user, listed[0]["id"])
    urls = [s.get("url") for s in full["sources"]] + [s.get("url") for s in full["profile"]["dossier"]["sources"]]
    shown = [it["url"] for c in r["cards"] if c["kind"] == "web" for it in c["items"]]
    for u in urls + shown:
        assert "zorblax" in u.lower(), u                                               # nothing about anyone else
    for stranger in STRANGERS:
        assert stranger["url"] not in r["raw"] and stranger["url"] not in json.dumps(full, default=str)
    assert not any("linkedin.com/in" in u or "x.com/" in u or "instagram.com" in u for u in fake_web["read_profiles"])   # a stranger's profile is never opened
    assert urls and shown
    assert not banned_in(r["text"]), banned_in(r["text"])
    assert not banned_in(json.dumps(CM.list_clients(chat.user)))
    return full


def test_bug2_a_quoted_client_name_is_saved_exactly(chat, fake_web):
    """Live: 'Research the business "DEMO Zorblax Fictional Coaching Test Co" and add it as a client.' saved '... Test Co add it as'."""
    tid = chat.new()
    r = chat(tid, f'Research the business "{NAME}" and add it as a client.')
    assert f"I'll research {NAME} across" in r["text"] and "add it as" not in r["text"]
    assert not banned_in(r["raw"]), banned_in(r["raw"])                                # the confirm card too ("cited" was in it)
    r = chat(tid, "Yes, start the research")
    _client_checks(chat, r, fake_web)
    assert f"{NAME} is on your Clients page" in r["text"]


def test_bug2_names_without_quotes_lose_the_trailing_instruction():
    from operator_ai import deep_research as DR
    from operator_ai.areas import clients as clients_area
    for t in (f"Research the business {NAME} and add it as a client.", f"research {NAME} then add them as a client",
              f"Research {NAME}, add it as a client", f"Research {NAME} and add it to my clients list"):
        assert DR.parse_target(t)["name"] == NAME, t
    for t in (f'Add a new client: "{NAME}". Research them.', f"Add a new client: “{NAME}”… Research them."):
        assert DR.parse_target(t)["name"] == NAME, t
        tool, args = clients_area.parse(t, OWNER)
        assert tool == "client_add" and args["name"] == NAME and not args.get("note"), args


def test_bug3_add_then_research_finishes_and_never_researches_a_stand_in(chat, fake_web):
    """Live: 'Add a new client: "DEMO Zorblax..."... Research them.' -> 'The research hit a problem and stopped', then a retry that
    offered to research 'or from prior context'."""
    tid = chat.new()
    r = chat(tid, f'Add a new client: "{NAME}". Research them.')
    assert f"I'll research {NAME} across" in r["text"]
    r = chat(tid, "Yes, start the research")
    _client_checks(chat, r, fake_web)


def test_bug3_when_nothing_public_matches_the_research_still_finishes_with_no_sources(chat, fake_web, monkeypatch):
    """The crash: every result was about someone else, the filter dropped them, and the write-up indexed a source that was not there."""
    from operator_ai import client_memory as CM
    monkeypatch.setitem(globals(), "ON_TARGET", [])
    tid = chat.new()
    chat(tid, f'Add a new client: "{NAME}". Research them.')
    r = chat(tid, "Yes, start the research")
    assert "hit a problem" not in r["text"] and "stopped" not in r["text"]
    assert "No public page matched this business" in r["text"]
    c = CM.list_clients(chat.user)[0]
    assert c["name"] == NAME and c["research_status"] == "done" and c["sources"] == 0
    for stranger in STRANGERS: assert stranger["url"] not in r["raw"]


def test_bug3_a_real_failure_is_explained_once_and_is_not_replanned(chat, fake_web, monkeypatch):
    from operator_ai import agent, agent_loop, client_memory as CM, deep_research as DR
    def boom(*a, **k): raise RuntimeError("search backend down")
    monkeypatch.setattr(DR, "run", boom)
    replans = []
    monkeypatch.setattr(agent_loop, "_replan", lambda *a, **k: (replans.append(1), ([{"tool": "deep_research", "target": "the client or from prior context"}], ""))[1])
    tid = chat.new()
    chat(tid, f'Add a new client: "{NAME}". Research them.')
    r = chat(tid, "Yes, start the research")
    assert not replans                                                                  # no automatic retry with a guessed target
    assert "prior context" not in r["raw"] and "hit a problem" not in r["text"]
    assert f"I've added {NAME} to your clients" in r["text"] and "nothing was charged" in r["text"]
    c = CM.list_clients(chat.user)[0]
    assert c["name"] == NAME and c["research_status"] == "failed"                       # said plainly; never 'running' for ever
    # and if a planner does hand over a stand-in, the member's own message is used, or the member is asked: it is never researched
    from tests.test_entry_points_wiring import FakeTurn
    turn = FakeTurn(tid, f'Research "{NAME}"')
    agent.TOOLS["deep_research"](turn, "s1", {"tool": "deep_research", "target": "the client or from prior context"}, chat.user)
    assert NAME in turn.questions[0][0] and "prior context" not in turn.questions[0][0]
    turn = FakeTurn(tid, "try that again")
    agent.TOOLS["deep_research"](turn, "s1", {"tool": "deep_research", "target": "or from prior context"}, chat.user)
    assert turn.questions[0][0].startswith("Who should I research?")


def test_bug4_every_research_path_drops_people_who_are_not_the_business(chat, fake_web):
    """Live: research sources still listed unrelated real people's LinkedIn and X profiles."""
    from operator_ai import client_memory as CM, deep_research as DR
    target = DR.parse_target(f'research "{NAME}"')
    assert [s["url"] for s in DR.relevant_sources(STRANGERS + ON_TARGET, target)] == [s["url"] for s in ON_TARGET]
    # path 1: the research engine itself
    out = DR.run(f'research "{NAME}"', budget_s=40, kb=lambda *a: [], synth=lambda *a: ("brief", "facts"))
    assert out["sources"] and all("zorblax" in s["url"] for s in out["sources"])
    # path 2: the client record's own background research (add client -> public research)
    c, _ = CM.add(chat.user, NAME, None, research=True)
    c = CM.get(chat.user, c["id"])
    blob = json.dumps(c, default=str)
    assert c["research_status"] == "done"
    for stranger in STRANGERS: assert stranger["url"] not in blob
    assert all("zorblax" in s["url"] for s in c["sources"] if s.get("url"))
    assert not c["profile"]["dossier"].get("socials")                                   # the strangers' social profiles are not 'their socials'
    # path 3: a dossier attached from anywhere is filtered on the way in
    c = CM.attach_dossier(chat.user, c["id"], "They coach founders.", STRANGERS + ON_TARGET)
    assert [s["url"] for s in c["sources"]] == [s["url"] for s in ON_TARGET]
    # a business with a website keeps its own pages and its own company profile
    acme = {"name": "Acme Growth", "domain": "acmegrowth.co.uk"}
    assert DR.source_on_target({"url": "https://acmegrowth.co.uk/pricing", "title": "Pricing"}, acme)
    assert DR.source_on_target({"url": "https://www.linkedin.com/company/acme-growth", "title": "Acme Growth | LinkedIn"}, acme)
    assert not DR.source_on_target({"url": "https://www.linkedin.com/in/sam-growth-hacker", "title": "Sam P - Growth marketer"}, acme)


# ---- bug 6: "Build my webinar, including the slide deck." skipped every question and made a generic deck titled "****" ----
WEBINAR_ASK = "Build my webinar, including the slide deck."
W_OFFER = "The Zorblax Growth Sprint, a 12-week coaching programme"
W_WHO = "Fictional zorblax breeders with fewer than 10 buyers a month"
W_RESULT = "They get 10 new buyers a month"
W_PAIN = "Posting every day and nobody enquires"


def _built(r):
    return [e for e in (r["meta"].get("events") or []) if isinstance(e, dict) and e.get("t") == "deliverable"]


def test_bug6_the_webinar_ask_goes_to_the_webinar_builder_and_asks_first(chat):
    from operator_ai import system_builder as SB, workers
    workers.init()
    assert SB.kind_of(WEBINAR_ASK) is None                        # never the generic file builder (the 7-second generic deck)
    assert SB.kind_of("Make me a slide deck for my offer") == "pptx"   # an ordinary deck ask is still a file build
    tid = chat.new()
    r = chat(tid, WEBINAR_ASK)
    assert "What do you sell" in r["text"], r["text"]
    assert not _built(r) and not [c for c in r["cards"] if c.get("kind") == "files"], r["raw"][:600]   # nothing built before the answers


def test_bug6_plain_answers_are_taken_and_the_deck_is_full_specific_and_the_same_in_every_format(chat, tmp_path, monkeypatch):
    import re
    from pptx import Presentation
    from operator_ai import db, full_build, workers
    monkeypatch.setattr(full_build, "FILES", tmp_path / "deliverable_files")
    workers.init()
    tid = chat.new()
    r = chat(tid, WEBINAR_ASK); assert "What do you sell" in r["text"]
    r = chat(tid, W_OFFER); assert "Who exactly is this for" in r["text"] and not _built(r), r["text"]
    r = chat(tid, W_WHO); assert "What result do they get" in r["text"] and not _built(r), r["text"]
    r = chat(tid, W_RESULT)                                       # the live failure: a plain answer here must be taken and the flow goes on
    assert "What result do they get" not in r["text"] and "What do they most want to avoid" in r["text"] and not _built(r), r["text"]
    r = chat(tid, W_PAIN)
    dl = _built(r); assert len(dl) == 1, r["text"]
    for q in ("What do you sell", "Who exactly", "What result", "most want to avoid"): assert q not in r["text"], r["text"]   # no question asked twice
    prof = workers.get_profile(chat.user["username"])["data"]
    assert prof["offer"] == W_OFFER and prof["avatar"] == W_WHO and prof["result"] == "10 new buyers a month" and prof["pain"] == W_PAIN
    d = dl[0]
    assert d["deck"] and d["deck_pdf"] and d["deck_html"] and d["deck_slides"] >= 20, d
    assert f"{d['deck_slides']} slides" in r["text"] and "PowerPoint, PDF and a browser view" in r["text"], r["text"]
    assert not banned_in(r["text"]), banned_in(r["text"])
    meta = json.loads(db.q("SELECT meta FROM deliverables WHERE id=?", (d["id"],), one=True)["meta"])
    key = meta["deck"].get("dir") or meta["key"]
    prs = Presentation(str(full_build.file_path(key, "deck.pptx")))
    pdf = full_build.file_path(key, "deck.pdf").read_bytes()
    html = full_build.file_path(key, "deck.html").read_text(encoding="utf-8")
    texts = ["\n".join(sh.text_frame.text for sh in s.shapes if sh.has_text_frame) for s in prs.slides]
    n = len(prs.slides)
    assert n >= 20 and n == d["deck_slides"] == html.count("<section") == len(re.findall(rb"/Type /Page\b", pdf)), (n, d["deck_slides"])   # PPTX = PDF = HTML
    title = "How fictional zorblax breeders with fewer than 10 buyers a month get 10 new buyers a month"
    assert title in texts[0] and title.replace("&", "&amp;") in html                      # a real title from the member's answers
    blob = "\n".join(texts)
    assert "****" not in blob and "The result they want" not in blob and "the people you serve" not in blob and "how you help them" not in blob
    assert W_OFFER in blob and "nobody enquires" in blob                                   # their offer by its own name, their problem in their words
    # the same words on every slide of the HTML and the PPTX
    import html as H
    hh = [H.unescape(x) for x in re.findall(r"<h2>(.*?)</h2>", html)]
    assert len(hh) == n and all(hh[i] in texts[i] for i in range(n))
    # nothing invented: no first-person story, no testimonial, no income figure, no offer name the member did not give
    low = blob.lower()
    for bad in ("when i started", "my client ", "one of my clients", "testimonial", "i was broke", "£", "$", "%", "revenue", "six figure", "6-figure"):
        assert bad not in low, bad
    assert not banned_in(blob), banned_in(blob)


def test_bug6_a_generic_deck_has_one_pdf_page_per_slide_and_never_an_empty_title(monkeypatch):
    import re
    from operator_ai import system_builder as SB, pdfout
    spec = {"title": "****", "ai": True, "slides": [{"title": f"Point {i}", "bullets": ["One clear point", "A second point"]} for i in range(1, 11)]}
    pdf = pdfout.slides_pdf(spec["slides"], "Offer overview")
    assert pdf.startswith(b"%PDF-1.4") and len(re.findall(rb"/Type /Page\b", pdf)) == 10      # was a 2-page outline for a 10-slide deck
    t = tenant(practice=False)
    from operator_ai import tenancy
    with tenancy.use(t):
        monkeypatch.setattr(SB, "doc_spec", lambda text, ground, kind: dict(spec))
        monkeypatch.setattr(SB, "grounding", lambda text, k=2: [])
        out = SB.build(dict(OWNER), "Make me a slide deck for my offer overview", "pptx")
    assert out["status"] == "done" and re.search(r"[A-Za-z]", out["title"]) and "*" not in out["title"], out["title"]
    assert "10 slides" in out["text"] and [f["fmt"] for f in out["files"]] == ["PPTX", "PDF", "Preview"]


# ---- bug 8: "Open example.org and tell me the heading" stopped with "I was going round in circles" after it already had the answer ----
class _ExampleOrg:
    """A browser that opens example.org (no network): the real page's title, heading and text."""
    opened = []
    def __init__(self, profile): self.u = "about:blank"; self.gotos = _ExampleOrg.opened
    def url(self): return self.u
    def goto(self, url):
        from operator_ai.agentpc import browser_session as BS
        BS.guard(url); self.gotos.append(url); self.u = url; return url
    def detect(self): return []
    def observe(self):
        return {"url": self.u, "title": "Example Domain", "fields": [],
                "text": "Example Domain\nThis domain is for use in documentation examples without needing permission. Avoid use in operations.\nLearn more"}
    def controls(self): return [{"ref": 1, "kind": "link", "tag": "a", "label": "Learn more", "href": "https://iana.org/domains/example"}]
    def masked_png(self): return b"\x89PNG\r\n\x1a\nFAKE"
    def student_jpeg(self): return b"\xff\xd8\xffFAKE"
    def focused_sensitive(self): return False
    def agent_fill(self, sel, val): raise AssertionError("nothing is typed in a read-only task")
    def agent_click(self, sel): raise AssertionError("nothing is pressed in a read-only task")
    def wait_url(self, contains, timeout_ms=4000): return contains in self.u
    def close(self): pass


def _web_task(chat, monkeypatch, decide):
    import time
    from operator_ai.agentpc import browser_session as BS, web_agent as WA, sandbox as sb
    from operator_ai import browser_service as bsafe
    monkeypatch.setattr(bsafe, "_resolve", lambda host: {"93.184.216.34"})
    monkeypatch.setattr(WA, "enabled", lambda: True)
    monkeypatch.setattr(WA, "llm_decide", decide)
    monkeypatch.setattr(WA, "vision_reader", lambda goal: (lambda s, name, png: None))
    monkeypatch.setattr(BS.MANAGER, "driver_factory", _ExampleOrg); BS.MANAGER.reset(); WA._Q.clear()
    _ExampleOrg.opened.clear()
    emitted = []; real = BS.MANAGER._emit
    monkeypatch.setattr(BS.MANAGER, "_emit", lambda s, kind, summary, key=None, **kw: (emitted.append((kind, summary, kw.get("final"))), real(s, kind, summary, key=key, **kw))[1])
    tid = chat.new("web task"); other = chat.new("another chat")
    r = chat(tid, "Open example.org and tell me the heading")
    assert "Started in your browser on **example.org**" in r["text"], r["text"]
    s = BS.MANAGER.current(sb.who(), chat.user["username"]); assert s is not None
    end = time.time() + 20
    while s.state not in BS.TERMINAL and time.time() < end: time.sleep(0.05)
    assert s.state in BS.TERMINAL, s.state
    s.emitted = emitted
    return s, r, tid, other


def test_bug8_the_web_task_answers_as_soon_as_the_page_shows_the_heading(chat, monkeypatch):
    from operator_ai.agentpc import browser_session as BS, web_agent as WA
    asked = []
    def decide(system, prompt):   # what the live model did: open the page again instead of answering, until told it is already there
        asked.append(prompt)
        if WA.ALREADY_HERE.strip()[:40] in prompt: return {"do": "done", "summary": "The heading on example.org is \"Example Domain\"."}
        return {"do": "goto", "url": "https://example.org/", "why": "open the page"}
    try:
        s, r, tid, other = _web_task(chat, monkeypatch, decide)
        assert s.summary == "The heading on example.org is \"Example Domain\".", s.summary
        assert "round in circles" not in (s.summary or "") and not getattr(s, "unfinished", None)
        assert len(asked) == 2, len(asked)                                  # one look at the page, one nudge: no wasted steps
        assert len(_ExampleOrg.opened) == 1, _ExampleOrg.opened               # the page was opened once, not again and again
        kinds = [k for k, _t, _f in s.emitted]
        assert "outcome_verified" in kinds and "outcome_unknown" not in kinds, kinds
        assert any(k == "observation" and "Example Domain" in t for k, t, _f in s.emitted)   # the answer is what the member is shown
    finally:
        BS.MANAGER.reset()


def test_bug8_a_model_that_never_says_done_still_ends_with_the_answer_not_a_loop_message(chat, monkeypatch):
    from operator_ai.agentpc import browser_session as BS, web_agent as WA
    def decide(system, prompt):
        if system == WA.SUM_SYS: return {"do": "done", "summary": "The heading is \"Example Domain\" (https://example.org/)."}
        return {"do": "goto", "url": "https://example.org/", "why": "open the page"}
    try:
        s, r, tid, other = _web_task(chat, monkeypatch, decide)
        assert "Example Domain" in s.summary and "round in circles" not in s.summary and "couldn't finish" not in s.summary, s.summary
        assert not getattr(s, "unfinished", None)                           # a read-only task answered from the page read is finished
        finals = [(k, t) for k, t, f in s.emitted if f]
        assert finals and finals[-1][0] == "outcome_verified" and "Stopped before the task was finished" not in json.dumps(finals), finals
    finally:
        BS.MANAGER.reset()


# ---- bug 12: the whole-system hunt (found by typing everyday messages into a member chat) ----

def test_hunt_a_statement_with_every_day_is_not_a_schedule(chat):
    """Live hunt: 'They post every day and nobody enquires' (the member describing the problem) made a daily 9am job."""
    from operator_ai import agent_schedules
    stored = lambda: len(agent_schedules.items(chat.user["username"]))
    for said in ("They post every day and nobody enquires",
                 "My clients post every day and still nobody enquires",
                 "I email my list every week and get no replies",
                 "We check in with our leads every Monday but they go quiet"):
        r = chat(chat.new(), said)
        assert not [c for c in r["cards"] if c.get("kind") == "schedule"], (said, r["text"])
        assert "First one lands" not in r["text"] and agent_schedules.parse(said) is None, said
        assert not banned_in(r["text"]), (said, banned_in(r["text"]))
    assert stored() == 0                                                                 # nothing was stored
    # a real request still schedules, word for word as before
    for said, when in (("Every day at 8am send me 3 content ideas", "Every day at 08:00"),
                       ("Remind me every Monday at 9am to review my leads", "Every Monday at 09:00"),
                       ("I want you to send me a summary of my numbers every Friday at 4pm", "Every Friday at 16:00"),
                       ("Can you send me my leads report every week?", "Every")):
        r = chat(chat.new(), said)
        assert [c for c in r["cards"] if c.get("kind") == "schedule"] and when in r["text"], (said, r["text"])
    assert stored() == 4


def test_hunt_an_advice_question_with_get_more_is_not_a_goal(chat):
    """Live hunt: 'What should I post every day to get more enquiries?' was answered with 'By when do you want this?' (goal setup)."""
    from operator_ai import goal_engine as GE
    for said in ("What should I post every day to get more enquiries?",
                 "What should I change on my page to get more clients?",
                 "Which platform should I use to find more leads?",
                 "Should I post more to get more bookings?"):
        tid = chat.new()
        r = chat(tid, said)
        assert "By when do you want this" not in r["text"] and "Taken on as a goal" not in r["text"], (said, r["text"])
        assert not [c for c in r["cards"] if c.get("kind") in ("goal_engine", "schedule")], (said, r["cards"])
        assert GE.advice_not_goal(said) and not GE.chat_pending(tid, chat.user), said
        assert not banned_in(r["text"]), (said, banned_in(r["text"]))
    assert GE.list_goals(chat.user) == []
    # asking for it to be done still starts goal setup
    assert not GE.advice_not_goal("Can you get me more clients?")
    assert not GE.advice_not_goal("What I need: can you get me 5 new clients by 31 January 2027?")   # a count and a date: a goal
    r = chat(chat.new(), "Can you get me more clients?")
    assert "By when do you want this" in r["text"], r["text"]


def test_hunt_asking_for_a_phone_call_never_names_the_crm(chat):
    """Live hunt: 'Can you call my client for me?' answered '... through your own CRM (HighLevel) ...'."""
    import pathlib
    for said in ("Can you call my client for me?", "Phone my leads for me", "Call my new lead and book them in"):
        r = chat(chat.new(), said)
        assert not banned_in(r["text"]), (said, banned_in(r["text"]), r["text"])
        assert "[object Object]" not in r["text"] and "undefined" not in r["text"]
    root = pathlib.Path(__file__).resolve().parent.parent / "operator_ai"
    for name in ("launch_soon.py", "job_noun.py"):                                    # the replies members get word for word
        src = (root / name).read_text(encoding="utf-8")
        assert "(HighLevel)" not in src and "(GoHighLevel)" not in src and "(GHL)" not in src, name
        assert not [ln for ln in src.splitlines() if "turn.say(" in ln and banned_in(ln)], name



def test_hunt_a_webinar_build_that_names_the_slides_asks_first_and_never_schedules(chat):
    """Live hunt (typed into the app): 'Build me a webinar and the slide deck for it' built four hosted pages, picked a date
    ('Scheduled Thursday ...') and answered 'Done.': no questions, and no deck the member asked for."""
    from operator_ai import webinar_system as WS
    for said in ("Build me a webinar and the slide deck for it",
                 "Can you build me a webinar with the slides?",
                 "Create a webinar for my coaching offer with a slide deck"):
        r = chat(chat.new(), said)
        assert "What do you sell" in r["text"], (said, r["text"])               # the webinar build asks its questions first
        assert not [c for c in r["cards"] if c.get("kind") in ("site", "webinar_run", "goal_engine", "schedule")], (said, r["cards"])
        assert "Scheduled" not in r["raw"] and "Done." != r["text"].strip(), said
        assert not banned_in(r["text"])
    assert WS.mine(chat.user) == []                                                 # no webinar event was created or dated
    # asking for it to be hosted or run still starts the hosted webinar, as before
    r = chat(chat.new(), "Run a webinar on lead generation for my coaching offer")
    assert "What do you sell, in one line" not in r["text"] and "webinar" in r["text"].lower(), r["text"]


def test_hunt_can_you_build_me_a_webinar_is_a_build_not_a_goal(chat):
    """Live hunt: 'Can you build me a webinar?' was answered 'By when do you want this?' (goal setup)."""
    from operator_ai import goal_engine as GE
    for said in ("Can you build me a webinar?", "Can you make me an ad?", "Could you write me a welcome email?", "Can you create a landing page for my offer?"):
        tid = chat.new()
        r = chat(tid, said)
        assert "By when do you want this" not in r["text"] and "Taken on as a goal" not in r["text"], (said, r["text"])
        assert GE.build_not_goal(said) and not GE.chat_pending(tid, chat.user), said
        assert not [c for c in r["cards"] if c.get("kind") == "goal_engine"], said
        assert not banned_in(r["text"]), (said, banned_in(r["text"]))
    assert GE.list_goals(chat.user) == []
    r = chat(chat.new(), "Can you build me a webinar?")
    assert "What do you sell" in r["text"], r["text"]                           # the webinar build's first question
    # outcomes are still goals: with or without a build verb, a count and a date of the member's own make it one
    assert not GE.build_not_goal("Can you get me more clients?") and not GE.build_not_goal("Can you book me 5 calls?")
    assert not GE.build_not_goal("Build me a funnel that gets 5 new clients by 31 January 2027")
    for said in ("Can you get me more clients?", "Can you book me 5 calls?"):
        r = chat(chat.new(), said)
        assert "By when do you want this" in r["text"], (said, r["text"])
    # an answer to the goal's own pending question is never read as a build request
    tid = chat.new()
    r = chat(tid, "Can you get me more clients?"); assert "By when do you want this" in r["text"]
    r = chat(tid, "By 31 January 2027, 5 new clients.")
    assert "Taken on as a goal" in r["text"], r["text"]
