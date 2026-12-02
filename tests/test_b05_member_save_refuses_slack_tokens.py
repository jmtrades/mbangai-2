"""B-05 (2) (MASTER_LAUNCH_PROMPT_20261202), member save endpoint: the member form for Slack was replaced by "Coming soon", but the
workspace save endpoint still took a pasted Slack token, for the Slack coach card and for Slack as the Community group platform. Both
are now refused with one plain sentence; a Telegram community group (no OAuth by design) still saves."""
import uuid
import pytest
from fastapi.testclient import TestClient
from operator_ai import app as A, connections

PW = "right-password-b05-123"


@pytest.fixture(scope="module")
def ws():
    from operator_ai import tenancy, auth as AU
    tid = "b05" + uuid.uuid4().hex[:8]
    tenancy.provision(tid, f"Client {tid} DEMO", "client", None, owner_username="boss", owner_password=PW)
    with TestClient(A.app, raise_server_exceptions=False) as c:
        AU._FAILS.clear()
        assert c.post(f"/t/{tid}/auth/login", json={"username": "boss", "password": PW}).status_code == 200
        yield c, tid


def test_b05_member_cannot_paste_a_slack_coach_token(ws):
    c, tid = ws
    r = c.post(f"/t/{tid}/connections/slack", json={"values": {f["id"]: "xoxb-MBANG-TEST" for f in connections.CONN["slack"]["fields"][:1]}})
    assert r.status_code == 409 and "Slack" in r.json()["detail"] and "OPERATOR_" not in r.text


def test_b05_member_cannot_make_slack_the_community_platform(ws):
    c, tid = ws
    r = c.post(f"/t/{tid}/connections/community", json={"values": {"platform": "Slack", "token": "xoxb-MBANG-TEST", "channel": "C0MBANGTEST"}})
    assert r.status_code == 409 and r.json()["detail"] == connections.MEMBER_COMMUNITY_SLACK


def test_b05_member_telegram_community_group_still_saves(ws):
    c, tid = ws
    r = c.post(f"/t/{tid}/connections/community", json={"values": {"platform": "telegram", "token": "123456:MBANG-TEST", "channel": "-100123"}})
    assert r.status_code == 200, r.text
