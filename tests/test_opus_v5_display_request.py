"""Opus master fix v5, P0-6: a saved piece shows the member's words, never the builder's prompt; Memory shows clean coaching notes. Offline."""
import json
import re
import time

import pytest
from operator_ai import agent, bottleneck_scan, db, display_request as D, llm, mbang, member_memory
from tests.test_chat_media_edits import chat, post  # noqa: F401

SCAN = {"sources": [{"name": "Your profile", "status": "used"}, {"name": "CRM", "status": "not_connected"}], "input": {}, "measurement_sources": {}}
LEAK = re.compile(r"EVIDENCE|DETERMINISTIC|FIX FROM THE METHOD|LOCKED NAMES|Earlier in this chat|Apply this ONLY|reference \d|\[(?:rewrite|cut|slot)|SOURCES|Never ask what|operator brain|ref_sales_line")


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setattr(llm, "available", lambda *a, **k: False); monkeypatch.setattr(llm, "_proxied", lambda *a, **k: False)


def _evidence():
    try: return bottleneck_scan.evidence_block(SCAN)
    except Exception: return ("EVIDENCE (only these were read; say so; never invent a missing number):\n- CRM: not connected.\nDETERMINISTIC BOTTLENECK: not enough numbers to pick one. "
                              "Ask for at most 3 missing items.\nAsk for at most 3 missing items, each with one action. Never ask what to analyse.")


@pytest.mark.parametrize("raw,want", [
    (lambda: _evidence() + "\n\nBuild my funnel plan", "Build my funnel plan"),
    (lambda: re.sub(r"\s+", " ", _evidence() + "\n\nBuild my funnel plan"), "Build my funnel plan"),
    (lambda: _evidence()[:400], "Funnel plan"),   # a legacy row cut off inside the evidence: the title is shown
    (lambda: "Weekly performance report. Use ONLY these real numbers, never invent one. Real in-app numbers for the last 7 days: 3 chats.\n\nThe owner asked: how did my week go?", "how did my week go?"),
    (lambda: "Write me 3 emails\n\n(Deliver exactly 3 emails: a numbered list of 3, one per line, and nothing else. Count them before you finish: there must be 3.)", "Write me 3 emails"),
    (lambda: "Write an offer and a page\n\n(This step writes ONE part of that request: the offer. Write the offer in full and nothing else; the other part is written in its own step.)", "Write an offer and a page"),
    (lambda: "Build my onboarding. Rewrite it as a completely fresh, fully custom version for my business. My instructions: shorter", "Build my onboarding."),
    (lambda: "Build a welcome plan\n\nThe new client is NOT named. Don't assume they are any lead. Write it for [client name], with fill-ins for their details.", "Build a welcome plan"),
    (lambda: "operator brain ads job 41", "Funnel plan"), (lambda: "Review the following measured figures. 100 leads", "Funnel plan"),
    (lambda: "Make a script [rewrite: no income claim] for my call", "Make a script for my call"), (lambda: "", "Funnel plan"),
    (lambda: "Write a cold DM for gym owners (UK, 1-3 sites)", "Write a cold DM for gym owners (UK, 1-3 sites)")])
def test_only_the_members_words_are_shown(raw, want):
    got = D.display_request(raw(), "Funnel plan")
    assert got == want and not LEAK.search(got)


@pytest.mark.parametrize("skill,msg", [("funnel", "Build my funnel plan for my coaching offer"), ("kpis", "Build me a KPI scorecard"), ("report", "Build my weekly report")])
def test_a_built_piece_saves_and_returns_clean_words(chat, monkeypatch, skill, msg):
    seen = {}
    real = mbang.run_chat
    def spy(req, *a, **k): seen["req"] = req; return real(req, *a, **k)
    monkeypatch.setattr(mbang, "run_chat", spy)
    monkeypatch.setattr(bottleneck_scan, "gather", lambda *a, **k: {**SCAN, "label": ""}); monkeypatch.setattr(bottleneck_scan, "evidence_block", lambda s: "EVIDENCE (only these were read; say so): DETERMINISTIC BOTTLENECK: none. Never ask what to analyse.")
    class T:
        tid = None; t0 = time.time(); user_text = msg; mid = 1; deliverables = []
        def step(self, *a, **k): pass
        def emit(self, *a, **k): pass
        def say(self, *a, **k): pass
        def question(self, *a, **k): pytest.fail("asked")
    r = agent.t_build(T(), "s1", {"skill": skill, "request": msg, "launch": True}, {"username": "client", "role": "client"})
    assert "EVIDENCE" in seen["req"]   # the builder still gets what was scanned
    raw = db.q("SELECT request FROM deliverables WHERE id=?", (r["ids"][0],), one=True)["request"]
    assert raw == msg and mbang.deliverable(r["ids"][0])["request"] == msg
    assert all(not LEAK.search(d["request"]) for d in mbang.deliverables())


def test_a_legacy_row_and_its_versions_read_clean(chat):
    mbang.init(); ev = re.sub(r"\s+", " ", _evidence())
    ins = lambda req, meta: db.x("INSERT INTO deliverables(owner,skill,title,request,markdown,sources,meta,run_id,created,demo) VALUES(?,?,?,?,?,?,?,?,?,?)",
                                 ("client", "optimise", "Bottleneck review", req, "# Review\n\nText.", "[]", json.dumps(meta), None, time.time(), 0))
    a = ins(ev, {}); b = ins(ev + " find my bottleneck", {"root": a, "version": 2, "mode": "edit", "instruction": "Make it shorter Apply this ONLY to the ad"})
    assert mbang.deliverable(a)["request"] == "Bottleneck review" and mbang.deliverable(b)["request"] == "find my bottleneck"
    assert {d["id"]: d["request"] for d in mbang.deliverables("client")}[a] == "Bottleneck review"
    v = mbang.versions(a, "client")
    assert v[1]["instruction"] == "Make it shorter" and not LEAK.search(json.dumps(v))


def test_an_answered_question_keeps_the_original_ask():
    assert D.asked_for("busy gym owners", "Write my sales call script", True) == "Write my sales call script"
    assert D.asked_for("yes", "Write my sales call script") == "Write my sales call script"
    assert D.asked_for("Write me a VSL for my roofing clients", "vsl script") == "Write me a VSL for my roofing clients"


@pytest.mark.parametrize("reply,want", [
    ("**Your show rate** then tell the most similar guidance:; Offer & lead method \u00b7 reference 202", ""),
    ("Here's what I'd do:\n- Call every lead within five minutes of the form.\n- Then text them.", "Call every lead within five minutes of the form."),
    ("S3 \u00b7 Ads method. Raise the price before you add more ads. It changes the maths.", "Raise the price before you add more ads."),
    ("and so you should probably", "")])
def test_the_gist_is_one_whole_sentence(reply, want):
    assert D.gist(reply) == want


def test_garbled_notes_are_clean_when_read(chat):
    member_memory.ensure()
    bad = 'Coaching (03 Nov 2026): you asked "how do I price it?". Gist: then tell the most similar guidance:; Offer & lead method \u00b7 reference 202'
    good = 'Coaching (04 Nov 2026): you asked "what next?". Gist: Call every lead within five minutes of the form.'
    for t in (bad, good): member_memory.save("client", "coaching", t, "auto")
    notes = [r["text"] for r in member_memory.list_("client", ["coaching"])]
    assert 'Coaching (03 Nov 2026): you asked "how do I price it?".' in notes and good in notes
    assert all(not re.search(r"reference \d+|[:;]$", n) for n in notes)
