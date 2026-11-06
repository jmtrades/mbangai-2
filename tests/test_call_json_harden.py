"""Call JSON hardening — corrupt parties/result must not 500."""
import os, tempfile
from pathlib import Path
import pytest

@pytest.fixture(scope="module")
def client():
    tmp = tempfile.mkdtemp(prefix="callharden_")
    os.environ["OPERATOR_DATA_DIR"] = tmp
    os.environ["OPERATOR_DEMO_DB"] = str(Path(tmp)/"demo.db")
    os.environ["OPERATOR_LLM_STUB"] = "1"
    os.environ["OPERATOR_AGENT_SCHEDULES"] = "0"
    os.environ.pop("OPERATOR_DISABLE_LLM", None)
    from fastapi.testclient import TestClient
    from operator_ai import db, auth, call_review
    from operator_ai.app import app
    c = TestClient(app); c.__enter__()
    with db.use(db.DB):
        auth.create_user("owner-ch", "owner", "Owner", pw="owner-ch-password-99", demo=False)
    r = c.post("/api/auth/login", json={"username": "owner-ch", "password": "owner-ch-password-99"})
    assert r.status_code == 200, r.text
    yield c
    c.__exit__(None, None, None)

def test_consent_corrupt_parties_404(client):
    from operator_ai import db, call_review
    cid = call_review.record_consent(
        "t",
        [{"name":"A","role":"rep","consented":True,"method":"written","at":"2026-01-01T12:00:00"},
         {"name":"B","role":"prospect","consented":True,"method":"written","at":"2026-01-01T12:00:00"}],
        "owner-ch")
    db.x("UPDATE call_consents SET parties=? WHERE id=?", ("NOT_JSON", cid))
    assert call_review.consent(cid) is None
    r = client.get(f"/api/calls/consent/{cid}")
    assert r.status_code == 404, r.text

def test_call_get_corrupt_result_200(client):
    from operator_ai import db, call_review
    cid = call_review.record_consent(
        "t2",
        [{"name":"A","role":"rep","consented":True,"method":"written","at":"2026-01-01T12:00:00"},
         {"name":"B","role":"prospect","consented":True,"method":"written","at":"2026-01-01T12:00:00"}],
        "owner-ch")
    db.x("INSERT INTO calls(call_ref,rep,source,overall,leak,created,consent_id,result,reviewed_by) VALUES(?,?,?,?,?,?,?,?,?)",
         ("ref","owner-ch","x",1.0,"",1.0,cid,"NOT_JSON_RESULT","owner-ch"))
    row = db.q("SELECT id FROM calls ORDER BY id DESC LIMIT 1", one=True)
    r = client.get(f"/api/calls/{row['id']}")
    assert r.status_code == 200, r.text
    assert isinstance(r.json().get("result"), dict)
