"""Addendum 1 to the t985u sweep, items 1-5 (live generator failures, 7 Dec 2026). Every test replays what went out live with the
model stubbed to write it again, and checks the member never sees it. No network, no model calls."""
import json

import pytest

from operator_ai import gen_guard as G, review_guard as RG, llm
from operator_ai.roles import core, copywriter as CW

U = {"username": "gymcoach", "role": "member"}
PROFILE = {"offer": "Gym Growth Accelerator", "avatar": "gym owners stuck below 40 new members per month", "price": "$3000"}


@pytest.fixture
def biz(monkeypatch):
    monkeypatch.setattr(core, "profile", lambda u: dict(PROFILE))
    from operator_ai import settings, member_context
    monkeypatch.setattr(member_context, "profile", lambda u: dict(PROFILE))   # the member's own numbers are theirs
    monkeypatch.setattr(settings, "get", lambda k, d=None: {"name": "DEMO Iron Den Coaching", "icp": PROFILE["avatar"], "offer": PROFILE["offer"], "price": "$3000"} if k == "business" else d)
    monkeypatch.setattr(core, "member", lambda: True)
    monkeypatch.setattr(core, "ground", lambda *a, **k: [])
    monkeypatch.setattr(core, "memory_lines", lambda *a, **k: [])
    monkeypatch.setattr(core, "memory_facts", lambda *a, **k: {})
    from operator_ai import member_method as MM
    monkeypatch.setattr(MM, "notes", lambda q, **k: ["Open on the pain, name the mechanism, then make one offer. Example: a dentist who filled the diary."])


def _writer(monkeypatch, *drafts):
    """core.ai_json stub that returns the drafts in order (the last one again after that); records every prompt."""
    seen = []
    def fake(system, prompt, max_tokens=0):
        seen.append((system, prompt))
        return {"title": "x", "markdown": drafts[min(len(seen), len(drafts)) - 1]}
    monkeypatch.setattr(core, "ai_json", fake)
    return seen


# ---------------------------------------------------------------------------------------------------- item 1: VSL backstory
LIVE_VSL = """## Hook (0:00-0:30)
If you own a gym and you are stuck below 40 new members a month, the next few minutes are for you.

## Story (0:30-2:00)
For years I charged dentists and ecommerce skincare brands for my help. Then I saw the same pattern in gyms. My clients have doubled their intake since.

## Mechanism (2:00-5:00)
The Gym Growth Accelerator works in three steps: one offer, one follow-up routine and one weekly review.

## Offer (5:00-7:00)
The Gym Growth Accelerator is $3000. Book a call and I will walk you through it.
"""


def test_vsl_never_invents_a_backstory_even_when_the_model_writes_one_twice(biz, monkeypatch):
    seen = _writer(monkeypatch, LIVE_VSL)
    kind, title, md, ev, ai = CW.write("write me a VSL script", U)
    assert kind == "vsl" and ai
    low = md.lower()
    for bad in ("i charged", "dentist", "ecommerce", "skincare", "my clients have doubled"):
        assert bad not in low, bad
    assert G.STORY_SLOT in md and md.count(G.STORY_SLOT) == 1          # the missing history is a clearly marked placeholder, once
    assert "three steps" in md and "stuck below 40 new members" in md    # what is true is kept
    assert "$3,000" in md and "$3000" not in md
    assert len(seen) == 2 and "invents the member's history" in seen[1][1] and "dentists" in seen[1][1]   # one retry, problems named


def test_a_clean_second_draft_is_the_one_that_ships(biz, monkeypatch):
    good = LIVE_VSL.replace("For years I charged dentists and ecommerce skincare brands for my help. Then I saw the same pattern in gyms. My clients have doubled their intake since.",
                            G.STORY_SLOT).replace("$3000", "$3,000")
    seen = _writer(monkeypatch, LIVE_VSL, good)
    _k, _t, md, _ev, _ai = CW.write("write me a VSL script", U)
    assert len(seen) == 2 and G.STORY_SLOT in md and "dentists" not in md and "weekly review" in md


def test_history_the_member_told_us_is_kept(biz, monkeypatch):
    monkeypatch.setattr(core, "memory_lines", lambda *a, **k: ["I ran a gym in Leeds for nine years before I started coaching gym owners"])
    _writer(monkeypatch, LIVE_VSL.replace("For years I charged dentists and ecommerce skincare brands for my help.", "I ran a gym in Leeds for nine years before I started coaching gym owners."))
    _k, _t, md, _ev, _ai = CW.write("write me a VSL script", U)
    assert "I ran a gym in Leeds for nine years" in md


def test_defaults_are_never_handed_to_the_writer_as_facts(monkeypatch):
    monkeypatch.setattr(core, "profile", lambda u: {})
    from operator_ai import settings
    monkeypatch.setattr(settings, "get", lambda k, d=None: d)
    monkeypatch.setattr(core, "member", lambda: True); monkeypatch.setattr(core, "ground", lambda *a, **k: [])
    monkeypatch.setattr(core, "memory_lines", lambda *a, **k: []); monkeypatch.setattr(core, "memory_facts", lambda *a, **k: {})
    seen = _writer(monkeypatch, "## Hook\n" + "A plain line about the offer. " * 12)
    CW.write("write me a VSL script", {"username": "nobody", "role": "member"})
    p = seen[0][1]
    assert "a predictable result" not in p and "your programme" not in p and "promise=not given: write a [placeholder]" in p
    assert "You know NOTHING about this person's past" in seen[0][0] and "[Your story:" in seen[0][0]


def test_guard_units_for_history_and_niches():
    known = G.known_text("vsl for my gym coaching", PROFILE)
    assert G.backstory("I charged dentists for my help.", known) and G.backstory("After 12 years of coaching, I know this.", known)
    assert G.backstory("My clients have doubled their intake.", known) and G.backstory("I've helped over 200 owners do this.", known)
    for fine in ("I help gym owners fill their classes.", "We built this for gym owners.", "I managed to keep it to three steps.", "We run a weekly call.",
                 "Avoid lines like 'I worked with 200 gyms'."):
        assert not G.backstory(fine, known), fine
    assert {f for f, _w, _s in G.foreign_niches("Dentists, plumbers and Shopify stores all use it.", known)} == {"dental", "trades", "ecommerce"}
    assert not G.foreign_niches("Gym owners and personal trainers use it. The beauty of it is the mechanics.", known)   # their own family; plain words


def test_the_footer_no_longer_says_the_method():
    import inspect
    from operator_ai.roles import chat
    src = inspect.getsource(chat.t_copywriter)
    assert "the method" not in src and "written from the business details you gave me" in src


# ---------------------------------------------------------------------------------------------------- item 2: ad review compliance
LIVE_AD = ("GUARANTEED: a full gym or you don't pay. Gym owners, our system brings new members in every week. "
           "Only 3 spots left this month, so book your call now and see how it works for your gym.")


def _review(monkeypatch, scored=None):
    from operator_ai import tools, deep_review, db
    from operator_ai.agents import reviewer
    monkeypatch.setattr(tools, "search", lambda *a, **k: [])
    if scored is None: monkeypatch.setattr(llm, "chat", lambda *a, **k: (_ for _ in ()).throw(llm.LLMError("off")))
    else:   # the model scores every rule and, as it did live, says nothing about the claims
        scored = {**scored, "criteria": [{"key": c["key"], "score": 6, "issue": "Could be sharper.", "quote": "book your call now", "fix": "Say what happens on the call.", "refs": []}
                                         for c in reviewer.RUBRICS["ad"]["criteria"]]}
        monkeypatch.setattr(llm, "chat", lambda *a, **k: (scored, 0.1))
    monkeypatch.setattr(deep_review, "work", lambda *a, **k: None)
    with db.use(db.DB):
        db.init()
        return reviewer.run(LIVE_AD, "ad")


@pytest.mark.parametrize("scored", [None, {"criteria": [], "summary": "The hook is clear enough.", "top_fixes": ["Tighten the hook."], "rewrite": ""}])
def test_ad_review_names_the_guarantee_and_the_fake_scarcity_first(monkeypatch, scored):
    out = _review(monkeypatch, scored)
    rules = [c["rule"] for c in out["compliance"]]
    assert "guarantee" in rules and "fake_scarcity" in rules
    assert all(c["quote"] and c["fix"] for c in out["compliance"])                    # each finding quotes the ad and carries its fix
    first = " ".join(out["top_fixes"][:len(out["compliance"])])
    assert "GUARANTEED" in first and "Only 3 spots" in first and all(f.startswith("Compliance (") for f in out["top_fixes"][:len(out["compliance"])])
    assert out["summary"].startswith("Fix compliance first") and "GUARANTEED" in out["summary"] and "Only 3 spots" in out["summary"]
    assert "GUARANTEED" in out["answer"] and "Only 3 spots" in out["answer"]         # the thread shows output.answer
    assert out["score"] is None or out["score"] <= 40


def test_a_clean_ad_gets_no_compliance_findings():
    from operator_ai.agents import reviewer
    assert reviewer.compliance_findings("Gym owners: a simple weekly routine for new member enquiries. Book a call to see how it works.") == []


# ---------------------------------------------------------------------------------------------------- item 3: email review rewrite
EMAIL = ("Subject: Quiet month?\n\nHi,\n\nIf new member sign-ups feel slow, you are not alone. Most gym owners rely on walk-ins and hope. "
         "There is a simpler way to bring enquiries in each week.\n\nReply to this email and I will send you the outline.")
LIVE_REWRITE = ("Subject: Quiet month?\n\nHi,\n\nThe same 5-10 new members trickle in every month and you can't see why. Guys in your exact spot fix this "
                "with one routine. There is a simpler way to bring enquiries in each week.\n\nReply to this email and I will send you the outline.")


def test_review_rewrite_never_adds_a_figure_or_invented_peers():
    out = RG.clean_review({"criteria": [], "summary": "", "top_fixes": ["Cut the opening to 2 lines [E1]."], "rewrite": LIVE_REWRITE,
                           "deep": {"rewrite": LIVE_REWRITE, "fixes": [{"title": "Opening", "after": "The same 5-10 new members trickle in every month.", "why": "Specific."},
                                                                         {"title": "CTA", "after": "Reply and I will send you the outline.", "why": "One ask."}]}}, EMAIL, {})
    blob = json.dumps(out)
    assert "5-10" not in blob and "trickle" not in blob and "exact spot" not in blob and "Guys" not in blob
    assert "There is a simpler way to bring enquiries in each week." in out["rewrite"] and "Reply to this email" in out["deep"]["rewrite"]
    assert [f["title"] for f in out["deep"]["fixes"]] == ["CTA"]                      # the fix that was only an invented figure is gone
    assert out["top_fixes"] == ["Cut the opening to 2 lines [E1]."]                   # advice may count lines; copy may not gain figures


def test_numbers_the_member_wrote_or_saved_stay():
    src = "We add 12 members a month for gyms. Book a call."
    assert G.new_numbers("We add 12 members a month. Email 2 goes out on day 3. Join 30 others.", src) == ["30"]
    assert G.new_numbers("We add twelve members a month.", src) == [] and G.new_numbers("About five to ten members join.", src) == ["5", "10"]
    assert "40" in RG.clean_copy("Stuck below 40 new members? Book a call.", "Book a call.", {"avatar": "gym owners stuck below 40 new members"})
    assert G.drop_invented_peers("You guys know this already. Book a call.", "Book a call.") == "You know this already. Book a call."


# ---------------------------------------------------------------------------------------------------- item 4: email sequence
def _live_sequence():
    tops = ["Welcome aboard.", "Yesterday I promised more.", "Here is the middle part.", "People often ask about cost.", "This is the final note."]
    points = ["Walk-ins are falling.", "Follow-up is where enquiries die.", "One routine each morning changes it.", "Most owners ask about time.", "The door closes on Friday."]
    mails = []
    for i in range(1, 6):
        price = "" if i == 1 else " The Gym Growth Accelerator is $3000."
        mails.append(f"## Email {i} (day {i})\n**Subject:** Note {i}\n**Preview:** {points[i - 1][:12]}\n\n{tops[i - 1]}\n\nHi,\n\n"
                     f"{points[i - 1]} You want a predictable result.{price}\n\n**CTA:** Book a call")
    return "\n\n".join(mails)


def test_email_sequence_money_price_count_layout_and_repeats(biz, monkeypatch):
    seen = _writer(monkeypatch, _live_sequence())
    kind, _t, md, _ev, _ai = CW.write("write me a 5-email sequence for my Gym Growth Accelerator", U)
    assert kind == "email"
    assert "$3000" not in md and md.count("$3,000") == 2                              # formatted; named in two emails, not four
    pre, parts = G.email_split(md)
    assert len(parts) == 5 and [bool(G._money(b)) for _h, b in parts] == [False, False, False, True, True]
    assert G.email_structure_problems(md) == []
    for _h, b in parts:
        body = [ln for ln in b.split("\n") if ln.strip() and not G._META.match(ln)]
        assert body[0].strip() == "Hi,", body[:2]                                      # the greeting is the first line of the body
    retry = seen[1][1]
    assert "The price is named in 4 emails" in retry and "Body text sits above the greeting" in retry and "'predictable result'" in retry
    assert "EMAIL LAYOUT" in seen[0][1] and "at most two emails" in seen[0][1]


def test_template_sequence_does_not_repeat_itself(biz, monkeypatch):
    monkeypatch.setattr(core, "ai_json", lambda *a, **k: None)
    _k, _t, md, _ev, ai = CW.write("write me a 5-email sequence", U)
    assert not ai and len(G.email_split(md)[1]) == 5
    assert G.email_repeats(md) == [] and G.email_structure_problems(md) == [] and md.count("with a clear process") == 1


def test_money_formatting():
    assert G.fmt_money("It is $3000, or £12500.50 a year, not $3,000 or $3k or 3000 steps.") == "It is $3,000, or £12,500.50 a year, not $3,000 or $3k or 3000 steps."


# ---------------------------------------------------------------------------------------------------- item 5: image ad copy
def test_ad_package_has_no_internal_words_garbled_lines_or_invented_spend(tmp_path, monkeypatch):
    from operator_ai import full_build as FB
    monkeypatch.setattr(FB, "FILES", tmp_path)
    spine = {"title": "Gym ads", "offer": "Gym Growth Accelerator", "audience": "gym owners",
             "angles": [{"name": "Stuck at 40", "core_idea": "The plateau is a follow-up problem.", "why": "It is their words.", "format": "static"}]}
    ad = {"name": "Feed 1", "placement": "Feed", "aspect": "1:1", "hook": "Gym owners: stuck below 40 new members?", "headline": "Fill the gap for $3000",
          "primary_text": "Gym owners, this is for you. Your $3,000 offer that adds for gym owners stuck below 40 per month. One routine fixes the follow-up.",
          "description": "For gym owners", "cta": "Learn More", "creative_brief": {"image_prompt": "an empty gym floor at dawn"}}
    res = {"angle0": {"ads": [ad]},
           "extras": {"summary": "I built these from the package spine angles. The first angle is the strongest, and that's where I put the bulk of the spend. Start with the feed ad.",
                      "sections": [{"heading": "Test plan", "body": "- Launch each ad on its own.\n- I've already put most of the budget behind angle one.\n- Read the numbers after 3 days."}],
                      "best_practice": "- One idea per ad.\n- Per the spine, keep the offer first.", "next_steps": ["Generate the images", "Shift budget: that's where the bulk of the spend goes", "Launch paused"]}}
    d = FB._a_assemble(spine, res, {"key": "t985u", "failed_parts": []})
    blob = json.dumps(d).lower()
    for bad in ("spine", "bulk of the spend", "put most of the budget", "that adds for", "$3000"):
        assert bad not in blob, bad
    assert d["summary"] == "Start with the feed ad."
    assert "one routine fixes the follow-up" in blob and "fill the gap for $3,000" in blob and "read the numbers after 3 days" in blob
    assert d["next_steps"] == ["Generate the images", "Launch paused"]


def test_ad_gate_reads_the_whole_ad_and_the_prompt_hides_our_working_name():
    from operator_ai import full_build as FB
    o = {"ads": [{"name": "Feed 1", "hook": "Gym owners: stuck below 40 new members?", "headline": "Gym Growth Accelerator",
                  "primary_text": "Your $3,000 offer that adds for gym owners stuck below 40 per month. That's where I put the bulk of the spend."}]}
    bad = " | ".join(FB._angle_problems(o, {"offer": "Gym Growth Accelerator", "audience": "gym owners"}))
    assert "word missing" in bad and "ad spend or results that do not exist" in bad
    assert "SPINE" not in FB.PLAN_LABEL.upper() and "no money has been spent" in FB.NO_CAMPAIGN
    import inspect
    assert "PACKAGE SPINE" not in inspect.getsource(FB._a_angle) + inspect.getsource(FB._a_extras)


def test_notes_about_a_real_campaign_are_left_alone_when_one_exists():
    t = "That's where I put the bulk of the spend. Keep the offer first."
    assert G.clean_notes(t) == "Keep the offer first." and G.clean_notes(t, campaign=True) == t
