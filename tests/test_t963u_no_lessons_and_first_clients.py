"""t963u: members are never told which lesson/SOP advice comes from; a 'how do I get my first 10 paying clients?'
ask is answered as a plan, never parked behind a deadline question."""
from operator_ai import attribution as AT, goal_engine as GE, operator_brain as B
from tests.exec_fakes import OWNER

Q = "I'm a new online fitness coach. How do I get my first 10 paying clients? (QA TEST t963u)"
SHORT = "How do I get my first 10 paying clients?"

def test_training_used_and_sop_titles_are_stripped_from_member_text():
    ads = ("Test one variation per ad set with the exact structure from Direct Response Ad Creation Framework SOP.\n\n"
           "1. No Time Trap")
    out = AT.no_lessons_text(ads)
    assert "SOP" not in out and "Direct Response Ad Creation" not in out
    assert "No Time Trap" in out and "exact structure" in out
    brief = "Here's the brief.\n\nTraining used:\n[S1] Unique Mechanism Mastery\n[S2] How to Land BIG Clients\n\nNext step: run one ad."
    out = AT.no_lessons_text(brief)
    assert "Training used" not in out and "Unique Mechanism" not in out and "[S1]" not in out
    assert "Here's the brief." in out and "Next step: run one ad." in out
    assert AT.no_lessons_text("Costs [1] and [2] per the page.") == "Costs [1] and [2] per the page."

def test_how_to_get_first_clients_is_not_a_goal_intake_or_vague_question():
    U = dict(OWNER)
    for t in (Q, SHORT, "how do I get 10 booked calls a month?"):
        assert GE.route_chat(t, 1, U) is None, t
        assert B.vague_goal(t) is False, t
    # a genuine outcome request with a deadline still reaches the engine
    r = GE.route_chat("get me 10 qualified booked calls a month for my coaching offer by December", 1, U)
    assert r and r[0]["calls"][0]["tool"] == "goal_engine_intake"
    # C-03: a vague 'more clients' ask is still recognised (the Start-card question, not a deadline)
    assert B.vague_goal("how do I get more clients?") is True

def test_research_progress_steps_never_name_the_course_or_count_lessons():
    import inspect
    src = inspect.getsource(__import__("operator_ai.deep_research", fromlist=["x"]))
    wrap = inspect.getsource(__import__("operator_ai.agent_deep_research", fromlist=["x"]))
    assert "Writing the brief through the course lens" not in src
    assert "Writing the brief" in src
    assert "{len(r['lessons'])} lessons" not in wrap and "0 lessons" not in wrap
    assert 'label=f"Brief ready: {k[\'sources\']} sources, {len(r[\'profiles\'])} social profiles"' in wrap
    from operator_ai.agent import _member_step_text
    assert _member_step_text("Writing the brief through the course lens") == "Writing the brief"
    assert _member_step_text("Brief ready: 101 sources, 6 social profiles, 0 lessons") == "Brief ready: 101 sources, 6 social profiles"
    assert _member_step_text("101 sources, 0 lessons") == "101 sources"
    assert _member_step_text("Answered from the lessons") == "Answered"
