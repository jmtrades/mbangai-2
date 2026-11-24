"""CORRECTIONS 3a6585c7 C-15 / 1181be36 C-15 (E-10 remainder): internal labels still reached member JSON on live:
GET /api/outreach had the key "mock_delivered" and text "counts practice delivered_mock as practice sends"; GET /api/crm/ghl had
"mode": "mock". Member payloads say practice mode, in keys AND values (test_L07 only looked at values).
CONTROLLED: TestClient, no network, no AI."""
import json
import re

import pytest
from fastapi.testclient import TestClient

PW = "c15-test-password-1"
MOCK = re.compile(r"mock", re.I)


@pytest.fixture(scope="module")
def member():
    from operator_ai import buyer
    from operator_ai.app import app
    boot = TestClient(app); boot.__enter__()
    buyer._RL.clear(); code = buyer.new_invite("c15", 7, "test")
    c = TestClient(app, raise_server_exceptions=False); c.__enter__()
    r = c.post("/api/signup", json={"invite": code, "business": "QA TEST C15 Gym", "display": "QA TEST", "username": "qa-c15",
                                    "password": PW, "accept_terms": True})
    assert r.status_code == 200, r.text
    return c


def _keys(o, out):
    if isinstance(o, dict):
        for k, v in o.items(): out.append(str(k)); _keys(v, out)
    elif isinstance(o, list):
        for v in o: _keys(v, out)
    return out


@pytest.mark.parametrize("path", ["/api/outreach", "/api/crm/ghl", "/api/channels", "/api/inbox"])
def test_C15_member_json_has_no_mock_label(member, path):
    r = member.get(path)
    if r.status_code != 200 or "json" not in r.headers.get("content-type", ""): return
    body = r.json()
    bad_keys = [k for k in _keys(body, []) if MOCK.search(k)]
    assert not bad_keys, (path, bad_keys)
    assert not MOCK.search(json.dumps(body)), (path, json.dumps(body)[:600])


def test_C15_backstop_renames_keys_and_values():
    from operator_ai import member_surface as ms
    out = ms.clean({"mock_delivered": 3, "practice_mock_delivered": 2, "mode": "mock", "items": [{"status": "delivered_mock"}],
                    "note": "counts practice delivered_mock as practice sends"})
    s = json.dumps(out)
    assert not MOCK.search(s), s
    assert out["mode"] == "practice" and out["items"][0]["status"] == "delivered_practice"
    assert out["practice_delivered"] in (3, 2)
