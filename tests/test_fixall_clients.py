"""Fix-all P0-1: "My clients" crashed for any member with a client (the list rows had no `profile`, the page read c.profile.offer),
and the Client fulfilment page read the legacy academy `clients` table, so it said "No client records" while My clients listed one.
Now: the list rows carry profile {offer, audience, notes} in the same form get() returns; the fulfilment data endpoint lists the
member's own clients with their build boards (and never the academy table in a member workspace); and both pages render with one
client. Offline: no AI, no web research, a stub builder."""
import re, time
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from operator_ai import tenancy

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def app():
    from operator_ai import db
    db.DEMO_DB = Path(db.DB).with_name("demo_fixall_clients.db")
    from operator_ai.app import app
    TestClient(app).__enter__(); return app


_n = [0]
def member(app):
    """A real member (client) workspace, signed up through the product's own invite flow."""
    from operator_ai import buyer; buyer._RL.clear(); _n[0] += 1
    c = TestClient(app); c.__enter__()
    un = f"fx-boss-{_n[0]}-{int(time.time() * 1000) % 100000}"
    r = c.post("/api/signup", json={"invite": buyer.new_invite("test", 7, "test"), "business": f"Fixall Co {_n[0]}", "display": "Boss",
                                    "username": un, "password": "buyer-test-password-1", "accept_terms": True})
    assert r.status_code == 200, r.text
    me = c.get("/api/me").json()
    return c, un, me["tenant"]["id"]


def _builder():
    from operator_ai import mbang
    def b(req, user, skill):
        did = mbang.save(user["username"], skill, f"{skill} for client", req, f"# {skill}\n\nDraft {skill} written for this client.", [], {}, None, False)
        return {"deliverables": [{"id": did}], "ai": True}
    return b


def test_client_rows_carry_the_profile_the_page_reads(app):
    c, _un, _t = member(app)
    r = c.post("/api/assistant/clients", json={"name": "Test Client", "research": False}); assert r.status_code == 200, r.text
    cid = r.json()["client"]["id"]
    row = c.get("/api/assistant/clients").json()["clients"][0]
    assert row["name"] == "Test Client" and "profile" in row and "offer" in row["profile"] and "audience" in row["profile"]   # was the crash
    assert c.post(f"/api/assistant/clients/{cid}/note", json={"field": "offer", "text": "Invisible aligners for adults"}).status_code == 200
    c.post(f"/api/assistant/clients/{cid}/note", json={"text": "Prefers morning calls"})
    row = c.get("/api/assistant/clients").json()["clients"][0]
    full = c.get(f"/api/assistant/clients/{cid}").json()
    assert row["profile"]["offer"]["user"] == full["profile"]["offer"]["user"] == "Invisible aligners for adults"   # same Sec form as get()
    assert row["profile"]["notes"] == [{"text": "Prefers morning calls"}] and row["offer"] == "Invisible aligners for adults"
    assert "user_prov" not in row["profile"]["offer"] and "history" not in row["profile"]["offer"]                      # no internals in the list


def test_built_client_shows_in_my_clients_and_on_the_fulfilment_board(app):
    from operator_ai import client_build as CB
    c, un, tid = member(app)
    with tenancy.use(tid):
        out = CB.build({"username": un, "role": "owner"}, "Test Client", builder=_builder())
    assert len(out["board"]["tasks"]) == 6
    names = [x["name"] for x in c.get("/api/assistant/clients").json()["clients"]]
    assert names == ["Test Client"]
    ful = c.get("/api/clients"); assert ful.status_code == 200, ful.text
    rows = ful.json()
    assert [r["name"] for r in rows] == ["Test Client"]                       # the member's own client, and no academy records
    assert all(r.get("source") == "my_clients" for r in rows)
    tasks = rows[0]["board"]["tasks"]
    assert len(tasks) == 6 and all(t["state"] == "done" and t["deliverable"] for t in tasks)
    ops = c.get("/api/ops/fulfilment/clients/Test%20Client"); assert ops.status_code == 200, ops.text   # the card's "Build board" link
    assert len(ops.json()["tasks"]) == 6


def test_a_member_with_no_clients_sees_no_academy_records(app):
    c, _un, _t = member(app)
    assert c.get("/api/clients").json() == []


def test_pages_read_the_new_shape_safely():
    """Source-level: My clients never dereferences c.profile without optional chaining and has a per-client build board; Fulfilment
    lists the member's clients with their boards and has no 'demo workspace has fictional clients' line."""
    mc = (ROOT / "web/src/views/MyClients.tsx").read_text(encoding="utf-8")
    assert not re.search(r"c\.profile\.(offer|audience|notes)", mc), "unguarded c.profile.<field> would crash on a row with no profile"
    assert "c.profile?.offer" in mc and "Build board" in mc and "/api/ops/fulfilment/clients/" in mc
    fu = (ROOT / "web/src/views/Fulfilment.tsx").read_text(encoding="utf-8")
    assert "demo workspace has fictional clients" not in fu
    assert 'source === "my_clients"' in fu and "board" in fu and "My clients" in fu


# ------------------------------------------------------------------ route-level render check (headless Chrome)
@pytest.mark.timeout(300)
def test_my_clients_and_fulfilment_render_with_one_client():
    """#/my-clients and #/fulfilment render with no error boundary when one client exists (the E2FC crash)."""
    pytest.importorskip("playwright.sync_api")
    from operator_ai import screens
    if not screens.CHROME: pytest.skip("no Chrome/Chromium on this machine")
    dist = ROOT / "web/dist/index.html"
    if not dist.exists(): pytest.skip("web/dist not built (npm run build)")
    src = [ROOT / "web/src/views/MyClients.tsx", ROOT / "web/src/views/Fulfilment.tsx"]
    if dist.stat().st_mtime < max(p.stat().st_mtime for p in src): pytest.skip("web/dist is older than the page sources (npm run build)")
    from playwright.sync_api import sync_playwright
    from tests._ui_server import Server
    s = Server()
    try:
        tok = s.session("owner")
        with sync_playwright() as p:
            b = p.chromium.launch(executable_path=screens.CHROME, headless=True, args=screens.chrome_quiet(offline_proxy=True))
            ctx = b.new_context(viewport=screens.VIEWPORTS["desktop"])
            ctx.add_cookies([{"name": screens.SESSION_COOKIE, "value": tok, "url": s.base}])
            pg = ctx.new_page(); errs = []
            pg.on("pageerror", lambda e: errs.append(str(e)))
            pg.on("response", lambda r: r.status >= 500 and errs.append(f"HTTP {r.status} {r.url}"))
            pg.goto(s.base + "/#/start"); pg.wait_for_selector("main", timeout=30000)
            assert pg.request.post(s.base + "/api/assistant/clients", data={"name": "Not Created", "research": False}).status == 403   # CSRF guard is on: no token, no write
            hd = s.write_headers(ctx)
            r = pg.request.post(s.base + "/api/assistant/clients", data={"name": "Test Client", "research": False}, headers=hd); assert r.status == 200, r.text()
            r = pg.request.post(s.base + "/api/ops/fulfilment/clients/Test%20Client/plan", data={}, headers=hd); assert r.status == 200, r.text()
            for route, want in (("my-clients", "Test Client"), ("fulfilment", "Build board: Test Client")):
                pg.goto(s.base + f"/#/{route}")
                pg.wait_for_function("w => (document.querySelector('main')?.innerText || '').includes(w)", arg=want, timeout=30000)
                txt = pg.inner_text("main")
                assert "Something went wrong" not in txt and "Error ref" not in txt, (route, txt[:600])
            pg.goto(s.base + "/#/my-clients"); pg.wait_for_selector("text=Test Client", timeout=30000)
            pg.get_by_role("button", name="Build board").first.click()
            pg.wait_for_function("() => /Offer document|Not started|No build yet/.test(document.querySelector('main')?.innerText || '')", timeout=30000)
            assert not errs, errs
            b.close()
    finally:
        s.close()
