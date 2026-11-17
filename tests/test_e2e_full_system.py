"""P4: scripts/e2e_full_system.py itself. Fast and offline: the area map covers all 11 areas with real test files, the report marks
FAIL / NOT RUN honestly and exits non-zero on a FAIL, and the live checks are read-only (GET only, no account) -- driven here against a
fake server, never the network. The full run is `python scripts/e2e_full_system.py --offline --live` (minutes, see the report)."""
import importlib.util, sys
from pathlib import Path
import httpx, pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("e2e_full_system", ROOT / "scripts" / "e2e_full_system.py")
E = importlib.util.module_from_spec(spec); spec.loader.exec_module(E)


def test_all_eleven_areas_and_every_listed_test_file_exists():
    assert sorted(E.AREAS) == list(range(1, 12))
    for n, (name, files) in E.AREAS.items():
        assert name
        if n != 11: assert files, f"area {n} has no acceptance tests"
        for f in files: assert (ROOT / "tests" / f"{f}.py").exists(), f


def test_report_counts_and_exit_code(tmp_path, monkeypatch):
    monkeypatch.setattr(E, "run_test_file", lambda name, timeout=600: (name, name != "test_owner_command", "1 passed"))
    out = tmp_path / "r.md"
    assert E.main(["--offline", "--areas", "8", "--report", str(out)]) == 1
    t = out.read_text(encoding="utf-8")
    assert "| 8 Owner command centre | offline | tests/test_owner_command.py | FAIL |" in t and "1 PASS, 1 FAIL" in t
    monkeypatch.setattr(E, "run_test_file", lambda name, timeout=600: (name, True, "ok"))
    assert E.main(["--offline", "--areas", "8", "--report", str(out)]) == 0


def _fake_live(gate_me_user=None, header=True):
    seen = []
    js = 'x="Continue with Google";y="/api/auth/google/start?intent=signup"'
    def h(req):
        seen.append(req.method)
        p = req.url.path
        hdr = {"strict-transport-security": "x", "x-content-type-options": "nosniff", "content-security-policy": "x", "referrer-policy": "x"} if header else {}
        if p == "/health": return httpx.Response(200, json={"ok": True, "sha": "abc"})
        if p == "/": return httpx.Response(200, text='<html><script src="/a.js"></script></html>', headers=hdr)
        if p == "/a.js": return httpx.Response(200, text=js)
        if p == "/api/signup/mail": return httpx.Response(200, json={"ready": True, "google": True})
        if p == "/api/auth/google/start":
            return httpx.Response(302, headers={"location": "https://accounts.google.com/o/oauth2/v2/auth?redirect_uri=https%3A%2F%2Fmbangai.com%2Fapi%2Fauth%2Fgoogle%2Fcallback"})
        if p == "/api/me": return httpx.Response(200, json={"user": gate_me_user, "features": []})
        return httpx.Response(401, json={"detail": "sign in"})
    return h, seen


@pytest.mark.parametrize("me_user,headers,fails", [(None, True, 0), ({"username": "x"}, True, 1), (None, False, 1)])
def test_live_checks_are_read_only_and_judge_gates_and_headers(monkeypatch, me_user, headers, fails):
    handler, seen = _fake_live(me_user, headers)
    real = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(handler), **kw))
    rep = E.Report(); E.live_checks(rep, base="https://fake.test")
    assert set(seen) == {"GET"}
    assert len(rep.failed()) == fails, rep.failed()
    assert sum(r[3] == "NOT RUN" for r in rep.rows) == len(E.NEEDS_MEMBER) + 1   # signed-in journeys + live load, never PASS
