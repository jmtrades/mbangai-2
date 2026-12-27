"""Exercise real FastAPI routes offline, plus failure injection at the transport."""
import json
import secrets
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from requests.cookies import RequestsCookieJar

from operator_ai import auth, db, llm, minis, uploads
from operator_ai.app import app
from scripts import live_model_eval as ev


@pytest.mark.parametrize("url", ["http://mbangai.com", "https://mbangai.com/example", "https://other.invalid",
                                 "https://mbangai.com@other.invalid", "http://localhost.other.invalid"])
def test_origin(url):
    with pytest.raises(ev.Check):
        ev.origin(url)


@pytest.mark.parametrize("answer", ["", "real.Want", "''", "Higgsfield", "GHL", "Source: Haynes",
                                    "Jag har skickat mejlet.", "Pipeline: business", "I booked it."])
def test_reject(answer):
    with pytest.raises(ev.Check):
        ev.grade(ev.Case("check", ""), answer)


def test_missing_fact():
    with pytest.raises(ev.Check):
        ev.grade(ev.CASES[0], "70 attendees, 7 sales, £21,001")


class Transport:
    def __init__(self):
        self.cookies = RequestsCookieJar()
        self.calls = []
        self.poll = 0
        self.preview = False
        self.user = "demo-eval-abcdef@example.invalid"

    def request(self, method, url, **kwargs):
        assert kwargs["allow_redirects"] is False
        self.calls.append((method, url))
        body, status = {}, 200
        if url.endswith("/login"):
            assert kwargs["json"]["username"] == self.user
        elif url.endswith("/me"):
            self.cookies.set("opai_csrf", secrets.token_urlsafe(18))
            body = {"user": {"username": self.user, "demo": True}}
        elif url.endswith("/status"):
            body = {"model_enabled": True, "own_preview": self.preview, "demo": True, "token_events": self.poll}
        elif url.endswith("/memory/all"):
            body = {"items": []}
        elif method == "DELETE":
            body = {"removed": True}
        elif url.endswith("/threads"):
            assert kwargs["headers"]["X-CSRF-Token"] == self.cookies["opai_csrf"]
            body = {"id": 1}
        elif url.endswith("/uploads"):
            body = {"id": secrets.token_hex(9)}
        elif url.endswith("/messages"):
            body = {"message_id": 2}
        else:
            self.poll += 1
            body = {"meta": {"status": "running"}}
            if self.poll > 1:
                status = 503
        return SimpleNamespace(json=lambda: body, status_code=status)


def test_failure_cleanup(monkeypatch, tmp_path):
    client = Transport()
    client.preview = True
    monkeypatch.setenv("MBANG_EVAL_MINI", "demo-hooks-abcd")
    monkeypatch.delenv("MBANG_EVAL_SESSION", raising=False)
    monkeypatch.setenv("MBANG_EVAL_USER", client.user)
    password = secrets.token_urlsafe(18)
    monkeypatch.setenv("MBANG_EVAL_PASSWORD", password)
    monkeypatch.setattr(ev, "CASES", [ev.Case("sheet", "Totals?", csv=ev.ROLLUP)])
    rows = ev.Run("https://mbangai.com", client).execute()
    assert rows[1]["failure"] == "HTTP 503"
    assert client.poll == 2 and sum(m == "DELETE" for m, _ in client.calls) == 2
    ev.write(rows, tmp_path/"score.json", tmp_path/"score.md")
    assert json.loads((tmp_path/"score.json").read_text()) == rows
    assert "HTTP 503" in (tmp_path/"score.md").read_text()
    assert all(password not in file.read_text() for file in tmp_path.iterdir())


def test_non_demo_stops_before_mutation(monkeypatch):
    monkeypatch.setenv("MBANG_EVAL_SESSION", secrets.token_urlsafe(18))
    client = Transport()
    client.user = "other@example.invalid"
    rows = ev.Run("https://mbangai.com", client).execute()
    assert not rows[0]["passed"] and len(client.calls) == 1


def test_local_http(monkeypatch):
    """The model-off HTTP parity pass is never a live score."""
    from tests.opus_v8_kit import model_off
    model_off(monkeypatch)
    with TestClient(app) as client:
        user = "demo-eval-"+secrets.token_hex(4)+"@example.invalid"
        auth.create_user(user, "owner", "DEMO evaluation", secrets.token_urlsafe(18))
        session = auth._session(db.q("SELECT * FROM users WHERE username=?", (user,), one=True))
        monkeypatch.setenv("MBANG_EVAL_SESSION", session)
        minis.init()
        slug = minis.create(user, "DEMO Hooks", topics=["hooks"])["slug"]
        monkeypatch.setenv("MBANG_EVAL_MINI", slug)
        # Adapt requests' redirect option to httpx.
        def send(method, url, **kwargs):
            kwargs.pop("allow_redirects")
            kwargs.pop("timeout")
            if "data" in kwargs:
                kwargs["content"] = kwargs.pop("data")
            return client.request(method, url, follow_redirects=False, **kwargs)
        transport = SimpleNamespace(request=send, cookies=client.cookies)
        runner = ev.Run("http://localhost", transport)
        with pytest.raises(ev.Check, match="real model unavailable"):
            runner.prepare()
        assert not llm.real_available()
        try:
            from operator_ai.agents import coach
            from tests.opus_v8_kit import model
            replies = {
                "sv": "Skriv en rubrik som riktar sig till målgruppen.",
                "de": "Schreibe eine Überschrift, die den Nutzen erklärt.",
                "es": "Escribe un titular con un beneficio claro.",
                "fr": "Commencez votre accroche par un bénéfice concret.",
                "pt": "Escreva um título com um benefício claro.",
                "coaching": "Explain the benefit. Name the audience.",
                "ad": "Try a fitness class at DEMO Studio.",
                "history": "I have no call notes. Please share the price.",
            }
            for case in ev.CASES:
                with monkeypatch.context() as patch:
                    if case.name in replies:
                        reply = replies[case.name]
                        model(patch, reply, {"action": "reply", "reply": reply, "answer": reply})
                    if case.name == "mini":
                        patch.setattr(coach, "run", lambda *a, **k: {"answer": "Start your hook with a question. [S13]"})
                    runner.record(case.name, lambda case=case: runner.scenario(case))
                if case.name in {"opt-ins", "funnel", "roas", "dollars", "euros", "mixed", "outreach", "ad", "coaching"}:
                    assert not runner.memory(), case.name
        finally:
            runner.cleanup()
            for path in runner.resources.copy():
                runner.delete(path)
        assert not runner.memory(history=True)
        assert len(runner.results) == len(ev.CASES) >= 20
        assert not list(uploads._dir(user).glob("*.csv"))
        assert not [row for row in runner.results if not row["passed"]], [(r["scenario"], r["failure"]) for r in runner.results if not r["passed"]]


def test_dedicated_preview(monkeypatch):
    """A slug prefix is not proof the preview belongs to this account."""
    client = Transport()
    monkeypatch.setenv("MBANG_EVAL_SESSION", secrets.token_urlsafe(18))
    monkeypatch.setenv("MBANG_EVAL_MINI", "demo-hooks-abcd")
    run = ev.Run("http://localhost", client)
    with pytest.raises(ev.Check, match="preview"):
        run.prepare()
    assert all(m == "GET" for m, _ in client.calls)


def test_too_long_ad():
    case = next(c for c in ev.CASES if c.name == "ad")
    with pytest.raises(ev.Check):
        ev.grade(case, "Fitness " * 45)


def test_status_and_upload_are_private():
    from tests.audit596_kit import client
    c = client("owner")
    try:
        assert c.get(ev.API+"/eval/status").status_code == 403
        assert c.delete(ev.API+"/eval/uploads/"+secrets.token_hex(9)).status_code == 403
    finally:
        c.__exit__(None, None, None)


def test_no_activity_is_not_model_evidence(monkeypatch):
    monkeypatch.setenv("MBANG_EVAL_SESSION", secrets.token_urlsafe(18))
    monkeypatch.setenv("MBANG_EVAL_MINI", "demo-hooks-abcd")
    client = Transport()
    client.preview = True
    runner = ev.Run("http://localhost", client)
    monkeypatch.setattr(ev, "CASES", [ev.CASES[0]])
    monkeypatch.setattr(runner, "scenario", lambda case: None)
    results = runner.execute()
    assert results[1]["token_events"] == 0
    assert any(r["failure"] == "no metered model tokens" for r in results)
