"""Isolated memory, slide edits, and text guards for the PR 72 follow-up."""
import pytest

from operator_ai import (agent, agent_general, asked_items, chat_capture, member_data_guard,
                         member_face, webinarrun)
from operator_ai.turn_evidence import Evidence
from tests import test_photo_destination_evidence as base
from tests.audit596_kit import turn
from tests.test_astra_v13_p0 import demo  # noqa: F401

files = base.files


def test_scoped_recall(monkeypatch):
    memory = {"channel":"Channel: Google Search ads", "pref:schedule":"No calls on Thursdays",
              "retention":"Retention: 6 months", "price":"Price: £2,900"}
    monkeypatch.setattr(chat_capture, "current", lambda username: memory)
    def recall(q):
        return chat_capture.recall(base.U, q, None)
    for question in ["What platform is my website on?", "What platform do I host my site on?",
                     "Which platform is my funnel on?", "What CRM platform do I use?",
                     "Which platform do I use for email?"]:
        assert recall(question) is None
    for join in ["plus", "&", "as well as", "and also", "also"]:
        assert recall(f"What is my price {join} my accountant?") is None
        assert recall(f"What's my price {join} my marketing platform?") == memory["price"] + "\n" + memory["channel"]
    assert recall("How many days do clients stay with me?") == memory["retention"]
    assert recall("Which day do I never take calls?") == memory["pref:schedule"]


def test_unmapped_part_reaches_full_answer(demo, monkeypatch):
    turn(demo, "My price is £2,900/mo.")
    def answer(t, sid, c, user):
        t.say("DEMO full answer about your accountant.", pace=False)
    monkeypatch.setattr(agent_general, "t_answer", answer)
    _, msg = turn(demo, "What is my price plus my accountant?")
    assert "full answer about your accountant" in msg["text"]


@pytest.mark.parametrize("where", ["to the whole deck and slide 2", "across the deck, including slide 2",
                                   "to the homepage and slide 2", "to the website as well as slide 2",
                                   "to our newsletter plus slide 2"])
@pytest.mark.parametrize("remove", [False, True])
def test_prefix_destination(files, monkeypatch, where, remove):
    slug = base.webinar()["slug"]
    if remove:
        where = where.replace("to ", "from ")
        base.placement.change(base.U, "site:" + slug, 2, files, thread=15, client=None)
    before = webinarrun.load(slug)
    t, reply = base.edit(monkeypatch, slug, ("Remove the photo " if remove else "Add this photo ") + where, None if remove else files)
    assert t.clarifying and "single slide" in reply and not t.evidence.photo_receipts
    assert webinarrun.load(slug) == before
    e = Evidence(15)
    e.record("photo_placement", "ok", {"position":2,"removed":remove})
    assert "couldn't confirm" in e.check(("I removed the photo " if remove else "I added the photo ") + where + ".")


@pytest.mark.parametrize("msg", ["Add this photo to slide 2 of my deck", "Replace the image on slide 2 of the deck"])
def test_deck_qualifier(files, monkeypatch, msg):
    slug = base.webinar()["slug"]
    t, reply = base.edit(monkeypatch, slug, msg, files)
    assert t.evidence.photo_receipts == {(2, False)} and "Photo saved" in reply
    assert set(webinarrun.load(slug)["member_photos"]) == {"2"}


@pytest.mark.parametrize("wrapper", ["- {}", "1. {}", "> {}", "> **{}**.", "“{}”."])
def test_image_markdown(wrapper):
    headline = "Drop 15 lbs in 90 Days Without Giving Up Family Dinners"
    quote = wrapper.format(headline)
    token = member_data_guard.IMAGE_LINES.set({headline})
    try:
        text = agent.drop_story_placeholders(agent.safe(quote + "\nDrop 25 lbs in 30 days."))
        assert text.strip() == quote
    finally:
        member_data_guard.IMAGE_LINES.reset(token)


@pytest.mark.parametrize("marker", ["[cut: claim]", "[rewrite: claim]", "[claim removed: claim]"])
def test_removed_slot(marker):
    before = f"The price is {marker} per month, billed yearly. Read the payment terms."
    assert member_face.scrub(before) == "Read the payment terms."
    assert member_face.presentation(before) == "Read the payment terms."


@pytest.mark.parametrize("ask", ["Give me a recap in 3 bullets", "Summarise this in three bullet points"])
def test_recap_in_bullets(ask):
    assert asked_items.requested_bullets("A\nB\nC", ask) == "- A\n- B\n- C"


def test_conversational_prefix():
    from operator_ai.photo_destination import single_slide
    assert single_slide("I want to add this photo to my homepage and slide 2") is None
    assert single_slide("I want to add this photo to slide 2 of my deck") == 2


@pytest.mark.parametrize("prefixes", [("- ", "- ", "- "), ("1. ", "2. ", "3. ")])
def test_complete_list_preserves_following_prose(prefixes):
    lead = "This week in the DEMO workspace\n\n"
    footer = "\n\nNothing was changed."
    reply = lead + "\n".join(prefix + item for prefix, item in zip(prefixes, "ABC")) + footer
    assert asked_items.requested_bullets(reply, "Summarise this in three bullets") == lead + "- A\n- B\n- C" + footer
