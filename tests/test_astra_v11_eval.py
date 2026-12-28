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
    with pytest.raises(ev.Check):
        ev.check_progress(ev.EXTENDED_CASES[0], [{"t": "status", "text": label}])


def test_fixtures():
    assert len(ev.EXTENDED_CASES) == 12
    for name, sig in [("image-ad-3-improvements", b"\x89PNG"), ("pdf-grounded-goal", b"%PDF")]:
        assert ev.attachment(ev.Case(name, ""))[2].startswith(sig)


def test_cli_tears_down_on_preflight_failure(monkeypatch):
    import requests
    from tests._ui_server import Server
    server = Server()
    try:
        import subprocess
        import sys
        # Model the platform owner on the isolated primary database, not the pitch demo owner.
        seed = """
import secrets
from operator_ai import auth, db
name = 'demo-owner@example.invalid'
auth.create_user(name, 'owner', 'DEMO Owner', secrets.token_urlsafe(24), demo=False)
print(auth._session(db.q('SELECT * FROM users WHERE username=?', (name,), one=True)))
"""
        owner_session = subprocess.check_output([sys.executable, "-c", seed], env=server.env, text=True)
        monkeypatch.setenv("MBANG_OWNER_SESSION", owner_session.strip())
        with requests.Session() as demo, requests.Session() as owner:
            rows = ev.provisioned(ev.Run(server.base, demo), ev.Run(server.base, owner))
        assert [(r["scenario"], r["failure"]) for r in rows] == [
            ("owner authentication", ""), ("provision", ""),
            ("preflight", "real model unavailable"), ("teardown", "")]
    finally:
        server.close()


def test_provisioned_cases_offline(monkeypatch):
    from types import SimpleNamespace
    from tests.audit596_kit import model_off
    model_off(monkeypatch)
    owner = client()
    try:
        data = owner.post(PATH).json()
        with TestClient(app) as demo:
            demo.cookies.update(owner.cookies)
            assert demo.post(ev.API + "/eval/session", json=data).status_code == 200

            def send(method, url, **kwargs):
                kwargs.pop("allow_redirects")
                kwargs.pop("timeout")
                return demo.request(method, url, follow_redirects=False, **kwargs)
            runner = ev.Run("http://localhost", SimpleNamespace(request=send, cookies=demo.cookies))
            runner.mini = data["mini"]
            for case in ev.CASES + ev.EXTENDED_CASES:
                if case.name in {"voice", "opt-out", "multi-goal-memory", "hallucination-trap-call-notes", "scaling-plan-price-parse"}:
                    runner.scenario(case)
            assert not runner.memory()
    finally:
        owner.delete(PATH + "/" + data["username"])
        owner.__exit__(None, None, None)
