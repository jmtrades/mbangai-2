"""Build my webinar goes through the real mbang.py path, with AI and when the spend ledger blocks it.

The deck is a real 20-26 slide pptx and html file. The hosting offer is said once. Member-facing
text does not name a model, a lesson, an SOP, or a CRM.
"""
import base64
import json
import re
from pathlib import Path
import uuid

import pytest
from pptx import Presentation

from operator_ai import agent, db, full_build, llm, tenancy, webinarrun as W, workers
from operator_ai.llm import SpendBlocked

ASK = "Build my webinar on booking calls for busy dads who want a clear weekly plan for their coaching business"
BANNED = ("claude", "gpt", "grok", "anthropic", "openai", "xai", "gohighlevel", "highlevel", "ghl",
          "haynes", "lesson", "module", "citation", "sop", "programme library")
PROF = {"business_name": "Northside Coaching", "niche": "fitness for busy dads", "offer": "12-week coaching",
        "avatar": "busy dads", "result": "a plan they can start this week", "price": 2000}


class _Turn:
    def __init__(self, text):
        self.user_text, self.tid, self.t0 = text, None, 0
        self.events, self.deliverables, self.text = [], [], ""
        self.user = {"username": "member", "role": "owner"}

    def step(self, sid, **kw):
        self.events.append({"t": "step", "id": sid, **kw})

    def emit(self, ev, save=True):
        self.events.append(ev)
        return ev

    def say(self, text, pace=True, facts="", post=None):
        self.text = (self.text + ("\n\n" if self.text else "") + str(text or "")).strip()
        return text

    def stream(self, system, user, fallback, max_tokens=500, model=None, post=None):
        return self.say("Your webinar is ready to rehearse. Fill any brackets before you present.")

    def question(self, text, options):
        self.events.append({"t": "question", "text": text})


def _ws():
    with db.use(db.DB):
        db.init()
    t = f"w{uuid.uuid4().hex[:8]}"
    email = f"{t}@example.invalid"
    tenancy.provision(t, "Webinar Co", "client", owner_username=email, owner_password="correct-horse-battery-1")
    return t, {"username": email, "role": "owner", "name": "Sam"}


def _fake_call(system, user, max_tokens, temperature=0.5):
    if "decide the spine" in system:
        return {"title": "Booking calls for busy dads", "promise": "A plan you can start this week", "audience": "busy dads",
                "big_belief": "Order beats more effort", "secrets": ["Foundation", "Order", "Repeatable"],
                "offer_name": "12-week coaching", "offer_core": "A plan and weekly support", "length_min": 70}
    if "slide deck" in system:
        return {"slides": [{"beat": "Beat", "headline": f"Point {i}", "body": ["One clear point"], "notes": f"Say point {i}."} for i in range(1, 23)]}
    return {"sections": [{"heading": "Spoken section", "body": "Here is the spoken line for this part of the session. Say it in your own words."}]}


def _banned(blob):
    low = blob.lower()
    return [w for w in BANNED if w in low]


def _verify_bundled_fonts(html):
    """Check exact font bytes separately so encoded glyphs aren't treated as copy."""
    from operator_ai import ad_design, design_system

    def verify(match):
        family, payload = match.groups()
        assert family in design_system.FONTS
        font = Path(ad_design.__file__).parent / "static" / "fonts" / (family + ".woff2")
        assert base64.b64decode(payload, validate=True) == font.read_bytes()
        return match.group(0).replace(payload, "")

    return re.sub(r"@font-face\{font-family:mb([a-z0-9]+);src:url\(data:font/woff2;base64,([A-Za-z0-9+/=]+)\)", verify, html)


def test_deck_copy_check_keeps_slide_text_and_rejects_unknown_font_bytes():
    from operator_ai import ad_design
    face = "@font-face{font-family:mbinter;src:url(" + ad_design._font_uri("inter") + ")}"
    checked = _verify_bundled_fonts(f"<style>{face}</style><section>Week one</section>")
    assert not _banned(checked)
    assert "gpt" in _banned(_verify_bundled_fonts(f"<style>{face}</style><section>GPT</section>"))
    with pytest.raises(AssertionError):
        _verify_bundled_fonts("@font-face{font-family:mbinter;src:url(data:font/woff2;base64,YQ==)}")


def _deck(meta):
    deck = meta.get("deck") or {}
    assert deck.get("pptx") == "deck.pptx" and deck.get("html") == "deck.html", deck
    assert "error" not in deck
    assert full_build.DECK_MIN <= int(deck.get("slides") or 0) <= full_build.DECK_MAX
    key = deck.get("dir") or meta.get("key")
    pptx = Presentation(str(full_build.file_path(key, "deck.pptx")))
    html = full_build.file_path(key, "deck.html").read_text(encoding="utf-8")
    assert len(pptx.slides) == deck["slides"]
    assert len(pptx.slides) == html.lower().count("<section")
    return _verify_bundled_fonts(html)


@pytest.fixture
def member(tmp_path, monkeypatch):
    monkeypatch.setattr(full_build, "FILES", tmp_path / "deliverable_files")
    t, user = _ws()
    with tenancy.use(t):
        db.init()
        workers.init()
        workers.put_profile(user["username"], PROF, "test")
        yield user


def _run(user, turn):
    out = agent.t_build(turn, "s1", {"skill": "webinar", "request": ASK}, user)
    assert not out.get("question"), out.get("question")
    assert out.get("ids"), out
    agent._wrap(turn, [out])
    return out


def test_ai_on_mbang_path_writes_a_deck_and_offers_hosting_once(member, monkeypatch):
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(llm, "_proxied", lambda: False)
    monkeypatch.setattr(full_build, "_call", _fake_call)
    monkeypatch.setattr(llm, "chat", lambda *a, **k: (_ for _ in ()).throw(llm.LLMError("LLM disabled by OPERATOR_DISABLE_LLM")))
    turn = _Turn(ASK)
    turn.user = member
    tid = member["username"].split("@")[0]
    with tenancy.use(tid):
        out = _run(member, turn)
        row = db.q("SELECT markdown, meta FROM deliverables WHERE id=?", (out["ids"][0],), one=True)
        trace = json.loads(db.q("SELECT trace FROM runs WHERE agent='mbang_ai' ORDER BY id DESC LIMIT 1", one=True)["trace"])
    meta = json.loads(row["meta"] or "{}")
    html = _deck(meta)
    md = row["markdown"]
    assert "Point 1" in html or "Edit in your own words" in html or "AI-drafted" in html
    assert turn.text.count(W.HOST_LINE) == 1
    assert turn.text.count("Want me to host and run it as well") == 1
    blob = md + "\n" + html + "\n" + turn.text
    assert not _banned(blob), _banned(blob)
    steps = " ".join(p.get("step") or "" for p in trace.get("plan") or [])
    assert "SOPs" not in steps and "lessons" not in steps.lower() and "citation" not in steps.lower()


def test_spend_ledger_block_still_writes_the_rules_deck(member, monkeypatch):
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(llm, "_proxied", lambda: False)

    def blocked(*a, **k):
        raise SpendBlocked("held", "no approval for model grok-4 on xAI")

    monkeypatch.setattr(full_build, "build", blocked)
    monkeypatch.setattr(llm, "chat", blocked)
    turn = _Turn(ASK)
    turn.user = member
    tid = member["username"].split("@")[0]
    with tenancy.use(tid):
        out = _run(member, turn)
        row = db.q("SELECT markdown, meta FROM deliverables WHERE id=?", (out["ids"][0],), one=True)
        trace = json.loads(db.q("SELECT trace FROM runs WHERE agent='mbang_ai' ORDER BY id DESC LIMIT 1", one=True)["trace"])
    meta = json.loads(row["meta"] or "{}")
    html = _deck(meta)
    assert meta["deck"].get("rules_only") is True
    assert "Edit in your own words" in html
    assert turn.text.count(W.HOST_LINE) == 1
    blob = row["markdown"] + "\n" + html + "\n" + turn.text + "\n" + json.dumps(trace.get("notes") or [])
    assert not _banned(blob), _banned(blob)


def test_member_progress_and_coach_rail_hide_course_words():
    from operator_ai.agent import _member_step_text
    from operator_ai.runtime import member_step
    raw = "Webinar plan & script: pull the playbook (SOPs + lessons)"
    assert "SOP" not in member_step(raw) and "lesson" not in member_step(raw).lower()
    assert member_step("Check citations, claims and voice") == "Checking claims and voice"
    note = _member_step_text("AI spend blocked: no approval for model grok-4 on xAI. Showing rules.")
    low = note.lower()
    assert "grok" not in low and "xai" not in low and "sop" not in low
    coach = open("web/src/views/Coach.tsx", encoding="utf-8").read()
    assert "useStaffSources" in coach and "showSources && sources.length" in coach
    sources = open("web/src/components/sources.tsx", encoding="utf-8").read()
    assert "useStaffSources" in sources and "if (!show) return null" in sources
    askbar = open("web/src/components/askbar.tsx", encoding="utf-8").read()
    assert "showSources && <aside" in askbar
