"""S0 carry-over F-023 rest (NR-79, LD-19): the system persona never uses the workspace's own assistant name (it defaulted to
"<business> assistant", so TEST workspace names reached identity replies) and never claims material the workspace hasn't got."""
import uuid
import pytest
from operator_ai import tenancy, db, console, tools, llm, voice_style

PW = "correct-horse-battery-1"


@pytest.fixture
def ws():
    with db.use(db.DB): db.init()
    t = f"pn{uuid.uuid4().hex[:8]}"
    tenancy.provision(t, "TEST DELETE ME Atlas Fitness Coaching", "client", owner_username="boss", owner_password=PW)
    with tenancy.use(t):
        db.init()
        console.set_personality({"assistant_name": "TEST DELETE ME Atlas Fitness Coaching assistant",
                                 "owner_display_name": "TEST DELETE ME Atlas Fitness Coaching"}, "boss")
        yield t


@pytest.mark.parametrize("mode", ["coach", "agent"])
def test_persona_uses_mbang_ai_not_the_workspace_name(ws, monkeypatch, mode):
    monkeypatch.setattr(llm, "budget_zero", lambda: False)   # the AI-on path that folds in the owner personality
    p = tools.persona(mode)
    assert "MBang AI" in p
    assert "Atlas Fitness Coaching assistant" not in p and "the assistant name is" not in p
    assert "trained on this business's own material" not in p


def test_identity_answer_has_no_workspace_name_or_claimed_material(ws):
    a = voice_style.identity_answer(console.personality().get("assistant_name"))
    assert "MBang AI" in a and "Atlas" not in a and "TEST DELETE ME" not in a
    assert "your lessons, SOPs and call recordings" not in a
