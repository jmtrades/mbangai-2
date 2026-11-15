"""F-140 (CLAUDE_LAUNCH_FINAL): the licensed course library is never served to anyone signed out or to member workspaces.
/api/source: logged out 401, member workspace 403, owner-workspace staff at most 60 lines. And a CI guard: every route must have a
sign-in dependency or be on the reviewed list below, so a new unauthenticated route fails this test until someone looks at it.
CONTROLLED: a temporary corpus file, the test client, no network."""
import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from operator_ai import corpus
from operator_ai import app as A
from tests.test_v2 import client
from tests.test_api_exec import app as exec_app, owner  # noqa: F401


@pytest.fixture
def doc(tmp_path, monkeypatch):
    f = tmp_path / "ad_scaling.txt"
    f.write_text("\n".join(f"line {i}" for i in range(1, 501)), encoding="utf-8")
    client("coach")
    d = {"doc_id": "sop:ad_scaling", "title": "Ad scaling", "path": str(f), "kind": "sop", "quality": "ok"}
    monkeypatch.setattr(corpus, "list_documents", lambda *a, **k: [d])
    return d


def test_source_logged_out_is_401(doc):
    r = TestClient(A.app).get("/api/source", params={"doc": "sop:ad_scaling", "start": 1, "end": 100000})
    assert r.status_code == 401 and "line 1" not in r.text


def test_source_member_workspace_is_403(doc, exec_app):
    c, _ = owner(exec_app)
    r = c.get("/api/source", params={"doc": "sop:ad_scaling", "start": 1, "end": 100000})
    assert r.status_code == 403 and "line 1" not in r.text
    assert not A.client_path_ok("/api/source")


def test_source_student_role_is_403(doc):
    assert client("student").get("/api/source", params={"doc": "sop:ad_scaling"}).status_code == 403


@pytest.mark.parametrize("start,end", [(1, 100000), (200, 0), (450, 900), (-5, 3)])
def test_source_owner_gets_at_most_60_lines(doc, start, end):
    r = client("owner").get("/api/source", params={"doc": "sop:ad_scaling", "start": start, "end": end})
    assert r.status_code == 200
    j = r.json(); assert 1 <= len(j["lines"]) <= A.SOURCE_MAX_LINES and j["to"] - j["from"] + 1 == len(j["lines"])


# Routes with no sign-in dependency, reviewed for F-140 (14-15 Nov 2026). Most check the session inside the handler, verify a
# webhook signature, or are public pages. Adding a route that needs no sign-in means adding it here on purpose.
def _auth_dep(route):
    stack = list(route.dependant.dependencies)
    while stack:
        d = stack.pop()
        q = getattr(d.call, "__qualname__", "") or ""
        if q.startswith("require.") or "current" in q or "owner" in q.lower(): return True
        stack.extend(d.dependencies)
    return False


def _all_routes():
    """Every API route, including those inside included routers (FastAPI 0.14x keeps them as _IncludedRouter entries)."""
    out = []
    for r in A.app.routes:
        if isinstance(r, APIRoute): out.append(r)
        elif hasattr(r, "effective_route_contexts"):
            ctx = r.effective_route_contexts
            out.extend(c for c in (ctx() if callable(ctx) else ctx) if getattr(c, "dependant", None) is not None and getattr(c, "methods", None))
    return out


def _no_dep_routes():
    TestClient(A.app).__enter__()   # routers mounted at start-up are included
    rs = _all_routes(); assert len(rs) > 500   # the walk really reached the included routers
    return sorted({f"{m} {r.path}" for r in rs if not _auth_dep(r) for m in r.methods})


def test_source_has_a_sign_in_dependency():
    assert "GET /api/source" not in _no_dep_routes()


def test_every_route_without_a_sign_in_dependency_is_reviewed():
    from pathlib import Path
    reviewed = {l.strip() for l in (Path(__file__).with_name("public_routes_reviewed.txt")).read_text(encoding="utf-8").splitlines()
                if l.strip() and not l.startswith("#")}
    new = [r for r in _no_dep_routes() if r not in reviewed]
    assert not new, "Routes with no sign-in dependency that nobody has reviewed (add auth, or add them to public_routes_reviewed.txt): " + ", ".join(new)
