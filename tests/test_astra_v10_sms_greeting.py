import pytest

from operator_ai import agent_exec
from operator_ai.areas import sms_send
from tests.test_astra_v10_drafts import OWNER, stand_in


@pytest.mark.parametrize("message,expected", [
    ("Text DEMO Alex that the time changed", "Hi Alex, the time changed."),
    ("Draft a text to DEMO lead Priya saying the session moved to 3pm", "Hi Priya, the session moved to 3pm."),
    ("Text DEMO Alex that Thursday is best", "Hi Alex, Thursday is best."),
    ("Text DEMO Alex saying Hello Alex!", "Hello Alex!"),
])
def test_named_no_number(monkeypatch, message, expected):
    agent_exec._load_area_chat()
    monkeypatch.setattr(sms_send, "contacts_named", lambda name: [])
    turn = stand_in(message)
    result = agent_exec.TOOLS["sms_draft"](turn, "draft", {}, OWNER)
    assert result["status"] == "no_number"
    assert "> " + expected + "\n" in turn.lines[-1]
