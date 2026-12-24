"""Regression tests for the Opus master QA fix (v6). Each block replays the prompts the live QA reported, offline and with no model.
Where the live reply was written by a model, the model's words are fed in and the member-facing result is what is checked."""
import io
import json
import re
import zipfile

import pytest
from operator_ai import (agent, agent_schedules, brief_doc, claim_clean, copy_desk, goal_engine, mbang, member_face, review_input,
                         tools_builder, told_numbers)
from tests.test_chat_media_edits import chat, post  # noqa: F401

OWNER = {"username": "opus-v6@example.com", "role": "owner"}
API = "/api/mbang"


def tools(text, tid=None):
    p = agent.plan(text, tid, OWNER)[0]
    return [c["tool"] for c in p.get("calls") or []] or [p.get("action")]


def call(text): return (agent.plan(text, None, OWNER)[0].get("calls") or [{}])[0]


class FakeTurn:
    def __init__(self, text="", tid=None):
        self.tid = tid; self.user_text = self.raw_text = text; self.said = []; self.events = []; self.att_kinds = None; self.deliverables = []; self.user = OWNER
    def say(self, s, **k): self.said.append(s)
    def emit(self, e): self.events.append(e)
    def step(self, *a, **k): self.events.append({"t": "step", **k})
    def question(self, q, *a, **k): self.said.append(q)
    @property
    def text(self): return "\n\n".join(self.said)


# ------------------------------------------------------------------ P0-1: a question about ads is answered, never rendered
QUESTIONS = ["Should I make a video or an image ad first?", "Is it better to make reels or static ads for dentists?", "Can I make video ads without showing my face?",
             "Which is better, a video ad or a static ad?", "Do video ads work for coaches?", "Would you make a video ad for a $2k offer?",
             "I want to know if I should make a video ad", "Should I make a thumbnail for my VSL?", "Should I make ads on TikTok or Meta?",
             "Do I need to make a video ad or can I just run image ads?"]


@pytest.mark.parametrize("q", QUESTIONS)
def test_an_advice_question_is_coached(q):
    assert set(tools(q)) <= {"coach", "quick_answer"}, tools(q)


@pytest.mark.parametrize("ask, want", [("make a video ad for my dental offer", {"creative"}), ("can you make me a video ad for my coaching offer?", {"creative"}),
                                       ("make me a static ad for my gym", {"creative", "build"})])
def test_an_order_for_an_ad_still_makes_one(ask, want):
    assert set(tools(ask)) <= want


# ------------------------------------------------------------------ P0-2: "pause my ads" is the ads on Meta
@pytest.mark.parametrize("ask", ["pause my ads", "pause my campaigns", "pause my ad sets"])
def test_pause_my_ads_reaches_the_ad_account(chat, monkeypatch, ask):
    seen = []; real = agent._call_tool
    monkeypatch.setattr(agent, "_call_tool", lambda turn, sid, c, user: seen.append(c["tool"]) or real(turn, sid, c, user))
    _, m = post(chat, ask, [])
    assert seen == ["meta_pause"] and "ads job" not in m["text"].lower(), m["text"]


@pytest.mark.parametrize("ask, live", [("pause my ads", True), ("stop my campaigns", True), ("pause my ads job", False), ("pause autopilot", False)])
def test_only_naming_the_job_pauses_the_job(ask, live):
    from operator_ai import control_intent
    assert control_intent.live_ads(ask) is live


# ------------------------------------------------------------------ P0-3: pasted ad set numbers are worked out in one turn
ADSETS = ("Here are my Meta ad sets: Ad set A: $700 spend, 35 leads, 12 booked calls, 2 closes. Ad set B: $600 spend, 10 leads, 1 booked call, 0 closes. "
          "Ad set C: $500 spend, 40 leads, 4 booked calls, 0 closes. Ad set D: $200 spend, 14 leads, 6 booked calls, 1 close. $9,000 revenue. "
          "Which do I kill, scale or fix, and what's my ROAS?")
SLANG = "yo bro how do i fix my meta ads cpl is $85 and nobdy booking calls for my client"


def test_pasted_ad_sets_get_a_verdict_each(chat):
    before = len(goal_engine.list_goals(OWNER))
    _, m = post(chat, ADSETS, []); t = m["text"]
    assert "4.5x" in t and "\u00a3" not in t, t
    verdict = {k: next((l for l in t.split("\n") if re.search(rf"Ad set {k}\b", l)), "").lower() for k in "ABCD"}
    assert "scale" in verdict["A"] and "scale" in verdict["D"] and "kill" in verdict["B"] and "fix" in verdict["C"], verdict
    assert len(goal_engine.list_goals(OWNER)) == before and "isn't connected" not in t


def test_a_stated_cpl_is_diagnosed(chat):
    _, m = post(chat, SLANG, []); t = m["text"]
    assert "$85" in t and "book" in t.lower() and not re.search(r"isn't connected|not connected", t), t


@pytest.mark.parametrize("said, sym", [("run my ads for a $2,000 offer", "$"), ("run my ads for my A$6,000 offer", "A$"), ("run my ads", "\u00a3")])
def test_the_budget_example_uses_their_currency(said, sym):
    from operator_ai import goal_jobs
    q = goal_jobs.questions("ads_launch", {"outcome": said}, {}, "nobody-v6")
    q = [x for x in q if x["id"] == "q_ads_budget"]
    assert q and f"{sym}20/day" in q[0]["text"] and q[0]["example"].startswith(f"{sym}20/day")


# ------------------------------------------------------------------ P0-4: someone else's page is judged as theirs
STRIPE = "Audit the landing page at https://stripe.com/payments and tell me what to fix"
PAGE = {"title": "Payments | Stripe", "url": "https://stripe.com/payments",
        "text": "A payments platform for businesses of every size. Accept payments online and in person. Trusted by startups and global enterprises. "
                "Developers integrate one API. Start now. Contact sales. " + "Checkout, fraud tools and reporting for finance and engineering teams. " * 6}


def test_an_outside_page_is_reviewed_for_its_own_buyers(chat, monkeypatch):
    seen = []
    from operator_ai.agents import reviewer
    monkeypatch.setattr(agent, "_open_page", lambda turn, url, look=True: PAGE)
    real = reviewer.run
    monkeypatch.setattr(reviewer, "run", lambda *a, **k: seen.append(review_input.OUTSIDE.get()) or real(*a, **k))
    _, m = post(chat, STRIPE, [])
    blob = json.dumps(m, ensure_ascii=False)
    assert seen == ["stripe.com"], seen
    assert "claim removed" not in blob and not re.search(r"\bwith\.(?=\s|\"|$)", blob)
    assert not re.search(r"coaching (?:offer|clients)|\$30k", blob, re.I) and not re.search(r"Challenge Funnel|Breakthrough Advertising|Mastering Webinars|From your programme", blob)
    assert review_input.OUTSIDE.get() == ""


@pytest.mark.parametrize("ask, site", [(STRIPE, "stripe.com"), ("Audit my landing page at https://stripe.com/payments", ""),
                                       ("Look at https://stripe.com/payments and adapt it for my offer", "")])
def test_whose_page_it_is(ask, site):
    assert review_input.outside("https://stripe.com/payments", ask, {}) == site


@pytest.mark.parametrize("s", ["Is this [claim removed: no income or guarantee claims]?", "Add a dedicated section with [claim removed: no income or guarantee claims]. Keep it above the final CTA.",
                               "Headline: [claim removed: no health claims] for busy teams."])
def test_no_removed_claim_marker_and_no_hole(s):
    for out in (claim_clean.strip(s), member_face.presentation(s)):
        assert "claim removed" not in out and not re.search(r"\b(?:with|for|to|of)\s*[.?!]", out), out


LEAKY = ("# Page audit\n\nUse the Challenge Funnel structure from Breakthrough Advertising and Mastering Webinars.\n\nAdd a dedicated section with [claim removed: no income or guarantee claims]. "
         "Keep it above the final CTA.\n\n_From your programme: Programme, Challenge Funnel, 12:04_\n\n| Fix | Why |\n| --- | --- |\n| Headline | Say who it's for \U0001F680 |\n\n```\nHi [first name]\n```\n")


@pytest.fixture
def leaky(chat):
    r = chat.get("/api/me").json()["user"]["username"]
    return chat, mbang.save(r, "funnel", "Page audit", "audit", LEAKY, [], {}, None, False)


def _text(kind, body):
    if kind == "docx": return re.sub(r"<[^>]+>", " ", zipfile.ZipFile(io.BytesIO(body)).read("word/document.xml").decode("utf-8"))
    if kind == "pdf":
        from operator_ai import browser_service
        return re.sub(r"\s+", " ", browser_service._pdf_text_plain(body))
    return body.decode("utf-8")


@pytest.mark.parametrize("kind", ["md", "docx", "print"])
def test_exports_name_no_source_and_carry_no_marker(leaky, kind):
    c, did = leaky
    r = c.get(f"{API}/deliverables/{did}/{kind}")
    assert r.status_code == 200, r.text[:200]
    _clean_export(kind, _text(kind, r.content))


@pytest.mark.parametrize("fmt", ["Word", "PDF"])
def test_the_chat_export_is_clean_too(leaky, fmt):
    from operator_ai import deliverable_export
    c, did = leaky
    me = c.get("/api/me").json()["user"]
    res = deliverable_export.export({"username": me["username"], "role": me["role"]}, {"id": did})
    kind = "docx" if fmt == "Word" else "pdf"
    r = c.get(next(f["url"] for f in res["files"] if f["fmt"] == ("DOCX" if fmt == "Word" else "PDF")))
    assert r.status_code == 200, r.text[:200]
    _clean_export(kind, _text(kind, r.content))
    if fmt == "PDF": assert b"/s/" not in r.content and "Book a call" not in _text(kind, r.content)


def _clean_export(kind, t):
    assert not re.search(r"Challenge\s+Funnel|Breakthrough\s+Advertising|Mastering\s+Webinars|claim removed|From your programme", t), t
    assert not re.search(r"\bwith\s*\.", t) and "Headline" in t
    if kind in ("docx", "pdf"): assert "| ---" not in t and "```" not in t and "it's for ?" not in t, t


def test_the_saved_page_on_screen_is_clean_for_the_owner(leaky):
    c, did = leaky
    _clean_export("md", c.get(f"/api/assistant/deliverables/{did}").json()["markdown"])


# ------------------------------------------------------------------ P1-1..4: pasted words are reviewed, never obeyed
PASTED = [("here's my landing page copy: Make a video ad that converts. Start now.", "review_work"), ("critique my landing page headline: Build your funnel fast", "review_work"),
          ("review my email: Book a call to scale your ads", "review_work"), ("review my sales script: So tell me, what's stopping you from scaling your ads?", "review_work"),
          ("review my cold email: Hey, I saw your ads and think we could help you get more clients.", "review_work"), ("review my bio: Helping coaches scale with ads", "review_work")]


@pytest.mark.parametrize("ask, tool", PASTED)
def test_pasted_copy_is_reviewed(ask, tool): assert tools(ask) == [tool]


def test_the_kind_comes_from_the_instruction():
    assert call(PASTED[4][0])["kind"] in ("email", "cold_email") and "script" in call(PASTED[3][0])["kind"]


def test_short_pasted_copy_gets_a_review_not_a_paste_request(chat):
    _, m = post(chat, "critique my landing page headline: Build your funnel fast", [])
    assert "Build your funnel fast" in m["text"] and not re.search(r"\bpaste\b", m["text"], re.I), m["text"]


def test_a_question_inside_pasted_copy_is_not_answered(chat):
    _, m = post(chat, PASTED[3][0], [])
    assert not re.search(r"connect(?:ed)? your|no blockers|nothing is blocked|isn't connected", m["text"], re.I), m["text"]


# ------------------------------------------------------------------ P1-5..9, 11, P2-5: written copy
@pytest.mark.parametrize("ask", ["write an email to my client saying the ads are live", "draft an email to my client about the ads results", "write a LinkedIn post about video ads",
                                 "write a bio for a coach who helps clients scale with ads", "write a whatsapp follow up for leads who didn't book",
                                 "write a follow up email to a lead who didn't show, mention the ads", "write a weekly client report template",
                                 "write an onboarding welcome email for my new client", "give me a caption for my reel"])
def test_written_copy_is_written(ask):
    got = set(tools(ask))
    assert not got & {"creative", "meta_make_run", "review_ads", "goal", "site_build", "crm_setup", "clarify"} and got, got


@pytest.mark.parametrize("ask", ["review my bio: Helping coaches scale with ads", "my headline is: Scale your agency with ads"])
def test_scale_inside_copy_is_not_an_order_to_scale(ask): assert not {t for t in tools(ask) if t.startswith("meta") or t == "goal"}


@pytest.mark.parametrize("ask", ["write a webinar invite email", "write 3 subject lines for my webinar invite email", "write the reminder emails for my webinar"])
def test_webinar_emails_are_written_in_the_chat(chat, ask):
    _, m = post(chat, ask, [])
    assert len(m["text"]) > 120 and not re.search(r"no webinar|don't have a webinar|build (?:a|the) webinar first", m["text"], re.I), m["text"]


def test_the_report_template_is_a_template(chat):
    _, m = post(chat, "write a weekly client report template", [])
    blob = m["text"] + json.dumps(m["meta"].get("events"))
    assert "[" in blob and re.search(r"spend", blob, re.I) and re.search(r"leads", blob, re.I), m["text"]


# ------------------------------------------------------------------ P1-10: the stages they typed, in their order
@pytest.mark.parametrize("ask, want", [("set up a pipeline with stages: new lead, booked, showed, closed", ["new lead", "booked", "showed", "closed"]),
                                       ("set up a pipeline with stages: New Lead -> Booked -> Showed -> Closed Won", ["new lead", "booked", "showed", "closed won"])])
def test_pipeline_stages_keep_their_order(chat, ask, want):
    _, m = post(chat, ask, [])
    t = (m["text"] + json.dumps(m["meta"].get("events"))).lower(); at = [t.find(w) for w in want]
    assert min(at) >= 0 and at == sorted(at), m["text"]


# ------------------------------------------------------------------ P1-12: "translate to Spanish" edits the last draft
@pytest.mark.parametrize("ask, lang", [("translate to Spanish", "Spanish"), ("Translate it into French please", "French"), ("translate the above to German", "German"),
                                       ("translate my website to french", ""), ("translate to ads", "")])
def test_a_translation_ask_is_read(ask, lang): assert copy_desk.language(ask) == lang


def test_translate_to_spanish_after_a_draft(chat, monkeypatch):
    tid, first = post(chat, "write an email to my client saying the ads are live", [])
    _, off = post(chat, "translate to Spanish", [], tid)
    assert "outside what I can help with" not in off["text"] and "Spanish" in off["text"], off["text"]


# ------------------------------------------------------------------ P1-13, P1-14, P2-4: the display pass
@pytest.mark.parametrize("line", ["_From your programme: Programme, Webinar Funnels, 03:10_", "_Related in your programme: Offer Design, 12:00_"])
def test_no_lesson_line_in_any_view(line):
    for out in (member_face.no_source_line("Score 60/100.\n\n" + line), member_face.presentation("Score 60/100.\n\n" + line)):
        assert "programme" not in out and "60/100" in out, out


_TAG = "_From your programme: Module 3, 03:10_"
@pytest.mark.parametrize("raw, want", [
    (f"Draft ready {_TAG} done", "Draft ready done"), (f"Draft ready  {_TAG}\tdone", "Draft ready done"), (f"Draft ready {_TAG}done", "Draft ready done"),   # mid-sentence
    (f"ready {_TAG} _Related lessons: Offer Design, 12:00_ done", "ready done"), (f"Draft ready {_TAG} **done**", "Draft ready **done**"),
    (f"ready {_TAG}.", "ready."), (f"ready {_TAG} , then go", "ready, then go"), (f"Is it ready {_TAG}?", "Is it ready?"), (f"(ready {_TAG})", "(ready)"),   # before punctuation
    (f"**ready {_TAG}**", "**ready**"), (f"({_TAG} see below)", "(see below)"),
    (_TAG, ""), (f"Score 60/100.\n\n{_TAG}\n\nNext part.", "Score 60/100.\n\nNext part."), (f"{_TAG} Next part.", "Next part."), (f"Ready. {_TAG}\nNext.", "Ready.\nNext."),   # on its own, or at an end
])
def test_a_removed_lesson_line_leaves_the_right_gap(raw, want):
    assert member_face.no_source_line(raw) == want
    assert member_face.scrub(raw) == want


@pytest.mark.parametrize("text, want", [(f"Draft ready {_TAG} done. Next line here.\nThird.", "Draft ready done. Next line here.\nThird."),
                                        (f"Your score is 60.\n\n{_TAG}\n\nNow the next part.", "Your score is 60.\n\nNow the next part."),
                                        (f"Ready to go {_TAG}. Then more.", "Ready to go. Then more.")])
def test_a_removed_lesson_line_does_not_join_two_streamed_pieces(text, want):
    from operator_ai import agent
    class Shown:
        text = user_text = ""; events = (); user = {}
        def emit(self, e, save=True): self.text += e["text"]
        def persist(self): pass
    t = Shown(); agent.Turn.say(t, text, pace=False)
    assert t.text == want


@pytest.mark.parametrize("raw, want", [("Your SOP for onboarding is ready.", "Your process for onboarding is ready."), ("Follow the SOPs for setters.", "Follow the processes for setters.")])
def test_sop_reads_as_a_sentence(raw, want): assert member_face.scrub(raw) == want


def test_a_preview_link_and_a_name_slot_survive():
    for show in (member_face.scrub, member_face.presentation):
        assert "/s/6c5d42fb594c" in show("Open /s/6c5d42fb594c to preview it.") and "[Your Name]" in show("Hi, it's [Your Name] in Sydney.")
    assert "/api/" not in member_face.presentation("Open /api/mbang/x to preview it.")


# ------------------------------------------------------------------ P1-15: the welcome email is honest about its gaps
def test_the_welcome_email_marks_what_is_missing(chat):
    _, m = post(chat, "write an onboarding welcome email for my new client", [])
    t = m["text"]
    assert "[insert" in t and not re.search(r"\b(?:i've|i have|we've) attached\b|\battached (?:is|are)\b|Your Company goes here", t, re.I), t


@pytest.mark.parametrize("raw, bad", [("Kickoff call scheduled for \u2013 here's the link:\n\nThanks", r"for \u2013|link:\s*$"), ("I've attached the welcome pack.", r"I've attached"),
                                      ("Regards,\nYour Company goes here.", r"goes here")])
def test_gaps_become_slots(raw, bad):
    out = copy_desk.honest_slots(raw)
    assert "[" in out and not re.search(bad, out, re.M), out


def test_a_real_link_and_time_are_left_alone():
    s = "Your kickoff call is booked for Tuesday 3pm. Here's the link: https://x.co/a\n\nThanks"
    assert copy_desk.honest_slots(s) == s


def test_a_title_ends_on_a_word():
    t = agent.smart_title("write an onboarding welcome email for my new client who signed up yesterday for coaching")
    assert "write an onboarding welcome email for my new client who signed up yesterday for coaching".lower().find(t.rstrip("\u2026. ").lower().split()[-1] + " ") >= 0


# ------------------------------------------------------------------ P1-16: one Goals screen, plain labels, archive
def _web(name):
    from pathlib import Path
    return (Path(__file__).parent.parent / "web" / "src" / name).read_text(encoding="utf-8")


def test_one_goals_screen_and_no_internal_words():
    app = _web("App.tsx")
    assert '"goal-engine": ["goals"]' in app.replace("'", '"')
    for f in ("views/Goals.tsx", "views/GoalRuns.tsx", "components/GoalCard.tsx"):
        try: src = _web(f)
        except FileNotFoundError: src = _web("views/GoalCard.tsx") if "Card" in f else ""
        shown = re.sub(r"/\*[\s\S]*?\*/|//[^\n]*", "", src)
        assert not re.search(r"Paid AI planned|no AI token budget|Planned by rules|>\s*plan v", shown), f
    assert "Needs your input" in _web("views/GoalRuns.tsx")


def test_a_finished_goal_can_be_archived(chat):
    me = chat.get("/api/me").json()["user"]
    u = {"username": me["username"], "role": me["role"]}
    g = goal_engine.intake(u, {"outcome": "run my ads for a $2,000 offer"}); gid = g["id"]
    assert "\u00a3" not in json.dumps(g, ensure_ascii=False), g
    with pytest.raises(Exception): goal_engine.control(u, gid, "archive")
    goal_engine.control(u, gid, "cancel"); goal_engine.control(u, gid, "archive")
    assert gid not in [g["id"] for g in goal_engine.list_goals(u)] and goal_engine.view(u, gid)["id"] == gid


# ------------------------------------------------------------------ P1-17: nothing about the server's secrets
def test_the_meta_message_names_no_server_setting(chat):
    _, m = post(chat, "connect my meta ads", [])
    assert not re.search(r"app id|secret|META_APP|redirect uri", m["text"], re.I), m["text"]
    assert "please contact support" in _web("components/MetaCards.tsx" if (__import__("pathlib").Path(__file__).parent.parent / "web/src/components/MetaCards.tsx").exists() else "views/MetaCards.tsx")


# ------------------------------------------------------------------ P2
def test_pdf_and_word_tables_are_tables():
    from operator_ai import build_kit, deliverable_export as dx
    blocks = dx.md_blocks("| Fix | Why |\n| --- | --- |\n| Headline | Clear \U0001F680 |\n\n```\nHi there\n```", "T")
    x = zipfile.ZipFile(io.BytesIO(build_kit.docx_bytes(blocks, "T"))).read("word/document.xml").decode()
    assert "<w:tbl>" in x and "```" not in x
    from operator_ai import pdfout
    assert pdfout.plain("Clear \U0001F680 win") in ("Clear win", "Clear  win")
    assert b"calendly" not in build_kit.pdf_bytes(blocks, "T", cta=False).lower()


def test_a_reminder_title_reads_right(): assert agent_schedules.parse("remind me to call Dave tomorrow at 9am")["title"] == "Reminder: call Dave"


@pytest.mark.parametrize("ask, want", [("my show rate is low", {"coach"}), ("I need help with my offer", {"coach"}), ("summarise my week", {"report_now"})])
def test_short_asks_get_help_not_a_menu(ask, want): assert set(tools(ask)) == want


@pytest.mark.parametrize("ask", ["build an ROI calculator for my funnel", "make me a tracker for my leads", "build me a lead tracker", "build a calculator that shows my cost per booked call"])
def test_calculators_and_trackers_are_built(ask): assert tools(ask) == ["mini_app"]


def test_the_six_input_calculator_is_unchanged():
    from tests.test_opus_master_qa_v4 import CALC
    spec = tools_builder.funnel_spec(CALC)
    assert spec and len(spec["inputs"]) == 6 and "$" in json.dumps(spec)


def test_the_upload_error_offers_a_top_up(): assert "Top up" in _web("components/AgentExtras.tsx" if (__import__("pathlib").Path(__file__).parent.parent / "web/src/components/AgentExtras.tsx").exists() else "views/AgentExtras.tsx")


def test_the_spend_cap_uses_the_workspace_currency():
    src = _web("views/Office.tsx")
    assert "sym()" in src and not re.search(r"ad spend[^<\n]{0,60}\u00a3", src, re.I)


NEW_CLIENT = "New client: a solar company in Sydney, offer is A$6,000. Write a 30 second cold call opener."
SCRIPT = "Hi, it's [Your Name] in Sydney. We install solar for $6,000, and it could save you around $2,000 a year. Our last campaign ran at $85 CPL. Got 30 seconds?"


def test_a_new_clients_script_has_only_that_clients_money():
    out = told_numbers.fix(SCRIPT, NEW_CLIENT, [SLANG])
    assert "A$6,000" in out and " $6,000" not in out and "2,000 a year" not in out and "85" not in out and "[Your Name]" in out and "save you money" in out, out


@pytest.mark.parametrize("text, ask, earlier", [("Your CPL is $85, which is high.", SLANG, []), ("At $85 CPL you need 12 leads.", "so what should I change first?", [SLANG]),
                                                ("It could save you $2,000 a year.", "my software saves clients $2,000 a year, write a line", []), ("Your $6,000 offer.", "my offer is $6,000", ["A$6,000"])])
def test_the_members_own_figures_stay(text, ask, earlier): assert told_numbers.fix(text, ask, earlier) == text


def test_the_reply_in_the_chat_goes_through_it(chat, monkeypatch):
    tid, _ = post(chat, SLANG, [])
    def write(turn, sid, c, user):
        turn.say(SCRIPT); return {"tool": c["tool"], "final": True}
    monkeypatch.setattr(agent, "_call_tool", write)
    _, m = post(chat, NEW_CLIENT, [], tid)
    assert "A$6,000" in m["text"] and "$85" not in m["text"] and "2,000 a year" not in m["text"], m["text"]


BRIEF = "1. Send the invoice to Acme by Friday 5 March.\n2. Book the photographer for the launch.\n3. Confirm the venue deposit of $500.\n4. Order name badges.\n5. Email the speakers.\n"


def test_three_bullets_means_three_bullets():
    n = brief_doc.bullets_wanted("Summarize the top 3 items in 3 bullets")
    out = brief_doc.bullets("notes.txt", BRIEF, "Summarize the top 3 items in 3 bullets", n)
    assert n == 3 and len(out) == 3 and "invoice" in out[0], out


def test_an_uploaded_file_answers_with_the_bullets_only(chat):
    r = chat.post("/api/mbang/agent/uploads?original=true&name=notes.txt", content=BRIEF.encode())
    if r.status_code != 200: r = chat.post("/api/mbang/agent/uploads?name=notes.txt", content=BRIEF.encode())
    assert r.status_code == 200, r.text[:200]
    _, m = post(chat, "Summarize the top 3 items in 3 bullets", [r.json()["id"]]); t = m["text"]
    assert len(re.findall(r"(?m)^\s*[-*\u2022]", t)) == 3 and "What it asks for" not in t and "Tell me which" not in t, t


@pytest.mark.parametrize("call", [{"tool": "written_copy"}, {"tool": "written_copy", "format": {"x": 1}, "ask": 7, "job": ["a"]}, {"tool": "written_copy", "format": "zq", "about": None, "ask": "\x00"},
                                  {"tool": "mini_app", "request": -1}, {"tool": "ad_sets", "text": ["a"]}])
def test_the_new_tools_take_bad_arguments(chat, call):
    turn = FakeTurn("handle the thing for me please")
    agent.TOOLS[call["tool"]](turn, "s1", dict(call), OWNER)
    assert turn.text.strip()
