"""Stress test 12 Nov 2026: /readyz answered 503 "data directory is not writable" on 5 of 30 requests at concurrency 10 (disk free).
Cause: every call in one process wrote and deleted the SAME probe file, so one request's delete broke another's write.
Each call now uses its own file. Offline; temp data dir from conftest."""
from concurrent.futures import ThreadPoolExecutor


def test_writable_probe_never_races():
    from operator_ai import readiness
    with ThreadPoolExecutor(max_workers=20) as ex:
        res = list(ex.map(lambda _: readiness.configuration()["data_dir_writable"], range(200)))
    assert all(res), f"{res.count(False)} of {len(res)} probes reported the data dir unwritable"


def test_readyz_and_health_under_concurrency():
    from fastapi.testclient import TestClient
    from operator_ai.app import app
    c = TestClient(app)
    def hit(i):
        r = c.get("/readyz" if i % 2 else "/health")
        body = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
        return r.status_code, " ".join(body.get("reasons") or [])
    with ThreadPoolExecutor(max_workers=10) as ex:
        res = list(ex.map(hit, range(40)))
    assert not [r for r in res if "not writable" in r[1]], res
    assert all(code == 200 for code, _ in res if code != 503), res


def test_login_is_rate_limited_per_ip_and_render_client_ip(monkeypatch):
    """Stress test 12 Nov 2026: 25 rapid wrong-password POSTs were all 401, no 429. And on Render every visitor looked like Render's proxy."""
    from fastapi.testclient import TestClient
    from operator_ai.app import app
    from operator_ai import auth
    auth._FAILS.clear()
    monkeypatch.setenv("RENDER", "true")
    c = TestClient(app); c.__enter__(); codes = []
    for i in range(25):
        codes.append(c.post("/api/auth/login", json={"username": f"nobody{i}@example.invalid", "password": "wrong-password-x"},
                            headers={"x-forwarded-for": "198.51.100.7"}).status_code)
    assert 429 in codes and codes.index(429) <= auth.FAIL_LIMIT_IP, codes
    other = c.post("/api/auth/login", json={"username": "someone@example.invalid", "password": "wrong-password-x"}, headers={"x-forwarded-for": "203.0.113.9"})
    assert other.status_code == 401        # a different visitor is not locked out by the first one
    auth._FAILS.clear()
