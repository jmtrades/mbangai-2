"""Sweep t981u, errors / resilience / data integrity / public site. Offline. Each test fails on the code before the sweep.
- A scheduled social post is claimed before it is published: two overlapping ticks post it once; a crash mid-post is never reposted.
- site.json is saved through a temp file and swapped in; a broken file is a plain 404 for visitors, not a 500.
- The approval queue lists items still waiting first, so an old pending item is not hidden behind 300 newer decided ones.
- List routes clamp limit / offset (LIMIT -1 no longer returns a whole table).
- A bug inside an ops / flows / goals handler does not print Python's own error text to the member.
- Public site: /refund reaches /refunds, the sitemap lists /subprocessors and /security, share cards have a description, and the
  no-JavaScript landing text no longer promises a free plan."""
import json, pathlib, threading, time

import pytest
from fastapi.testclient import TestClient

from operator_ai import db, sites

ROOT = pathlib.Path(__file__).resolve().parents[1]


# ---------------------------------------------------------------- scheduled social posts
def test_scheduled_post_is_claimed_before_it_is_published(monkeypatch):
    from operator_ai.areas import social_schedule as SS, social_meta
    from operator_ai import exec_hub as hub
    SS._init()
    monkeypatch.setattr(SS, "block_reason", lambda r, now: (None, None))
    monkeypatch.setattr(SS, "row_stamp", lambda r: None)
    monkeypatch.setattr(hub, "Http", lambda *a, **k: object())
    monkeypatch.setattr(hub, "ctx_for", lambda *a, **k: {})
    cols = [r["name"] for r in db.q("PRAGMA table_info(ex_social_queue)")]
    row = {"mode": "live", "network": "facebook", "caption": "Sweep claim test", "at": time.time() - 5, "status": "queued"}
    row = {k: v for k, v in row.items() if k in cols}
    db.x("UPDATE ex_social_queue SET status='cancelled' WHERE status='queued'")
    rid = db.x(f"INSERT INTO ex_social_queue({','.join(row)}) VALUES({','.join('?' * len(row))})", tuple(row.values()))
    posted, seen_status = [], []
    gate = threading.Event()

    def run_post(h, p, ctx):
        seen_status.append(db.q("SELECT status FROM ex_social_queue WHERE id=?", (rid,), one=True)["status"])
        posted.append(p["caption"]); gate.wait(2)
        return {"id": "post-1"}
    monkeypatch.setattr(social_meta, "run_post", run_post)
    now = time.time()
    t = threading.Thread(target=lambda: SS.tick(now)); t.start()
    for _ in range(100):
        if posted: break
        time.sleep(0.02)
    assert SS.tick(now) == 0                    # a second tick while the first is still publishing: nothing to do
    gate.set(); t.join(5)
    assert posted == ["Sweep claim test"] and seen_status == ["posting"]
    assert db.q("SELECT status FROM ex_social_queue WHERE id=?", (rid,), one=True)["status"] == "posted"


def test_a_crash_mid_post_is_not_posted_again(monkeypatch):
    from operator_ai.areas import social_schedule as SS, social_meta
    from operator_ai import exec_hub as hub
    SS._init()
    monkeypatch.setattr(SS, "block_reason", lambda r, now: (None, None)); monkeypatch.setattr(SS, "row_stamp", lambda r: None)
    monkeypatch.setattr(hub, "Http", lambda *a, **k: object()); monkeypatch.setattr(hub, "ctx_for", lambda *a, **k: {})
    db.x("UPDATE ex_social_queue SET status='cancelled' WHERE status='queued'")
    rid = db.x("INSERT INTO ex_social_queue(mode,network,caption,at,status) VALUES(?,?,?,?,?)", ("live", "facebook", "Sweep crash test", time.time() - 5, "queued"))
    calls = []

    def boom(h, p, ctx): calls.append(1); raise RuntimeError("connection reset after the provider accepted the post")
    monkeypatch.setattr(social_meta, "run_post", boom)
    SS.tick(time.time()); SS.tick(time.time())
    r = db.q("SELECT status, error FROM ex_social_queue WHERE id=?", (rid,), one=True)
    assert len(calls) == 1 and r["status"] == "unknown"
    assert "connection reset" not in (r["error"] or "") and "couldn't confirm" in r["error"]


# ---------------------------------------------------------------- site.json
def test_site_json_is_saved_through_a_temp_file(tmp_path, monkeypatch):
    f = tmp_path / "site.json"; f.write_text(json.dumps({"v": 1}))
    sites._save_site(f, {"v": 2})
    assert json.loads(f.read_text()) == {"v": 2} and [p.name for p in tmp_path.iterdir()] == ["site.json"]
    import os
    monkeypatch.setattr(os, "replace", lambda a, b: (_ for _ in ()).throw(OSError("disk full")))
    with pytest.raises(OSError): sites._save_site(f, {"v": 3})
    assert json.loads(f.read_text()) == {"v": 2}                                  # the last good file is still there
    assert [p.name for p in tmp_path.iterdir()] == ["site.json"]                  # and no stray temp file
    src = (ROOT / "operator_ai/sites.py").read_text(encoding="utf-8") + (ROOT / "operator_ai/vslfunnel.py").read_text(encoding="utf-8")
    assert '"site.json").write_text(' not in src


def test_a_broken_site_file_is_a_404_not_a_500(monkeypatch):
    from fastapi import HTTPException
    slug = "abcdefabcdef"
    d = sites.root() / slug; d.mkdir(parents=True, exist_ok=True)
    (d / "site.json").write_text('{"slug": "abcdefabcdef", "kind": "optin", "copy": {')   # cut off mid-write
    with pytest.raises(HTTPException) as e: sites._meta(slug)
    assert e.value.status_code == 404
    (d / "site.json").unlink(); d.rmdir()


# ---------------------------------------------------------------- queue order and list limits
@pytest.fixture(scope="module")
def owner():
    from tests.test_v2 import client
    return client("owner")


def test_old_pending_items_come_first_in_the_queue(owner):
    from operator_ai.app import _page
    ins = "INSERT INTO queue(kind,agent,channel,recipient,subject,body,meta,status,created,demo) VALUES(?,?,?,?,?,?,?,?,?,?)"
    old = db.x(ins, ("reply", "sales", "email", "a@shop.example", "Sweep old pending", "x", "{}", "pending", time.time() - 9e6, 0))
    newer = [db.x(ins, ("reply", "sales", "email", "a@shop.example", f"Sweep decided {i}", "x", "{}", "approved", time.time(), 0)) for i in range(4)]
    try:
        open_n = db.q(f"SELECT COUNT(*) n FROM queue WHERE status IN ({','.join('?' * len(db.OPEN))})", db.OPEN, one=True)["n"]
        rows = owner.get(f"/api/queue?limit={open_n}").json()
        assert old in [r["id"] for r in rows] and all(r["status"] in db.OPEN for r in rows)   # a page of N holds exactly the N waiting items
        ids = [r["id"] for r in owner.get("/api/queue?limit=500").json()]
        assert ids.index(old) < min(ids.index(n) for n in newer)                   # waiting before decided, whatever its age
        assert _page(-1) == (1, 0) and _page(10 ** 9, -5) == (500, 0) and _page("x", "y", default=25) == (25, 0)
    finally:
        db.x(f"DELETE FROM queue WHERE id IN ({','.join('?' * (len(newer) + 1))})", (old, *newer))


@pytest.mark.parametrize("path", ["/api/queue", "/api/students", "/api/leads", "/api/audit", "/api/runs", "/api/actions"])
def test_list_routes_clamp_a_negative_or_huge_limit(owner, path):
    for q in ("limit=-1", "limit=100000000&offset=-9"):
        r = owner.get(f"{path}?{q}")
        assert r.status_code == 200, (path, q, r.status_code, r.text[:160])
    body = owner.get(f"{path}?limit=-1").json()
    rows = body if isinstance(body, list) else next((v for v in body.values() if isinstance(v, list)), [])
    assert len(rows) <= 1                                                       # -1 used to mean "everything"


# ---------------------------------------------------------------- plain errors
def test_a_handler_bug_does_not_print_python_text():
    from fastapi import HTTPException
    from operator_ai import api_ops
    msg = api_ops._plain_bug(AttributeError("'NoneType' object has no attribute 'get'"))
    assert "NoneType" not in msg and "attribute" not in msg and "try again" in msg.lower()
    src = (ROOT / "operator_ai/api_v5.py").read_text(encoding="utf-8")
    assert 'f"GoHighLevel: {type(e).__name__}' not in src and '"error": str(e)[:200]' not in src
    for mod, names in (("api_flows", "F.FlowError, ValueError, InvalidOperation"), ("api_goals", "GE.GoalError, ValueError")):
        s = (ROOT / f"operator_ai/{mod}.py").read_text(encoding="utf-8")
        assert f"except ({names}) as e" in s and "_plain_bug(e" in s
    assert HTTPException


# ---------------------------------------------------------------- public site
def test_public_site_details():
    from operator_ai.app import app
    from operator_ai import public_site, legal
    c = TestClient(app, raise_server_exceptions=False)
    r = c.get("/refund", follow_redirects=False)
    assert r.status_code == 308 and r.headers["location"] == "/refunds"
    assert c.get("/refunds").status_code == 200
    sm = c.get("/sitemap.xml").text
    assert "/subprocessors</loc>" in sm and "/security</loc>" in sm and "/refunds</loc>" in sm
    for p in ("/subprocessors", "/security"): assert c.get(p).status_code == 200, p
    page = legal._page("Refunds", "<p>x</p>", "refunds", "How refunds work.")
    html = page.body.decode() if hasattr(page, "body") else str(page)
    assert "twitter:description" in html and "twitter:title" in html
    door = (ROOT / "web/door.html").read_text(encoding="utf-8")
    assert 'name="twitter:description"' in door
    assert "Start free" not in door and "no card needed" not in door and "$297 a month" in door
    assert "/refund" in public_site.PUBLIC_PATHS[6]
