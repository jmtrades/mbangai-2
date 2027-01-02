"""Regression tests for generated and previously saved member content. Offline only."""
from types import SimpleNamespace
import io
import re
import zipfile
import zlib

import pytest

from operator_ai import (ad_playbook, agent, agent_exec, agent_methodlab, brand_copy,
                         claim_check, claim_clean, deck_design, deep_review, exec_hub,
                         export_clean, fee_math, full_build, grounding, guardrails,
                         llm, mbang, member_face, member_method, request_scope,
                         scenario_math, signoff, slide_copy, story_guard)
from tests.audit596_kit import model, turn
from tests.test_astra_v13_p0 import demo  # noqa: F401


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    monkeypatch.setattr(claim_check, "WORKED", type(claim_check.WORKED)("worked", default=""))
    monkeypatch.setattr(story_guard, "MEMBER_TEXT", type(story_guard.MEMBER_TEXT)("member", default=""))


REPORT = "£1,200 spent, 50 leads (£24 CPL), 15 booked calls, 10 showed, 2 closed at £2,200 each (£4,400 revenue)"
BODY = ("This week we spent £1,200 and generated 50 leads at £24 CPL.\n"
        "We booked 15 calls, 10 showed up, and closed 2 clients at £2,200 each.\n"
        "Revenue was £4,400 with 3.67x ROAS.")


@pytest.mark.parametrize("evidence", [REPORT, REPORT + ", 3.67x ROAS"])
def test_report_keeps_each_measured_fact(evidence):
    story_guard.MEMBER_TEXT.set(evidence)
    for clean in (agent.safe, mbang._scrub_claims, lambda s: claim_check.check(s, member_text=evidence, mode="chat")[0]):
        result = clean("Subject: Progress\n" + BODY)
        for value in ("£1,200", "50 leads", "£24", "15 calls", "10 showed", "2 clients", "£2,200", "£4,400", "3.67x ROAS"):
            assert value in result, result


def test_weekly_report_reaches_chat(demo, monkeypatch):
    model(monkeypatch, "Subject: Weekly update\n\nHi,\n\n" + BODY + "\n\nThanks")
    reply = turn(demo, "Write a weekly client update email reporting " + REPORT + ", 3.67x ROAS.")[1]["text"]
    assert "50 leads" in reply and "£4,400" in reply and "3.67x ROAS" in reply, reply


def test_decimal_in_reporting_sentence():
    line = "This week we generated 50 leads with 3.67x ROAS."
    assert guardrails.strip_invented_results(line, REPORT) == line
    assert "50 leads" not in guardrails.strip_invented_results(line, "Only 3.67x ROAS.")


def test_standalone_report_ratio():
    assert guardrails.measured_ratio("2.75x ROAS", "Spent €200, 2.75x.")
    assert not guardrails.measured_ratio("2.75x ROAS", "Spent €200, goal 2.75x.")
    assert not guardrails.measured_ratio("2.75x ROI", "Spent €200, 2.75x.")


def test_worked_values_are_not_interchangeable():
    claim_check.worked_out("32 leads, 9 booked calls")
    assert "32 leads" in mbang._scrub_claims("We generated 32 leads.")
    for line in ("We booked 32 calls.", "We generated 99 leads.", "We generated 32 leads for a new client."):
        assert line[:-1] not in mbang._scrub_claims(line)
    assert not guardrails.measured_ratio("3.67x ROAS", REPORT.replace("£4,400", "$4,400"))
    assert "3.67x" not in guardrails.strip_result_promises("You will get 3.67x ROAS.", REPORT + ", 3.67x ROAS")


FEES = ("Should we charge a flat £2,000/month retainer or £1,500 setup + 20% of added revenue "
        "for a clinic doing £35k/mo right now? Give me the pros, cons, and the exact math if we add £15k/mo.")


def test_fee_comparison_reaches_chat(demo, monkeypatch):
    model(monkeypatch, "Unrelated response.")
    message = turn(demo, FEES)[1]["text"]
    for value in ("£3,000", "£4,500", "£50,000", "£2,500", "£37,500", "£24,000"):
        assert value in message, message
    assert "attribution" in message
    assert not fee_math.compare(FEES.replace("£15k", "€15k"))
    assert "€1,500" in scenario_math.answer(FEES.replace("£", "€").replace("20%", "10%"))


def test_inline_arithmetic():
    math = "20% of £15,000 = £3,000. £1,500 + £3,000 = £4,500. £4,500 - £2,000 = £2,500. £2,000 × 12 = £24,000."
    assert claim_check.check(math, member_text=FEES, mode="chat")[0] == math
    assert not fee_math.verified("€15k + £1,500 = £16,500", FEES)
    assert not fee_math.verified("£2,000 * 12 = £29,000", FEES)
    assert not fee_math.verified("£7,000 + £1,500 = £8,500", FEES)
    out = claim_check.check("Pros: easy to bill. Cons: It costs £99,999.", member_text=FEES, mode="chat")[0]
    assert "easy to bill" in out and "Cons:" not in out


@pytest.mark.parametrize("key,label", [("big_belief", "Big belief"), ("story_beat_2", "Story beat 2"),
                                        ("secret_1_proof", "Secret 1 · Proof"), ("final_close", "Final close"),
                                        ("transition_to_offer", "Transition to offer")])
def test_saved_slide_outline(key, label):
    assert slide_copy.human_beat(key) == label
    text = export_clean.clean(f"## Story\n\nStart ({key}) [PROOF: a real, consented story] and {key.upper()}")
    assert label in text and key not in text.lower() and "PROOF:" not in text
    assert "https://example.org/final_close" in export_clean.clean("https://example.org/final_close")


def test_deck_files(tmp_path, monkeypatch):
    s = dict(beat="secret_1_proof", headline="An example", body=["[PROOF: a quote]", "An idea"],
             notes="Next [PROOF: tell a story] (final_close)")
    assert "Proof" in slide_copy.outline([s])
    item = deck_design.norm([s])[0]
    assert item["beat"] == "Secret 1 · Proof" and "[PROOF:" not in str(item)
    monkeypatch.setattr(full_build, "FILES", tmp_path)
    monkeypatch.setattr(deck_design, "enabled", lambda: False)
    full_build.deck_files([s], "Demo", "trial")
    with zipfile.ZipFile(io.BytesIO(next(tmp_path.rglob("*.pptx")).read_bytes())) as z:
        xml = b"".join(z.read(n) for n in z.namelist() if n.endswith(".xml"))
    from operator_ai import pdfout
    pdf = pdfout.slides_pdf([s], "Demo")
    stream = zlib.decompress(pdf.split(b"stream\n", 1)[1].split(b"\nendstream", 1)[0])
    for data in (xml, stream, next(tmp_path.rglob("*.html")).read_bytes()):
        assert b"SECRET 1" in data.upper()
        assert not re.search(rb"secret_1|final_close|\[proof:", data, re.I)


@pytest.mark.parametrize("style", ["ready to read aloud", "no timestamps", "zero stage directions", "no brackets", "spoken only"])
def test_bespoke_script_skips_frame(style):
    ask = "Write a 30-second video script for a local clinic targeting cyclists with sore knees, " + style
    assert not agent_methodlab.fast(ask, None, {})
    assert not agent_methodlab.strong(ask, None, {})


def test_custom_video_uses_writer(demo, monkeypatch):
    calls = model(monkeypatch, "Hook: Riding with sore knees?\nBody: Start with your saddle height.\nCTA: Book a bike fitting.")
    answer = turn(demo, "Write a 30-second vertical video script (hook, body, CTA) for a sports clinic targeting cyclists with knee pain. Ready to read aloud, zero stage directions or brackets.")[1]["text"]
    assert calls and "saddle height" in answer
    assert not re.search("Hook:|Filming and format|0-3s", answer)


def test_ad_framework_speech():
    result = ad_playbook.script(dict(topic="cycle fitting", audience="the cyclists", problem="sore knees", mechanism="a bike fitting"), "cold_30")
    words = ad_playbook.script_markdown(result, spoken=True)
    assert "cyclists" in words and "the the" not in words and "Filming" not in words and "0-3s" not in words


def draft(monkeypatch, raw, purpose, replies):
    calls, said = [], []
    t = SimpleNamespace(tid=None, user_text=raw, discard_context=True,
                        step=lambda *a, **kw: None, emit=lambda e: None, say=lambda s, **kw: said.append(s))
    def writer(notes, system, data, **kw):
        calls.append(system)
        answer = replies[len(calls) - 1]
        if isinstance(answer, Exception):
            raise answer
        return answer, {}
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(member_method, "writer_notes", lambda *a: ())
    monkeypatch.setattr(member_method, "writer_chat", writer)
    from operator_ai import copy_desk, fallback
    monkeypatch.setattr(copy_desk, "facts", lambda *a: {})
    monkeypatch.setattr(fallback, "void_charge", lambda: None)
    request_scope.answer(t, purpose, {"username": "demo"})
    return calls, said[-1]


@pytest.mark.parametrize("bad", [llm.LLMError("timeout"), "", "Subject: try this", "We work with clients. [cut]"])
def test_spoken_retry(monkeypatch, bad):
    calls, result = draft(monkeypatch, "Write a cold Loom script for bicycle shops", "spoken video script",
                          [bad, "Check the first screen. Can visitors book a fitting?"])
    assert len(calls) == 2 and "book a fitting" in result


@pytest.mark.parametrize("failure,expected", [(llm.LLMError("HTTP 503"), 2), (llm.SpendBlocked("over_cap", "limit"), 1)])
def test_spoken_fallback(monkeypatch, failure, expected):
    calls, result = draft(monkeypatch, "Write a cold Loom script for bicycle shops", "spoken video script", [failure] * 2)
    assert len(calls) == expected and "bicycle shops" in result and "[" not in result


@pytest.mark.parametrize("name", ["[Your Name]", "[Name]", "Alex"])
def test_spoken_intro(name):
    text = f"Hi, it's {name} here in Cardiff."
    cleaned = signoff.clean_slots(claim_check.public_copy(text, "", []))
    assert "Cardiff" in cleaned and "reaching out" in cleaned and "Alex" not in cleaned
    assert "Hi, The" not in claim_check.public_copy("Hi, this is Alex, The reason I called.", "", [])


def test_spoken_name_validation_after_slot_cleanup():
    raw = "Hi, I'm Alex. Take a look at this page."
    assert signoff.clean_slots(raw) == raw
    assert "Alex" not in claim_check.public_copy(request_scope.spoken_copy(raw), "Write a Loom", [])
    assert "Alex" in claim_check.public_copy(request_scope.spoken_copy(raw), "Write a Loom. I'm Alex.", [])


def test_location_survives_spoken_cleanup(monkeypatch):
    calls, reply = draft(monkeypatch, "Write a cold Loom script for bicycle shops", "spoken video script",
                         ["Hi, it's [Your Name] here in York. (Pause) Can visitors book a fitting?"])
    assert len(calls) == 1 and "reaching out from York" in reply and "Pause" not in reply


def test_opener_checked_after_claims(monkeypatch):
    story = "One clinic owner we work with in a similar town was constantly worried about diary gaps and inconsistent income."
    assert "diary gaps" not in claim_check.generated(story)
    sentence = "Can I ask how new patients arrange their first appointment with you? "
    answers = "\nObjection responses\n1. How about tomorrow?\n2. What would be useful?\n3. Is Tuesday better?"
    calls, result = draft(monkeypatch, "Write a 60-second cold call opener and 3 objection responses.", "inline copy",
                          [sentence * 9 + story + answers, sentence * 11 + answers])
    assert len(calls) == 2 and "an example" not in calls[0]
    assert 110 <= len(result.split("**Objection")[0].split()) <= 160 and "diary gaps" not in result


@pytest.mark.parametrize("phrase", ["lifts show rates 10–15 points", "raised open rates by 7 percentage points",
                                    "improves close rates 10%", "cuts re-injury rates", "cut booking rates by 20 percent",
                                    "raises click-through rates 3-7 points", "improving conversion rates by 4%"])
def test_unverified_lift(phrase):
    assert guardrails.LIFT.search(phrase)
    assert phrase not in guardrails.strip_result_promises(phrase)
    assert "Quick voice note explaining" in signoff.clean_slots("Quick voice note from [Your Name] explaining what to bring.")


@pytest.mark.parametrize("source", ["**Target Audience:** Busy UK professionals (30–50)",
                                   "Target Audience — Busy UK professionals (30-50)", "Target Audience:\n\nBusy UK professionals"])
@pytest.mark.parametrize("heading", ["## Target Audience", "**Target Audience:**", "Target Audience:"])
def test_rewrite_heading(source, heading):
    text = heading + "\n\n## Plan\n\nDiscuss time limits."
    assert "Busy UK professionals" in grounding.clean_rewrite(agent.safe(text), source)
    assert "Target Audience" not in grounding.clean_rewrite(text, "No facts")
    assert "In 90 Days" not in claim_clean.cut("Try a plan / Drop 15 lbs In 90 Days Without Giving Up Family Dinners", 13, 24)


@pytest.mark.parametrize("text", ["return it in extra patients inside 30-45 days", "make back the investment within 2 months",
                                  "earn back your payment in 90 days", "pay back the fee over 3 months"])
def test_implied_return(text):
    assert guardrails.ROI_PROMISE.search(text)
    assert text not in guardrails.strip_result_promises(text)
    assert " X." not in agent.safe("What I need from you are X.")
    assert signoff.clean_slots("X/Twitter, 3.67x, 10x\n## Part X") == "X/Twitter, 3.67x, 10x\n## Part X"


def test_slashed_headline_after_outcome_repair():
    for source in ("Drop 15 lbs / In 90 Days Without Giving Up Family Dinners",
                   "Build habits that support your health / Drop 15 lbs In 90 Days Without Giving Up Family Dinners"):
        assert agent.safe(source) == "Build habits that support your health"


def test_hero_scope(monkeypatch):
    assert "to more comfortable movement" in agent.safe("Get Back to Pain-Free Running in 8 Weeks")
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(deep_review, "_ground", lambda *a, **k: [])
    calls = []
    monkeypatch.setattr(llm, "chat", lambda s, *a, **k: (calls.append(s), None))
    deep_review.work("Book a fitting", "landing page", [])
    assert "Never introduce a video" in calls[0]


def test_offer_pruning():
    text = "## Price and value logic\nThis needs too many sales to move the needle. That's the frame. Flip it.\n## Services\nWeekly support."
    result = export_clean.clean(text, own="Write our £375 offer")
    assert "Weekly support" in result and "Price and value" not in result and "needle" not in result
    assert not claim_check.generated("Double their knee rehab revenue.")
    assert export_clean.clean("We triple their shop revenue.").strip() == "We track changes in revenue."
    assert "## Parent" in export_clean.clean("## Parent\n### Child\nContent\n## Empty")


@pytest.mark.parametrize("link", ["Calendly", "scheduling", "call"])
def test_booking_link(link):
    assert signoff.clean_slots(f"Choose a time: [{link} Link]") == "Choose a time: the booking page"
    assert "[Call Link](/s/demo)" == signoff.clean_slots("[Call Link](/s/demo)")


def test_repair_hook():
    text = "1. Only 0.8% click? Find a bike fitting near you.\n2. Only 2% of leads book?"
    out = claim_check.public_copy(text, "Write two hooks", [], hooks=True, profile={"audience": "Local cyclists"})
    assert "bike fitting" in out and "Local cyclists" in out and "%" not in out


def test_comparison():
    for clean in (brand_copy.pre, agent.safe, export_clean.clean):
        assert "Haynes" not in clean("Vs. Haynes’s **practice**:")
    assert "proven" not in brand_copy.LIBRARY_NAME
    assert agent.safe("GoHighLevel (GHL)") == "CRM"
    assert member_face.scrub("GHL / GoHighLevel") == "CRM"


def test_extensions():
    line = "The .txt includes a summary from the .md file."
    for clean in (agent.safe, brand_copy.pre, member_face.scrub, export_clean.clean):
        assert clean(line).strip() == line, clean


def test_setup_notice(monkeypatch):
    monkeypatch.setattr(exec_hub, "_setup_note", lambda _: "")
    error = exec_hub.SetupNeeded("email_send")
    assert "needs Your" not in str(error)
    steps, cards, replies = [], [], []
    action = {"status": "failed", "error": {"kind": "setup", "message": str(error)}}
    monkeypatch.setattr(exec_hub, "propose", lambda *a: action)
    monkeypatch.setattr(agent_exec, "action_card", lambda t, a, u: cards.append(a))
    t = SimpleNamespace(tid=None, step=lambda *a, **kw: steps.append(kw), say=replies.append)
    agent_exec.propose_and_report(t, "a", {}, "email_send", "send", {}, "Send")
    assert cards == [action] and steps[0]["detail"].endswith("setup needed")
    assert str(error) not in replies[0] and "card" in replies[0]
