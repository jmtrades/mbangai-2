"""FINAL D: scripts/e2e_full_system.py --live-member runs the signed-in journeys ONLY in the TEST workspace, reads the login from env and
never prints it, and does nothing (no network) without a login. Offline: a fake HTTP client stands in for production."""
import importlib.util, json, pathlib
ROOT = pathlib.Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("e2e", ROOT / "scripts" / "e2e_full_system.py"); e2e = importlib.util.module_from_spec(spec); spec.loader.exec_module(e2e)

class Resp:
    def __init__(self, code=200, data=None): self.status_code = code; self._d = data if data is not None else {}; self.text = json.dumps(self._d)
    def json(self): return self._d

class Fake:
    calls = []
    def __init__(self, *a, **k): pass
    def post(self, path, json=None):
        Fake.calls.append(("POST", path, json))
        return Resp(200, {"ok": True})
    def get(self, path):
        Fake.calls.append(("GET", path))
        return Resp(200, {"user": {"username": "x"}, "tenant": {"id": Fake.tenant, "programme": True}} if path == "/api/me" else {})

def test_no_login_means_not_run_and_no_network(monkeypatch):
    monkeypatch.delenv("OPERATOR_E2E_USER", raising=False); monkeypatch.delenv("OPERATOR_E2E_PASSWORD", raising=False)
    import httpx
    monkeypatch.setattr(httpx, "Client", lambda *a, **k: (_ for _ in ()).throw(AssertionError("network used")))
    rep = e2e.Report(); e2e.live_member_checks(rep)
    assert rep.rows and all(r[3] == "NOT RUN" for r in rep.rows)

def test_stops_when_signed_into_any_other_workspace(monkeypatch, capsys):
    import httpx
    Fake.calls = []; Fake.tenant = "some-real-members-workspace"
    monkeypatch.setattr(httpx, "Client", Fake)
    monkeypatch.setenv("OPERATOR_E2E_USER", "qa@example.com"); monkeypatch.setenv("OPERATOR_E2E_PASSWORD", "pw-SECRET-123")
    rep = e2e.Report(); e2e.live_member_checks(rep)
    assert not any(c[1] in ("/api/coach", "/api/review") for c in Fake.calls)        # no journey, no AI spend, elsewhere
    assert any(r[3] == "FAIL" and "qa-livetest-2026-11-4015" in r[2] for r in rep.rows)
    assert "pw-SECRET-123" not in capsys.readouterr().out and "pw-SECRET-123" not in json.dumps(rep.rows)

def test_covers_every_area_the_prompt_lists():
    import inspect
    src = inspect.getsource(e2e.live_member_checks)
    for must in ("/api/auth/login", "/api/profile", "/api/coach", "From your programme", "/api/coach/still/", "/api/review", "/api/mbang/sites",
                 "STOP", "income", "/api/queue", "/api/mbang/exec/areas", "/api/owner/usage", "/api/credits"):
        assert must in src, must
    assert "--live-member" in inspect.getsource(e2e.main)
