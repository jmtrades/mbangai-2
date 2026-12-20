"""COMPLETE_MASTER batch 1 security and ops items (CLAUDE_FIX_ALL_81b79317.md).

- P1-SEC-1: the session cookie is Secure by default on an https or production box (OPERATOR_COOKIE_SECURE=0 only matters on plain
  http), always HttpOnly and SameSite=Lax.
- P1-SEC-2: the public chat surfaces (website widget, webinar room chat, replay chat) have per-IP and per-key limits that answer 429
  before any work runs; the widget caps new visitor rows per day and purges idle rows.
- P1-SEC-3: sign-up is 10 an hour per IP by default, refuses throwaway inboxes and stops at a global daily cap with an owner notice.
- P2-4: no member GET route (every route, included routers too) shows a source, person or provider name.
- P2-9 / P2-14: a failed non-fatal step on the delivery and credits paths calls ops_alerts.report (the send outcome write retries once).
- P2-18: a restore archive with a ../ path, an absolute path or a symlink is refused before anything is extracted.
All local: temp data dir, no network, nothing sent."""
import io, os, re, subprocess, sys, tarfile, time, uuid
from types import SimpleNamespace
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from operator_ai import db, ops_alerts, public_limits
from tests._routes import all_routes
from tests.test_api_exec import app, P, PW  # noqa: F401
from tests.test_owner_command import owner, boss  # noqa: F401

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import state_backup as sb  # noqa: E402


@pytest.fixture
def reports(monkeypatch):
    got = []
    monkeypatch.setattr(ops_alerts, "report", lambda where, exc=None, note="": got.append((where, type(exc).__name__ if exc else None)) or True)
    return got


# ------------------------------------------------------------------ P1-SEC-1
@pytest.mark.parametrize("env, want", [
    ({}, False),
    ({"OPERATOR_COOKIE_SECURE": "1"}, True),
    ({"OPERATOR_ENV": "production"}, True),
    ({"OPERATOR_ENV": "production", "OPERATOR_COOKIE_SECURE": "0"}, True),            # 0 never switches Secure off in production
    ({"OPERATOR_PUBLIC_URL": "https://app.example.test"}, True),
    ({"OPERATOR_PUBLIC_URL": "https://app.example.test", "OPERATOR_COOKIE_SECURE": "0"}, True),
    ({"OPERATOR_PUBLIC_URL": "http://localhost:8850", "OPERATOR_COOKIE_SECURE": "0"}, False),   # local plain http override
])
def test_cookie_secure_default(monkeypatch, env, want):
    from operator_ai import auth
    for k in ("OPERATOR_ENV", "OPERATOR_COOKIE_SECURE", "OPERATOR_PUBLIC_URL"): monkeypatch.delenv(k, raising=False)
    for k, v in env.items(): monkeypatch.setenv(k, v)
    assert auth.cookie_secure_default() is want


def test_production_import_turns_secure_on():
    env = dict(os.environ, OPERATOR_ENV="production", OPERATOR_COOKIE_SECURE="0", OPERATOR_PUBLIC_URL="", OPERATOR_DISABLE_LLM="1")
    r = subprocess.run([sys.executable, "-c", "from operator_ai import auth; assert auth.COOKIE_SECURE is True"], cwd=ROOT, env=env,
                       capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr[-2000:]


def test_production_session_cookie_is_secure_httponly_lax(app, monkeypatch):
    from operator_ai import auth
    monkeypatch.setenv("OPERATOR_ENV", "production")
    monkeypatch.setattr(auth, "COOKIE_SECURE", auth.cookie_secure_default())
    monkeypatch.delenv("OPERATOR_ENV")                     # the request itself runs as the offline suite does
    name, pw = f"sec1-{uuid.uuid4().hex[:6]}", "sec1-owner-password-1"
    with db.use(db.DB): auth.create_user(name, "owner", "Owner", pw=pw, demo=False)
    c = TestClient(app); c.__enter__()
    r = c.post("/api/auth/login", json={"username": name, "password": pw})
    assert r.status_code == 200, r.text
    sc = [v for k, v in r.headers.multi_items() if k.lower() == "set-cookie" and v.startswith("opai_session=")]
    assert sc, r.headers
    flags = [f.strip().lower() for f in sc[0].split(";")]
    assert "secure" in flags and "httponly" in flags and "samesite=lax" in flags and not any(f.startswith("domain=") for f in flags)


# ------------------------------------------------------------------ P1-SEC-2
def test_31st_widget_message_from_one_ip_in_a_minute_is_429(app, monkeypatch):
    from operator_ai import channels_ext as CX
    public_limits.reset(); calls = []
    monkeypatch.setattr(CX, "widget_message", lambda key, vid, text: calls.append(1) or {"ok": True})
    monkeypatch.delenv("OPERATOR_PUBLIC_CHAT_PER_IP_MIN", raising=False)
    c = TestClient(app); c.__enter__()
    ip = {"x-forwarded-for": "198.51.100.31"}
    codes = [c.post("/api/widget/wk_test/message", json={"vid": "v1", "text": "hi"}, headers=ip).status_code for _ in range(31)]
    assert codes[:30] == [200] * 30 and codes[30] == 429 and len(calls) == 30    # refused before any work
    r = c.post("/api/widget/wk_test/message", json={"vid": "v1", "text": "hi"}, headers=ip)
    assert r.status_code == 429 and int(r.headers["retry-after"]) >= 1
    assert c.post("/api/widget/wk_test/message", json={"vid": "v2", "text": "hi"}, headers={"x-forwarded-for": "198.51.100.32"}).status_code == 200
    public_limits.reset()


def test_per_key_limit_spans_ips(app, monkeypatch):
    from operator_ai import channels_ext as CX
    public_limits.reset()
    monkeypatch.setattr(CX, "widget_message", lambda key, vid, text: {"ok": True})
    monkeypatch.setenv("OPERATOR_PUBLIC_CHAT_PER_KEY_MIN", "5")
    c = TestClient(app); c.__enter__()
    codes = [c.post("/api/widget/wk_k/message", json={"text": "hi"}, headers={"x-forwarded-for": f"198.51.100.{40 + i}"}).status_code for i in range(6)]
    assert codes == [200] * 5 + [429]
    assert c.post("/api/widget/wk_other/message", json={"text": "hi"}, headers={"x-forwarded-for": "198.51.100.99"}).status_code == 200
    public_limits.reset()


@pytest.mark.parametrize("path", ["/w/nosuchevent/chat", "/s/no-such-page/x/chat"])
def test_webinar_and_replay_chat_are_limited_per_ip(app, path):
    public_limits.reset()
    c = TestClient(app); c.__enter__()
    ip = {"x-forwarded-for": "198.51.100.77"}
    codes = [c.post(path, json={"text": "hello"}, headers=ip).status_code for _ in range(31)]
    assert 429 not in codes[:30] and codes[30] == 429
    public_limits.reset()


def test_widget_rows_capped_per_day_and_idle_rows_purged(app, monkeypatch):
    from fastapi import HTTPException
    from operator_ai import channels_ext as CX
    with db.use(db.DB):
        CX.init(); db.x("DELETE FROM widget_sessions")
        now = time.time()
        db.x("INSERT INTO widget_sessions VALUES(?,?,?,?,?)", ("old1", "{}", "en", now - 40 * 86400, now - 40 * 86400))
        db.x("INSERT INTO widget_sessions VALUES(?,?,?,?,?)", ("new1", "{}", "en", now, now))
        assert CX.purge_widget_sessions(now) == 1
        assert [r["vid"] for r in db.q("SELECT vid FROM widget_sessions")] == ["new1"]
        monkeypatch.setenv("OPERATOR_WIDGET_SESSIONS_PER_DAY", "3")
        CX._widget_room(now)                                              # 1 row today: room for more
        for v in ("new2", "new3"): db.x("INSERT INTO widget_sessions VALUES(?,?,?,?,?)", (v, "{}", "en", now, now))
        with pytest.raises(HTTPException) as e: CX._widget_room(now)
        assert e.value.status_code == 429
        db.x("DELETE FROM widget_sessions")


# ------------------------------------------------------------------ P1-SEC-3
def test_signup_default_is_ten_an_hour_per_ip(app, monkeypatch):
    from operator_ai import buyer
    monkeypatch.delenv("OPERATOR_SIGNUP_PER_IP_HOUR", raising=False); buyer._RL.clear()
    assert buyer.SIGNUP_PER_IP_HOUR() == 10
    c = TestClient(app); c.__enter__()
    ip = {"x-forwarded-for": "203.0.113.10"}
    codes = [c.post("/api/signup", json={"invite": "not-a-code", "display": "X", "accept_terms": True}, headers=ip).status_code for _ in range(11)]
    assert 429 not in codes[:10] and codes[10] == 429
    buyer._RL.clear()


def test_disposable_and_blocked_domains_are_refused(app, monkeypatch):
    from operator_ai import buyer
    buyer._RL.clear()
    assert buyer.disposable_email("someone@mailinator.com") and buyer.disposable_email("a@sub.yopmail.com")
    assert not buyer.disposable_email("owner@realbusiness.example")
    monkeypatch.setenv("OPERATOR_SIGNUP_BLOCKED_DOMAINS", "spam.example, @junk.example")
    assert buyer.disposable_email("x@spam.example") and buyer.disposable_email("x@mail.junk.example")
    c = TestClient(app); c.__enter__()
    r = c.post("/api/signup/start", json={"email": "throwaway@mailinator.com", "display": "T", "accept_terms": True})
    assert r.status_code == 400 and "permanent email" in r.json()["detail"]
    r = c.post("/api/signup", json={"invite": buyer.new_invite("test", 7, "test"), "display": "T", "email": "y@spam.example",
                                    "password": PW, "accept_terms": True})
    assert r.status_code == 400 and "permanent email" in r.json()["detail"]
    buyer._RL.clear()


def test_global_daily_cap_refuses_and_tells_the_owner_once(app, monkeypatch):
    from operator_ai import buyer, auth, notifications
    buyer._RL.clear(); buyer._CAP_NOTICE["day"] = None
    with db.use(db.DB):
        try: auth.create_user("owner-cap", "owner", "Owner", pw="owner-cap-password-1", demo=False)
        except Exception: pass
    alerts = []; monkeypatch.setattr(ops_alerts, "alert", lambda key, text, now=None: alerts.append(key) or {"sent": [], "skipped": None})
    c = TestClient(app); c.__enter__()
    body = lambda: {"invite": buyer.new_invite("test", 7, "test"), "display": "Cap", "username": f"cap-{uuid.uuid4().hex[:6]}", "password": PW, "accept_terms": True}
    assert c.post("/api/signup", json=body()).status_code == 200            # at least one sign-up in the last 24 hours
    monkeypatch.setenv("OPERATOR_SIGNUP_DAILY_CAP", str(buyer.signups_last_day()))
    for _ in range(2):
        r = c.post("/api/signup", json=body())
        assert r.status_code == 503 and "paused for today" in r.json()["detail"]
    assert alerts == ["signup_cap"]                                        # once per day, not per refused visitor
    with db.use(db.DB): assert any("daily cap" in n["title"] for n in notifications.items("owner-cap"))
    monkeypatch.setenv("OPERATOR_SIGNUP_DAILY_CAP", "100000")
    assert c.post("/api/signup", json=body()).status_code == 200
    buyer._RL.clear()


# ------------------------------------------------------------------ P2-4
NAMES = re.compile(r"\b(?:haynes|jeremy|kajabi|wistia|xai|x\.ai|grok|higgsfield|elevenlabs)\b", re.I)


def _member_get_paths(app):
    skip = ("/api/auth/", "/api/live/export", "/api/signup", "/api/join")
    seen = set()
    for r in all_routes(app):
        path, methods = getattr(r, "path", ""), getattr(r, "methods", None) or set()
        if "GET" not in methods or not path.startswith("/api/") or "{" in path or path.startswith(skip) or "stream" in path: continue
        if path.endswith((".csv", ".zip", ".ics")) or path in seen: continue
        seen.add(path); yield path


def test_every_member_get_route_is_free_of_source_and_provider_names(app):
    member, _ = owner(app)
    checked, leaks = 0, []
    for p in _member_get_paths(app):
        r = member.get(p)
        if r.status_code != 200: continue
        ct = r.headers.get("content-type") or ""
        if not (ct.startswith("application/json") or ct.startswith("text/")): continue
        m = NAMES.search(r.text)
        if m: leaks.append((p, m.group(0)))
        checked += 1
    assert not leaks, leaks
    assert checked > 40


def test_owner_library_labels_are_neutral():
    from operator_ai import library_licences as L
    for s in L.SOURCES.values(): assert not NAMES.search(s["label"]) and "Kajabi" not in s["label"], s["label"]


# ------------------------------------------------------------------ P2-9 / P2-14
def test_send_outcome_write_retries_once_then_reports(app, monkeypatch, reports):
    from operator_ai import delivery_bridge as DB
    tries = []
    monkeypatch.setattr(DB, "db", SimpleNamespace(q=lambda *a, **k: tries.append(1) or (_ for _ in ()).throw(RuntimeError("database is locked"))))
    monkeypatch.setattr(DB.time, "sleep", lambda s: None)
    assert DB._mark(1, {"text": "Sent", "state": "sent"}) is False
    assert len(tries) == 2 and reports == [("delivery.mark_outcome", "RuntimeError")]


def test_send_outcome_write_second_try_succeeds_without_report(app, monkeypatch, reports):
    from operator_ai import delivery_bridge as DB
    n = []
    def flaky(*a, **k):
        n.append(1)
        if len(n) == 1: raise RuntimeError("database is locked")
        return {"meta": "{}"}
    monkeypatch.setattr(DB, "db", SimpleNamespace(q=flaky, x=lambda *a, **k: None)); monkeypatch.setattr(DB.time, "sleep", lambda s: None)
    assert DB._mark(1, {"text": "Sent", "state": "sent"}) is True and reports == []


def test_sync_waiting_failure_is_reported_not_swallowed(app, monkeypatch, reports):
    from operator_ai import delivery_bridge as DB
    monkeypatch.setattr(DB, "_sync_waiting", lambda: (_ for _ in ()).throw(ValueError("bad row")))
    with db.use(db.DB): assert DB.send_due() == 0
    assert ("delivery.sync_waiting", "ValueError") in reports


def test_credits_failures_are_reported(app, monkeypatch, reports):
    from operator_ai import credits, creative_jobs, paused_builds, settings
    monkeypatch.setattr(creative_jobs, "resume_paused", lambda: (_ for _ in ()).throw(RuntimeError("x")))
    monkeypatch.setattr(paused_builds, "resume_paused", lambda: [])
    assert credits._resume_jobs() == []
    assert ("credits.resume_jobs", "RuntimeError") in reports
    monkeypatch.setattr(settings, "get", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("settings")))
    with db.use(db.DB): assert credits.currency() == "gbp"
    assert ("credits.currency", "RuntimeError") in reports


def test_report_logs_and_alerts_and_never_raises(monkeypatch, capsys):
    sent = []
    monkeypatch.setattr(ops_alerts, "alert", lambda key, text, now=None: sent.append(key) or {"sent": [], "skipped": None})
    monkeypatch.setattr(ops_alerts, "capture_exception", lambda exc, method="", path="", now=None: (_ for _ in ()).throw(RuntimeError("tracker down")))
    assert ops_alerts.report("credits.test", ValueError("owner@example.com failed")) is False   # the tracker blew up: still no raise
    monkeypatch.setattr(ops_alerts, "capture_exception", lambda exc, method="", path="", now=None: {"sent": False})
    assert ops_alerts.report("credits.test", ValueError("owner@example.com failed"), "note for jo@example.com") is True
    assert sent == ["op:credits.test"] and "ops: credits.test ValueError" in capsys.readouterr().out
    assert "example.com" not in str(ops_alerts.REPORTED[-1])


# ------------------------------------------------------------------ P2-18
def _tar(path, add):
    with tarfile.open(path, "w:gz") as t: add(t)
    return path


def _file(t, name, data=b"x"):
    ti = tarfile.TarInfo(name); ti.size = len(data); t.addfile(ti, io.BytesIO(data))


@pytest.mark.parametrize("kind", ["dotdot", "absolute", "symlink", "hardlink"])
def test_malicious_restore_archive_is_refused(tmp_path, kind):
    def add(t):
        _file(t, "./MANIFEST.json", b"{}")
        if kind == "dotdot": _file(t, "./../escaped.txt")
        elif kind == "absolute": _file(t, str((tmp_path / "abs_escaped.txt").as_posix()))
        elif kind == "symlink":
            ti = tarfile.TarInfo("./link"); ti.type = tarfile.SYMTYPE; ti.linkname = str(tmp_path.parent); t.addfile(ti)
        else:
            ti = tarfile.TarInfo("./hard"); ti.type = tarfile.LNKTYPE; ti.linkname = "../../etc/passwd"; t.addfile(ti)
    arc = _tar(tmp_path / "bad.tgz", add)
    dest = tmp_path / "dest"; dest.mkdir()
    man, probs = sb.unpack_and_verify(arc, dest)
    assert man is None and probs and "nothing was extracted" in probs[-1]
    assert list(dest.iterdir()) == []                                     # not even the manifest was written
    assert not (tmp_path / "escaped.txt").exists() and not (tmp_path / "abs_escaped.txt").exists()


def test_plain_archive_still_unpacks(tmp_path):
    arc = _tar(tmp_path / "ok.tgz", lambda t: (_file(t, "./MANIFEST.json", b"{}"), _file(t, "./sub/a.txt", b"a")))
    dest = tmp_path / "dest"; dest.mkdir()
    man, probs = sb.unpack_and_verify(arc, dest)
    assert (dest / "sub" / "a.txt").read_bytes() == b"a" and not any("nothing was extracted" in p for p in probs)


def test_signup_recovers_from_business_id_collision_without_crossing_workspaces(app, monkeypatch):
    from operator_ai import buyer, tenancy

    for name in ("DEMO Same Name", "9", "東京", "x" * 300):
        candidate = buyer._slug(name)
        assert tenancy.ID_RX.fullmatch(candidate) and re.search(r"-[a-f0-9]{12}$", candidate)

    first = buyer._slug("DEMO Same Name")
    second = buyer._slug("DEMO Same Name")
    ids = iter([first, first, second])
    monkeypatch.setattr(buyer, "_slug", lambda name: next(ids))
    buyer._RL.clear()
    try:
        with TestClient(app) as client:
            def invite():
                return {"invite": buyer.new_invite("test", 7, "test"), "display": "Test",
                        "business": "DEMO Same Name", "username": "collision-" + uuid.uuid4().hex[:12],
                        "password": PW, "accept_terms": True}

            a, b = invite(), invite()
            for payload, expected in [(a, first), (b, second)]:
                client.cookies.clear()
                response = client.post("/api/signup", json=payload)
                assert response.status_code == 200
                assert response.json()["tenant"]["id"] == expected
            for name, other, tid in [(a["username"], b["username"], first), (b["username"], a["username"], second)]:
                assert tenancy.login_tenant(name)["id"] == tid
                with tenancy.use(tid):
                    assert db.q("SELECT id FROM users WHERE username=?", (name,), one=True)
                    assert not db.q("SELECT id FROM users WHERE username=?", (other,), one=True)

            # Bounded exhaustion releases the exact invite and the login claim.
            attempts = []
            monkeypatch.setattr(buyer, "_slug", lambda name: attempts.append(name) or first)
            c = invite()
            client.cookies.clear()
            blocked = client.post("/api/signup", json=c)
            assert blocked.status_code == 503 and len(attempts) == 5
            assert first not in blocked.text and not tenancy.login_tenant(c["username"])
            third = "isolated-" + uuid.uuid4().hex[:16]
            monkeypatch.setattr(buyer, "_slug", lambda name: third)
            retry = client.post("/api/signup", json=c)
            assert retry.status_code == 200 and retry.json()["tenant"]["id"] == third
            assert client.post("/api/signup", json=c).status_code != 200
    finally:
        buyer._RL.clear()


def test_provision_refuses_stale_workspace_lookup_before_any_setup(monkeypatch):
    from operator_ai import tenancy

    tid = "existing-" + uuid.uuid4().hex[:15]
    tenancy.provision(tid, "DEMO original")
    with monkeypatch.context() as race:
        race.setattr(tenancy, "get", lambda _: None)
        with pytest.raises(tenancy.TenantIdTaken):
            tenancy.provision(tid, "DEMO unrelated")
    assert tenancy.get(tid)["name"] == "DEMO original"


def test_non_collision_signup_failures_are_never_retried(monkeypatch):
    from operator_ai import buyer, tenancy

    calls = []

    def fail(*args, **kwargs):
        calls.append(args[0])
        raise tenancy.TenantError("Registration unavailable")

    monkeypatch.setattr(tenancy, "provision", fail)
    with pytest.raises(tenancy.TenantError, match="Registration unavailable"):
        buyer._provision_claimed("test", PW, "Test", "DEMO Same Name", "invite")
    assert len(calls) == 1
