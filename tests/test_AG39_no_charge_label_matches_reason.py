"""LAUNCH_MASTER P0-05 / AG-39: a failed Instagram browse wrote "No charge: Question back to you: not charged", and the turn said
"Stopped to stay inside this message's credit cap" after two failed attempts with 0 spent. The no-charge label names the real reason,
and the cap wording appears only when work that will be charged reached the cap. CONTROLLED: no network, no AI."""
from types import SimpleNamespace

from operator_ai import agent, agent_loop


def _turn(steps, text="", clarifying=False):
    t = SimpleNamespace(deliverables=[], events=[{"t": "step", "id": k, "tool": tool, "status": st} for k, (tool, st) in steps.items()],
                        text=text, clarifying=clarifying)
    t._step_status = {k: st for k, (tool, st) in steps.items()}
    return t


def test_AG39_failed_browse_is_not_called_a_question_back():
    t = _turn({"s1": ("browse", "error"), "s2": ("browse", "error"), "x0": ("", "done")},
              text="I couldn't open that Instagram page. Can you paste the bio?")
    why = agent._no_charge_reason(t)
    assert "question" not in why.lower(), why
    assert "didn't open" in why.lower(), why


def test_AG39_question_back_keeps_its_label():
    t = _turn({}, text="Who is the offer for?", clarifying=True)
    assert "question back" in agent._no_charge_reason(t).lower()


def test_AG39_other_failed_step_names_it():
    t = _turn({"s1": ("render", "error")}, text="The render didn't finish.")
    assert "didn't finish" in agent._no_charge_reason(t).lower()


def test_AG39_cap_message_only_when_something_is_charged():
    failed = [{"tool": "browse", "error": "timeout"}, {"tool": "browse", "error": "blocked"}]
    lab = agent_loop._stop_label(failed)
    assert "credit cap" not in lab.lower() and "nothing was charged" in lab.lower(), lab
    ok = [{"tool": "browse", "url": "https://example.org", "words": 900}]
    assert "credit cap" in agent_loop._stop_label(ok).lower()
