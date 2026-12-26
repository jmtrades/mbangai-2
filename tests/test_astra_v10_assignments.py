from operator_ai import office_chat
from tests.test_astra_v10_drafts import OWNER, stand_in


def test_assignment(monkeypatch):
    monkeypatch.setattr(office_chat, "directory", lambda user: [
        {"name": "DEMO Finch", "owns": "Support inbox", "off_today": False},
        {"name": "DEMO Lake", "owns": "Support policies", "off_today": False},
    ])
    ask = "Who handles support inbox?"
    turn = stand_in(ask)
    assert office_chat.route(turn, ask, OWNER)
    assert "DEMO Finch" in turn.lines[0] and "DEMO Lake" not in turn.lines[0]
    for q in ("Who handles support queries?", "Who handles objections on sales calls?"):
        assert office_chat.route(stand_in(q), q, OWNER) is None
