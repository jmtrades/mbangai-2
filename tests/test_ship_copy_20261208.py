"""Combined ship, 8 Dec 2026: copy defects seen in live reviews and builds on b03ed11a.

1  "(E1, E2)" after a fix in a review's fix list (evidence refs the reader has no list for).
2  A review verdict stopped mid-word ("The headline and sub speak to the") where a fixed length cut it.
3  The review's first line said "7 to fix" and listed four, and ran into the call-to-action count
   ("...; One clear call to action. No call to action found.").
4  The cut-short note lost its closing mark and ran on from the paragraph before it.
5  A generated VSL said "These calls are limited each week": capacity the member never stated.
CONTROLLED: no network, no AI."""
from operator_ai import attribution, mbang, reply_fixes, vslfunnel
from operator_ai.agents import reviewer


# ------------------------------------------------------------------------------------------------ 1
def test_ref_marks_in_brackets_or_parentheses_are_taken_out():
    f = attribution.no_ref_marks
    assert f("Name the buyer in the first line (E1, E2).") == "Name the buyer in the first line."
    assert f("Name the buyer [E1][E2] in line one") == "Name the buyer in line one"
    assert f("Add proof under the headline _(E3)_") == "Add proof under the headline"
    assert f("Use one button (see E1 and E2).") == "Use one button."
    # ordinary brackets are untouched
    for keep in ("Change the button (the green one) to 'Book a call'.", "Plan (E-commerce) stays.", "Add 2 (two) testimonials."):
        assert f(keep) == keep


def test_review_answer_never_shows_a_reason_that_is_only_refs():
    deep = {"verdict": "Passes 1 of 4.", "fixes": [{"title": "Headline", "after": "Barbers: fill your chairs (E1).", "why": "E1, E2"},
                                                    {"title": "Proof", "after": "Add two real quotes.", "why": "cold visitors need proof first [E3]"}]}
    md = reviewer.review_answer("Landing page", 45, "", [], deep)
    assert "E1" not in md and "E2" not in md and "E3" not in md and "()" not in md, md
    assert "- **Headline**: Barbers: fill your chairs." in md
    assert "_(cold visitors need proof first)_" in md
    md2 = reviewer.review_answer("Landing page", 45, "s", ["Rewrite the headline (E1, E2)", "Add proof [E2]"], {})
    assert "- Rewrite the headline\n- Add proof" in md2, md2


# ------------------------------------------------------------------------------------------------ 2
def test_long_text_ends_on_a_whole_sentence():
    t = "Passes 1 of 4 rules. " + "The headline names nobody. " * 30 + "The headline and sub speak to the wrong reader entirely."
    out = reply_fixes.whole(t, 600)
    assert len(out) <= 600 and out.endswith("The headline names nobody."), out[-60:]
    assert reply_fixes.whole("Short one.", 600) == "Short one."
    one = "word " * 300   # no sentence end at all: the last whole word, never half of one
    assert reply_fixes.whole(one, 101).split()[-1] == "word" and len(reply_fixes.whole(one, 101)) <= 101


# ------------------------------------------------------------------------------------------------ 3
def _crit(n_fail):
    c = [{"key": f"k{i}", "label": f"Rule {i}", "status": "fail"} for i in range(n_fail - 1)]
    return c + [{"key": "cta", "label": "One clear call to action", "status": "fail"}]


def test_status_line_says_how_many_it_lists_and_keeps_the_cta_count_apart():
    line = reviewer.verdict_lines(_crit(7), {"cta_asks": 0}, "ad")
    assert "7 to fix." in line and "To fix first: Rule 0; Rule 1; Rule 2; Rule 3 (and 3 more below)." in line, line
    assert line.endswith("It has no call to action."), line
    assert "One clear call to action. No call to action found" not in line
    few = reviewer.verdict_lines(_crit(2), {"cta_asks": 1}, "ad")
    assert "To fix: Rule 0; One clear call to action." in few and few.endswith("It has one call to action."), few
    assert reviewer.verdict_lines(_crit(1), {"cta_asks": 3}, "ad").endswith("It has 3 different calls to action.")


# ------------------------------------------------------------------------------------------------ 4
def test_cut_short_note_is_closed_and_gets_its_own_paragraph():
    t = 'Ad 1: Roofers, stop guessing. _This was cut short: Ad 2 is missing. Ask me to "continue it" and I\'ll finish it.'
    out = reply_fixes.tidy(t)
    assert out == 'Ad 1: Roofers, stop guessing.\n\n_This was cut short: Ad 2 is missing. Ask me to "continue it" and I\'ll finish it._', out
    assert reply_fixes.tidy(out) == out   # already right: unchanged


# ------------------------------------------------------------------------------------------------ 5
def test_capacity_claim_the_member_never_made_is_not_in_built_copy():
    f = mbang.no_capacity_claims
    vsl = "Book a strategy call below.\n\nThese calls are limited each week, so book yours now.\n\nWe only take five new clients a month. On the call we map your ads."
    out = f(vsl, "write me a VSL for my ad agency, price $3,000")
    assert "limited" not in out and "only take" not in out, out
    assert "Book yours now." in out and "On the call we map your ads." in out and "Book a strategy call below." in out, out
    assert "\n\n\n" not in out
    for s in ("Spots on my calendar are limited.", "I can only work with 3 businesses each month.", "There is a limited number of these calls.", "My calendar fills up fast."):
        assert f(s, "") == "", s
    # the member said it themselves: their own fact stays
    own = "We only take five new clients a month."
    assert f(own, "I only take 5 new clients a month, write my VSL") == own
    # not capacity: left alone
    for keep in ("Your time is limited, so the calls are short.", "Call volume is up this month.", "> These calls are limited each week."):
        assert f(keep, "") == keep, keep


def test_vsl_funnel_line_drops_a_capacity_claim():
    c = {"price": "$3,000", "offer": "ads management", "who": "coaches"}
    out = vslfunnel.clean_line("Book your call below. These calls are limited each week.", c)
    assert "limited" not in out and "Book your call below." in out, out


# ------------------------------------------------------------------------------------------------ 3b: the ad review's first line
def test_compliance_lead_reaches_the_card_whole():
    """Live thread 26: the card opened 'Fix compliance first: 4 lines ... mislead a buyer ("this month! To fix: ...'."""
    from operator_ai import agent, tenancy
    from tests.exec_fakes import tenant
    ad = ("GUARANTEED 20 new gym members in 30 days or you don't pay. Only 3 spots left this month! "
          "Gym owners are making $10k extra a month with our system. Click to book your call now.")
    lead = reviewer.compliance_lead(reviewer.compliance_findings(ad))
    rest = "Passes 0 of 7 rules checked from the ad; 7 to fix. It has one call to action."
    with tenancy.use(tenant(practice=False)):
        out = agent._review_lead_safe(lead + " " + rest)
        assert out == lead + " " + rest, out
        assert agent._review_lead_safe(rest) == agent.safe(rest)   # no lead: scrubbed exactly as before
