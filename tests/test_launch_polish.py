"""Launch QA (1 Nov): claim filters must not leave broken markdown, and 'how do I buy credits' gets the real packs, not invented numbers."""
from operator_ai import mbang, office_chat


def test_tidy_drops_empty_items_and_renumbers():
    t = "## Hooks bank\n\n1.\n\n2. Desk job draining?\n\n4. “Feeling guilty?\n\n5. Long days, right?\n"
    o = mbang._tidy(t)
    assert "\n1.\n" not in o and "1. Desk job draining?" in o and "2. Feeling guilty?" in o and "3. Long days, right?" in o
    assert "“" not in o


def test_tidy_balances_markers_and_keeps_tables_and_rules():
    o = mbang._tidy("1. confident dad they want to be_\n2. **Bold** fine _italic_\n3. **broken\n---\n| a | \"b |\nOverlay: \"Tired dad?\"")
    lines = o.split("\n")
    assert lines[0] == "1. confident dad they want to be"
    assert lines[1] == "2. **Bold** fine _italic_"
    assert lines[2] == "3. broken"
    assert "---" in lines and '| a | "b |' in lines and 'Overlay: "Tired dad?"' in lines


def test_best_practice_list_renders_bullets_not_repr():
    assert mbang._md_text(["Keep hooks short.", "- Test one angle"]) == "- Keep hooks short.\n- Test one angle"
    assert mbang._md_text("- a") == "- a"


def test_deoutcome_keeps_bold_item_label():
    o = mbang._deoutcome("1. **Energy for Real Life** (static): Drop the belly fat in 6 weeks.")
    assert o.startswith("1. **Energy for Real Life** (static):") and "belly fat" not in o


def test_topup_intent():
    for q in ("I am running low on credits. How do I buy more?", "How do I top up?", "buy more credits", "what credit packs are there"):
        assert office_chat.R_TOPUP.search(q), q
    for q in ("How many credits do I have left and what have I spent them on?", "Write me 5 hooks"):
        assert not office_chat.R_TOPUP.search(q), q


def test_rendered_ad_copy_follows_health_rules_and_uses_the_ad():
    from operator_ai import inhouse_ad as I, agent
    c = I.norm_copy({"headline": "Busy dads, lose the desk fat", "offer": "DEMO Dad Fit",
                     "hook_lines": ["Tired of the dad bod?", "Desk job killing your energy?", "No time for the gym?", "We fix that in six weeks",
                                    "Simple plan for busy dads", "Energy back for the kids", "Book a call"]}, I.default_copy("DEMO Dad Fit", "busy dads"))
    assert "lose" not in c["headline"].lower()
    assert not any(("dad bod" in x.lower() or "six weeks" in x) for x in c["hook_lines"])
    assert "proven" not in I.default_copy()["headline"]
    lines = agent._kinetic_lines("Desk job draining your energy?", "Energy for real life", "DEMO Dad Fit", "Book a call")
    assert len(lines) >= 4 and lines[0].startswith("Desk job") and "Still posting" not in " ".join(lines)
    assert I.clean("one two three four five six seven", 12) == "one two"
