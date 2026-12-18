"""Launch-day audit 14 Nov: LD-01 (never say 'we've sent' when nothing was sent; the cap keeps the live link), LD-07 (members can't
probe providers or see setup notes), LD-18 (tokens never reach the access log)."""
import logging, pytest
from fastapi import HTTPException
from operator_ai import app as A, buyer as B


def test_access_log_redacts_tokens():
    r = logging.LogRecord("uvicorn.access", 20, "", 0, '%s - "%s %s HTTP/%s" %d', ("1.2.3.4", "GET", "/?token=SU-secret&x=1", "1.1", 200), None)
    A._NoTokenAccessLog().filter(r)
    m = r.getMessage(); assert "SU-secret" not in m and "token=[redacted]" in m and "x=1" in m
    r = logging.LogRecord("uvicorn.access", 20, "", 0, '%s', ("x",), None); assert A._NoTokenAccessLog().filter(r)   # odd records pass through


def test_blocked_address_gets_an_honest_answer(monkeypatch):
    from operator_ai import action_safety
    monkeypatch.setattr(action_safety, "never_contact", lambda e: e == "blocked@example.invalid")
    assert B._blocked("blocked@example.invalid") and not B._blocked("ok@example.invalid")
    assert "can't be used" in B.BLOCKED_MSG and "sent" not in B.BLOCKED_MSG


def test_cap_message_is_honest_and_keeps_the_link():
    assert "sent" not in B.CAP_MSG.split(".")[0] or "newest email" in B.CAP_MSG
    import inspect
    src = inspect.getsource(B._issue_pending)
    assert "token_hash=NULL" not in src   # the cap no longer revokes the newest emailed link


def test_member_cannot_probe_and_inventory_is_plain(monkeypatch):
    from operator_ai import api_oauth as AO, exec_hub as hub, connections
    monkeypatch.setattr(hub, "_is_member", lambda: True)
    class Rq: headers = {}
    with pytest.raises(HTTPException) as e: AO.probe(Rq(), {"username": "m", "role": "owner"})
    assert e.value.status_code == 403
    # CRM is available to workspace owners. TikTok is still hidden pending provider review.
    def inventory():
        return [{"id": cid, "launch_reason": "Missing env: OPERATOR_SECRET", "state_reason": "x",
                 "missing_env": ["OPERATOR_SECRET"]} for cid in ("crm", "tiktok_ads", "stripe")]
    monkeypatch.setattr(connections, "inventory", inventory)
    from operator_ai import connector_states as _CS
    monkeypatch.setattr(_CS, "member_view", lambda cid, v=None, connected=None: {"status": "available", "label": "Not connected", "text": ""})
    monkeypatch.setattr(connections, "notices", lambda unread_only=True: [])
    j = AO.inventory({"username": "m", "role": "owner"})
    assert [r["id"] for r in j["integrations"]] == ["crm", "stripe"]
    for row in j["integrations"]:
        assert row["missing_env"] == [] and "OPERATOR_" not in row["launch_reason"] and row["member_status"] in ("connected", "available")
