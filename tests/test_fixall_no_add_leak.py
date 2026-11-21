"""CLAUDE_FIX_ALL_81b79317 P0-2: "Add: …" placeholder chips leaked mid-sentence into chat, decks, lead openers and drafts.

The guards now work per SENTENCE, never inline:
  - chat / advice      -> the sentence with an unbacked claim is dropped;
  - scripts / builds   -> the sentence becomes ONE slot on its own line (the slot is the whole line);
  - prospect-facing    -> no slot ever; the sentence is dropped; an empty draft is not queued.
The member's own words (message + profile) are passed as member_text, so their own "$20k/mo" is not treated as invented.
Nothing here calls a model or the network."""
import re
from pathlib import Path

import pytest

from operator_ai import claim_check as CC, fallback as FB, output_guard as OG, outreach_loop as OL, db

PROF = {"business_name": "Fit Dads Coaching", "offer": "a 12-week online coaching programme for busy dads", "avatar": "busy dads aged 30-45",
        "result": "get fit in 20 minutes a day", "price": "£3,000", "pain": "no time to train"}
MEMBER = "Make me a sales deck for my $3k coaching offer. My clients are fitness coaches doing $20k/mo."

DECK = "\n".join([
    "# Sales deck: Fit Dads Coaching",
    "## Slide 1: The problem",
    "Busy dads have no time to train. Most dads say the gym never fits around the school run.",
    "## Slide 4: The maths",
    "At £3,000 the programme pays back fast. The math works for £9,400 in year one. Here is the plan.",
    "## Slide 5: Proof",
    "- [client result]",
    "- A dad from Leeds joined us and dropped two stone in eight weeks. That is the system working.",
    "## Slide 6: Offer",
    "Hi [name], the programme is £3,000 for 12 weeks.",
])
STORIES = "\n".join(
    [f"## Story {i}" for i in range(1, 2)] + [
        "Story 1: [insert a story from your own experience] That's when I knew it had to change.",
        "Story 2: I was 20kg heavier and missed every school run. Then I built the system.",
        "Story 3: One client hit his strongest lifts in six weeks. You can too.",
        "Story 4: Most dads tell me they have no time. Here's the fix: twenty minutes.",
        "Story 5: Doors close at midnight on Sunday. Book now.",
        "Story 6: [add one true moment] Keep it real.",
        "Story 7: Here is your next step: book the call.",
    ])
CHAT = ("Lead with the problem, then the plan. The math works for £9,400 in year one, so price it with confidence. "
        "Most dads say the coaching pays for itself. Finish with one clear call to action.")
LIVE = ["the math works for Add: a real, permissioned result here, or leave this part out.",
        "Reach fitness coaches doing Add: the real figure/mo with a simple webinar.",
        "Hi Add: name, thanks for booking.",
        "Add: one true moment from your own experience here. Then tell them the plan."]

SLOT_LINE = re.compile(r"^\s*(?:[-*>]\s+|\d+[.)]\s+)?(?:_\(add [^)\n]+\)_|\[your story here[^\]\n]*\]|\[your client's real story[^\]\n]*\])\s*$")


def _leaks(text, prospect=False):
    """What must never reach a member or a prospect."""
    t = text or ""
    bad = [x for x in ("Add:", "[First Name]", "[your name]", " /mo") if x in t]
    if re.search(r"(?<=\S)  (?=\S)", t): bad.append("doubled space")
    for line in t.split("\n"):
        if ("_(add " in line or "[your story here" in line or "[your client's real story" in line) and not SLOT_LINE.match(line):
            bad.append(f"slot inside a sentence: {line!r}")
    if prospect and ("_(add" in t or "[your story" in t): bad.append("a slot in prospect text")
    return bad


def _build(md, member=MEMBER):
    with CC.mode("build"):
        t = FB.fill_placeholders(md, PROF)
        t, slots, _ = OG.guard(t, PROF, member)
        t = CC.place_slots(t, "build")[0]
    return t, slots


# ---------------------------------------------------------------- builds: one slot per line, never inside a sentence
def test_deck_gaps_are_whole_line_slots():
    t, slots = _build(DECK)
    assert not _leaks(t), (_leaks(t), t)
    assert "math works for" not in t and "Leeds" not in t and "two stone" not in t
    assert "At £3,000 the programme pays back fast." in t and "Here is the plan." in t   # the member's own price stays
    assert any(SLOT_LINE.match(l) for l in t.split("\n")) and slots
    need = FB.needs_input(t)
    assert need and len(need) == len(set(need))   # each gap listed once for the "Needs your input" banner


def test_seven_story_sequence_has_no_inline_slot():
    t, _ = _build(STORIES)
    assert not _leaks(t), (_leaks(t), t)
    assert sum(1 for l in t.split("\n") if l.startswith("Story ")) >= 4
    assert "20kg" not in t and "strongest lifts" not in t and "midnight" not in t
    assert "Story 7: Here is your next step: book the call." in t


# ---------------------------------------------------------------- chat: the sentence is dropped
def test_chat_answer_drops_the_claim_sentence():
    t, slots, _ = OG.guard(CHAT, PROF, "how do I price my offer?")
    assert not _leaks(t) and "_(add" not in t and "[your story" not in t, t
    assert t.startswith("Lead with the problem, then the plan.") and t.endswith("Finish with one clear call to action.")
    assert "9,400" not in t and "pays for itself" not in t and slots


def test_chat_placeholders_never_show_add_text():
    t = FB.fill_placeholders("Open with your hook. Then share [a client result]. Close with the offer.", {})
    assert t == "Open with your hook. Close with the offer.", t


# ---------------------------------------------------------------- prospect-facing: no slot ever, empty -> not queued
def test_lead_opener_outreach_and_booking_drafts_are_clean():
    op = OL._member_opener("Jane Doe", "", {**PROF, "avatar": "fitness coaches doing $20k/mo"})["body"]
    body, _ = OL.prospect_text(op, PROF, MEMBER)
    assert not _leaks(body, prospect=True) and "/mo" not in body and body.startswith("I help fitness coaches"), body
    draft = "I help busy dads get fit. One dad lost two stone in six weeks. Reply 'notes' and I'll send them."
    body, gaps = OL.prospect_text(draft, PROF, MEMBER)
    assert body == "I help busy dads get fit. Reply 'notes' and I'll send them." and gaps, body
    bk = OL.draft_booking("Jane Doe", ["Tue 10:00", "Wed 14:00"], profile={**PROF, "offer": "coaching at $20k/mo"})["body"]
    body, _ = OL.prospect_text(bk, PROF, MEMBER)
    assert not _leaks(body, prospect=True) and "/mo" not in body, body


def test_prospect_draft_that_is_only_a_claim_is_not_queued():
    db.init()
    body, gaps = OL.prospect_text("Most dads say it pays for itself.", PROF, "")
    assert body == "" and gaps
    n0 = db.q("SELECT COUNT(*) n FROM queue", one=True)["n"]
    qid = db.enqueue(None, "outreach", "opener", "dm (approval needed)", "@x", "First message", "_(add a real, permissioned client result)_ here is proof.",
                     meta={"prospect_facing": True, "opener": True})
    assert qid is None and db.q("SELECT COUNT(*) n FROM queue", one=True)["n"] == n0
    qid = db.enqueue(None, "outreach", "follow-up", "dm (approval needed)", "@x", "Follow-up",
                     "I help busy dads get fit. Add: one true moment here. Reply 'plan' and I'll send it.", meta={"prospect_facing": True})
    row = db.q("SELECT body FROM queue WHERE id=?", (qid,), one=True)
    assert row["body"] == "I help busy dads get fit. Reply 'plan' and I'll send it.", row


# ---------------------------------------------------------------- member_text: their own figure is not invented
def test_member_own_figure_is_not_treated_as_invented():
    line = "Your buyers are fitness coaches doing $20k/mo who want more calls."
    assert OG.guard(line, PROF, MEMBER)[0] == line
    t = OG.guard(line, PROF, "")[0]
    assert "$20k" not in t and "Add:" not in t and "_(add" not in t


# ---------------------------------------------------------------- the exact live strings
@pytest.mark.parametrize("s", LIVE)
def test_live_strings_never_ship_add_text(s):
    for mode in ("chat", "prospect"):
        t, gaps = CC.place_slots(s, mode)
        assert "Add:" not in t and "_(add" not in t and "/mo" not in t, (mode, t)
        assert gaps
    t, _ = CC.place_slots(s, "build")
    assert "Add:" not in t, t


def test_live_inputs_that_produced_them():
    # "the math works for £X" with a figure the member never gave
    t = OG.guard("The math works for £9,400 in year one. Book the call.", PROF, "")[0]
    assert t == "Book the call.", t
    with CC.mode("build"):
        t = OG.guard("The math works for £9,400 in year one. Book the call.", PROF, "")[0]
    assert t.split("\n")[0].startswith("_(add ") and SLOT_LINE.match(t.split("\n")[0]) and t.split("\n")[1] == "Book the call.", t
    # "fitness coaches doing $20k/mo" when the member never said it
    t = OG.guard("We help fitness coaches doing $20k/mo. Here's how.", PROF, "")[0]
    assert t == "Here's how." and "/mo" not in t, t
    # "[name]" / "[insert a story]" placeholders: never "Add: name" / "Add: one true moment" inside a sentence
    t = FB.fill_placeholders("Hi [name], here is the plan. [insert a story from your own experience] Then the offer.", {})
    assert t == "here is the plan. Then the offer." or t == "Then the offer." or "Add" not in t, t
    assert "_(add" not in t and "Add:" not in t
    with CC.mode("build"):
        t = FB.fill_placeholders("Hi [name], here is the plan. [insert a story from your own experience] Then the offer.", {})
    assert not _leaks(t) and any("one true moment" in l and SLOT_LINE.match(l) for l in t.split("\n")), t


# ---------------------------------------------------------------- the web app: a slot renders only as a whole line, never "Add:"
def test_web_renders_slots_only_as_whole_lines():
    src = (Path(__file__).resolve().parents[1] / "web" / "src" / "components" / "agent.tsx").read_text(encoding="utf-8")
    assert "Add: {" not in src and "function GapChip" not in src
    assert "isSlotLine(line)" in src and 'kind: "slot"' in src
    assert re.search(r"/\^_\\\(add /\.test\(p\) \|\| /\^\\\[your story/\.test\(p\) \? null", src)   # inline slot -> nothing mid-sentence
