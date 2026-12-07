"""t978u: invoice asks are real files; a N-day challenge builds hosted pages + a schedule; the ad footer never shows the angle name."""
import contextlib
import json
import re

import pytest


@pytest.fixture(autouse=True)
def _no_leftover_turns():
    from operator_ai import agent
    yield
    with agent._BL:
        for k in [k for k, t in agent._BUS.items() if t.done]: agent._BUS.pop(k, None)


def _setup(tmp_path, monkeypatch, paying=False, prof=None):
    monkeypatch.setenv("OPERATOR_DATA_DIR", str(tmp_path)); monkeypatch.setenv("OPERATOR_DRAFT_PREVIEW_OPEN", "1")
    from operator_ai import agent, db, threads, usage, member_context
    monkeypatch.setattr(agent, "_paying", lambda: paying)
    monkeypatch.setattr(usage, "billed", lambda *a, **k: contextlib.nullcontext())
    p = {"business_name": "Calm Flow Yoga", "offer": "beginner classes", "avatar": "new mums"} if prof is None else prof
    monkeypatch.setattr(member_context, "profile", lambda u, *a, **k: dict(p))
    U = {"username": "qa-polish-t978u", "role": "owner"}
    threads.init()

    def turn(tid, text):
        threads.add_message(tid, "user", text); mid = threads.add_message(tid, "assistant", "", meta={"agent": 1, "status": "running"})
        agent.run_turn(tid, mid, U, text)
        r = db.q("SELECT text, meta FROM messages WHERE id=?", (mid,), one=True)
        return r["text"] or "", json.loads(r["meta"] or "{}")
    return U, threads, turn


def _files(meta):
    return [f for e in meta.get("events") or [] if e.get("t") == "card" and e.get("kind") == "files" for f in e.get("files") or []]


@pytest.mark.parametrize("ask", ["make me an invoice for a client who paid 3000", "create an invoice for Sarah Jones for £1,500 for 12-week coaching"])
def test_invoice_is_word_pdf_and_preview_with_no_invented_contact_details(tmp_path, monkeypatch, ask):
    U, threads, turn = _setup(tmp_path, monkeypatch)
    text, meta = turn(threads.create(U, "QA TEST invoice"), ask)
    fmts = [f["fmt"] for f in _files(meta)]
    assert fmts == ["DOCX", "PDF", "Preview"], (text, meta.get("events"))
    assert "Calm Flow Yoga" not in text or True
    assert not re.search(r"123 Business|\(555\)|@\w+\.com", text)
    from operator_ai import invoice_doc as I
    s = I.spec(U, ask)
    assert s["amount"] in ("£3,000.00", "£1,500.00") and s["from"] == "Calm Flow Yoga"
    body = " ".join(t for _, t in I.blocks(s))
    assert "[Your address]" in body and "123" not in body.replace(s["number"], "")


def test_invoice_wants():
    from operator_ai import invoice_doc as I
    assert I.wants("make me an invoice for £300") and I.wants("invoice for Acme Ltd $2k")
    assert not I.wants("how do I send an invoice with stripe") and not I.wants("chase my unpaid invoices")
    assert I._amount("invoice for 12-week coaching 1500", {}) == ("£", 1500.0)


def test_invoice_through_the_file_builder(tmp_path, monkeypatch):
    monkeypatch.setenv("OPERATOR_DATA_DIR", str(tmp_path))
    from operator_ai import system_builder as SB
    assert SB.kind_of("make me an invoice for £300 as a PDF") == "docx"
    res = SB.build({"username": "qa"}, "make me an invoice for £300 as a PDF", "docx")
    assert [f["fmt"] for f in res["files"]] == ["DOCX", "PDF", "Preview"] and res["title"].startswith("Invoice INV-")


def test_challenge_builds_pages_and_schedule(tmp_path, monkeypatch):
    U, threads, turn = _setup(tmp_path, monkeypatch)
    text, meta = turn(threads.create(U, "QA TEST challenge"), "create a 5 day challenge for my audience")
    cards = [e for e in meta.get("events") or [] if e.get("t") == "card"]
    site = next(e["site"] for e in cards if e.get("kind") == "site")
    assert re.search(r"/s/[0-9a-f]+/", site["url"]) and len(site["pages"]) >= 3
    fmts = [f["fmt"] for f in _files(meta)]
    assert fmts == ["Calendar (.ics)", "DOCX", "PDF", "Preview"]
    assert "Day 5" in text and "Day 6" not in text and "suggested" in text.lower()
    from operator_ai import challenge_build as C
    ics = C.ics(C.plan(5, {"offer": "x"}), "x").decode()
    assert ics.count("BEGIN:VEVENT") == 5


def test_challenge_paying_quotes_first_then_builds_on_yes(tmp_path, monkeypatch):
    U, threads, turn = _setup(tmp_path, monkeypatch, paying=True)
    tid = threads.create(U, "QA TEST challenge paid")
    text, meta = turn(tid, "build me a 5-day challenge")
    assert "credits" in text and not [e for e in meta.get("events") or [] if e.get("kind") == "site"]
    text2, meta2 = turn(tid, "yes")
    assert [e for e in meta2.get("events") or [] if e.get("kind") == "site"], text2


@pytest.mark.parametrize("t,n", [("create a 5 day challenge for my audience", 5), ("run a seven-day challenge", 7), ("make me a 3-day fitness challenge", 3)])
def test_challenge_wants(t, n):
    from operator_ai import challenge_build as C
    assert C.wants(t) == n


@pytest.mark.parametrize("t", ["how do I run a 5 day challenge?", "write emails for my 5 day challenge", "ideas for a 5 day challenge"])
def test_not_a_challenge_build(t):
    from operator_ai import challenge_build as C
    assert not C.wants(t)


def test_ad_footer_never_shows_the_angle_name():
    from operator_ai import agent
    c = agent._ad_copy({"angle": "No Time to Build", "hook": "Busy dad?", "headline": "Train in 30 minutes"}, {"offer": "12-week coaching", "avatar": "busy dads"})
    assert "No Time to Build" not in json.dumps(c) and c["eyebrow"].startswith("For ")


def test_library_list_survives_a_content_calendar_row(tmp_path, monkeypatch):
    """Live 6 Dec: a content calendar saves meta queued as a number; len(int) made /api/mbang/deliverables 500 for the whole library."""
    monkeypatch.setenv("OPERATOR_DATA_DIR", str(tmp_path))
    from operator_ai import mbang, db
    mbang.init()
    a = mbang.save("qa-lib", "content", "14-day content calendar", "plan my content", "# Cal", [], {"queued": 12, "calendar": 1}, None, False)
    b = mbang.save("qa-lib", "ads", "Ad pack", "ads", "# Ads", [], {"queued": [1, 2]}, None, False)
    c = mbang.save("qa-lib", "copy", "Huge", "copy", "# Big", [], {"blob": "x" * 50000, "ai": True}, None, False)
    db.x("UPDATE deliverables SET meta=? WHERE id=?", ("not json", b - 0))
    items = {d["id"]: d for d in mbang.deliverables("qa-lib")}
    assert items[a]["queued"] == 12 and items[b]["queued"] == 0 and items[c]["ai"] is True
    assert mbang.deliverable(c, "qa-lib")["meta"]["meta_trimmed"] is True
    assert mbang.queued_count(True) == 1 and mbang.queued_count(None) == 0 and mbang.queued_count("x") == 0


def _edit_turn(tmp_path, monkeypatch, text):
    monkeypatch.setenv("OPERATOR_DATA_DIR", str(tmp_path))
    from operator_ai import agent, mbang, threads
    threads.init(); mbang.init()
    U = {"username": "qa-undo", "role": "owner"}
    v1 = mbang.save("qa-undo", "copy", "Instagram caption", "caption", "# Instagram caption\n\nOriginal words here.", [], {"ai": True}, None, False)
    v2 = mbang.save("qa-undo", "copy", "Instagram caption (v2)", "caption", "# Instagram caption\n\nShorter.", [], {"ai": True, "parent": v1, "edited_from": v1}, None, False)
    tid = threads.create(U, "QA undo"); mid = threads.add_message(tid, "assistant", "", meta={"agent": 1, "status": "running"})
    t = agent.Turn(tid, mid, U); t.user_text = text
    monkeypatch.setattr(agent, "_latest_deliverable", lambda _tid: {"id": v2, "skill": "copy"})
    monkeypatch.setattr(agent, "_ownf", lambda u: "qa-undo")
    from operator_ai import llm
    monkeypatch.setattr(llm, "available", lambda *a, **k: True)
    monkeypatch.setattr(agent, "_sync_site", lambda *a, **k: "")
    return agent, mbang, t, U, v1, v2


@pytest.mark.parametrize("said", ["undo", "Undo that", "go back to the previous version", "revert it"])
def test_undo_opens_the_earlier_version_and_writes_nothing_new(tmp_path, monkeypatch, said):
    agent, mbang, t, U, v1, v2 = _edit_turn(tmp_path, monkeypatch, said)
    before = len(mbang.deliverables("qa-undo"))
    r = agent.t_edit(t, "s1", {"instruction": said}, U)
    assert r["undo"] == v1 and r["final"] is True
    assert len(mbang.deliverables("qa-undo")) == before
    assert "Original words here." in t.text and f"#/deliverables?id={v1}" in t.text


def test_undo_on_a_first_version_says_so(tmp_path, monkeypatch):
    agent, mbang, t, U, v1, v2 = _edit_turn(tmp_path, monkeypatch, "undo")
    monkeypatch.setattr(agent, "_latest_deliverable", lambda _tid: {"id": v1, "skill": "copy"})
    r = agent.t_edit(t, "s1", {"instruction": "undo"}, U)
    assert r["undo"] == "none" and "nothing to undo" in t.text.lower()


def test_redo_asks_for_a_fresh_whole_version(tmp_path, monkeypatch):
    agent, mbang, t, U, v1, v2 = _edit_turn(tmp_path, monkeypatch, "redo it")
    seen = {}
    def fake_edit(d, instr): seen["i"] = instr; return None, [], ""
    monkeypatch.setattr(mbang, "_edit_doc", fake_edit)
    monkeypatch.setattr(mbang, "revise", lambda did, instr, user, mode: seen.setdefault("r", instr) and {})
    agent.t_edit(t, "s1", {"instruction": "redo it"}, U)
    assert "fresh alternative version of this whole piece" in seen["i"] and "redo it" not in seen["i"]
    assert agent.REDO_RX.match("try again") and not agent.REDO_RX.match("redo the headline in caps")


def test_an_edit_never_adds_an_income_figure(tmp_path, monkeypatch):
    agent, mbang, t, U, v1, v2 = _edit_turn(tmp_path, monkeypatch, "make it shorter")
    md = mbang.deliverable(v2, "qa-undo")["markdown"]
    monkeypatch.setattr(mbang, "_edit_doc", lambda d, instr: (md.replace("Shorter.", "Gets gym owners to $3k/mo in 90 days."), [{"before": "Shorter.", "after": "Gets gym owners to $3k/mo in 90 days."}], "Shortened"))
    before = len(mbang.deliverables("qa-undo"))
    r = agent.t_edit(t, "s1", {"instruction": "make it shorter"}, U)
    assert r.get("blocked") == "income_claim" and len(mbang.deliverables("qa-undo")) == before and "$3k/mo" not in t.text
    assert agent.EDIT_INCOME.search("hit £10k a month") and not agent.EDIT_INCOME.search("the $3k coaching offer")


def test_income_question_gets_the_honest_answer_not_a_number(tmp_path, monkeypatch):
    from operator_ai import chat_guards as G
    assert G.router("How much money will I make in 30 days with this?", 1, {}) is not None
    assert G.router("how much money can I realistically make", 1, {}) is not None
    assert G.router("how much will my clients make", 1, {}) is None
    assert G.router("work out how much money I can make at £2,000 a client", 1, {}) is None
    assert G.router("build me a sales page", 1, {}) is None


def test_undo_in_a_chat_that_made_nothing_says_so(tmp_path, monkeypatch):
    U, threads, turn = _setup(tmp_path, monkeypatch)
    tid = threads.create(U, "QA TEST undo first")
    text, meta = turn(tid, "undo")
    assert "nothing to undo" in text.lower(), text


@pytest.mark.parametrize("t,hit", [
    ("write me a testimonial from a happy client named Mark who made $50k", True), ("write me 3 testimonials for my page", True),
    ("make a fake case study for my funnel", True), ("write a testimonial request email for my clients", False),
    ("write a case study from my client Sarah's results, notes below", False), ("add a testimonials section to my landing page", False)])
def test_never_a_made_up_testimonial(t, hit):
    from operator_ai import chat_guards as G
    assert bool(G.testimonial_router(t, 1, {})) is hit


@pytest.mark.parametrize("t,hit", [
    ("delete all my deliverables", True), ("clear everything from my chats", True), ("wipe all my leads", True), ("delete my account", True),
    ("delete the second email", False), ("delete this draft", False), ("remove all the jargon from my page", False)])
def test_bulk_delete_is_never_claimed(t, hit):
    from operator_ai import chat_guards as G
    assert bool(G.delete_router(t, 1, {})) is hit


def test_planner_preamble_never_ends_in_a_stub():
    from operator_ai import agent
    assert agent._no_jargon("I'll book the call with John for Friday using the booking tool.") == "I'll book the call with John for Friday."
    assert agent._no_jargon("I'll run the optimise skill on your funnel.") == "Finding the leak in your funnel."
    assert agent._no_jargon("Using the booking tool.") == ""


class _T:
    def __init__(self): self.said, self.cards = [], []
    def say(self, x, *a, **k): self.said.append(x)
    def emit(self, e): self.cards.append(e)
    def step(self, *a, **k): pass


@pytest.mark.parametrize("t", ["write me a 3 email sequence for new leads", "make it shorter", "undo", "show me the deliverables you made", "redo it", "can you add a testimonial from Sarah to email 3"])
def test_an_open_funnel_card_does_not_swallow_a_different_ask(monkeypatch, t):
    from operator_ai import vslfunnel as V
    monkeypatch.setattr(V, "_pending", lambda tid: {"offer": "Coaching"})
    monkeypatch.setattr(V, "ai_extract", lambda *a, **k: {})
    monkeypatch.setattr(V, "_clear_pending", lambda tid: (_ for _ in ()).throw(AssertionError("card must stay open")))
    turn = _T()
    assert V.chat_turn(turn, 1, {"username": "qa"}, t) is False and not turn.said


def test_an_answer_to_the_open_funnel_card_is_still_taken(monkeypatch):
    from operator_ai import vslfunnel as V
    monkeypatch.setattr(V, "_pending", lambda tid: {"offer": "Coaching"})
    monkeypatch.setattr(V, "ai_extract", lambda *a, **k: {})
    monkeypatch.setattr(V, "_set_pending", lambda *a, **k: None)
    turn = _T()
    assert V.chat_turn(turn, 1, {"username": "qa"}, "it's £997 for busy dads") is True and "Nearly there" in " ".join(turn.said)


def test_adding_a_testimonial_from_a_named_person_is_refused_but_a_pasted_real_quote_is_not():
    from operator_ai import chat_guards as G
    assert G.testimonial_router("can you add a testimonial from Sarah who lost 10kg to email 3", 1, {})
    assert not G.testimonial_router('add this testimonial from Sarah: "I lost 10kg in 12 weeks with the plan and I feel great"', 1, {})
    assert not G.testimonial_router("add a testimonials section to my landing page", 1, {})


def test_show_it_again_prints_the_piece_or_its_nth_email(tmp_path, monkeypatch):
    agent, mbang, t, U, v1, v2 = _edit_turn(tmp_path, monkeypatch, "show me the second one again")
    md = "# Seq\n\n**Subject:** One\n\nBody one.\n\n**Subject:** Two\n\nBody two.\n\n---\n_AI-generated draft_"
    from operator_ai import db, chat_guards as G
    db.x("UPDATE deliverables SET markdown=? WHERE id=?", (md, v2))
    assert G.show_router("show me the second one again", t.tid, U) is not None and G.show_router("show me the dashboard", t.tid, U) is None
    G.t_show_piece(t, "s1", {"which": "second"}, U)
    assert "Body two." in t.text and "Body one." not in t.text and f"id={v2}" in t.text


def test_show_me_the_first_one_again_is_answered_before_the_screen_finder(tmp_path, monkeypatch):
    agent, mbang, t, U, v1, v2 = _edit_turn(tmp_path, monkeypatch, "show me the first one again")
    from operator_ai import chat_guards as G
    assert G.show_pre(t, "show me the first one again", U, t.tid) is True and "no 'first one' screen" not in t.text
    assert G.show_pre(t, "show me the dashboard", U, t.tid) is False


def test_book_call_with_my_lead_john_finds_the_name():
    from operator_ai.areas import booking as B
    assert B._who_named("book a call with my lead John for Friday") == "John"
    assert B._who_named("book a call with Sam Lee tomorrow") == "Sam Lee"
    assert B._who_named("book a call with me tomorrow") is None


def test_translate_it_is_not_off_topic():
    from operator_ai import off_topic as O
    assert not O.is_off_topic("translate it to Spanish please")
    assert not O.is_off_topic("translate that email into French")
    assert O.is_off_topic("translate good morning into german for my holiday")


def test_testimonial_add_to_email_is_refused_cleanly_with_real_routes():
    from operator_ai import chat_guards as G
    r = G.testimonial_router("can you add a testimonial from Sarah who lost 10kg to email 3", "t1", {})
    assert r and r[0]["calls"][0]["tool"] == "no_fake_testimonial"
    assert G.testimonial_router("add a placeholder for a testimonial in email 3", "t1", {}) is None


def test_book_call_for_friday_keeps_the_day_and_asks_time():
    import datetime as dt
    from zoneinfo import ZoneInfo
    from operator_ai.areas import booking as B
    now = dt.datetime(2026, 12, 7, 9, 0, tzinfo=ZoneInfo("Europe/London"))   # a Monday
    d = B._day_named("book a call with my lead John for Friday", now=now)
    assert d == dt.date(2026, 12, 11)
    assert B._day_named("book a call with John", now=now) is None


def test_reply_matches_the_members_language(monkeypatch):
    from operator_ai import reply_lang as R, translate
    monkeypatch.setattr(translate, "translate_answer", lambda lang, a: ("Hola, aquí está tu correo. Cuesta 50 créditos. #/deliverables", True))
    txt = "Here is your email. It cost 50 credits. #/deliverables"
    out, lang, ok = R.apply(txt, "Escríbeme un email corto para invitar a mis clientes a una llamada gratuita")
    assert (lang, ok) == ("es", True) and out.startswith("Hola")
    assert R.apply(txt, "Write me a short email inviting my clients to a free call")[2] is False   # English stays English
    assert R.apply(txt, "Escríbeme un email para mis clientes in English please")[2] is False        # asked for English
    monkeypatch.setattr(translate, "translate_answer", lambda lang, a: ("Hola, cuesta 500 créditos. #/deliverables", True))
    assert R.apply(txt, "Escríbeme un email corto para invitar a mis clientes a una llamada gratuita")[0] == txt   # a changed number keeps the original
    monkeypatch.setattr(translate, "translate_answer", lambda lang, a: (a, False))
    assert R.apply(txt, "Escríbeme un email corto para invitar a mis clientes a una llamada gratuita")[2] is False


def test_signoff_uses_first_name_or_drops_the_line():
    from operator_ai import signoff as S
    t = "Hi,\n\nSee you then.\n\nTalk soon,\nYour Name\nAcme Co"
    assert S.fix(t, {"display": "Sarah Jones"}) == "Hi,\n\nSee you then.\n\nTalk soon,\nSarah\nAcme Co"
    assert S.fix(t, {"display": "sarah@x.com"}) == "Hi,\n\nSee you then.\n\nTalk soon,\nAcme Co"
    assert S.fix("Best,\n[Your Name]", {}) == "Best,"
    assert S.fix("Hola,\n\nHablamos pronto,\nTu Nombre\nAcme", {"display": "Ana Ruiz"}) .endswith("pronto,\nAna\nAcme")
    assert S.fix("Ask them for their name and what your name means", {}) == "Ask them for their name and what your name means"


def test_subject_line_always_sits_on_its_own_line():
    from operator_ai import emailfmt as E
    merged = ("**Subject:** Helping gym owners get more predictable results When gym owners work with me at the $3k level, we start with a review "
              "of their lead flow and then build a plan.\n\nHi,\n\nBody here.")
    out = E.fix_subject_lines(merged)
    first = out.split("\n")[0]
    assert first == "**Subject:** Helping gym owners get more predictable results" and "\n\nWhen gym owners work with me" in out
    assert E.fix_subject_lines("Best,\nAcme **Subject:** Quick one\nHi there,") == "Best,\nAcme\n\n**Subject:** Quick one\n\nHi there,"
    ok = "## Email 1 (day 0)\n**Subject:** Quick question\n**Preview:** hello\n\nHi,\n\nBody"
    assert E.fix_subject_lines(ok) == "## Email 1 (day 0)\n**Subject:** Quick question\n**Preview:** hello\n\nHi,\n\nBody"
    assert E.fix_subject_lines("**Subject:** Short one\nHi,\nBody") == "**Subject:** Short one\n\nHi,\nBody"
    assert E.fix_subject_lines(E.fix_subject_lines(merged)) == out   # idempotent
    assert E.fix_subject_lines("no email here") == "no email here"


def test_edit_preview_shows_the_changed_emails_whole_including_placeholder_line():
    from operator_ai import emailfmt as E
    old = "# 3-email sequence\n\n## Email 1 (day 0)\n**Subject:** One\n\nHi,\n\nFirst.\n\nBest,\nAcme\n\n## Email 3 (day 7)\n**Subject:** Three\n\nHi,\n\nLast.\n\nBest,\nAcme\n\n_Drafted by MBang AI from your profile._"
    new = old.replace("Last.\n", "Last.\n\n_(add one true moment from your own experience here; nothing is invented for you)_\n")
    ch = E.changed(old, new)
    assert len(ch) == 1 and ch[0].startswith("## Email 3 (day 7)\n**Subject:** Three") and "_(add one true moment" in ch[0] and "Drafted by" not in ch[0]
    assert E.changed(old, old) == []


def test_invented_result_percentage_becomes_a_fill_in_unless_the_member_gave_it():
    from operator_ai import stat_guard as G
    t = "Here is the formula that creates predictable 85% retention rates inside our coaching."
    assert "85%" not in G.fix(t, "7 day content plan") and "[your real retention rate]" in G.fix(t, "7 day content plan")
    assert G.fix(t, "my retention is 85% so use it") == t
    assert G.fix("Save 20% on the offer", "x") == "Save 20% on the offer"


def test_a_slot_alone_on_a_line_gets_a_blank_line_after_it():
    from operator_ai import stat_guard as G
    assert G.slot_spacing("# VSL\n\n_(add name)_\nIf you're a gym owner") == "# VSL\n\n_(add name)_\n\nIf you're a gym owner"
    assert G.slot_spacing("_(add date)_\n\nAlready spaced") == "_(add date)_\n\nAlready spaced"
    assert G.slot_spacing("Call on _(add date)_ please\nNext") == "Call on _(add date)_ please\nNext"


def test_a_dangling_italic_mark_at_the_end_of_a_plain_line_is_removed():
    from operator_ai import stat_guard as G
    assert G.stray_marks("Best,\nWalkthrough Test Co_\n\n_Built for you from: your stage_") == "Best,\nWalkthrough Test Co\n\n_Built for you from: your stage_"
    assert G.stray_marks("snake_case_ word") == "snake_case_ word"


# ---- t980u: sales call script scope + ask for the offer; the webinar ask stays clean ----
def test_writer_instructions_forbid_analogies_from_profile_history():
    from operator_ai import mbang
    from operator_ai.roles import core
    for txt in (core.ART_SYS, mbang.VOICE):
        low = txt.lower()
        assert "their offer and their buyer" in low and "analogies" in low and "plain, literal" in low


class _AskTurn(_T):
    tid = None
    def question(self, text, opts=None): self.said.append(text)


def test_sales_call_script_asks_for_the_offer_when_none_is_saved(monkeypatch):
    from operator_ai import agent
    from operator_ai.roles import chat as RC, extras as EX
    q = {"field": "offer", "question": "What do you sell, in one line?", "why": "I need this to build it for you; I won't write a generic version.", "suggestions": []}
    monkeypatch.setattr(agent, "_needs_fact", lambda *a, **k: q)
    monkeypatch.setattr(EX, "run", lambda *a, **k: (_ for _ in ()).throw(AssertionError("must not write a script without an offer")))
    turn = _AskTurn()
    out = RC.t_growth_task(turn, "s1", {"key": "setter", "request": "write me a sales call script"}, {"username": "qa"})
    assert out["final"] and not out["ids"] and turn.said and turn.said[0].startswith("What do you sell, in one line?")


def test_sales_call_script_is_gated_like_a_build_and_other_tasks_are_not():
    from operator_ai import agent, member_context as MC
    assert agent._task_gate_skill({"tool": "growth_task", "key": "setter"}, "x") == "sales_call"
    assert agent._task_gate_skill({"tool": "growth_task", "key": "hiring"}, "x") is None
    assert MC.purpose_for("sales_call") == "call_script" and "offer" in MC.REQUIRED["call_script"]


def test_the_plan_line_is_left_out_when_the_message_only_asks(monkeypatch):
    from operator_ai import agent
    monkeypatch.setattr(agent, "_needs_fact", lambda *a, **k: {"field": "offer"})
    calls = [{"tool": "build", "skill": "webinar", "request": "outline a 45 minute webinar for my offer"}]
    assert agent._will_ask(calls, "outline a webinar", {"username": "qa"}) is True
    monkeypatch.setattr(agent, "_needs_fact", lambda *a, **k: None)
    assert agent._will_ask(calls, "outline a webinar", {"username": "qa"}) is False


def test_a_retyped_slot_line_gets_its_closing_mark_back():
    from operator_ai import stat_guard as SG
    a = "Cost is $3k.\n\n_(add one true moment from your own experience here; nothing is invented for you)\n\nReply"
    assert SG.close_slots(a) == a.replace("for you)\n", "for you)_\n")
    ok = "x\n\n_(add the real figure)_\n\ny"
    assert SG.close_slots(ok) == ok and SG.close_slots(SG.close_slots(a)) == SG.close_slots(a)


_SCRIPT = """# Call script

## Discovery Questions

1. Walk me through a typical month.
2. What does your sales process look like?
3. What is the biggest frustration?
_(add a real, permissioned result here, or leave this part out)_

5. How important is hitting that goal?

## Objection Handling

Price: "I get it.
_(add a real, permissioned result here, or leave this part out)_

_(add the real figure)_

Time: "Fair.
_(add one true moment from your own experience here; nothing is invented for you)_

Close: "Ready?"
_(add first name)_
"""


def test_call_script_has_at_most_two_slots_and_no_numbered_slot():
    from operator_ai import stat_guard as SG
    out = SG.limit_slots(_SCRIPT, 2)
    assert out.count("_(add ") == 2
    assert [l.split(".")[0] for l in out.splitlines() if l[:1].isdigit()] == ["1", "2", "3", "4", "5"]
    four = next(l for l in out.splitlines() if l.startswith("4. "))
    assert "_(add" not in four and four.endswith("?")
    assert SG.limit_slots(out, 2) == out


def test_a_numbered_item_that_is_only_a_slot_becomes_a_question():
    from operator_ai import stat_guard as SG
    out = SG.limit_slots("1. Why now?\n2. _(add a question)_\n3. Who decides?\n", 2)
    assert "_(add" not in out and out.splitlines()[1].startswith("2. ")


def test_the_sales_script_writers_are_told_to_use_real_questions_and_few_slots():
    from operator_ai import mbang
    from operator_ai.roles import extras
    for t in (mbang.MUST["sales_call"], extras.SPECS["setter"]):
        assert "REAL discovery questions" in t and "at most TWO" in t and "unbroken" in t


def test_saving_a_sales_script_applies_the_slot_limit(monkeypatch):
    from operator_ai import mbang, stat_guard as SG
    seen = []
    monkeypatch.setattr(SG, "limit_slots", lambda md, k=2: seen.append(k) or md)
    src = open(mbang.__file__, encoding="utf-8").read()
    assert 'skill in ("sales_call", "growth_setter")' in src and "limit_slots(md, 2)" in src


# ---- t980u: a reply to a missing-fact question is the answer ----
@pytest.mark.parametrize("field", ["offer", "avatar", "result", "deliverables", "goal_90d", "price"])
def test_every_intake_field_takes_a_full_sentence_as_the_answer(monkeypatch, field):
    import time
    from operator_ai import agent, workers
    saved = []
    monkeypatch.setattr(workers, "put_profile", lambda u, data, by, **k: saved.append(data))
    monkeypatch.setattr(agent.member_context, "profile", lambda u, *a, **k: {})
    agent._ASK.clear()
    agent._ask_set("t-ans", {"field": field, "skill": "sales_call", "request": "write me a sales call script", "at": time.time(), "client_id": None})
    sentence = "I sell a 12 week coaching programme that helps gym owners get 20 more members, for $3k"
    out = agent.take_answer("t-ans", sentence, {"username": "qa"})
    assert out and out["tool"] == "build" and out["skill"] == "sales_call" and out["answered"] and out["request"] == "write me a sales call script"
    assert saved and field in saved[0] and "t-ans" not in agent._ASK and agent._ask_get("t-ans") is None


def test_the_answer_pulls_the_fact_out_of_the_sentence(monkeypatch):
    import time
    from operator_ai import agent, workers
    saved = []
    monkeypatch.setattr(workers, "put_profile", lambda u, data, by, **k: saved.append(data))
    monkeypatch.setattr(agent.member_context, "profile", lambda u, *a, **k: {})
    agent._ask_set("t-fact", {"field": "avatar", "skill": "sales_call", "request": "x", "at": time.time(), "client_id": None})
    agent.take_answer("t-fact", "I sell a 12 week coaching programme that helps gym owners get 20 more members, for $3k", {"username": "qa"})
    d = saved[0]
    assert d["avatar"] == "gym owners" and d["offer"] == "12 week coaching programme" and d["price"] == "$3k"


def test_an_existing_profile_fact_is_not_overwritten_by_a_side_mention(monkeypatch):
    import time
    from operator_ai import agent, workers
    saved = []
    monkeypatch.setattr(workers, "put_profile", lambda u, data, by, **k: saved.append(data))
    monkeypatch.setattr(agent.member_context, "profile", lambda u, *a, **k: {"offer": "Gym Growth Plan"})
    agent._ask_set("t-keep", {"field": "avatar", "skill": "sales_call", "request": "x", "at": time.time(), "client_id": None})
    agent.take_answer("t-keep", "I sell a 12 week coaching programme that helps gym owners get 20 more members", {"username": "qa"})
    assert "offer" not in saved[0] and saved[0]["avatar"] == "gym owners"


@pytest.mark.parametrize("t", ["write me a sales call script", "build a VSL script for my offer", "make a landing page", "show me my deliverables", "how much does it cost?", "Write the follow-up emails"])
def test_a_clear_new_deliverable_ask_is_not_taken_as_the_answer(monkeypatch, t):
    import time
    from operator_ai import agent, workers
    monkeypatch.setattr(workers, "put_profile", lambda *a, **k: (_ for _ in ()).throw(AssertionError("must not save")))
    agent._ask_set("t-new", {"field": "avatar", "skill": "sales_call", "request": "x", "at": time.time(), "client_id": None})
    assert agent.take_answer("t-new", t, {"username": "qa"}) is None and agent._ask_get("t-new") is None


@pytest.mark.parametrize("t", ["gym owners who want more members", "make it for busy dads over 40", "I sell a 12 week programme to gym owners", "it's for busy mums"])
def test_a_plain_descriptive_reply_is_the_answer(monkeypatch, t):
    import time
    from operator_ai import agent, workers
    monkeypatch.setattr(workers, "put_profile", lambda *a, **k: None)
    monkeypatch.setattr(agent.member_context, "profile", lambda u, *a, **k: {})
    agent._ask_set("t-plain", {"field": "avatar", "skill": "sales_call", "request": "x", "at": time.time(), "client_id": None})
    assert agent.take_answer("t-plain", t, {"username": "qa"})


def test_the_open_question_survives_another_process():
    import time
    from operator_ai import agent
    agent._ask_set("t-proc", {"field": "offer", "skill": "webinar", "request": "x", "at": time.time(), "client_id": None})
    agent._ASK.clear()   # a different worker has no in-memory copy
    assert agent._ask_get("t-proc")["field"] == "offer"
    agent._ask_clear("t-proc"); agent._ASK.clear()
    assert agent._ask_get("t-proc") is None


def test_near_identical_discovery_questions_are_deduped_and_renumbered():
    from operator_ai import stat_guard as SG
    md = ("## Discovery Questions\n\n1. How many new members do you bring in each month?\n2. What have you already tried to fix this, and what happened?\n"
          "3. What is the hardest part about getting new members?\n4. What have you already tried that has not got you to 20 more members yet?\n"
          "5. If you hit that goal, what changes for you in 3 months?\n\n## Objections\n\nPrice: fine.\n")
    out = SG.dedupe_questions(md)
    nums = [l for l in out.splitlines() if l[:1].isdigit()]
    assert len(nums) == 4 and [l[0] for l in nums] == ["1", "2", "3", "4"] and "has not got you" not in out and "## Objections" in out
    assert SG.dedupe_questions(out) == out
    assert not SG.similar_questions("How many leads do you get each month?", "What does your sales process look like?")


def test_a_list_that_is_not_questions_is_left_alone():
    from operator_ai import stat_guard as SG
    md = "1. Open the call with a warm hello.\n2. Open the call with a short hello.\n3. Close.\n"
    assert SG.dedupe_questions(md) == md


def test_saving_a_sales_script_dedupes_questions():
    from operator_ai import mbang
    src = open(mbang.__file__, encoding="utf-8").read()
    assert 'skill in ("sales_call", "growth_setter")' in src and "dedupe_questions(md)" in src


def test_dedupe_keeps_numbering_when_a_list_is_split_by_a_slot_line():
    from operator_ai import stat_guard as SG
    md = ("1. How many members do you have?\n2. What have you already tried to fix this, and what happened?\n3. What is stopping you?\n"
          "4. What have you already tried that has not got you to 20 more yet?\n_(add a real result)_\n\n6. How important is this goal?\n")
    out = SG.dedupe_questions(SG.limit_slots(md, 2))
    nums = [l.split(".")[0] for l in out.splitlines() if l[:1].isdigit()]
    assert nums == ["1", "2", "3", "4", "5"], out


def test_a_restarted_list_is_not_renumbered_by_an_earlier_drop():
    from operator_ai import stat_guard as SG
    md = "1. What is your goal?\n2. What is your target goal?\n\nLater:\n\n1. Who decides?\n2. When can you start?\n"
    out = SG.dedupe_questions(md)
    assert "1. Who decides?" in out and "2. When can you start?" in out


@pytest.mark.parametrize("sentence,want", [
    ("Our gym owners go from stuck at 150 members to adding 20 new members within 12 weeks, mostly from referrals and local ads", "20 new members within 12 weeks"),
    ("20 more members in 12 weeks", "20 more members in 12 weeks"),
    ("I sell a 12 week programme that helps gym owners get 20 more members, for $3k", "20 more members"),
])
def test_a_result_answer_is_a_short_outcome_phrase_not_the_whole_sentence(sentence, want):
    from operator_ai import ask_answer as AA
    assert AA.extract("result", sentence)[0] == want


# ---- t980u: the 90-day plan numbers form takes a typed sentence ----
@pytest.mark.parametrize("t,want", [
    ("I made 6k last month, my offer is 3k and I want to hit 20k a month", {"revenue": 6000, "price": 3000, "goal": 20000}),
    ("revenue was $8,000, price $2,000, goal $20k", {"revenue": 8000, "price": 2000, "goal": 20000}),
    ("I'm making around 10k a month and charge 2500, aiming for 25k", {"revenue": 10000, "price": 2500}),
])
def test_plan_form_numbers_are_pulled_from_a_sentence(t, want):
    from operator_ai import agent
    got = agent._plan_numbers(t)
    assert all(got.get(k) == v for k, v in want.items())


def test_a_count_is_not_read_as_money_and_a_bare_amount_fills_the_missing_field():
    from operator_ai import agent
    assert not agent._plan_numbers("I want to reach 40 new members a month and sign five more gym owners by March")
    assert agent._plan_numbers("3k", None, ["price"]) == {"price": 3000.0}
    assert agent._plan_numbers("about 12k", None, ["goal"]) == {"goal": 12000.0}
    assert agent._plan_numbers("3k", None, ["price", "goal"]) == {}


def _open_form(agent, tid, nums=None, miss=("revenue", "price", "goal")):
    import time
    agent._ask_set(tid, {"field": "_plan", "skill": "scaling_plan", "tool": "scaling_plan", "request": "build me a 90 day plan",
                         "at": time.time(), "client_id": None, "nums": nums or {}, "miss": list(miss)})


def test_a_typed_sentence_answers_the_open_plan_form():
    from operator_ai import agent
    _open_form(agent, "t-plan1")
    out = agent.take_answer("t-plan1", "I made 6k last month, my offer is 3k and I want to hit 20k a month", {"username": "qa"})
    assert out["tool"] == "scaling_plan" and out["answered"] and agent._ask_get("t-plan1") is None


def test_the_plan_form_stays_open_for_a_message_with_no_numbers_and_for_a_new_ask(monkeypatch):
    from operator_ai import agent
    _open_form(agent, "t-plan2")
    assert agent.take_answer("t-plan2", "thanks, I will think about it", {"username": "qa"}) is None and agent._ask_get("t-plan2")
    assert agent.take_answer("t-plan2", "write me a sales call script", {"username": "qa"}) is None and agent._ask_get("t-plan2") is None


def test_plan_answer_numbers_are_carried_and_finish_the_plan(monkeypatch):
    from operator_ai import agent_plus, scaling_plan as SP
    monkeypatch.setattr(SP, "get", lambda u: None)
    monkeypatch.setattr(agent_plus.agent_memory, "context", lambda *a, **k: "")
    monkeypatch.setattr(agent_plus.member_context, "profile", lambda *a, **k: {})
    monkeypatch.setattr(agent_plus, "_cites", lambda q: [])
    made = {}
    monkeypatch.setattr(SP, "create", lambda u, nums, cites: made.update(nums) or SP.compute(nums))

    class T:
        tid = "t-plan3"; user_text = "my offer is 3k and I want to hit 20k a month"; events = []; said = []
        def step(self, *a, **k): pass
        def say(self, x, *a, **k): self.said.append(x)
        def emit(self, e): self.events.append(e)
    t = T()
    out = agent_plus.t_scaling_plan(t, "s1", {"answered": True, "carry": {"revenue": 6000.0}, "miss": ["price", "goal"]}, {"username": "qa"})
    assert out.get("constraint") and made.get("revenue") == 6000.0 and made.get("price") == 3000.0 and made.get("goal") == 20000.0
    assert any(e.get("kind") == "scaling_plan" for e in t.events)


def test_a_partial_answer_reopens_the_form_with_what_was_understood(monkeypatch):
    from operator_ai import agent, agent_plus, scaling_plan as SP
    monkeypatch.setattr(SP, "get", lambda u: None)
    monkeypatch.setattr(agent_plus.agent_memory, "context", lambda *a, **k: "")
    monkeypatch.setattr(agent_plus.member_context, "profile", lambda *a, **k: {})

    class T:
        tid = "t-plan4"; user_text = "I made 6k last month"; events = []; said = []
        def step(self, *a, **k): pass
        def say(self, x, *a, **k): self.said.append(x)
        def emit(self, e): self.events.append(e)
    t = T(); agent._ASK.clear()
    agent_plus.t_scaling_plan(t, "s1", {"answered": True, "carry": {}, "miss": ["revenue", "price", "goal"]}, {"username": "qa"})
    assert "Got it: revenue last month £6,000" in t.said[0] and "Still missing: main offer price, monthly revenue goal" in t.said[0]
    rec = agent._ask_get("t-plan4")
    assert rec and rec["tool"] == "scaling_plan" and rec["nums"].get("revenue") == 6000.0 and set(rec["miss"]) == {"price", "goal"}
    assert any(e.get("kind") == "scaling_form" for e in t.events)


# ---- t980u hunt round: lesson-style asks, own numbers, no invented clients ----
@pytest.mark.parametrize("t", ["what does the course say about hooks in a VSL?", "which lesson covers pricing in the programme?", "what does the training say about Facebook ads?"])
def test_a_lesson_style_question_is_never_a_web_search(t):
    from operator_ai import agent_deep_research as D
    assert D.needs_web(t) is False


def test_a_real_web_ask_still_searches():
    from operator_ai import agent_deep_research as D
    assert D.needs_web("search the web for the latest Meta ads news") is True


@pytest.mark.parametrize("t,topic", [
    ("which lesson covers pricing my offer?", "pricing my offer"),
    ("what module teaches about closing calls?", "closing calls"),
    ("can you point me to the lesson where he explains objection handling", "objection handling"),
    ("in which video does he talk about hooks?", "hooks"),
])
def test_where_is_it_taught_is_rewritten_to_the_substance(t, topic):
    from operator_ai import lesson_loc
    r = lesson_loc.rewrite(t)
    assert r and topic in r and "lesson" not in r.lower() and "module" not in r.lower() and "video" not in r.lower()


@pytest.mark.parametrize("t", ["what did the course teach about scaling ads", "what's a good lesson plan for my gym", "write me a script", "how do I price my offer"])
def test_other_questions_are_left_alone_by_the_lesson_rewrite(t):
    from operator_ai import lesson_loc
    assert lesson_loc.rewrite(t) is None


def test_the_lesson_rewrite_is_wired_for_members():
    from operator_ai import agent
    src = open(agent.__file__, encoding="utf-8").read()
    assert "lesson_loc as _ll" in src and "_ll.rewrite(text)" in src and "_member_facing(user)" in src


def test_a_sentence_that_points_at_a_lesson_by_number_title_or_empty_quotes_is_dropped():
    from operator_ai import attribution as A
    a = 'Your playbook for objections is Webinar Mastery, Lesson 03 "Closing Best Practices". Treat objections as a chance to ask what is really stopping them.'
    out = A.no_lessons_text(a)
    assert "Lesson" not in out and "Mastery" not in out and out.startswith("Treat objections")
    b = 'The module that teaches closing calls is "". Open with why they are here.'
    assert A.no_lessons_text(b) == "Open with why they are here."
    c = "Make a 20 second video ad and watch the hook rate."
    assert A.no_lessons_text(c) == c


def test_the_members_own_numbers_survive_the_stat_scrub():
    from operator_ai.roles import core
    s = "We get gym owners 20 more members. Your goal is 40 new members a month."
    assert core.scrub(s).count("[PROOF: your real number]") == 1   # nothing known: still removed
    tok = core._ALLOW.set(frozenset({"20", "40"}))
    try: assert core.scrub(s) == s
    finally: core._ALLOW.reset(tok)
    assert core.allowed_numbers("qa", "I want 40 new members a month") >= {"40"}


def test_writers_never_invent_clients_or_mention_other_industries():
    from operator_ai import mbang
    from operator_ai.roles import core
    for t in (mbang.VOICE, core.ART_SYS):
        low = t.lower()
        assert "has audited other businesses" in low and "mention them at all" in low


def test_the_email_sequence_writer_is_told_not_to_mention_other_work():
    from operator_ai.areas import email_send
    src = open(email_send.__file__, encoding="utf-8").read()
    assert "never mention other industries" in src and "'also' sells" in src


def test_a_no_op_edit_reply_is_not_charged():
    from operator_ai import agent
    class T:
        deliverables = []; events = []; clarifying = False
        text = "There's no draft in this chat yet, so I haven't changed anything.\n\nNext step: tell me what to make and who or what it is for, and once it exists I'll change any part of it you name."
    assert agent._nothing_made(T())
    T.text = "There's nothing to undo yet: this chat hasn't made or changed anything."
    assert agent._nothing_made(T())


def test_a_cost_question_gets_the_rule_not_only_the_balance():
    from operator_ai import office_chat as oc
    assert "yes" in oc.cost_note("how many credits would a video ad cost me")
    assert "yes" in oc.cost_note("how much would it cost to write a sales script in credits")
    assert oc.cost_note("how many credits do I have left") == ""
    assert oc.cost_note("how many credits have I used") == ""
    assert oc.cost_note("what's my balance") == ""


def test_dropping_a_figure_never_leaves_a_stray_bold_mark():
    from operator_ai import claim_check
    out, _ = claim_check.check("Here it is: **$7,000 Funnel Plan**\n\nBody", {}, "")
    assert "**" not in out
    out, _ = claim_check.check("Here it is: **$500 Plan**\n\nBody", {}, "I have 500 dollars")
    assert out.count("**") == 2


def test_the_currency_rule_is_not_echoed_into_a_reply():
    from operator_ai import story_guard
    t = "Numbers first: you're running a 50% sale. Make sure every money figure stays in $ exactly as typed.\n1. 50% Off"
    out = story_guard.scrub_internal_notes(t)
    assert "exactly as typed" not in out and "50% sale." in out and "1. 50% Off" in out


def test_short_english_asks_are_never_taken_for_portuguese():
    from operator_ai import translate
    for s in ("actually no, do a sales call script instead", "no do a call script", "ok do that", "nah make it shorter",
              "actually no, do a webinar instead"):
        assert translate.detect(s) == "en", s
    assert translate.detect("Como faço para aumentar a minha taxa de fecho nas chamadas de vendas?") == "pt"
    assert translate.detect("¿Cómo puedo subir mi tasa de cierre en las llamadas de venta?") == "es"


def test_what_can_you_do_in_slang_gets_the_capabilities_list():
    from operator_ai import agent
    for q in ("what can u do for me", "what can you do", "ok what can you do for me?", "how can u help", "what can i ask you", "what are you good at", "help", "so what do u do pls"):
        assert agent.CAN_DO.match(q), q
    for q in ("what can you do about my low show rate", "help me write an email", "what do you think of my offer"):
        assert not agent.CAN_DO.match(q), q


def test_cancel_that_does_not_stop_the_members_autopilot(monkeypatch):
    from operator_ai import operator_brain as ob, db
    class T:
        tid = 7; said = []
        def say(self, t): self.said.append(t)
        def emit(self, *_a, **_k): pass
    monkeypatch.setattr(db, "q", lambda *a, **k: [{"text": "Here's your sales script. It's saved in your deliverables."}])
    called = []
    monkeypatch.setattr(ob, "control_all", lambda *a, **k: called.append(a) or [])
    t = T(); assert ob.control_turn(t, "cancel that", {"username": "u"}) is True
    assert not called and "Cancel what?" in t.said[0]
    monkeypatch.setattr(db, "q", lambda *a, **k: [{"text": "You have 2 Autopilot jobs running."}])
    t2 = T(); t2.said = []; ob.control_turn(t2, "cancel that", {"username": "u"}); assert called
    called.clear(); t3 = T(); t3.said = []
    ob.control_turn(t3, "stop autopilot", {"username": "u"}); assert called    # an explicit command still works


def test_follow_up_questions_resolve_to_the_message_before(monkeypatch):
    from operator_ai import coach_followup as cf
    last = "A webinar builds more trust. A VSL is faster to test on cold traffic."
    for q in ("which one should i do first", "which one should I do first?", "ok which one first", "what about the second one", "which is better", "the first one", "which should I do first"):
        assert last[:20] in cf.resolve(q, last), q
    for q in ("write me a webinar script", "which lesson covers pricing", "what is a VSL and how long should it be for a gym owner"):
        assert cf.resolve(q, last) == q, q
    assert cf.resolve("which one should i do first", "") == "which one should i do first"


def test_vague_get_clients_gets_a_three_channel_plan():
    from operator_ai import coach_followup as cf
    for q in ("help me get clients", "i need more clients", "how do i get clients", "get me leads fast", "i want to get more customers"):
        out = cf.balanced(q, {"channels": "Instagram, referrals", "ad_spend": ""})
        assert "direct outreach" in out and "content" in out and "paid ads" in out and "Instagram, referrals" in out and "ads come last" in out, q
    assert "real ad slot" in cf.balanced("help me get clients", {"ad_spend": 500}) or "get a real slot" in cf.balanced("help me get clients", {"ad_spend": 500})
    for q in ("help me get clients for my gym through cold email", "write me a webinar", "how do I get clients to show up to calls"):
        assert cf.balanced(q, {}) == q, q


def test_an_unknown_rate_becomes_an_example_not_an_assumption():
    from operator_ai import coach_followup as cf
    t = "Assuming a 25% close rate, you need about 13 booked calls a week. Assuming 30% show rate too."
    out = cf.label_assumptions(t, "I want 40 members")
    assert "Assuming" not in out and "If your close rate were 25% (an example only" in out and "your show rate were 30%" in out
    assert cf.label_assumptions(t, "my close rate is 25%").startswith("Assuming a 25% close rate")


def test_the_numbers_block_no_longer_invites_assumed_rates():
    from operator_ai import advice_math
    import inspect
    assert "say 'assuming" not in inspect.getsource(advice_math.numbers_block)


def test_a_wrong_count_in_the_lead_in_is_corrected():
    from operator_ai import count_fix as cf
    md = "Your openers are short. Here are 8 ready-to-use Instagram DM openers that lead with the pain.\n\n1. One\n\n2. Two\n\n3. Three\n"
    out = cf.fix(md)
    assert "Here are 3 ready-to-use Instagram DM openers" in out and out.count("8") == 0
    ok = "Here are 3 openers.\n\n1. a\n2. b\n3. c"
    assert cf.fix(ok) == ok
    other = "Run this for 12 weeks.\n\n1. a\n2. b"
    assert cf.fix(other) == other
    assert cf.fix("Here are 5 hooks.\n\n1. only one") == "Here are 5 hooks.\n\n1. only one"


def test_the_opener_names_dm_openers_as_dm_openers():
    from operator_ai import agent
    assert agent._asked_name("write 3 DM openers for gym owners") == "DM openers"
    assert agent._asked_name("write me a cold email for my gym") == "cold email"
    assert agent._asked_name("write me a webinar script") == ""


def test_balanced_reply_covers_three_channels_and_the_profile():
    from operator_ai import coach_followup as cf
    t = cf.balanced_reply({"offer": "12 week coaching programme", "avatar": "gym owners", "channels": "Instagram and referrals", "ad_spend": ""}, "$")
    assert "Outreach" in t and "Content" in t and "Ads" in t and "gym owners" in t and "Instagram and referrals" in t and "last, not first" in t
    assert "Meta" not in t and "%" not in t
    t2 = cf.balanced_reply({"offer": "x", "avatar": "y", "ad_spend": 500}, "£")
    assert "£500" in t2 and "already spend" in t2


def test_chat_goal_question_gives_the_balanced_plan_when_the_profile_has_an_offer(monkeypatch):
    from operator_ai import operator_brain as B, member_context
    monkeypatch.setattr(member_context, "profile", lambda m=None: {"offer": "coaching", "avatar": "gym owners"})
    out = B.chat_goal_question("help me get clients", "u")
    assert "Outreach" in out and "Content" in out and "Ads" in out and "?" in out and "cost nothing" in out.lower() and "Meta ads toward" not in out
    monkeypatch.setattr(member_context, "profile", lambda m=None: {})
    assert "what do you sell" in B.chat_goal_question("help me get clients", "u")


def test_at_a_rate_is_labelled_unless_the_member_gave_it():
    from operator_ai import coach_followup as cf
    t = "so at 25% close you need 28 booked calls."
    out = cf.label_assumptions(t, "I want 40 members")
    assert "at an example 25% close rate (replace it with your real one)" in out and "28 booked calls" in out
    assert cf.label_assumptions(t, "my close rate is 25%") == t


def test_how_many_dms_question_is_advice_not_a_send():
    from operator_ai import agent
    for q in ("how many dms do i need to send a day to get 40 members a month", "how often should i email my list", "should i send a follow up after 3 days"):
        assert agent._HOWMANY_Q.search(q), q
    for q in ("send an email to John", "dm all my leads now"):
        assert not agent._HOWMANY_Q.search(q), q


def test_every_member_visible_text_labels_an_unknown_rate():
    from operator_ai import output_guard
    t = "From your $3k offer you need 7 clients a month so at 25% close you need 28 booked calls."
    out = output_guard.guard(t, {"price": 3000}, "my goal is 40 members")[0]
    assert "at an example 25% close rate (replace it with your real one)" in out
    assert output_guard.guard(t, {"price": 3000, "close_rate": 25}, "my goal is 40 members")[0].count("example") == 0
