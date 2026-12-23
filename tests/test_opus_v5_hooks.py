"""Opus master fix v5, P1-7: hooks and scripts carry no invented head-count, no line cut off mid-sentence and no "who've, gotten". Offline."""
import pytest
from operator_ai import claim_check as CC, completeness as CM, copy_repair as R, llm, member_method, output_guard as OG


@pytest.mark.parametrize("line,want", [
    ("How 200+ overwhelmed dads got their energy back", "How overwhelmed dads got their energy back"),
    ("I've helped 200+ overwhelmed dads get fit.", "I help overwhelmed dads get fit."),
    ("We have worked with over 300 coaches on this.", "We work with coaches on this."),
    ("Join 500+ coaches on the free training.", "Join coaches on the free training."),
    ("200+ busy owners read this every Monday.", "Busy owners read this every Monday."),
])
def test_an_invented_count_is_written_out(line, want): assert R.counts(line) == (want, False)


@pytest.mark.parametrize("line", ["Trusted by 1,000 owners.", "Joined by 500+ coaches this year.", "1,200 people have already joined."])
def test_a_line_that_is_only_the_count_is_a_claim(line):
    assert R.counts(line)[1] is True
    t = CC.check(line, {}, "", mode="build")[0]
    assert "1,000" not in t and "500" not in t and "1,200" not in t


@pytest.mark.parametrize("line", ["Aim for 5 clients in the first month.", "You need 10 clients to hit \u00a330k.", "Audience size: 500,000+ people.", "You have 35 members.", "12 customers paid this week.",
                                  "Message 20 people today.", "Your price is \u00a34,500 and 1,000 people is the audience.", "Whop: 7 active memberships."])
def test_targets_sizes_and_real_records_stay(line): assert R.counts(line) == (line, False)


def test_a_count_the_member_gave_stays():
    line = "I've helped 200+ overwhelmed dads get fit."
    assert "200+" in CC.check(line, {"proof": "200 dads coached since 2019"}, "")[0]
    assert "200+" in CC.check(line, {}, "I have coached 200 dads")[0]
    assert "200" not in CC.check(line, {}, "")[0] and "200" not in CC.check("## Hook 1: How 200+ overwhelmed dads got fit", {}, "")[0]


@pytest.mark.parametrize("bad,good", [("For dads who've, gotten soft.", "For dads who've gotten soft."), ("I'll, show you how.", "I'll show you how."), ("Dads who have, tried it all.", "Dads who have tried it all.")])
def test_the_stray_comma_goes(bad, good): assert CM.repair(bad) == good and OG.guard(bad)[0] == good


@pytest.mark.parametrize("ok", ["It is \u00a34,500 for 1,000 places.", "Dads who've, like me, gotten soft.", "If you can, start now.", "You've got this, so start.", "All they have, they gave."])
def test_real_commas_stay(ok): assert CM.repair(ok) == ok


C10 = ("## Hooks\n\n**Hook 1:** Your kids want you, not your phone.\n\n**Hook 2:** Tired by 3pm? It isn't your age.\n\n"
       "**Hook 3:** If you're one of the 200+ overwhelmed dads who've, gotten to the point where the ## Script\n\nStart with one walk after dinner.\n")


def test_c10_the_cut_hook_is_written_again(monkeypatch):
    seen = {}
    def chat(notes, system, user, **k):
        import json
        seen.update(json.loads(user)["cut_lines"]); return {"lines": {i: "You're not lazy. You're a dad running on empty." for i in seen}}, 0
    monkeypatch.setattr(llm, "available", lambda *a, **k: True); monkeypatch.setattr(member_method, "writer_chat", chat)
    md = OG.guard(R.mend(C10, "3 ad hooks and a script for overwhelmed dads"), {}, "3 ad hooks and a script for overwhelmed dads")[0]
    assert len(seen) == 1 and "**Hook 3:** You're not lazy." in md and "\n## Script\n" in md
    assert "200" not in md and "who've," not in md and not R.cut_lines(md)
    assert "Hook 1:** Your kids want you, not your phone." in md and "Start with one walk after dinner." in md


def test_c10_with_no_writer_nothing_cut_is_shown(monkeypatch):
    monkeypatch.setattr(llm, "available", lambda *a, **k: False); monkeypatch.setattr(llm, "_proxied", lambda *a, **k: False)
    md = R.mend(C10)
    assert not R.cut_lines(md) and "Hook 3" not in md and "Hook 2" in md and "## Script" in md
    assert R.mend("**Hook 1:** You train hard. You eat well. But the") == "**Hook 1:** You train hard. You eat well."


def test_a_rewrite_with_a_new_number_is_refused(monkeypatch):
    monkeypatch.setattr(llm, "available", lambda *a, **k: True)
    monkeypatch.setattr(member_method, "writer_chat", lambda *a, **k: ({"lines": {"0": "Dads lose 12kg in 6 weeks with this."}}, 0))
    assert "12kg" not in R.mend("**Hook 1:** Dads who are tired of the")


@pytest.mark.parametrize("whole", ["**Hook 1:** Your kids want you around", "- What to look for", "Here is what you get:", "## The plan for", "| a | the |", "The reason is simple and\nit is this.", "- Coaching for dads who want more energy"])
def test_whole_lines_are_left_alone(whole): assert R.mend(whole) == whole
