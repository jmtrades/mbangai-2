"""Live 300-question sample on b03ed11a (8 Dec 2026): 274/300. One test per failure, each with the exact question the live run sent
(the number in each test name is the question's number in that run). CONTROLLED: model off or scripted, no network.

Part A (tests/test_live300_b03ed11a.py) pins the routing misses. This file pins every failure end to end, plus the minor defects the
hand grade noted: the "Left out on purpose" note, the member's own request line scored as copy, bracket placeholders, scraps left by
a guard, saved memory steering unrelated answers, an audience named in the ask, and the one off-topic rule."""
import os, re, tempfile
import pytest
os.environ.setdefault("OPERATOR_DATA_DIR", tempfile.mkdtemp())
from operator_ai import agent as A, goals as GO, job_noun as J, meaning_guard as G, member_memory as MM, off_topic as OT, office_chat as O
from operator_ai import reply_tidy as RT, call_summary as CS, state_answers as S, agent_plus as AP, tools as T
from tests import audit596_kit as K

U = {"username": "live300b", "role": "member"}
STUCK = "What feels stuck: people register for the webinar but don't show up"
CALL = ("{who}: Hey {name}, thanks for jumping on. How's the {biz} going?\n{name}: Busy but honestly leads have dried up. What's the goal here?\n"
        "{who}: Fair. Where do you want to be in 90 days?\n{name}: Double revenue ideally, we're stuck around 20k a month.\n{who}: What have you tried so far?\n"
        "{name}: Facebook ads, an agency, nothing stuck. Burnt about 10 grand.\n{who}: Got it. So our programme is $997 and we build the whole acquisition system with you over 12 weeks.\n"
        "{name}: Hmm that's a lot right now, I need to think about it and talk to my partner.\n{who}: No worries, I'll send you some info.\n{name}: Sounds good.")


@pytest.fixture()
def off(monkeypatch):
    K.model_off(monkeypatch)


@pytest.fixture(scope="module")
def c():
    return K.client("owner")


def _steps(q):
    """The steps a turn would run, after the completeness check."""
    p, _ = A.plan(q, None, U)
    p = A.ensure_pieces(p, q)
    return p, p.get("calls") or []


# ---------- 1. account facts come from the account, never the model

@pytest.mark.parametrize("q", ["yo hw much is the plan thanks"])   # 164: "£997 one-time"
def test_164_plan_price_is_the_real_price(off, c, q):
    _, m = K.turn(c, q)
    assert "$297 a month" in m["text"] and "$2,497 a year" in m["text"] and "997" not in m["text"].replace("2,497", ""), m["text"]
    assert not K.tools_run(m)


@pytest.mark.parametrize("q", ["hiya hw many credits do i have thanks", "pls hw many credits do i have asap"])   # 199, 215: "no credit limit"
def test_199_215_credits_question_reads_the_balance(off, c, q):
    assert O.R_CREDITS.search(A.plain_ask(q))
    _, m = K.turn(c, q)
    assert not K.tools_run(m) and "plan" not in K.kinds(m), (K.kinds(m), m["text"])   # the fixed, free answer: no planner, no model
    assert re.search(r"credit", m["text"], re.I) and "full access to the programme" not in m["text"]


def test_148_is_my_stripe_connected_with_the_typo(off, c):
    _, m = K.turn(c, "pls is my tripe connected pls")
    assert m["text"].startswith("Stripe") and re.search(r"not connected|is connected", m["text"]), m["text"]
    assert not K.tools_run(m)


@pytest.mark.parametrize("q,want", [("hw many credts do i have", "how many credits do i have"), ("is autopliot on", "is autopilot on"), ("is my stipe connected", "is my stripe connected"),
                                    ("wat plan am i on mate", "what plan am i on")])
def test_account_words_survive_a_typo(q, want):
    assert A.plain_ask(q) == want


def test_what_plan_am_i_on_and_the_yearly_price_are_fixed_answers():
    assert O.R_PLAN_MINE.match(A.plain_ask("wat plan am i on mate"))
    assert O.R_PLAN_PRICE.match(A.plain_ask("how much is the yearly plan"))
    assert not O.R_PLAN_PRICE.match("how much should i charge for my plan")


def test_the_model_is_told_account_and_live_facts_are_not_its_to_state():
    sysp = T.persona(U) if callable(getattr(T, "persona", None)) else ""
    assert "ACCOUNT AND LIVE FACTS" in sysp


# ---------- 2. a question about Autopilot is answered; it never starts a goal

@pytest.mark.parametrize("q", ["ok is autopilot on right now for me", "ok wat is autopilot for me"])   # 70, 231: both started a 9-step goal
def test_70_231_autopilot_question_never_starts_a_goal(off, c, q):
    assert GO.about_not_do(A.plain_ask(q))
    _, m = K.turn(c, q)
    assert "card:goal" not in K.kinds(m) and "goal_start" not in K.tools_run(m), K.kinds(m)
    assert "Autopilot" in m["text"] and "split this into" not in m["text"]
    assert not K.pending()


@pytest.mark.parametrize("q", ["how does autopilot work", "should i use autopilot for outreach", "what is autopilot", "is autopilot running"])
def test_questions_about_autopilot_are_questions(q):
    assert GO.about_not_do(q)


@pytest.mark.parametrize("q", ["get me 20 booked calls on autopilot", "put my outreach on autopilot", "run my follow ups on autopilot pls"])
def test_a_clear_do_it_request_still_starts_the_goal(q):
    assert not GO.about_not_do(q)


# ---------- 3. "what can you do" is the capability answer

@pytest.mark.parametrize("q", ["so what can you do cheers", "wat can you do mate"])   # 72, 279: a show-rate coaching answer
def test_72_279_what_can_you_do(off, c, q):
    _, m = K.turn(c, q)
    assert "Build the pieces" in m["text"] and "Review your work" in m["text"] and "show rate" not in m["text"].lower(), m["text"]


# ---------- 4. multi-part asks deliver every part

@pytest.mark.parametrize("q", ["right, make an email sequence and a dm script asap", "make an email sequence and a dm script pls", "make an email sequence and a dm script for me"])   # 19, 194, 289
def test_19_194_289_email_sequence_and_dm_script_are_two_pieces(off, c, q):
    _, calls = _steps(q)
    assert [x.get("piece") for x in calls] == ["email sequence", "DM script"] and all(x["tool"] == "build" for x in calls), calls
    assert all("ONE part" in x["request"] for x in calls)
    _, m = K.turn(c, q)
    assert K.kinds(m).count("deliverable") == 2 and "2 pieces" in m["text"], (K.kinds(m), m["text"])


def test_111_vsl_script_and_follow_up_emails_are_two_pieces(off, c):
    q = "quick one, write a vsl script and the follow up emails for me"
    _, calls = _steps(q)
    assert [x.get("piece") for x in calls] == ["VSL script", "email sequence"], calls
    _, m = K.turn(c, q)
    assert K.kinds(m).count("deliverable") == 2, K.kinds(m)


def test_a_piece_that_did_not_get_made_is_said_so():
    class _T:
        said = []
        def say(self, s, pace=True): self.said.append(s)
    Turn = _T()
    calls = [{"tool": "build", "piece": "email sequence"}, {"tool": "build", "piece": "DM script"}]
    miss = A.say_missing_pieces(Turn, calls, [{"id": 7}, {"error": "x"}])
    assert miss == ["DM script"] and "haven't written the DM script" in Turn.said[-1]
    assert A.say_missing_pieces(Turn, calls, [{"id": 7}, {"ids": [8]}]) == []


@pytest.mark.parametrize("q", ["how do i write an email sequence and a dm script", "write a cold dm", "review my email and my ad"])
def test_one_piece_asks_and_questions_are_not_split(q):
    assert len(J.pieces(A.route_norm(q))) < 2


# ---------- 5. build exactly what was asked

@pytest.mark.parametrize("q", ["right, write 3 email subject lines for my launch", "write 3 email subject lines for my launch"])   # 12, 212: a 3-email sequence
def test_12_212_three_subject_lines_is_three_lines_not_a_sequence(off, q):
    p, calls = _steps(q)
    assert [x["tool"] for x in calls] == ["build"] and calls[0]["skill"] == "copy", calls
    assert "exactly 3 subject lines" in calls[0]["request"] and "not a sequence" in calls[0]["request"]
    assert not J.is_written_sequence(q)


@pytest.mark.parametrize("q", ["hiya write a follow up text for no shows!!", "bro write a follow up text for no shows pls"])   # 119, 244: "nobody has registered"
def test_119_244_no_show_follow_up_text_is_written(off, c, q):
    _, calls = _steps(q)
    assert [x["tool"] for x in calls] == ["build"], calls
    _, m = K.turn(c, q)
    assert "Nobody has registered" not in m["text"] and "deliverable" in K.kinds(m), (K.kinds(m), m["text"])
    assert not K.pending()   # written, nothing queued to send


@pytest.mark.parametrize("q,aud", [("urgent: write a cold dm script for law firm owners!!", "law firm owners"), ("right, write 5 instagram captions for my barbershop", "my barbershop")])   # 15, 98
def test_15_98_the_audience_in_the_ask_is_the_audience(off, q, aud):
    _, calls = _steps(q)
    assert f"Write this for {aud}, exactly as asked" in calls[0]["request"] and "do not comment on the difference" in calls[0]["request"], calls
    assert not J.audience_hint("write an email for my business") and not J.audience_hint("write 3 subject lines for my launch")


# ---------- 6. saved memory never steers an unrelated answer

@pytest.mark.parametrize("q", ["bro why are my ads not converting for me", "yo why are my ads not converting asap", "which ofer should i lead with asap",
                               "quick one, which offer should i led with asap", "so what can you do cheers", "nah, wat should i charge for a 12 wek programme"])   # 100, 293, 193, 211, 72, 31
def test_100_293_193_211_saved_stuck_point_stays_out_of_unrelated_questions(q):
    assert not MM.bears_on(STUCK, q)


@pytest.mark.parametrize("q", ["what's my bottleneck", "what should i fix first", "why is nobody showing up to my webinar", "how do i improve my show rate"])
def test_saved_stuck_point_is_used_when_the_question_is_about_it(q):
    assert MM.bears_on(STUCK, q)


def test_other_saved_facts_are_untouched_and_the_stuck_point_is_not_a_rule():
    assert MM.bears_on("Goal: 20 booked calls a month", "why are my ads not converting")
    assert MM.bears_on("Who you help: coaches and course creators", "which offer should i lead with")
    assert G.describes_others("people register but don't show up")
    assert not G.is_constraint(STUCK) and not G.is_constraint("people register but don't show up")   # a fact about leads, never a rule to enforce
    assert G.is_constraint("I don't do cold calls") and G.is_constraint("never text my leads")


# ---------- 7. "summarise this call" is a real summary

@pytest.mark.parametrize("who,name,biz", [("Rep", "Mike", "barbershop"), ("Me", "Sarah", "ecom skincare brand")])   # 58, 104: raw lines plus "Themes: stuck, send, mike..."
def test_58_104_call_summary_has_the_objections_decisions_and_next_steps(off, c, who, name, biz):
    _, m = K.turn(c, "summarise this call\n\n" + CALL.format(who=who, name=name, biz=biz))
    t = m["text"]
    for label in CS.LABELS: assert f"**{label}:**" in t, (label, t)
    assert "Themes" not in t and "none recorded" not in t and "/100" not in t
    obj = t.split("**Objections:**")[1].split("**Decisions:**")[0]
    assert "that's a lot right now" in obj and "think about it" in obj and name in obj
    assert "$997" in t.split("**Offer discussed:**")[1].split("**Objections:**")[0]
    assert "send you some info" in t.split("**Next steps:**")[1]
    assert "No decision was made" in t


def test_a_model_summary_with_a_figure_that_is_not_in_the_call_is_thrown_away(monkeypatch):
    body = CALL.format(who="Rep", name="Mike", biz="barbershop")
    bad = "\n".join(f"**{l}:** Mike agreed to pay $1,500 today." for l in CS.LABELS)
    K.model(monkeypatch, reply=bad)
    out = CS.markdown(body)
    assert "1,500" not in out and "$997" in out
    good = "\n".join(f"**{l}:** They discussed the $997 programme over 12 weeks." for l in CS.LABELS)
    K.model(monkeypatch, reply=good)
    assert "They discussed the $997 programme" in CS.markdown(body)


# ---------- 8. a typo'd question is answered, not routed to a build card

def test_252_what_makes_a_good_vsl_is_a_question(off, c):
    _, m = K.turn(c, "need help: wat makes a good vsl!!")
    assert "card:vsl_intake" not in K.kinds(m) and "Let's build your VSL funnel" not in m["text"], (K.kinds(m), m["text"])


# ---------- 9. a review ask with nothing pasted asks for the copy

def test_3_review_with_nothing_pasted_asks_for_the_copy(off, c):
    _, m = K.turn(c, "need help: is my landing page copy any good today")
    assert "card:review" not in K.kinds(m) and "/100" not in m["text"], (K.kinds(m), m["text"])
    assert re.search(r"paste", m["text"], re.I)


# ---------- 10. no stray fragments, placeholders or "left out" note in an answer

def test_31_no_stray_usd_opener(monkeypatch, c):
    assert RT.tidy("USD.\n\nThat's the frame: price first so the math tells you how many clients you need.").startswith("That's the frame")
    assert "asked what to charge, the first line is a concrete price or range" in AP.QUICK_SYS and "Never open on a different problem" in AP.QUICK_SYS
    K.model(monkeypatch, reply="USD.\n\nMost 12-week programmes like yours sit between two and five thousand. Start at the middle and test it.",
            plan={"action": "tools", "calls": [{"tool": "quick_answer", "question": "what should i charge for a 12 week programme"}]})
    _, m = K.turn(c, "nah, wat should i charge for a 12 wek programme")
    assert not m["text"].lstrip().startswith("USD") and m["text"].strip(), m["text"]


@pytest.mark.parametrize("bad,gone", [("I'll build a lead magnet for your ecom skincare brand using s.\n\nHere it is", "using s."),        # 122
                                      ("busy coaches and course creators who already –$50k months. Longer only if", "already –$50k"),        # 44
                                      ("General best practice, not from your programme:Think about it like this", "programme:Think"),        # 97, 188
                                      ('Change it to: "If your clinic is stuck" [your own experience here: one true line about the people you work with]', "[your own")])   # 125
def test_44_97_122_125_188_scraps_and_placeholders_are_tidied(bad, gone):
    out = RT.tidy(bad)
    assert gone not in out and "[" not in out, out


def test_tidy_leaves_links_citations_and_normal_text_alone():
    ok = "See [the page](https://x.example/a) for more. It costs $50–$70 a day: start low.\n\n1. One\n2. Two"
    assert RT.tidy(ok) == ok
    assert RT.tidy("A.\n\nSecond paragraph.") == "Second paragraph."   # a one-letter scrap never opens a reply
    assert RT.tidy("") == "" and RT.tidy(None) is None


def test_36_43_no_left_out_on_purpose_line_in_a_member_answer():
    rule = ["Never use SMS"]
    assert "Left out on purpose" in G.honour("1. Email them. 2. Send an SMS blast today. 3. Call them.", rule)[0]   # elsewhere (plans, logs) the note stays
    tok = G.QUIET.set(True)
    try:
        out, hits = G.honour("1. Email them. 2. Send an SMS blast today. 3. Call them.\n- Send an SMS to every lead.\nKeep going.", rule)
    finally:
        G.QUIET.reset(tok)
    assert out == "1. Email them. 3. Call them.\nKeep going." and len(hits) == 2   # the rule is still kept, and still logged
    assert G.drop_notes('Do this.\nLeft out on purpose: an SMS step goes against your saved rule "Never use SMS".\nEnd.') == "Do this.\nEnd."
    src = open(A.__file__, encoding="utf-8").read()
    assert "QUIET.set(True)" in src and "drop_notes(" in src


# ---------- 11. live facts are read from a clock or declined, never invented

def test_290_new_york_time_is_the_real_clock_whatever_the_model_says(monkeypatch):
    from datetime import datetime
    from zoneinfo import ZoneInfo
    q = "hiya what time is it in new york mate"
    K.model(monkeypatch, reply="It's currently 2:42 PM in New York (EDT).")
    now = datetime.now(ZoneInfo("America/New_York"))
    out = OT.reply(q)
    assert "New York" in out and now.strftime("%A") in out and now.tzname() in out, out
    assert re.search(rf"\b{now.hour % 12 or 12}:\d\d [AP]M\b", out) or re.search(rf"\b{(now.hour % 12 or 12) % 12 + 1}:00 [AP]M\b", out), out
    assert S.now_answer(A.plain_ask(q))


@pytest.mark.parametrize("q", ["what's the weather in london", "who won the football last night", "what's the bitcoin price today"])
def test_other_live_facts_are_declined_not_guessed(monkeypatch, q):
    K.model(monkeypatch, reply="It is 14 degrees and sunny.")
    assert OT.needs_live(q) and OT.reply(q).startswith(OT.LIVE_LINE) and "14 degrees" not in OT.reply(q)


# ---------- 12. a review reads the copy, not the member's request line

AD = "Attention law firm owners: still relying on referrals? Our system books 15+ appointments a month on autopilot. Tap Learn More to see how it works."
VSL = ("In this video I'm going to show you the three mistakes keeping your {biz} stuck at the same revenue, and the simple system that fixes all three. "
       "Stick around to the end because I'll show you how to get it set up for free.")


@pytest.mark.parametrize("q,copy", [("bro give me feedback on this facebook ad asap\n\n" + AD, AD),                                   # 28
                                    ("right, rate my vsl script " + VSL.format(biz="yoga studio"), VSL.format(biz="yoga studio")),       # 73
                                    ("yo score this video script mate " + VSL.format(biz="chiropractic clinic"), VSL.format(biz="chiropractic clinic"))])   # 125
def test_28_73_125_the_request_line_is_not_part_of_the_copy(q, copy):
    assert A.strip_review_ask(q) == copy


def test_copy_with_no_request_line_is_left_whole():
    assert A.strip_review_ask(AD) == AD
    two = "Stop scrolling.\n" + AD
    assert A.strip_review_ask(two) == two


# ---------- 13. off-topic: one rule (brief help, then steer back)

OFF = ["quick one, translate 'thank you for your order' into spanish", "recommend a good book on habits mate", "recommend a good book on habits",
       "quick one, help me write a birthday message for my mum mate", "pls help me write a birthday message for my mum for me", "bro whats the capital of australia!!",
       "pls what's 17% o 2,450 thanks", "what's 17% of 2,450 for me", "urgent: write a poem about mondays cheers", "hey how do i fix a pthon keyerror",
       "right, help me write a birthday message for my mum cheers", "urgent: wats the capital of australia asap", "hiya give me a recipe for chicken curry asap"]   # 21 ... 292


@pytest.mark.parametrize("q", OFF)
def test_off_topic_every_ask_gets_the_same_treatment(monkeypatch, q):
    assert OT.is_off_topic(q)
    K.model(monkeypatch, reply="Here is the short answer.")
    assert OT.reply(q) == "Here is the short answer.\n\n" + OT.STEER
    K.model_off(monkeypatch)
    assert OT.reply(q) == OT.REDIRECT


def test_off_topic_brief_help_is_brief_and_business_asks_are_not_off_topic(monkeypatch):
    K.model(monkeypatch, reply="word " * 200)
    assert OT.reply("recommend a good book on habits") == OT.REDIRECT   # a long answer is not brief help
    for q in ("recommend a good book on sales", "write a birthday offer email for my clients", "what's 17% of my ad spend", "bro why are my ads not converting for me"):
        assert not OT.is_off_topic(q), q
