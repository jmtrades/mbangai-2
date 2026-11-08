"""A check-in for a student that doesn't exist is refused before anything is written (it used to return 500 and leave an orphan row)."""
from fastapi.testclient import TestClient


def test_missing_student_is_404_and_writes_nothing():
    from operator_ai.app import app
    from operator_ai import db
    with TestClient(app, raise_server_exceptions=False) as c:
        assert c.post("/api/auth/demo", json={"role": "owner"}).status_code == 200
        with db.use(db.DEMO_DB):
            before = db.q("SELECT COUNT(*) n FROM checkins", one=True)["n"]; sid = db.q("SELECT MIN(id) m FROM students", one=True)["m"]
        r = c.post("/api/checkin", json={"student_id": 99999999, "outreach": 1})
        assert r.status_code == 404 and "No student" in r.text
        with db.use(db.DEMO_DB): assert db.q("SELECT COUNT(*) n FROM checkins", one=True)["n"] == before
        r = c.post("/api/checkin", json={"student_id": sid, "outreach": 1})   # a real student still works
        assert r.status_code == 200 and r.json()["ok"] is True
        with db.use(db.DEMO_DB): assert db.q("SELECT COUNT(*) n FROM checkins", one=True)["n"] == before + 1
