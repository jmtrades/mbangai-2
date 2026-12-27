from types import SimpleNamespace
from operator_ai import tools, member_method, agent


def test_notes():
    note = dict(kind="lesson", title="DEMO Intro", text="Lead with value.")
    assert member_method.prompt_notes([note]).strip() == "[S1] Lead with value."
    ev = dict(note, quality="ok", ref="S1", file="DEMO.txt", lines="5", quote=note["text"])
    assert tools.fmt_evidence([ev]).split() == ["[S1]", "Lead", "with", "value."]


def test_persona():
    out = tools.persona("copy")
    assert out.startswith("The member's requested format, length, and language override every style default.")
    assert "41% on 80 booked" not in out and "programme's method" not in out


def test_docx_ask():
    turn = SimpleNamespace(att_kinds=["document"], raw_text="Write 1 short ad headline that obeys every rule in the brief",
                           atts=[dict(ext="docx", text="Book a free consultation")])
    assert agent._attachment_plan(turn)[1] == "file_question"
