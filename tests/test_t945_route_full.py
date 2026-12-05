"""t945 (c): the full chat router (agent.plan) sends Drive/Slack asks to their tools, not the in-app document builder. Offline, no AI."""
import pytest
from operator_ai import llm, agent, tenancy
from tests.exec_fakes import tenant, OWNER


@pytest.fixture(autouse=True)
def nollm(monkeypatch):
    monkeypatch.setattr(llm, "available", lambda: False)
    monkeypatch.setattr(agent, "_latest_deliverable", lambda tid: None); monkeypatch.setattr(agent, "_hist", lambda tid, n=40: [])


@pytest.mark.parametrize("text,tool", [("create a Google Doc called Client onboarding: welcome to the programme", "drive_doc"),
                                       ("make a Drive folder called Clients 2027", "drive_folder"),
                                       ("create a Slack channel called client-wins", "slack_channel")])
def test_full_router(text, tool):
    with tenancy.use(tenant()):
        out, how = agent.plan(text, 1, OWNER)
    assert (out.get("calls") or [{}])[0].get("tool") == tool, (text, how, out)


def test_early_file_shortcut_leaves_google_docs_alone():
    from operator_ai import system_builder as SB
    assert SB.early_plan("create a Google Doc called Client onboarding: welcome to the programme", 1, OWNER) is None
    assert SB.early_plan("make me a Word doc called Client onboarding", 1, OWNER) is not None
