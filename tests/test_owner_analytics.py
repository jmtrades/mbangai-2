"""owner-analytics: owner-only analytics page (operator_ai/owner_analytics.py). Members and the public get 401/403 on every route,
counts match the workspace databases, test/E2E workspaces are flagged and left out by default, chat text never leaves the member
workspace, the metrics maths and the CSV export are right, and auth.current records last_seen + one active_day row per day."""
import csv, io, json, time, uuid
from pathlib import Path
from fastapi.testclient import TestClient
from operator_ai import auth, buyer, db, tenancy, owner_analytics as oa
from tests.test_api_exec import app, P, PW  # noqa: F401
from tests.exec_fakes import net, OWNER  # noqa: F401
import pytest

ROUTES = ["/api/owner/insights", "/api/owner/insights?include_test=1", "/api/owner/insights/members", "/api/owner/insights/members.csv",
          "/api/owner/insights/members/some-tid"]


def member(app, business=None, username=None):
    buyer._RL.clear(); k = uuid.uuid4().hex[:6]
    c = TestClient(app); c.__enter__()
    r = c.post("/api/signup", json={"invite": buyer.new_invite("test", 7, "test"), "business": business or f"Analytics Co {k}", "display": "Dana",
                                    "username": username or f"an-dana-{k}", "password": PW, "accept_terms": True})
    assert r.status_code == 200, r.text
    return c, r.json()["tenant"]["id"]


@pytest.fixture(scope="module")
def boss(app):
    with db.use(db.DB):
        try: auth.create_user("owner-an", "owner", "Owner", pw="owner-an-password-1", demo=False)
        except Exception: pass
        try: auth.create_user("coach-an", "coach", "Coach", pw="coach-an-password-1", demo=False)
        except Exception: pass
    c = TestClient(app); c.__enter__()
    assert c.post("/api/auth/login", json={"username": "owner-an", "password": "owner-an-password-1"}).status_code == 200
    return c


def test_public_and_members_get_refused(app, boss):
    anon = TestClient(app)
    for r in ROUTES: assert anon.get(r).status_code in (401, 403), r
    c, tid = member(app)          # a member is "owner" of their own workspace: still refused (403), server side
    for r in ROUTES + [f"/api/owner/insights/members/{tid}"]:
        assert c.get(r).status_code == 403, r


def test_coach_in_owner_workspace_refused(app, boss):
    c = TestClient(app); c.__enter__()
    assert c.post("/api/auth/login", json={"username": "coach-an", "password": "coach-an-password-1"}).status_code == 200
    for r in ROUTES: assert c.get(r).status_code == 403, r


def test_owner_sees_members_counts_and_no_chat_text(app, boss):
    c, tid = member(app)
    now = time.time()
    with tenancy.use(tid):
        th = db.x("INSERT INTO threads(username,title,created,updated) VALUES(?,?,?,?)", ("x", "Offer ideas", now, now))
        db.x("INSERT INTO messages(thread_id,role,text,meta,created) VALUES(?,?,?,?,?)", (th, "user", "secret plan for my dads offer", "{}", now - 2))
        db.x("INSERT INTO messages(thread_id,role,text,meta,created) VALUES(?,?,?,?,?)", (th, "assistant", "private reply body",
             '{"status": "done", "events": [{"t": "step", "tool": "read_link"}]}', now))
        db.audit("x", "oauth_connected", "pipedrive", "area crm")
        db.audit("x", "connection_saved", "connection:stripe_pay", "fields set")
        db.audit("x", "connection_cleared", "connection:stripe_pay", "")
    d = boss.get("/api/owner/insights").json()
    assert d["headline"]["signups_total"] >= 1 and d["headline"]["signups_today"] >= 1 and d["funnel"]["first_chat"] >= 1
    assert any(t["name"] == "read_link" for t in d["usage"]["top_tools"])
    assert d["revenue"]["label"] and "gaps" in d
    rows = boss.get("/api/owner/insights/members", params={"q": tid}).json()["rows"]
    assert len(rows) == 1
    r = rows[0]
    assert r["chats"] == 1 and r["messages"] == 2 and r["connectors"] == ["pipedrive"] and not r["test"]
    det = boss.get(f"/api/owner/insights/members/{tid}")
    assert det.status_code == 200
    body = det.json()
    assert any(t["title"] == "Offer ideas" and t["messages"] == 2 for t in body["threads"])
    assert any(e["kind"] == "chat" for e in body["timeline"]) and any(e["kind"] == "signup" for e in body["timeline"])
    blob = json.dumps(d) + json.dumps(rows) + det.text
    assert "secret plan" not in blob and "private reply body" not in blob
    assert '"pw"' not in blob and "pbkdf2" not in blob.lower()
    assert boss.get("/api/owner/insights/members/no-such-tid").status_code == 404


def test_test_workspaces_hidden_by_default(app, boss):
    k = uuid.uuid4().hex[:5]
    _, real = member(app)
    _, qa = member(app, business=f"QA LIVETEST {k}")
    _, e2e = member(app, username=f"e2e-tester-{k}")
    ids = lambda inc: {r["id"] for r in boss.get("/api/owner/insights/members", params={"include_test": inc, "per": 500}).json()["rows"]}   # noqa: E731
    assert real in ids(0) and qa not in ids(0) and e2e not in ids(0)
    assert {real, qa, e2e} <= ids(1)
    a0, a1 = boss.get("/api/owner/insights").json(), boss.get("/api/owner/insights", params={"include_test": 1}).json()
    assert a1["headline"]["signups_total"] >= a0["headline"]["signups_total"] + 2 and a0["test_hidden"] >= 2


def test_csv_export(app, boss):
    _, tid = member(app)
    r = boss.get("/api/owner/insights/members.csv", params={"q": tid})
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv") and "attachment" in r.headers["content-disposition"]
    rows = list(csv.reader(io.StringIO(r.text)))
    assert rows[0] == oa.CSV_COLS and len(rows) == 2 and rows[1][-1] == tid


def test_csv_formula_guard_and_columns():
    row = {"id": "t1", "name": "=HYPERLINK(\"x\")", "email": "+44@x.com", "workspace": "W", "plan": "pro", "source": "community", "signed_up": 1764633600,
           "last_active": None, "chats": 3, "messages": 9, "jobs": 1, "builds": 2, "credits_used": 10.5, "credits_left": None, "ai_cost_usd": 0.12,
           "revenue": {"gbp": 2900}, "connectors": ["google", "stripe_pay"], "activated": True, "test": False, "test_why": ""}
    out = list(csv.reader(io.StringIO(oa.to_csv([row]))))
    assert out[1][0].startswith("'=") and out[1][1].startswith("'+") and out[1][5] == "2025-12-02 00:00" and out[1][6] == ""
    assert out[1][14] == "gbp:2900" and out[1][15] == "google stripe_pay" and out[1][16] == "yes"


def _s(tid, created, last=None, chats=0, **kw):
    return {"id": tid, "created": created, "last_active": last, "chats": chats, "threads": chats, "messages": chats * 2, "test": kw.pop("test", False), **kw}


def test_metrics_maths():
    now = 1764849600.0                       # Thu 4 Dec 2025 12:00 UK
    t0, w0, m0 = oa.period_starts(now)
    assert t0 == 1764806400.0 and w0 == 1764547200.0 and m0 == 1764547200.0   # today 00:00, Monday 1 Dec, 1 Dec
    D = 86400
    sc = [_s("a", now - 3600, now - 60, chats=2, deliverables=1, active_days=[oa.day_of(now)]),     # today, active, activated
          _s("b", now - 2 * D, now - 3 * D, chats=1),                                                # this week, chatted only
          _s("c", now - 20 * D, now - 20 * D),                                                       # last month, never chatted
          _s("t", now - 60, now - 30, chats=5, deliverables=3, test=True)]                          # a test account
    ai = [{"tenant": "a", "usd": 0.5, "ts": now - 100, "model": "m1"}, {"tenant": "t", "usd": 9.0, "ts": now, "model": "m1"},
          {"tenant": "owner", "usd": 2.0, "ts": now, "model": "m2"}]
    rev = [{"tenant": "a", "kind": "subscription", "net_minor": 2900, "currency": "gbp", "ts": now - 5 * D},
           {"tenant": "a", "kind": "subscription", "net_minor": 2900, "currency": "gbp", "ts": now - 40 * D},
           {"tenant": "b", "kind": "pack", "net_minor": 1000, "currency": "gbp", "ts": now - D},
           {"tenant": "t", "kind": "pack", "net_minor": 99999, "currency": "gbp", "ts": now}]
    s = oa.summary(sc, ai, rev, now, include_test=False, mode="test")
    h = s["headline"]
    assert (h["signups_total"], h["signups_today"], h["signups_week"], h["signups_month"]) == (3, 1, 2, 2)
    assert (h["active_1d"], h["active_7d"], h["active_30d"]) == (1, 2, 3)
    f = s["funnel"]
    assert (f["signed_up"], f["first_chat"], f["activated"], f["first_chat_pct"], f["activated_pct"]) == (3, 2, 1, 66.7, 33.3)
    assert s["ai_cost"]["total_usd"] == 0.5 and s["ai_cost"]["platform_and_owner_usd"] == 2.0      # test tenant's 9.0 never counts
    assert s["revenue"]["mrr"] == {"gbp": 2900} and s["revenue"]["collected_by_kind"]["pack"] == {"gbp": 1000}
    assert s["revenue"]["test_mode"] is True and "TEST MODE" in s["revenue"]["label"]
    assert s["test_hidden"] == 1 and len(s["signups_daily"]) == 30 and s["signups_daily"][-1] == 1 and s["active_daily"][-1] == 1
    s1 = oa.summary(sc, ai, rev, now, include_test=True, mode="live")
    assert s1["headline"]["signups_total"] == 4 and s1["ai_cost"]["total_usd"] == 9.5 and s1["revenue"]["label"] == "LIVE"


def test_sort_filter_and_test_reason():
    rows = [{"name": "Bo", "email": "bo@x.com", "signed_up": 2, "messages": 5}, {"name": "al", "email": "al@y.com", "signed_up": 1, "messages": 50}]
    assert [r["name"] for r in oa.filter_sort(rows, sort="messages")] == ["al", "Bo"]
    assert [r["name"] for r in oa.filter_sort(rows, sort="name", desc=False)] == ["al", "Bo"]
    assert [r["name"] for r in oa.filter_sort(rows, q="y.com")] == ["al"]
    assert oa.filter_sort(rows, sort="pw; DROP")[0]["name"] == "Bo"       # unknown sort key falls back to sign-up date
    t = {"id": "dad-fit", "name": "Dad Fit"}
    assert oa.test_reason(t, [{"display": "E2E Tester 23", "username": "e2e23"}])
    assert oa.test_reason(t, [{"display": "Sam", "username": "growthops+mbang-member-20261202@mail.grokbot.com"}])
    assert oa.test_reason({"id": "qa-1", "name": "x"}, []) and oa.test_reason({"id": "demo-x", "name": "x"}, [])
    assert oa.test_reason(t, [{"display": "Contestant Sam", "username": "sam@dadfit.co.uk"}]) == ""


def test_connectors_from_audit():
    rows = [{"ts": 1, "action": "oauth_connected", "target": "google"}, {"ts": 2, "action": "connection_saved", "target": "connection:ghl"},
            {"ts": 3, "action": "oauth_grant_revoked", "target": "google"}]
    st = oa.connectors_from_audit(rows)
    assert st["ghl"]["on"] and not st["google"]["on"]


def test_last_seen_and_one_active_day_row(app):
    c, tid = member(app)
    auth._SEEN.clear()
    assert c.get("/api/me").status_code == 200
    auth._SEEN.clear()                     # a second request after the throttle window: last_seen moves, still one row today
    assert c.get("/api/me").status_code == 200
    with tenancy.use(tid):
        assert db.q("SELECT last_seen FROM users WHERE role='owner'", one=True)["last_seen"]
        assert db.q("SELECT COUNT(*) n FROM audit WHERE action='active_day'", one=True)["n"] == 1


def test_ai_cost_read_incrementally_from_the_ledger(tmp_path, monkeypatch):
    from operator_ai import ai_ledger as AL
    led = tmp_path / "ledger.jsonl"
    monkeypatch.setattr(AL, "_ledger_path", lambda: led)
    monkeypatch.setattr(oa, "_AI", {"sig": None, "rows": [], "ino": None, "off": 0, "res": {}})
    ts = "2026-12-02T10:00:00+00:00"
    rs = lambda rid, t, est: json.dumps({"op": "reserve", "rid": rid, "est_usd": est, "purpose": "chat", "ts": ts, "binding": {"tenant": t, "model": "grok-x"}})   # noqa: E731
    led.write_text(rs("r1", "a", 0.5) + "\n" + json.dumps({"op": "commit", "rid": "r1", "actual_usd": 0.2}) + "\n" + rs("r2", "b", 0.3) + "\n"
                   + json.dumps({"op": "release", "rid": "r2"}) + "\n")
    rows = oa.ai_rows()
    assert [(r["tenant"], r["usd"]) for r in rows] == [("a", 0.2)]
    with open(led, "a") as f: f.write(rs("r3", "a", 0.4)[:20])            # half-written line: not read yet
    assert sum(r["usd"] for r in oa.ai_rows()) == 0.2
    with open(led, "a") as f: f.write(rs("r3", "a", 0.4)[20:] + "\n")    # completed: an open reservation counts its estimate
    assert round(sum(r["usd"] for r in oa.ai_rows()), 3) == 0.6 and oa._AI["off"] == led.stat().st_size


def test_member_browser_gets_html_not_json_on_owner_console(app):
    c, _tid = member(app)
    r = c.get("/api/owner/insights", headers={"accept": "text/html,application/xhtml+xml;q=0.9"})
    assert r.status_code == 403
    assert "text/html" in r.headers.get("content-type", "")
    assert "This area is for the platform owner" in r.text and "Go to your workspace" in r.text
    assert '{"detail"' not in r.text
    j = c.get("/api/owner/insights")
    assert j.status_code == 403 and j.headers.get("content-type", "").startswith("application/json")
    assert "platform owner" in j.json()["detail"].lower() or "not part of your workspace" in j.json()["detail"].lower()


def test_signed_in_owner_is_sent_to_the_insights_dashboard(boss):
    r = boss.get("/owner", headers={"accept": "text/html"}, follow_redirects=False)
    assert r.status_code == 302 and r.headers.get("location", "").endswith("/preview/#/insights")


def test_owner_dashboard_loading_copy_is_visible():
    """A slow insights or credits load must show readable 'Loading your dashboard…' text, not unlabelled grey bars."""
    ui = (Path(__file__).resolve().parents[1] / "web/src/components/ui.tsx").read_text()
    app = (Path(__file__).resolve().parents[1] / "web/src/App.tsx").read_text()
    insights = (Path(__file__).resolve().parents[1] / "web/src/views/OwnerInsights.tsx").read_text()
    credits = (Path(__file__).resolve().parents[1] / "web/src/views/OwnerCredits.tsx").read_text()
    assert 'Loading your dashboard…' in ui
    assert 'className="sr-only">Loading' not in ui
    assert 'Loading your dashboard…' in app
    assert "Loading your dashboard…" in insights and "<PageLoading" in credits
    assert 'owner: ["insights", "console", "start"]' in app
