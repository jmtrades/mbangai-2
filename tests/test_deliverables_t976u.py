"""t976u (Junior, 6 Dec: "there are loads of errors like that"): deliverable asks that came back half-done on live.
A. 'set up a booking calendar so leads can book a call' opened the Google Calendar OAuth paste card; it is the booking page build.
B. 'check out my funnel <link> and tell me what to fix' started a paid browser task; a feedback ask on a link is the free link review.
C. a slide deck came back as a PPTX download only; it now also has a viewable slide preview and a PDF."""
import contextlib
import re

import pytest


@pytest.fixture(autouse=True)
def _no_leftover_turns():
    from operator_ai import agent
    yield
    with agent._BL:
        for k in [k for k, t in agent._BUS.items() if t.done]: agent._BUS.pop(k, None)


@pytest.mark.parametrize("t", ["set up a booking calendar so leads can book a call", "build a booking system for my clinic",
                               "make a page so people can book a call with me", "I need a scheduler for discovery calls"])
def test_booking_calendar_is_the_booking_page(t):
    from operator_ai import site_ask as S
    assert S.kind(t) == "booking"


@pytest.mark.parametrize("t", ["connect my google calendar", "set up my booking calendar with calendly", "connect my booking calendar",
                               "sync my outlook calendar so clients can book"])
def test_calendar_connect_asks_stay_connect(t):
    from operator_ai import site_ask as S
    assert S.kind(t) != "booking"


def _setup(tmp_path, monkeypatch, role="owner"):
    monkeypatch.setenv("OPERATOR_DATA_DIR", str(tmp_path)); monkeypatch.setenv("OPERATOR_DRAFT_PREVIEW_OPEN", "1")
    from operator_ai import agent, db, threads, usage, member_context
    monkeypatch.setattr(agent, "_paying", lambda: False)
    monkeypatch.setattr(usage, "billed", lambda *a, **k: contextlib.nullcontext())
    monkeypatch.setattr(member_context, "profile", lambda u: {"business_name": "Calm Flow Yoga", "offer": "beginner classes", "avatar": "new mums"})
    U = {"username": "qa-deliv-t976u", "role": role}
    threads.init()

    def turn(tid, text):
        threads.add_message(tid, "user", text); mid = threads.add_message(tid, "assistant", "", meta={"agent": 1, "status": "running"})
        agent.run_turn(tid, mid, U, text)
        return db.q("SELECT text, meta FROM messages WHERE id=?", (mid,), one=True)
    return U, threads, turn


@pytest.mark.parametrize("role", ["owner", "client"])
def test_booking_calendar_builds_pages_not_the_oauth_card(tmp_path, monkeypatch, role):
    U, threads, turn = _setup(tmp_path, monkeypatch, role)
    tid = threads.create(U, "QA TEST booking t976u")
    r = turn(tid, "set up a booking calendar so leads can book a call")
    meta = str(r["meta"])
    assert "ex_connect" not in meta and "refresh_token" not in meta
    assert '"site_build"' in meta or "site_build" in meta
    assert re.search(r"/s/[0-9a-f]+/", r["text"] or "") or "credits" in (r["text"] or "")


@pytest.mark.parametrize("t", ["check out my funnel https://mysite.com/optin and tell me what to fix",
                               "look at my VSL https://www.youtube.com/watch?v=abc and give feedback",
                               "look at this ad https://example.com/ad thoughts?"])
def test_link_feedback_is_not_a_browser_task(t):
    from operator_ai import off_topic as O
    from operator_ai.agentpc import web_agent as W
    assert not O.explicit_web_ask(t)
    assert W.early(t, None, {"username": "x", "role": "owner"}) is None


@pytest.mark.parametrize("t", ["go to https://bbc.co.uk and check the weather", "open amazon.com and buy me a kettle",
                               "open my site mysite.com and fill in the form", "use my browser to open gov.uk"])
def test_real_web_tasks_still_start(t):
    from operator_ai import off_topic as O
    assert O.explicit_web_ask(t)


def test_deck_has_preview_and_pdf(tmp_path, monkeypatch):
    monkeypatch.setenv("OPERATOR_DATA_DIR", str(tmp_path))
    from operator_ai import system_builder as SB
    spec = {"title": "Pitch: Calm Flow Yoga", "ai": True, "slides": [{"title": "Calm Flow Yoga", "bullets": ["Beginner classes for new mums"]},
            {"title": "What you get", "bullets": ["Weekly classes", "Breathing plan <b>"]}]}
    monkeypatch.setattr(SB, "doc_spec", lambda text, ground, kind: spec)
    monkeypatch.setattr(SB, "grounding", lambda text: [])
    res = SB.build({"username": "qa"}, "make me a slide deck", "pptx")
    fmts = [f["fmt"] for f in res["files"]]
    assert fmts == ["PPTX", "PDF", "Preview"]
    html = SB.deck_preview_html(spec).decode()
    assert "What you get" in html and "&lt;b&gt;" in html and html.count("<section") == 2
    m = SB._root() / res["build"]
    assert (m / [f["name"] for f in res["files"] if f["fmt"] == "PDF"][0]).read_bytes()[:4] == b"%PDF"


def test_content_calendar_hooks_are_not_repeated_word_for_word():
    """D. a 30-day calendar repeated the same 4 hooks every week ('I built this for people I work with: Website: ...')."""
    from operator_ai import content_engine as CE
    prof = {"offer": "12-week coaching", "avatar": "busy dads", "result": "getting fit"}
    p_asset = {"key": "asset", "label": "Show the work: Website: Demo Fitness Coaching", "asset": "a1"}
    hooks = [CE.script_for({**p, "round": r}, prof)["hook"] for p in (p_asset, {"key": "teach", "label": "t"}, {"key": "invite", "label": "i"}) for r in range(4)]
    assert len(set(hooks)) == len(hooks)
    assert not any("Website:" in h for h in hooks)
    assert CE.script_for({"key": "teach", "label": "t"}, prof)["hook"] == "One thing most busy dads get wrong about getting fit."


@pytest.mark.parametrize("ask,title", [("download my VSL script as a word doc", "VSL script: fitness coaching"),
                                       ("export my 5 email sequence as a PDF", "5-email sequence (draft)")])
def test_download_a_saved_piece_as_word_or_pdf(tmp_path, monkeypatch, ask, title):
    """E. 'download my VSL script as a word doc' was answered "I can't generate downloadable Word docs"; 'export my emails as a PDF'
    wrote a new sequence with no file. Both are the saved piece as DOCX + PDF + preview."""
    U, threads, turn = _setup(tmp_path, monkeypatch, "owner")
    from operator_ai import mbang, db
    mbang.init()
    db.x("INSERT INTO deliverables(owner,skill,title,request,markdown,created,meta) VALUES(?,?,?,?,?,?,?)",
         (U["username"], "copywriter", "VSL script: fitness coaching", "vsl", "# VSL script: fitness coaching\n\n**Hook:** Busy dad?\n\n- Point one\n", 1.0, "{}"))
    db.x("INSERT INTO deliverables(owner,skill,title,request,markdown,created,meta) VALUES(?,?,?,?,?,?,?)",
         (U["username"], "email_sequence", "5-email sequence (draft)", "emails", "# 5-email sequence (draft)\n\n## Email 1\n**Subject:** Hi\n\nBody\n", 2.0, "{}"))
    tid = threads.create(U, "QA TEST export t976u")
    r = turn(tid, ask)
    meta, text = str(r["meta"]), r["text"] or ""
    assert "deliverable_export" in meta and ".docx" in meta and ".pdf" in meta and "/view/" in meta
    assert title in text and "can't" not in text.lower()


def test_export_ask_without_a_saved_piece_falls_through():
    from operator_ai import deliverable_export as DX
    assert DX.wants("download my VSL script as a word doc")
    assert not DX.wants("make me a proposal document as a PDF") and not DX.wants("export my leads as a csv")
    assert not DX.wants("write a new VSL script and export it as a PDF")
    B = DX.md_blocks("# T\n\n## Email 1\n**Subject:** Hi\n- a\n1. b\n- [ ] c", "T")
    assert B == [("h1", "T"), ("h2", "Email 1"), ("p", "Subject: Hi"), ("li", "a"), ("li", "b"), ("check", "c")]


@pytest.mark.parametrize("t", ["make me a proposal document for a corporate wellness client as a PDF",
                               "write a proposal for a corporate wellness client as a pdf", "make me a client onboarding pack"])
def test_document_asks_build_files(t):
    """K. 'make me a proposal document ... as a PDF' came back as copy in the chat with a cut-off title and no PDF."""
    from operator_ai import system_builder as SB
    assert SB.kind_of(t) == "docx"


@pytest.mark.parametrize("t", ["write a proposal for a corporate wellness client", "export my leads as a pdf", "what is a proposal document?"])
def test_plain_asks_stay_where_they_were(t):
    from operator_ai import system_builder as SB
    assert SB.kind_of(t) is None


@pytest.mark.parametrize("t", ["look at my funnel https://mbangai.com", "check out my landing page https://mysite.com/x", "have a look at my VSL https://youtu.be/abc"])
def test_bare_look_at_my_asset_link_is_the_free_review(t):
    """t978u: live 'look at my funnel <link>' (no 'tell me what to fix') still started a 560-credit browser task."""
    from operator_ai import off_topic as O
    assert not O.explicit_web_ask(t)


@pytest.mark.parametrize("t", ["go to mbangai.com and fill in the form", "look at my funnel https://x.com and submit the form", "open https://news.bbc.co.uk"])
def test_real_site_actions_are_still_browser_tasks(t):
    from operator_ai import off_topic as O
    assert O.explicit_web_ask(t)
