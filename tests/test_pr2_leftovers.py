"""PR #2 leftovers (master handoff, 8 Dec 2026):
1. the generator scrub rewrites an outside author's named playbook the way the chat scrub does;
2. a mid-sentence 'see lesson 4 ...' is removed, not only at a sentence start or after a comma;
3. a saved deliverable no longer ends with 'Built on the growth method (...)' for a member;
4. the two failures that were red on master (brand literal in office_chat.py, an unused name in a test)."""
import re
from pathlib import Path

import pytest

from operator_ai import agent, gen_guard, provider_scrub

ROOT = Path(__file__).resolve().parents[1]

AUTHOR = [
    ("According to the Hormozi playbook, lead with the offer and stack the value.", "According to this playbook, lead with the offer and stack the value."),
    ("Lead with the offer. According to the Hormozi playbook, stack the value next.", "Lead with the offer. According to this playbook, stack the value next."),
    ("Per the Hormozi playbook: make the offer hard to refuse.", "Per this playbook: make the offer hard to refuse."),
    ("Use Alex Hormozi's framework for the value stack.", "Use this framework for the value stack."),
]


@pytest.mark.parametrize("src,want", AUTHOR)
def test_generator_scrub_matches_chat_on_a_named_playbook(src, want):
    assert gen_guard.clean(src) == want
    assert provider_scrub.scrub(src, ()) == want
    assert "ormozi" not in agent.safe(src)


def test_as_author_says_lead_is_dropped_in_generated_copy():
    assert gen_guard.clean("As Alex Hormozi says, the offer is everything.") == "The offer is everything."
    assert gen_guard.clean("According to Hormozi, price is a signal.") == "Price is a signal."


def test_an_author_the_member_named_in_their_brief_stays():
    src = "According to the Hormozi playbook, lead with the offer."
    assert gen_guard.clean(src, known="write my ad the way the Hormozi playbook does it") == src
    assert provider_scrub.scrub(src, ("Hormozi",)) == src


MID = [
    ("Start with a hook and see lesson 4 for the formula, then add proof.", "Start with a hook, then add proof."),
    ("Open with the pain then see module 3 (step 27) and close with the offer.", "Open with the pain and close with the offer."),
    ("Write three hooks, and then check lesson 12 for examples.", "Write three hooks."),
    ("Your hook is weak, see lesson 4 for the formula.", "Your hook is weak."),
    ("Open with the pain then (step 27) and close with the offer.", "Open with the pain and close with the offer."),
]


@pytest.mark.parametrize("src,want", MID)
def test_mid_sentence_lesson_reference_is_removed(src, want):
    assert provider_scrub.scrub(src, ()) == want
    assert gen_guard.clean(src) == want


@pytest.mark.parametrize("src", [m[0] for m in MID[:4]])
def test_chat_reply_carries_no_lesson_reference(src):
    out = agent.safe(src)
    assert not re.search(r"\b(?:lesson|module)\s+\d|\(step\s+\d+\)", out, re.I), out


@pytest.mark.parametrize("src", [
    "I can't see lesson 4 in my course portal.",
    "Module 3 of your own course covers onboarding.",
    "Add proof, then close with the offer.",
    "Walk them through the booking form (step 2) before the call.",
])
def test_ordinary_sentences_are_left_alone(src):
    assert provider_scrub.scrub(src, ()) == src


def test_member_deliverable_has_no_method_footer(monkeypatch):
    from operator_ai.roles import core
    ev = [{"ref": "S1", "title": "Lesson 14: the hook formula", "quote": "q"}, {"ref": "S2", "title": "Offer SOP", "quote": "q"}]
    monkeypatch.setattr(core, "member", lambda: True)
    assert core.evidence_md(ev) == ""
    monkeypatch.setattr(core, "member", lambda: False)
    assert "Sources (owner view)" in core.evidence_md(ev)


def test_refund_reply_uses_the_brand_helper():
    src = (ROOT / "operator_ai" / "office_chat.py").read_text(encoding="utf-8")
    code = re.sub(r'"""[\s\S]*?"""', "", src)
    code = "\n".join(line.split("#")[0] for line in code.splitlines())
    assert "MBang AI" not in code
    from operator_ai import office_chat

    class T:
        said = ""

        def say(self, s): self.said += s

        def emit(self, e): pass
    t = T()
    assert office_chat.refund_turn(t, {"username": "x"}) is True
    assert "MBang AI membership" in t.said and "/refunds" in t.said


def test_publish_it_straight_after_a_named_page_publish(monkeypatch):
    """'publish the Five day challenge page' then 'publish it': 'it' is the page just named, never the other page with an older card.
    Nothing goes live from either chat line: both pages stay drafts until the owner taps Approve."""
    from operator_ai import db, exec_hub as hub, sites
    from tests.audit596_kit import cards, client, me, model_off, pending, turn
    from tests.test_pr2_review_shouldfix import PMD
    monkeypatch.delenv("OPERATOR_DRAFT_PREVIEW_OPEN", raising=False)
    monkeypatch.setenv("OPERATOR_PUBLIC_URL", "https://app.example.test")
    monkeypatch.setattr(hub, "SYNC", True)
    model_off(monkeypatch)
    o = client("owner"); uo = me(o)
    for q in pending("ex-hosted_site"):
        with db.use(db.DB): db.x("UPDATE queue SET status='rejected' WHERE id=?", (q["id"],))
    tid, _ = turn(o, "hello")
    with db.use(db.DB):
        other = sites.build("landing", uo, PMD, "Five day challenge page")
        here = sites.build("landing", uo, PMD, "Back pain landing page", thread_id=tid)
        sites.request_change(here["slug"], uo, "publish", {"base": "https://app.example.test"}, thread_id=tid)
    _, m1 = turn(o, "publish the Five day challenge page", tid)
    assert other["slug"] in [c["action"]["payload"]["slug"] for c in cards(m1, "ex_action")]
    _, m2 = turn(o, "publish it", tid)
    slugs = [c["action"]["payload"]["slug"] for c in cards(m2, "ex_action")]
    assert here["slug"] not in slugs, (slugs, m2["text"])
    assert other["slug"] in slugs or "Five day challenge" in m2["text"], (slugs, m2["text"])
    with db.use(db.DB):
        for s in (other, here):
            assert not (sites._meta(s["slug"]).get("published") or {}).get("url")


def test_pointer_only_sentence_goes_and_cited_web_text_keeps_company_names_and_links():
    from operator_ai import provider_scrub as ps
    assert ps.scrub("Open with the pain. If you want the detail see lesson 12 on objections. Then close.") == "Open with the pain. Then close."
    t = "OpenAI announced a deal [1](https://www.reuters.com/technology/openai-expects-cash-burn/)."
    assert "the AI" in ps.scrub("This runs on OpenAI.", ())
    assert "openai-expects-cash-burn" in ps.scrub(t, ())            # a link is never rewritten
    with ps.sourced(t):
        assert ps.scrub(t, ()) == t                                  # a cited answer keeps the source's company names
    assert ps.SOURCED.get() == ""
