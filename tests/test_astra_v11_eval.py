import secrets
import pytest
from fastapi.testclient import TestClient
from operator_ai import auth, db, uploads
from operator_ai.app import app
from scripts import live_model_eval as ev
from tests.audit596_kit import client

PATH = ev.API + "/eval/provision"


def test_provision():
    c = client()
    try:
        created = c.post(PATH)
        assert created.status_code == 200
        data = created.json()
        name = data["username"]
        assert ev.NAME.fullmatch(name)
        assert not auth.check(name, data["password"])
        with TestClient(app) as demo:
            demo.cookies.update(c.cookies)
            assert demo.post(ev.API + "/eval/session", json=data).status_code == 200
            assert c.post(ev.API + "/eval/session", json=data).status_code == 403
            assert demo.get("/api/me").json()["user"]["username"] == name
            assert demo.get(ev.API + "/eval/status", params={"mini": data["mini"]}).json()["own_preview"]
            ask = "/api/mini/" + data["mini"] + "/ask"
            assert c.post(ask, json={"question": "DEMO gardens"}).status_code == 404
            assert demo.post(ask, json={"question": "DEMO gardens"}).status_code == 200
            assert demo.post(PATH).status_code == 403
            assert demo.delete(PATH + "/" + name).status_code == 403
            assert demo.post(ev.API + "/threads", json={}).status_code == 200
            assert demo.post(ev.API + "/memory", json={"fact": "DEMO writes short headlines"}).status_code == 200
            (uploads._dir(name) / "DEMO.csv").write_text("DEMO")
            assert c.delete(PATH + "/" + name).status_code == 200
            assert not demo.get("/api/me").json().get("user")
        for table, col in [("threads","username"), ("users","username"), ("member_memory","username"), ("minis","by")]:
            assert not db.q(f"SELECT 1 FROM {table} WHERE {col}=?", (name,))
        assert not (uploads._dir(name) / "DEMO.csv").exists()
        other = "demo-eval-" + secrets.token_hex(5) + "@example.invalid"
        auth.create_user(other, "student", "DEMO", secrets.token_urlsafe(18))
        assert c.delete(PATH + "/" + other).status_code == 404
        assert db.q("SELECT 1 FROM users WHERE username=?", (other,))
    finally:
        c.__exit__(None, None, None)


@pytest.mark.parametrize("label", ["Writing the answer from the", "Checking the programme’s takeaways", "No sources cited"])
def test_progress(label):
    with pytest.raises(ev.Check):
        ev.check_progress(ev.EXTENDED_CASES[0], [{"sub": [{"label": label}]}])


def test_fixtures():
    assert len(ev.EXTENDED_CASES) == 12
    for name, sig in [("image-ad-3-improvements", b"\x89PNG"), ("pdf-grounded-goal", b"%PDF")]:
        assert ev.attachment(ev.Case(name, ""))[2].startswith(sig)
