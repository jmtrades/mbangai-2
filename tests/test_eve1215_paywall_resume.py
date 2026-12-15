"""15 Dec evening, item 12: "Unpaid member gets a 200 on /api/credits/resume/..".

The saved-prompt routes themselves were already behind the paywall (the route matrix in test_paywall_t909u covers them). What answered
200 was the path "/api/credits/resume/..": a browser, an HTTP library or the edge proxy folds ".." away, the request arrives as
"/api/credits", and that balance read is open to an unpaid member on purpose (it is how a purchase made on /pricing lands).

1  An unpaid member is refused (402 membership_required) on the saved-prompt routes: a real saved token, a made-up token, GET and POST.
2  The saved text never appears in any answer an unpaid member gets, whatever the path looks like.
3  A path with a "." or ".." segment, a backslash, an empty segment or a still-encoded dot / slash is never on the unpaid allow-list,
   also under an allowed prefix ("/api/auth/../threads"). Sent raw (no folding by the client) it gets 402 at the door.
4  The plain allowed paths still answer, and a paid member reads the saved prompt as before."""
import asyncio, json

import pytest
from fastapi.testclient import TestClient

from operator_ai import credits, paywall, tenancy
from tests.test_api_exec import app, owner  # noqa: F401
from tests.test_whop_billing_20261203 import SECRET, _pay, _post

SAVED = "DEMO write my webinar about zorblax-free meal plans"


@pytest.fixture
def gate(monkeypatch):
    monkeypatch.setenv("OPERATOR_PAYWALL", "1"); monkeypatch.setenv("WHOP_WEBHOOK_SECRET", SECRET)
    monkeypatch.setenv("OPERATOR_PUBLIC_EDGE", "1")
    monkeypatch.delenv("OPERATOR_BILLING_PROVIDER", raising=False); paywall.invalidate()
    yield
    paywall.invalidate()


def _save(tid):
    with tenancy.use(tenancy.get(tid)):
        return credits.save_resume("webinar", "/api/webinar/create", {"request": SAVED})


def _raw(app, path, cookies, method="GET"):  # noqa: F811
    """One request with the path exactly as written: httpx (the test client) folds dot segments before sending, a raw socket doesn't."""
    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method, "scheme": "http", "path": path,
             "raw_path": path.encode(), "query_string": b"", "root_path": "", "client": ("testclient", 50000), "server": ("testserver", 80),
             "headers": [(b"host", b"testserver"), (b"accept", b"application/json"),
                         (b"cookie", "; ".join(f"{k}={v}" for k, v in cookies.items()).encode())]}
    out = {"status": None, "body": b""}

    async def receive(): return {"type": "http.request", "body": b"", "more_body": False}

    async def send(m):
        if m["type"] == "http.response.start": out["status"] = m["status"]
        elif m["type"] == "http.response.body": out["body"] += m.get("body") or b""

    asyncio.run(app(scope, receive, send))
    return out["status"], out["body"].decode("utf-8", "replace")


def test_unpaid_member_cannot_read_or_close_a_saved_prompt(app, gate):  # noqa: F811
    c, tid = owner(app)
    tok = _save(tid)
    for m, p in (("GET", f"/api/credits/resume/{tok}"), ("POST", f"/api/credits/resume/{tok}/done"), ("GET", "/api/credits/resume/nope"),
                 ("POST", "/api/credits/resume/nope/done"), ("GET", f"/api/credits/resume/{tok}/"), ("GET", "/api/credits/resume")):
        r = c.request(m, p, json={} if m == "POST" else None, follow_redirects=False)
        assert r.status_code == 402 and r.json()["code"] == "membership_required", (m, p, r.status_code)
        assert SAVED not in r.text
    with tenancy.use(tenancy.get(tid)):
        assert credits.get_resume(tok), "the refused POST must not have closed the saved prompt"


DOTTED = ["/api/credits/resume/..", "/api/credits/resume/../", "/api/credits/resume/../resume/x", "/api/credits/./resume/x",
          "/api/auth/../threads", "/api/auth/../credits/resume/x", "/api/signup/../../api/threads", "/s/../api/threads", "/api/webhooks/..",
          "/api/credits/..", "/api/me/../threads", "/api/auth\\..\\threads", "/api/auth//threads", "/api/auth/%2e%2e/threads",
          "/api/auth/..%2fthreads", "/api/auth/%2E%2E%5Cthreads", "/./api/me", "/.."]


def test_dotted_paths_are_never_on_the_unpaid_allow_list():
    for p in DOTTED:
        for m in ("GET", "POST"):
            assert paywall.member_may(p, m) is False, (m, p)
    assert paywall.member_may(None) is False
    # the plain paths are unchanged
    for p in ("/api/me", "/api/credits", "/api/credits/", "/membership", "/api/auth/logout", "/api/auth/2fa/setup", "/s/abc", "/.well-known/security.txt",
              "/pricing", "/"[:0] + "/api/security"):
        assert paywall.member_may(p, "GET") is True, p
    assert paywall.member_may("/api/credits", "POST") is False and paywall.member_may("/", "GET") is False


def test_dotted_path_sent_raw_is_refused_at_the_door(app, gate):  # noqa: F811
    c, tid = owner(app)
    tok = _save(tid)
    for p in DOTTED + [f"/api/credits/resume/{tok}/..", f"/api/credits/resume/{tok}/../{tok}"]:
        st, body = _raw(app, p, c.cookies)
        # never an answer from a route. The saved-prompt paths get the paywall's own 402; a few other shapes are turned away even
        # earlier (the sign-up paths skip the member lookup and match no route: 404; an empty segment fails the workspace path rule: 403)
        assert st in (402, 403, 404), (p, st, body[:120])
        if "/credits" in p: assert st == 402 and json.loads(body)["code"] == "membership_required", (p, st, body[:120])
        assert SAVED not in body and "balance" not in body
    # folded by the client it is the balance read, which is open on purpose and holds no saved prompt
    r = c.get("/api/credits/resume/..")
    assert r.status_code == 200 and "balance" in r.json() and SAVED not in r.text
    st, body = _raw(app, "/api/credits", c.cookies)
    assert st == 200 and SAVED not in body


def test_paid_member_still_reads_and_closes_the_saved_prompt(app, gate):  # noqa: F811
    c, tid = owner(app)
    tok = _save(tid)
    assert c.get(f"/api/credits/resume/{tok}").status_code == 402
    ev, _mem = _pay(tid=tid)
    assert _post(TestClient(app), ev).json()["plan"] == "membership"
    r = c.get(f"/api/credits/resume/{tok}")
    assert r.status_code == 200 and SAVED in r.text
    assert c.post(f"/api/credits/resume/{tok}/done").json()["ok"]
    other, _ = owner(app)   # another workspace never sees it, paid or not
    assert other.get(f"/api/credits/resume/{tok}").status_code == 402
