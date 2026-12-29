"""PR 72. Offline API and draft checks with isolated DEMO fixtures."""
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from operator_ai import (agent, agent_general, agent_web, chat_capture, db, export_clean,
                         llm, member_face, runtime, sites, static_review, threads, webinarrun)
from operator_ai.turn_evidence import Evidence
from tests import test_photo_destination_evidence as base
from tests.audit596_kit import client, me, model_off, turn
from tests.test_astra_v13_finish import workspace  # noqa: F401
from tests.test_astra_v13_p0 import demo  # noqa: F401

files = base.files
chat = base.chat
ROOT = Path(__file__).resolve().parents[1]


def test_ordered_cross_chat_recall(demo, monkeypatch):
    tid = None
    for update in ("My price is £2,900/mo.", "I never take calls on Thursdays.", "My team has 3 setters.",
                   "My average client stays 6 months.", "I only run Google Search ads (never YouTube ads)."):
        tid, _ = turn(demo, update, tid)
    q = ("What is my DEMO price, which day do I never take calls, how many setters do I have, "
         "how long do clients stay, and what ad platform am I running?")
    new_tid, result = turn(demo, q)
    assert tid != new_tid
    expected = ("2,900", "Thursdays", "3 setters", "6 months", "Google Search", "never YouTube")
    positions = [result["text"].index(x) for x in expected]
    assert positions == sorted(positions)
    user = me(demo)
    with db.use(db.DEMO_DB):
        for ask, value in [("what day don't I take calls", "Thursdays"), ("which ad platform do I use", "Google"),
                           ("where do I run ads", "Google"), ("what are my call availability rules", "Thursdays"),
                           ("What's my price?", "2,900"), ("Which advertising platform do I use?", "Google")]:
            assert value in chat_capture.recall(user, ask, None)
        assert chat_capture.recall(user, "What's my platform and price?", None).startswith("Channel:")
        for missing in ("What is my price and who is my accountant?", "My price? Where is my office?",
                        "What's my price, audience and team?", "What is my price and why?"):
            assert chat_capture.recall(user, missing, None) is None
        monkeypatch.setattr(agent_general, "t_answer", lambda *a: "full answer")
        t = SimpleNamespace(user_text="What's my price and who is my accountant?", step=lambda *a, **k: None)
        assert agent_web.t_research(t, 1, {}, user) == "full answer"


HEADLINE = "Drop 15 lbs in 90 Days Without Giving Up Family Dinners"
IMAGE_LINES = ["DEMO AD CREATIVE - APEX DEMO COACHING", "Headline: " + HEADLINE,
               "Offer: DEMO 1-on-1 Coaching - GBP 1,800 / 12 weeks",
               "Metrics shown: CTR 0.9%, CPL GBP 42, Show Rate 38%", "CTA: Book Your Free DEMO Gameplan Call"]
READING = "TEXT ON IMAGE:\n" + "\n".join(IMAGE_LINES) + "\nWHAT IT SHOWS:\nDark headline.\nCLAIMS/CTA:\nBook now."


@pytest.mark.parametrize("wrapper", ["{}", "“{}”", "**{}**", "unlabelled"])
def test_transcription_stream_and_finish(chat, monkeypatch, wrapper):
    monkeypatch.setattr(llm, "vision", lambda *a, **k: READING)
    monkeypatch.setattr(llm, "real_available", lambda: True)
    monkeypatch.setattr(llm, "available", lambda: True)
    q = "Review this ad image and quote the exact headline on it."
    def write(t, brief, stills, refs, names):
        row = dict(image=1, detail=HEADLINE, verdict="Make the offer easier to spot.",
                   changes=["Increase contrast on the main button.", "Move the offer above the button.", "Give the headline more space."])
        reviews, contrasts = static_review._compose({"reviews":[row]}, stills, refs, asked=q)
        if wrapper == "unlabelled":
            reviews[1] = reviews[1].replace("Headline: ", "")
        else:
            reviews[1] = reviews[1].replace(HEADLINE, wrapper.format(HEADLINE))
        reviews[1] += "\nDrop 25 lbs in 60 days."
        return reviews, contrasts
    monkeypatch.setattr(static_review, "_write", write)
    stream = []
    emit = agent.Turn.emit
    def observe(self, event, *args, **kwargs):
        value = emit(self, event, *args, **kwargs)
        if event.get("t") == "delta":
            stream.append(self.text)
        return value
    monkeypatch.setattr(agent.Turn, "emit", observe)
    fid = chat.post(base.media.A + "/uploads?review=true&name=DEMO.png", content=base.media.photo((30, 90, 140))).json()["id"]
    _, msg = base.media.post(chat, q, [fid])
    for text in (stream[-1], msg["text"]):
        for line in IMAGE_LINES:
            if wrapper == "unlabelled":
                assert line.removeprefix("Headline: ") in text
            else:
                assert line.replace(HEADLINE, wrapper.format(HEADLINE)) in text
        assert "25 lbs" not in text
    assert "15 lbs" not in agent.drop_story_placeholders(agent.safe("Drop 15 lbs in 90 days."))


BAD = "Show an empty pipeline. [cut: a claim you can't back up]; Animated pipeline graphic shows deals moving."
GOOD = "Show an empty pipeline. Animated pipeline graphic shows deals moving."


def test_product_copy_and_saved_ads(workspace, monkeypatch):
    inbox = (ROOT / "web/src/views/Inbox.tsx").read_text().lower()
    assert not re.search(r"simulator|webhook|handler|mock transport", inbox)
    assert 'me.features.includes("channels") && !me.tenant' in inbox
    model_off(monkeypatch)
    c = client("student")
    try:
        studio = workspace.get("/api/studio")
        assert studio.status_code == 200
        assert not re.search(r"\([^()]*\b(?:method|lessons?)\)", studio.text, re.I)
        with db.use(db.DEMO_DB):
            run = runtime.Run("ads_ops", "DEMO ad", {}, subject=me(c)["username"])
            run.finish({"script": BAD})
            item = c.get(f"/api/runs/{run.id}")
            assert item.status_code == 200
            assert item.json()["output"]["script"] == GOOD
    finally:
        c.__exit__(None, None, None)
    assert member_face.scrub_run_output({"old_field": "A.; B"})["old_field"] == "A. B"
    assert GOOD in export_clean.clean(BAD, {"role":"student"})
    assert member_face.scrub("A. [method] ; B,; ; C") == "A. B; C"


EXTRA = [
    "the whole deck", "throughout the deck", "everywhere else", "the subsequent ones",
    "the ones surrounding it", "so on", "keep going", "duplicate it across", "the conclusion",
    "the FAQ", "the website", "the newsletter", "the homepage", "the same for the surrounding ones",
    "the appendix", "my brochure", "the whole presentation", "the pricing table", "our blog",
    "all remaining sections", "the next", "the back cover", "copy it everywhere", "the agenda",
    "the final panel", "our podcast", "the rest of the deck",
]


@pytest.mark.parametrize("extra", EXTRA)
@pytest.mark.parametrize("remove", [False, True])
def test_multi_destination(files, monkeypatch, extra, remove):
    slug = base.webinar()["slug"]
    if remove:
        for slot in (1, 2, 3):
            base.placement.change(base.U, "site:" + slug, slot, files, thread=15, client=None)
    before = webinarrun.load(slug)
    q = ("Remove the photo from " if remove else "Add this photo to ") + "slide 2 and " + extra
    t, reply = base.edit(monkeypatch, slug, q, None if remove else files)
    assert t.clarifying and "single slide" in reply
    assert not t.evidence.photo_receipts
    assert webinarrun.load(slug) == before
    e = Evidence(15)
    e.record("photo_placement", "ok", {"position":2,"removed":remove})
    claim = ("I removed the photo from " if remove else "I added the photo to ") + "slide 2, and " + extra + "."
    assert "couldn't confirm" in e.check(claim)


@pytest.mark.parametrize("modifier", [
    "and make the title bigger", "and add a title", "for my offer", "before my next call",
    "and make it 50% bigger", "in 16:9", ", and don't change anything else", "through the editor",
    "and add two captions under the title", ", with a title", "and centre it on the left", "and centre it", "and crop it to 4:3",
])
def test_slide_modifiers(files, monkeypatch, modifier):
    slug = base.webinar()["slug"]
    t, reply = base.edit(monkeypatch, slug, "Add this photo to slide 2 " + modifier, files)
    assert t.evidence.photo_receipts == {(2, False)} and "Photo saved" in reply
    assert set(webinarrun.load(slug)["member_photos"]) == {"2"}


def test_photo_receipt_modifiers():
    e = Evidence(15)
    e.record("photo_placement", "ok", {"position":2,"removed":False})
    for claim in ("I added the photo to slide 2 and kept the title.",
                  "I added the photo to slide 2 and made the title bigger.",
                  "Your photo is now on slide 2, ready for your next call.",
                  "I added the photo to slide 2 and removed the old one."):
        assert e.check(claim) == claim
    assert "couldn't confirm" in e.check("I added the photo to slide 2 and added it to Instagram.")
    for join in (" plus ", " or ", ", ", " & ", " as well as ", " and ", " and also "):
        assert "couldn't confirm" in e.check("I added the photo to slide 2" + join + "the portfolio.")


def test_photo_chat_api(chat, monkeypatch, tmp_path):
    monkeypatch.setattr(sites, "root", lambda: tmp_path)
    who = chat.get("/api/me").json()
    user = who.get("user") or who
    tid = agent.new_thread(user, "DEMO ceramics")
    slug = webinarrun.build(user, webinarrun.fill_defaults(dict(topic="Glazing", who="potters"), user),
                            thread_id=tid, demo=True)["slug"]
    event = {"t":"card", "kind":"webinar_run", "webinar":{"slug":slug}}
    threads.add_message(tid, "assistant", "DEMO draft", meta={"status":"done", "events":[event]})
    fid = base.media.upload(chat)
    _, saved = base.media.post(chat, "Add this photo to slide 2 and don't change anything else", [fid], tid=tid)
    assert "Photo saved on slide 2" in saved["text"]
    before = webinarrun.load(slug)
    for command, attachments in [("Add this photo to slide 2 and the whole deck", [fid]),
                                 ("Remove the photo from slide 2 and my newsletter", [])]:
        _, msg = base.media.post(chat, command, attachments, tid=tid)
        assert "single slide" in msg["text"]
        assert webinarrun.load(slug) == before


def test_recursive_shard_inventory(tmp_path):
    from scripts.pytest_discovery import test_files
    paths = test_files(ROOT)
    assert paths == sorted(set(paths))
    expected = {str(p) for p in (ROOT / "tests/funnel_engine").glob("test_*.py")}
    assert expected and expected.issubset(paths)
    for name in ("fixtures/test_example.py", "standins/test_demo.py", "__pycache__/test_cached.py",
                 "nested/_test_helper.py", "nested/test_real.py"):
        path = tmp_path / "tests" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
    assert test_files(tmp_path) == [str(path)]
    assert 'files = test_files(".")' in (ROOT / ".github/workflows/tests.yml").read_text()
    assert "files = test_files(repo)" in (ROOT / "scripts/pytest_shards.py").read_text()


def test_figure_note_follows_final_copy():
    from operator_ai.agents.coach import FIG_NOTE, reconcile_figure_notes
    note = FIG_NOTE.format(figs="£2,900, 45%, 20%")
    body = "Your offer costs £2,900. Aim for 45%."
    assert reconcile_figure_notes(body + "\n\n" + note, "Price: £2,900/mo") == body + "\n\n" + FIG_NOTE.format(figs="45%")
    assert reconcile_figure_notes("Set your price.\n\n" + note, "") == "Set your price."
    all_present = body + " Try 20% next.\n\n" + note
    assert reconcile_figure_notes(all_present, "") == all_present
    assert reconcile_figure_notes("Target 120%.\n\n" + note, "") == "Target 120%."


@pytest.mark.parametrize("prefix", ["", "{n}. ", "{n}) ", "• "])
def test_final_pitch_recap(demo, monkeypatch, prefix):
    from operator_ai.agents.coach import FIG_NOTE
    user = me(demo)
    turn(demo, "My price is £2,900/mo.")
    with db.use(db.DEMO_DB):
        t = agent.Turn(-724, -724, user)
        monkeypatch.setattr(t, "persist", lambda *a, **kw: None)
        t.user_text = t.raw_text = "Write a short pitch for my offer plus a 3-bullet recap."
        points = ["Define your audience.", "Show the process.", "Explain the next step."]
        t.text = ("DEMO coaching for founders at £2,900.\n\nRecap:\n"
                  + "\n".join(prefix.format(n=i) + line for i, line in enumerate(points, 1))
                  + "\n\nMost coaches see a 45% show rate and close 20% of calls.\n\n"
                  + FIG_NOTE.format(figs="£2,900, 45%, 20%"))
        t.finish()
        assert re.findall(r"(?m)^- (.+)$", t.text) == points
        assert "2,900" in t.text and not re.search("rules of thumb|45%|20%", t.text)


def test_summary_lines_only():
    from operator_ai.asked_items import requested_bullets
    lines = "DEMO pitch.\n\nOne idea.\nAnother idea."
    assert requested_bullets(lines, "a pitch plus a two-bullet summary") == "DEMO pitch.\n\n- One idea.\n- Another idea."
    assert requested_bullets(lines, "a pitch plus a 3-bullet recap") == lines
    assert requested_bullets("1. First\n2. Next", "a 2-bullet list") == "- First\n- Next"


def test_retained_figure_note_in_final_reply(demo, monkeypatch):
    from operator_ai.agents.coach import FIG_NOTE
    user = me(demo)
    with db.use(db.DEMO_DB):
        t = agent.Turn(-725, -725, user)
        monkeypatch.setattr(t, "persist", lambda *a, **kw: None)
        t.user_text = t.raw_text = "How can I organise my time?"
        note = FIG_NOTE.format(figs="5%")
        t.text = "Try reserving 5% of your time for reflection.\n\n" + note
        t.finish()
        assert "5% of your time" in t.text and note in t.text


@pytest.mark.parametrize("marker", ["[cut: unsupported]", "[rewrite: unsupported]", "[claim removed: unsupported]"])
def test_export_repairs_embedded_markers(marker):
    body = f"Add a dedicated section with {marker}. Keep it above the final CTA."
    assert export_clean.clean(body, {"role": "owner"}).strip() == "Add a dedicated section. Keep it above the final CTA."
    assert member_face.scrub(BAD.replace("[cut: a claim you can't back up]", marker)) == GOOD
