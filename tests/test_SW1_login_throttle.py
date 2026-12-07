"""SW-1 / LT-62: the sign-in brute-force throttle must fire on live (Render, Cloudflare edge).

Live evidence (24-25 Nov 2026): 10 and 14 wrong passwords for one username from one IP all returned 401, never 429.
Two causes are covered here:
- client_ip on Render: when the edge does not pass CF-Connecting-IP, the hop rule used the LAST X-Forwarded-For entry, which is the
  edge hop Render saw (it rotates per request), so every attempt landed in a new (IP, username) bucket. Render's own True-Client-IP
  header (set by the edge for every request) must be used before the hop rule.
- a failed write to login_fails.db fell back silently to per-worker memory (3 workers = 3x the tries); it must be reported.
All local: temp data dir, no network."""
import itertools
from types import SimpleNamespace
from fastapi.testclient import TestClient
from operator_ai import auth, buyer
from tests.test_api_exec import app  # noqa: F401


def _req(h, client=("10.204.1.7", 443)):
    return SimpleNamespace(headers={k.lower(): v for k, v in h.items()}, client=SimpleNamespace(host=client[0], port=client[1]))


_edge = itertools.count(1)


def _render_headers(visitor="198.51.100.77"):
    """What Render hands the app: the visitor in True-Client-IP and leftmost in X-Forwarded-For, a different edge hop each time."""
    n = next(_edge)
    return {"true-client-ip": visitor, "x-forwarded-for": f"{visitor}, 172.71.{n % 250}.{n % 200 + 1}"}


def test_client_ip_is_stable_for_one_visitor_behind_render(monkeypatch):
    monkeypatch.setenv("RENDER", "true")
    monkeypatch.delenv("OPERATOR_CLIENT_IP_HEADER", raising=False); monkeypatch.delenv("OPERATOR_TRUSTED_PROXY_HOPS", raising=False)
    got = {buyer.client_ip(_req(_render_headers())) for _ in range(12)}
    assert got == {"198.51.100.77"}


def test_cloudflare_header_still_wins_when_present(monkeypatch):
    monkeypatch.setenv("RENDER", "true")
    monkeypatch.delenv("OPERATOR_CLIENT_IP_HEADER", raising=False)
    h = dict(_render_headers("203.0.113.9"), **{"cf-connecting-ip": "203.0.113.9"})
    assert buyer.client_ip(_req(h)) == "203.0.113.9"


def test_off_render_true_client_ip_is_never_trusted(monkeypatch):
    monkeypatch.delenv("RENDER", raising=False); monkeypatch.delenv("OPERATOR_CLIENT_IP_HEADER", raising=False)
    assert buyer.client_ip(_req({"true-client-ip": "1.2.3.4"}, ("203.0.113.5", 1))) == "203.0.113.5"


def test_ninth_wrong_password_is_429_with_retry_after_and_success_clears(app, monkeypatch):  # noqa: F811
    monkeypatch.setenv("RENDER", "true")
    monkeypatch.delenv("OPERATOR_CLIENT_IP_HEADER", raising=False); monkeypatch.delenv("OPERATOR_TRUSTED_PROXY_HOPS", raising=False)
    auth._FAILS.clear(); buyer._RL.clear()
    c = TestClient(app)
    name = "qa-test-sw1-nobody"
    codes = [c.post("/api/auth/login", json={"username": name, "password": "wrong-pass-1"}, headers=_render_headers()).status_code
             for _ in range(8)]
    assert codes == [401] * 8
    r = c.post("/api/auth/login", json={"username": name, "password": "wrong-pass-1"}, headers=_render_headers())
    assert r.status_code == 429 and int(r.headers.get("retry-after", "0")) > 0
    # t985u (replaces the v4 B2 account-wide lock at 8): the lock is on the address + account pair. Another visitor trying the same
    # name is not refused outright, but gets FAIL_SOFT_PAIR tries, not 8, while the account is under pressure; a different name is untouched
    codes = [c.post("/api/auth/login", json={"username": name, "password": "wrong-pass-1"}, headers=_render_headers("192.0.2.200")).status_code for _ in range(3)]
    assert codes == [401] * auth.FAIL_SOFT_PAIR + [429], codes
    other = c.post("/api/auth/login", json={"username": "qa-test-sw1-other", "password": "wrong-pass-1"}, headers=_render_headers("192.0.2.200"))
    assert other.status_code == 401
    # a successful sign-in clears this visitor's count
    auth.clear_failures("198.51.100.77", name)
    assert auth.throttled("198.51.100.77", name) == 0
    auth._FAILS.clear()


def test_fails_db_write_error_is_reported_not_swallowed(monkeypatch):
    from operator_ai import ops_alerts
    got = []
    monkeypatch.setattr(ops_alerts, "report", lambda where, exc=None, note="": got.append(where) or True)
    def boom(): raise OSError("disk full")
    monkeypatch.setattr(auth, "_fdb", boom)
    auth.note_failure("192.0.2.1", "qa-test-sw1-x")
    assert any("login_fails" in w for w in got)
    # and the lock still counts in memory, so sign-in stays fail-safe
    for _ in range(8): auth.note_failure("192.0.2.1", "qa-test-sw1-x")
    assert auth.throttled("192.0.2.1", "qa-test-sw1-x") > 0
    auth._MEM.clear()


def test_B2_username_lock_at_ninth_try_from_two_clients(app, monkeypatch):  # noqa: F811
    """v4 B2 (26afd53e live: 17 x 401, then 429 on the 18th from another client): 8 wrong passwords for ONE username lock it at the
    9th try, whatever IP each try came from (two different clients alternating here, and one with no edge header at all)."""
    monkeypatch.setenv("RENDER", "true")
    monkeypatch.delenv("OPERATOR_CLIENT_IP_HEADER", raising=False); monkeypatch.delenv("OPERATOR_TRUSTED_PROXY_HOPS", raising=False)
    monkeypatch.delenv("OPERATOR_LOGIN_FAILS_PER_USER", raising=False)
    auth._FAILS.clear(); buyer._RL.clear()
    c = TestClient(app)
    name = "qa-test-b2-nobody"
    n = itertools.count(1)
    def hdrs():   # client A has True-Client-IP; client B has only a rotating edge hop in X-Forwarded-For (no edge header)
        i = next(n)
        return _render_headers("198.51.100.31") if i % 2 else {"x-forwarded-for": f"203.0.113.{i}, 172.70.{i}.9"}
    codes = [c.post("/api/auth/login", json={"username": name, "password": "wrong-pass-1"}, headers=hdrs()).status_code for _ in range(8)]
    assert codes == [401] * 8, codes
    r = c.post("/api/auth/login", json={"username": name, "password": "wrong-pass-1"}, headers=hdrs())
    assert r.status_code == 429 and int(r.headers.get("retry-after", "0")) > 0, r.status_code
    assert "device" not in r.json().get("detail", "").lower()   # the lock is on the account, so the message doesn't blame a device
    auth._FAILS.clear()
