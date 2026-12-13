"""Regression tests for the live member-chat bugs: a webinar hosting line said twice, member-facing
citation and vendor leaks, a spend block with no log line, a webinar with no slide files when AI
writing is off, and a goal preview cut in the middle of a word."""
import io
import json
from contextlib import redirect_stdout

from operator_ai import agent, cliptext, full_build, llm, webinarrun as W
from operator_ai.ai_ledger import LedgerHeld


class _Turn:
    def __init__(self):
        self.text = ""
        self.user_text = "build my webinar"
        self.user = {"username": "member", "role": "member"}
        self.fallback = ""

    def say(self, text, pace=True, facts="", post=None):
        self.text = (self.text + ("\n\n" if self.text else "") + str(text or "")).strip()
        return text

    def stream(self, system, user, fallback, max_tokens=500, model=None, post=None):
        self.fallback = fallback
        return self.say("Your webinar script is ready. Rehearse the close once.")


def _webinar(inline=None, ai=True):
    row = {"tool": "build", "skill": "webinar", "deliverables": [{"title": "Webinar plan"}], "ai": ai, "host_offer": W.HOST_LINE}
    if inline:
        row["inline"] = inline
    return row


def test_host_line_is_said_once_when_ai_is_off(monkeypatch):
    monkeypatch.setattr(llm, "available", lambda: False)
    monkeypatch.setattr(llm, "_proxied", lambda: False)
    t = _Turn()
    agent._wrap(t, [_webinar()])
    assert t.text.count("Want me to host and run it as well") == 1
    assert t.text.count(W.HOST_LINE) == 1


def test_host_line_is_said_once_on_the_shown_script(monkeypatch):
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(llm, "_proxied", lambda: False)
    t = _Turn()
    agent._wrap(t, [_webinar(inline="Here it is: the script.\n\nOpen with the promise.")])
    assert t.text.count(W.HOST_LINE) == 1
    assert "Here it is: the script." in t.text


def test_member_outline_does_not_name_citations_or_the_library(monkeypatch):
    from operator_ai import tenancy
    monkeypatch.setattr(llm, "available", lambda: False)
    monkeypatch.setattr(llm, "_proxied", lambda: False)
    monkeypatch.setattr(llm, "budget_zero", lambda: True)
    monkeypatch.setattr(tenancy, "is_client", lambda: True)
    t = _Turn()
    agent._wrap(t, [{"tool": "build", "deliverables": [{"title": "Webinar plan"}], "ai": False}])
    low = t.text.lower()
    assert "is an outline" in low
    for banned in ("cited", "programme library", "programme's own lines", "gohighlevel", "highlevel", "claude", "haynes"):
        assert banned not in low, banned


def test_spend_block_is_logged_without_secrets():
    buf = io.StringIO()
    with redirect_stdout(buf):
        LedgerHeld("supplier unverified (source=env): no real call has succeeded", "supplier_unverified")
        LedgerHeld("blocked token xai-SECRETKEY1234567890 was refused", "held")
    log = buf.getvalue()
    assert "supplier_unverified" in log and "no real call has succeeded" in log
    assert "SECRETKEY" not in log and "[REDACTED]" in log
    assert "[ai_ledger] AI call blocked by spend check" in log


def test_spend_block_wording_is_accurate_for_the_person_chatting():
    what, todo = llm.FALLBACK_WORDS["spend_blocked"]
    assert "paused for this workspace" in what.lower()
    assert "ask the workspace owner" not in todo.lower()
    assert "settings" in todo.lower() and "ai writing" in todo.lower()
    assert "ai budget" not in todo.lower()


def test_goal_preview_cuts_on_a_word():
    raw = "Click to book your free strategy call today with the team"
    out = cliptext.preview(raw, 42)
    assert out.endswith("…")
    words = raw.split()
    kept = out[:-1].split()
    assert kept and kept[-1] in words and kept[-1] != "t"
    assert out == "Click to book your free strategy call…"
    assert cliptext.preview("Book a call", 40) == "Book a call"
    longer = cliptext.cut("Line one stays.\nClick to book your free strategy call today", 40)
    assert longer.endswith("…")
    assert longer.rstrip("…").split()[-1] in ("stays.", "book", "your", "free", "strategy", "call")


def test_rules_webinar_deck_is_a_real_pptx_and_html(tmp_path, monkeypatch):
    monkeypatch.setattr(full_build, "FILES", tmp_path / "deliverable_files")
    title, slides = full_build.rules_webinar_slides(request="build my webinar on booking calls for busy dads", who="busy dads")
    assert full_build.DECK_MIN <= len(slides) <= full_build.DECK_MAX
    blob = json.dumps(slides).lower()
    for banned in ("cited", "programme library", "gohighlevel", "highlevel", "claude", "openai", "haynes", "sop ", "lesson ", "module "):
        assert banned not in blob, banned
    out = full_build.deck_files(slides, title, "rulesdeck", footer="Edit in your own words")
    assert out.get("pptx") == "deck.pptx" and out.get("html") == "deck.html" and "error" not in out
    from pptx import Presentation
    deck = Presentation(str(full_build.file_path("rulesdeck", "deck.pptx")))
    assert len(deck.slides) == len(slides)
    html = full_build.file_path("rulesdeck", "deck.html").read_text()
    assert "Edit in your own words" in html and slides[0]["headline"] in html


def test_build_my_webinar_with_ai_writes_a_20_to_26_slide_deck(tmp_path, monkeypatch):
    """When AI writing is available, Build my webinar produces the full deck files with no error."""
    monkeypatch.setattr(full_build, "FILES", tmp_path / "deliverable_files")

    def fake_call(system, user, max_tokens, temperature=0.5):
        if "decide the spine" in system:
            return {"title": "Booking calls for busy dads", "promise": "A plan you can start this week", "audience": "busy dads",
                    "big_belief": "Order beats more effort", "secrets": ["Foundation", "Order", "Repeatable"],
                    "offer_name": "12-week coaching", "offer_core": "A plan and weekly support", "length_min": 70}
        if "slide deck" in system:
            return {"slides": [{"beat": "Beat", "headline": f"Point {i}", "body": ["One clear point"], "notes": f"Say point {i}."} for i in range(1, 23)]}
        return {"sections": [{"heading": "Spoken section", "body": "Here is the spoken line for this part of the session."}]}

    monkeypatch.setattr(full_build, "_call", fake_call)
    skill = {"key": "webinar", "title": "Webinar plan & script"}
    d, meta = full_build.build(skill, "Build my webinar on booking calls for busy dads", [], "audience: busy dads", None)
    assert not meta.get("deck", {}).get("error")
    assert meta["deck"].get("pptx") == "deck.pptx" and meta["deck"].get("html") == "deck.html"
    assert full_build.DECK_MIN <= meta["deck"]["slides"] <= full_build.DECK_MAX
    from pptx import Presentation
    deck = Presentation(str(full_build.file_path(meta["key"], "deck.pptx")))
    assert len(deck.slides) == meta["deck"]["slides"]
    assert "Point 1" in full_build.file_path(meta["key"], "deck.html").read_text()
    assert any("Slide deck" in str(s.get("heading")) for s in d["sections"])


def test_ai_webinar_deck_stays_between_20_and_26_slides():
    ai = [{"beat": "Beat", "headline": f"Slide {i}", "body": ["One point"], "notes": f"Say {i}"} for i in range(22)]
    kept, from_model = full_build.fit_webinar_slides(ai, title="Offer webinar")
    assert from_model and len(kept) == 22 and kept[3]["headline"] == "Slide 3"
    short, from_model = full_build.fit_webinar_slides(ai[:4], title="Offer webinar", who="busy dads")
    assert from_model is False and full_build.DECK_MIN <= len(short) <= full_build.DECK_MAX
    long, from_model = full_build.fit_webinar_slides(ai + ai, title="Offer webinar")
    assert from_model and len(long) == full_build.DECK_MAX
