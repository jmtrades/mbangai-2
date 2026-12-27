"""Opus master fix v5, P0-7 and P0-8: no internal marker, no chopped amount, no 'with we', no broken footer, no sentence with a hole. Offline."""
import json
import random
import re
import types

import pytest
from operator_ai import ads_thread, agent, clean_text as C, db, gen_guard, grounding, llm, mbang, meaning_guard, member_face, prospect_scan
from operator_ai.roles import core
from tests.test_chat_media_edits import chat, post  # noqa: F401

MARK = re.compile(r"\[(?:rewrite|cut|slot|add proof)\b", re.I)
S5 = "Write me a cold outreach DM script with an opener and two follow-ups for coaches who want to grow"


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setattr(llm, "available", lambda *a, **k: False); monkeypatch.setattr(llm, "_proxied", lambda *a, **k: False)


# ---------------------------------------------------------------- the live strings
@pytest.mark.parametrize("raw,want", [
    ("You booked a consultation with our team.", "You booked a consultation with us."),
    ("The booking you made with our team is confirmed.", "The booking you made with us is confirmed."),
    ("Our team is here to help and our team reviews every form.", "We are here to help and we review every form."),
    ("This is built on the programme's method.", "This is built on proven direct-response principles."),
    (core.DISCLOSURE, core.DISCLOSURE), (core.PROGRAMME_DISCLOSURE, core.PROGRAMME_DISCLOSURE),
    ("_Drafted by AI from your profile and the course playbook. Review before you use it; nothing has been sent or published._", core.PROGRAMME_DISCLOSURE),
    ("_Drafted by AI from your profile and the. Review before you use it; nothing has been sent or published._", core.PROGRAMME_DISCLOSURE)])
def test_words_are_swapped_as_whole_phrases(raw, want):
    assert member_face.presentation(raw) == want


@pytest.mark.parametrize("raw,want", [
    ("Stuck at with dental practice coaching?", "Stuck at the same level with dental practice coaching?"),
    ("We run it for a flat per participant.", "We run it for a flat fee per participant."),
    ("The programme delivers in revenue for each cohort.", "The programme delivers revenue for each cohort."),
    ("Divide your revenue goal by and confirm the number of clients.", "Divide your revenue goal by your price and confirm the number of clients."),
    ("## How works", "## How it works"), ("You booked with we.", "You booked with us."),
    ("- Webhook: POST JSON to (your URL)", "- Webhook: POST JSON to your own web address"),
    ("Good first line. This one costs only per month. Good last line.", "Good first line. Good last line."),
    ("We help dentists [rewrite: no income claim] in 60 days. Book a call.", "Book a call."),
    ("I help coaches [cut: outcome claim], never message people who opted out.", "Never message people who opted out."),
    ("[rewrite without an outcome claim]", ""), ("Hello there. Message [who it", "Hello there.")])
def test_holes_and_markers_are_repaired(raw, want):
    got = C.finish(raw)
    assert got == want and not C.holes(got) and not MARK.search(got) and C.finish(got) == got


@pytest.mark.parametrize("ok", [
    "Stuck at $20,000 a month with dental practice coaching?", "It delivers £50,000 in revenue.", "Track how much you generate in sales each week.",
    "Read the [guide](https://x.example/a) and tick [ ] each box.", "See how it works.", "Hi [First Name], quick question.", "Go from £2,000 to £4,500 a month.",
    "```\nx = a[cut:\nHow works\n```", "Who is it for? Anyone who wants to.", "| Price | £4,500 |\n|---|---|\n| Seats | 20 |"])
def test_good_text_is_not_touched(ok):
    assert C.finish(ok) == ok


def test_a_comma_inside_an_amount_is_never_a_split():
    s = "Never message a UK dental implant clinic charging £4,500 per implant, but only if they opted out."
    out = re.split(C.NUM_COMMA, s)
    assert "£4,500 per implant" in out[0] and len(out) == 2
    from operator_ai import webinarrun
    assert any("£4,500" in x for x in webinarrun._deliv({"deliverables": "Audit worth £4,500, weekly call"}))


def test_email_subject_that_loses_its_price_still_reads():
    md = "\n\n".join(f"## Email {i}\n**Subject:** Stuck at £10,000 with dental coaching?\n\nHi there,\n\nHere is a useful idea number {i} for your practice this week.\n" for i in range(1, 5))
    out = gen_guard.email_cap_price(md, cap=2)
    assert not C.holes(out) and out.count("£10,000") == 2 and "Stuck at the same level with dental coaching?" in out


def test_budget_guard_never_leaves_half_a_price(monkeypatch):
    monkeypatch.setattr(ads_thread, "_budgets", lambda t: {500.0}); monkeypatch.setattr(ads_thread, "_profile_price", lambda t: None)
    t = types.SimpleNamespace(user_text="run ads at £500 a day", user={"username": "x"})
    out = ads_thread.price_guard("We run the workshop for a flat £500 per participant.", t)
    assert not C.holes(out) and "flat" not in out


def test_two_hundred_sentences_keep_every_amount(chat):
    r = random.Random(7)
    pats = ["A UK dental clinic charging {a} per implant needs a call first.", "Your package is {a}, paid once, with a deposit of {b}.",
            "Keep {a} and {b} in separate budgets, then compare them.", "Never discount below {a}, but offer a plan of {b}.", "Budget {a}; keep {b} back for retargeting."]
    money = lambda s: re.findall(r"[£$][\d,]*\d", s)
    sents = []
    for i in range(200):
        amt = lambda: r.choice("£$") + f"{r.randint(1, 999)},{r.randint(0, 999):03d}" + (f",{r.randint(0, 999):03d}" if r.random() < .2 else "")
        sents.append(r.choice(pats).format(a=amt(), b=amt()))
    for s in sents:
        for f in (C.finish, member_face.presentation, agent.safe, lambda x: meaning_guard.preserve_final(x, x)):
            assert money(f(s)) == money(s), (s, f(s))
    # the whole reply path: said in a turn, then finished
    for n in range(0, 200, 20):
        t = agent.Turn(None, None, {"username": "client", "role": "client"}); t.user_text = "How should I price this? " + " ".join(sents[n:n + 20])
        for s in sents[n:n + 20]: t.say(s, pace=False)
        t._finish()
        for s in sents[n:n + 20]: assert all(m[1:] in t.text for m in money(s)), (s, t.text)   # an ad budget may be relabelled in the account's currency; the digits stay
        assert not MARK.search(t.text) and not C.holes(t.text)


# ---------------------------------------------------------------- outreach
def test_unknown_business_name_and_signature_are_not_faked():
    out = grounding.outreach_fill("Thanks for reaching out to my business.\n\nWe help [who it's for].\n\nBest,\n[Your Name]\n")
    assert "my business" not in out and "Thanks for reaching out." in out and not re.search(r"(?m)^\s*(?:me|Best,)\s*$", out)


SECTIONS = {"title": "Outreach scripts", "summary": "", "outbound": [], "sections": [
    {"heading": "Opener", "body": "Hi [First Name], I help coaches hit $100k/mo in 90 days. [rewrite: no income claim] Can I ask one question?"},
    {"heading": "Follow-up 1", "body": "Still open to a quick chat? [cut: outcome]"},
    {"heading": "Follow-up 2", "body": "Last note from me. Shall I close your file?"}]}
DRAFT = ("## Opener\nHi [First Name], I help coaches hit $100k/mo in 90 days. [rewrite: no income claim] Can I ask one question?\n\n"
         "## Follow-up 1\nStill open to a quick chat? [cut: outcome]\n\n## Follow-up 2\nLast note from me. Shall I close your file?\n")


@pytest.mark.parametrize("role", ["owner", "client"])
def test_outreach_is_clean_for_owner_and_member(chat, monkeypatch, role):
    from operator_ai import full_build
    monkeypatch.setattr(member_face, "for_member", lambda user=None: role != "owner")
    monkeypatch.setattr(full_build, "build", lambda sk, *a, **k: (json.loads(json.dumps(SECTIONS)), False))
    monkeypatch.setattr(mbang, "write", lambda sk, *a, **k: (json.loads(json.dumps(SECTIONS)), False))
    user = {"username": "owner-x" if role == "owner" else "client", "role": role}
    mbang.run_chat(S5, user, ["outreach"])
    row = db.q("SELECT id,markdown FROM deliverables ORDER BY id DESC LIMIT 1", one=True)
    for md in (row["markdown"], mbang.deliverable(row["id"])["markdown"]):
        assert "Shall I close your file?" in md and not MARK.search(md) and prospect_scan.LABEL not in md and "Harvi" not in md
        assert "$100k" not in md and "90 days" not in md and "[" not in md.replace("[First Name]", ""), md


def test_an_old_piece_with_markers_reads_clean(chat):
    did = mbang.save("client", "outreach", "Outreach", "Write a DM", "clean", [], {}, None, False)
    did = did["id"] if isinstance(did, dict) else did
    db.x("UPDATE deliverables SET markdown=? WHERE id=?", (DRAFT, did))
    r = chat.get(f"/api/mbang/deliverables/{did}")
    for md in (mbang.deliverable(did)["markdown"], r.text):
        assert not MARK.search(md) and "Shall I close your file?" in md and "Can I ask one question?" in md


def test_a_prospect_list_only_when_asked_and_never_an_old_one(monkeypatch):
    assert prospect_scan.asked("find me 10 fitness coach prospects") and prospect_scan.asked("give me a list of leads")
    assert not prospect_scan.asked(S5) and not prospect_scan.asked("write a DM script for my leads")
    monkeypatch.setattr(prospect_scan, "load", lambda: {"generated": "2020-01-01", "prospects": [{"name": "Old"}], "status": {"stale": True}})
    class T:
        user_text = "find me prospects"; events = []
        def step(self, *a, **k): pass
        def emit(self, e): self.events.append(e)
    from operator_ai import lead_search
    monkeypatch.setattr(lead_search, "connected", lambda *a, **k: False); monkeypatch.setattr(agent, "client", lambda *a, **k: False)
    t = T(); r = agent.t_find_leads(t, "s", {}, {"username": "o", "role": "owner"})
    assert r["count"] == 0 and not t.events


def test_a_safety_clause_beside_a_removed_claim_is_kept_in_an_owner_build(chat, monkeypatch):
    body = "**Hook:** Train at home, 20 minutes a day.\n\n**Primary text:** Results in 30 days guaranteed, not for anyone with a heart condition unless their GP says yes.\n\n**CTA button:** Learn More"
    monkeypatch.setattr(mbang, "write", lambda *a, **k: ({"title": "Ad package", "summary": "Three angles.", "sections": [{"heading": "Angle 1", "body": body}], "best_practice": "- One idea per ad.", "next_steps": []}, True))
    mbang.run_chat("Make me ads for my home workout offer", {"username": "owner-x", "role": "owner"}, ["ads"])
    row = db.q("SELECT id,markdown FROM deliverables ORDER BY id DESC LIMIT 1", one=True)
    for md in (row["markdown"], mbang.deliverable(row["id"])["markdown"]):
        assert "**Primary text:** Not for anyone with a heart condition unless their GP says yes." in md and not MARK.search(md) and "guaranteed" not in md, md
