"""Evening round, 15 Dec, item 4: "The hooks list is numbered 1. 1. 1. in chat."

Cause: the three helpers that renumber a list after a guard drops a line (agent._renumber, meaning_guard._renumber) or after the
model skips a number (agents.coach._renumber, run on EVERY coached answer) restarted the count at any plain line. A list whose
items each carry a line of explanation came out 1, 1, 1. The saved-document view had the same fault on screen: each item followed by
a line of text became its own list, drawn from 1.

  1  an explanation line, a blank line or an indented line between items never restarts the count
  2  gaps and repeats are still fixed (1, 3 -> 1, 2), and "1)" keeps its bracket
  3  two separate lists in one reply both start at 1; a heading starts a new list
  4  a list the writer numbered "1." on every item is counted 1, 2, 3
  5  the three helpers agree, and the reply scrub (agent.safe) and the coach clean-up give 1, 2, 3 for the hooks reply
  6  the saved-document view draws each list from the number it was written with"""
import pathlib
import re

from operator_ai import agent, list_numbers as LN, meaning_guard
from operator_ai.agents import coach

HOOKS = ("Here are 3 hook ideas for a fitness coach's Instagram reel:\n\n"
         "1. Stop doing crunches if you want a flat stomach.\nWhy it works: it breaks a belief in the first second.\n\n"
         "2. The 10-minute rule I give every busy dad.\nWhy it works: specific and easy to picture.\n\n"
         "3. What your PT won't tell you about cardio.\nWhy it works: curiosity with a named enemy.\n\nWant me to script one?")


def nums(text):
    return [int(m.group(1)) for m in re.finditer(r"(?m)^(\d{1,3})[.)]\s", text if isinstance(text, str) else "\n".join(text))]


def test_explanation_lines_do_not_restart_the_count():
    assert nums(LN.renumber_text(HOOKS)) == [1, 2, 3]
    assert nums(LN.renumber_text("1. a\n   why: x\n2. b\n   why: y\n3. c")) == [1, 2, 3]
    assert nums(LN.renumber_text("1. a\n\n2. b\n\n\n3. c")) == [1, 2, 3]
    assert nums(LN.renumber_text("Steps:\n1. a\nnote\n2. b\nnote\n3. c\nnote\n4. d\nDone.")) == [1, 2, 3, 4]


def test_gaps_and_repeats_are_fixed_and_the_mark_is_kept():
    assert nums(LN.renumber_text("1. a\n3. b\n4. c")) == [1, 2, 3]
    assert nums(LN.renumber_text("1. a\nwhy\n3. b\nwhy\n3. c")) == [1, 2, 3]
    assert nums(LN.renumber_text("2. b\n3. c")) == [1, 2]                       # a dropped first item: the list still starts at 1
    assert LN.renumber_text("1) a\nwhy\n4) b") == "1) a\nwhy\n2) b"
    assert LN.renumber_text("no list here\njust text") == "no list here\njust text"
    assert LN.renumber_text("   2. an indented item is left alone") == "   2. an indented item is left alone"
    assert LN.renumber_text("In 2024. we grew.\n1. a\n2. b") == "In 2024. we grew.\n1. a\n2. b"   # a year is not a list item (four digits)


def test_two_lists_and_headings():
    two = "Do this first:\n1. a\n2. b\n\nThen later:\n1. c\n2. d\n3. e"
    assert nums(LN.renumber_text(two)) == [1, 2, 1, 2, 3]
    assert nums(LN.renumber_text("## Hooks\n1. a\n2. b\n## Captions\n1. c\n2. d")) == [1, 2, 1, 2]
    assert nums(LN.renumber_text("**Hooks**\n1. a\n3. b\n**Captions**\n2. c\n3. d")) == [1, 2, 1, 2]
    assert nums(LN.renumber_text("1. a\nwhy\n2. b\n\nSecond list:\n1. c\nwhy\n2. d")) == [1, 2, 1, 2]


def test_lazy_numbering_is_counted():
    assert nums(LN.renumber_text("1. a\nwhy\n1. b\nwhy\n1. c")) == [1, 2, 3]
    assert nums(LN.renumber_text("1. a\nwhy\n1. b")) == [1, 2]
    assert nums(LN.renumber_text("1. a\n1. b\n1. c\n1. d")) == [1, 2, 3, 4]


def test_the_three_helpers_agree_on_the_hooks_reply():
    lines = HOOKS.split("\n")
    assert nums(agent._renumber(lines)) == nums(meaning_guard._renumber(lines)) == nums(coach._renumber(HOOKS)) == [1, 2, 3]
    assert nums(agent.safe(HOOKS)) == [1, 2, 3]
    assert coach._renumber(HOOKS) == HOOKS                                       # a correct list is returned unchanged
    assert coach._renumber("Steps: 1. Pick one offer 3. Post daily 4. Follow up") == "Steps: 1. Pick one offer 2. Post daily 3. Follow up"


def test_a_dropped_line_leaves_a_list_that_still_counts():
    kept = [l for l in HOOKS.split("\n") if not l.startswith("2.")]             # what a guard leaves when it takes item 2 out
    assert nums(agent._renumber(kept)) == [1, 2] and nums(meaning_guard._renumber(kept)) == [1, 2]


def test_saved_document_view_draws_each_list_from_its_own_number():
    src = (pathlib.Path(__file__).resolve().parents[1] / "web" / "src" / "components" / "askbar.tsx").read_text(encoding="utf-8")
    assert "start?: number" in src and "<ol key={j} start={b.start ?? 1}" in src
    assert re.search(r"start: Number\(/\^\\s\*\(\\d\+\)\\\./\.exec\(line\)", src), "the first item's written number is the list's start"
