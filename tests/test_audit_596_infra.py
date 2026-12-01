"""Audit of windows-local-setup 596beae5, infrastructure items 15, 16, 22, 24, 28 and 29 (health / ready / process lifecycle / env docs /
docs drift). One test group per item, named as the audit names them. Offline and deterministic: no model call, no network, no real
full disk (the free-space probe and the failing write are replaced), and every child process is a local `python -c sleep`.

  15 test_disk_full_honest                                   /ready 503 on low free space; writes answer 507 "storage full"
  16 test_no_orphan_children_after_shutdown                  the kb_pack builder a worker spawned ends when the app stops
  22 test_public_health_minimal                              no data path, ledger, cap, chunk count or model state for an anonymous caller
  24 test_env_vars_documented_and_test_switches_block_ready  docs/ENV_VARS.md names every variable the code reads; test switches fail /ready
  28 test_ready_while_index_builds                           the app answers before the index is built; /ready 503 "building index"
  29 test_docs_defaults_match_code                           the defaults the docs state are the defaults the code has"""
import collections, errno, json, re, sqlite3, subprocess, sys, threading, time
from pathlib import Path
from types import SimpleNamespace as NS

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
DOC = ROOT / "docs" / "ENV_VARS.md"


def _app():
    from operator_ai import app as A
    return A


def _client(role="owner"):
    """A started app. raise_server_exceptions=False: a crash is the 500 a browser would get, so the test reads the status code."""
    A = _app()
    c = TestClient(A.app, raise_server_exceptions=False); c.__enter__()
    if role: assert c.post("/api/auth/demo", json={"role": role}).status_code == 200
    return c


@pytest.fixture
def ready_ok(monkeypatch):
    """/ready with nothing wrong: workers reported, no cached answer carried in or out."""
    A = _app()
    monkeypatch.setattr(A, "_job_workers", lambda: (2, "self"))
    A._READY.update(at=0.0, body=None)
    yield A
    A._READY.update(at=0.0, body=None)


# ============================================================================================================== 15 disk full
_DU = collections.namedtuple("usage", "total used free")

def _disk(monkeypatch, free_mb):
    """The free-space probe: shutil.disk_usage answers `free_mb` for every path (a full or healthy data disk without a tmpfs)."""
    import shutil
    total = 50 * 2**30
    monkeypatch.setattr(shutil, "disk_usage", lambda p: _DU(total, total - free_mb * 2**20, free_mb * 2**20))


def test_disk_full_honest(ready_ok, monkeypatch):
    c = _client("owner")
    _disk(monkeypatch, 40 * 1024)                                   # control: 40 GB free
    r = c.get("/ready"); assert r.status_code == 200 and r.json()["ready"] is True, r.text
    assert c.post("/api/leads", json={"name": "TEST Disk Control", "email": "disk-control@example.invalid"}).status_code == 200

    _disk(monkeypatch, 0)                                           # the data disk is full
    r = c.get("/ready"); body = r.json()
    assert r.status_code == 503 and body["ready"] is False, body    # was 200 "ready" (or a reset connection) on a full disk
    assert body.get("status") == "storage_low" and "storage" in body["reason"].lower() and "THROTTLE_MIN_FREE_MB" in body["reason"], body
    for path, payload in (("/api/leads", {"name": "TEST Disk Full", "email": "disk-full@example.invalid"}),
                          ("/api/threads", {"title": "TEST disk full"}),
                          ("/api/uploads", {"name": "note.txt", "data_b64": "aGVsbG8="})):
        w = c.post(path, json=payload)
        assert w.status_code == 507, (path, w.status_code, w.text[:200])          # was 200 (probe only) / 500 (real disk)
        assert "storage full" in w.json()["detail"].lower() and "Traceback" not in w.text, (path, w.text[:200])
    for p in ("/health", "/healthz"):                              # liveness may stay liveness, but must not vouch for storage
        h = c.get(p); assert h.status_code == 200
        assert not re.search(r'"(storage|disk)[a-z_]*"\s*:\s*(true|"ok")', h.text), (p, h.text)

    _disk(monkeypatch, 40 * 1024)                                   # space is back: no restart needed
    assert c.get("/ready").status_code == 200
    assert c.post("/api/leads", json={"name": "TEST Disk Back", "email": "disk-back@example.invalid"}).status_code == 200


def test_disk_full_honest_low_space_floor_is_the_throttle_setting(ready_ok, monkeypatch):
    """Low (not yet full): /ready is 503 below THROTTLE_MIN_FREE_MB, and writes still work until the disk is actually full."""
    c = _client("owner")
    monkeypatch.setenv("THROTTLE_MIN_FREE_MB", "2048")
    _disk(monkeypatch, 1000)
    r = c.get("/ready"); assert r.status_code == 503 and r.json().get("status") == "storage_low", r.text
    assert c.post("/api/leads", json={"name": "TEST Low Not Full", "email": "low@example.invalid"}).status_code == 200
    _disk(monkeypatch, 4096)
    assert c.get("/ready").status_code == 200


def test_disk_full_honest_leads(ready_ok, monkeypatch):
    """The probe still sees space, the write itself fails (SQLite's own disk-full error): 507, not 500."""
    from operator_ai import db
    c = _client("owner"); real = db.x
    def full(sql, args=()):
        if "INSERT INTO leads" in sql: raise sqlite3.OperationalError("database or disk is full")
        return real(sql, args)
    monkeypatch.setattr(db, "x", full)
    w = c.post("/api/leads", json={"name": "TEST Enospc", "email": "enospc@example.invalid"})
    assert w.status_code == 507 and "storage full" in w.json()["detail"].lower(), (w.status_code, w.text[:200])


def test_disk_full_honest_uploads(ready_ok, monkeypatch):
    from operator_ai import threads
    c = _client("owner")
    def full(*a, **k): raise OSError(errno.ENOSPC, "No space left on device")
    monkeypatch.setattr(threads, "upload", full)
    w = c.post("/api/uploads", json={"name": "note.txt", "data_b64": "aGVsbG8="})
    assert w.status_code == 507 and "storage full" in w.json()["detail"].lower(), (w.status_code, w.text[:200])


def test_disk_full_honest_thread_post(ready_ok, monkeypatch):
    from operator_ai import threads
    c = _client("owner")
    tid = c.post("/api/threads", json={"title": "TEST enospc thread"}).json()["id"]
    def full(*a, **k): raise OSError(errno.ENOSPC, "No space left on device")
    monkeypatch.setattr(threads, "add_message", full)
    w = c.post(f"/api/threads/{tid}/messages", json={"text": "hello"})
    assert w.status_code == 507 and "storage full" in w.json()["detail"].lower(), (w.status_code, w.text[:200])


def test_disk_full_honest_other_errors_stay_500(ready_ok, monkeypatch):
    """Control: only a storage-full error becomes 507. Any other OSError is still the logged 500 with its ref."""
    from operator_ai import threads
    c = _client("owner")
    def boom(*a, **k): raise OSError(errno.EIO, "Input/output error")
    monkeypatch.setattr(threads, "upload", boom)
    w = c.post("/api/uploads", json={"name": "note.txt", "data_b64": "aGVsbG8="})
    assert w.status_code == 500 and w.json().get("ref"), (w.status_code, w.text[:200])


# ============================================================================================================== 16 orphan process
def _alive(p): return p.poll() is None

@pytest.fixture
def sleeper(monkeypatch, tmp_path):
    """kbstore.request_build with the builder replaced by a local `python -c sleep`: a real child process, started the way the app
    starts scripts/kb_pack.py (same Popen keywords), that would outlive the app for a minute if nothing ended it."""
    from operator_ai import kbstore, shutdown
    made = []; real = subprocess.Popen
    def popen(argv, **kw):
        assert "kb_pack.py" in " ".join(map(str, argv)) and "embeddings missing" in argv, argv
        kw.pop("cwd", None)
        p = real([sys.executable, "-c", "import time; time.sleep(60)"], **kw); made.append(p); return p
    monkeypatch.setattr(subprocess, "Popen", popen)
    monkeypatch.delenv("OPERATOR_KB_BUILDER", raising=False)
    monkeypatch.setitem(kbstore._REQ, "at", 0.0)
    yield kbstore, made, tmp_path
    for p in made:
        if _alive(p): p.kill()
        try: p.wait(timeout=10)
        except Exception: pass
    shutdown.reset()


def _gone(p, within=10.0):
    end = time.time() + within
    while time.time() < end:
        if not _alive(p): return True
        time.sleep(0.05)
    return False


def test_no_orphan_children_after_shutdown(sleeper):
    kbstore, made, data = sleeper
    A = _app()
    assert kbstore.request_build(data, "embeddings missing") is True and len(made) == 1
    child = made[0]; assert _alive(child)
    A._stop_background()                                            # what the app's shutdown handler runs
    assert _gone(child), f"the kb_pack builder (pid {child.pid}) is still running after the app's shutdown handler"


def test_no_orphan_children_after_shutdown_atexit_and_restart(sleeper):
    """The same stop runs at interpreter exit (a process that ends without the shutdown event), a finished child is forgotten, and
    a new start may spawn a builder again."""
    kbstore, made, data = sleeper
    assert kbstore.request_build(data, "embeddings missing") is True
    first = made[0]
    assert getattr(kbstore, "stop_children", None), "kbstore has no stop for the builders it spawned"
    assert kbstore.AT_EXIT_REGISTERED is True                        # atexit.register(stop_children) ran at import
    kbstore.stop_children()
    assert _gone(first) and kbstore.children() == []
    kbstore._REQ["at"] = 0.0
    assert kbstore.request_build(data, "embeddings missing") is True and len(made) == 2 and _alive(made[1])
    assert [p.pid for p in kbstore.children()] == [made[1].pid]
    kbstore.stop_children()
    assert _gone(made[1])


# ============================================================================================================== 22 info disclosure
def _leaks(text):
    from operator_ai import config
    bad = [str(config.DATA_DIR), str(config.DATA_DIR).replace("\\", "/"), str(config.DATA_DIR).replace("\\", "\\\\"), "persist_marker.json"]
    return [b for b in bad if b and b in text]


def test_public_health_minimal(monkeypatch):
    A = _app(); anon = _client(None)
    # 1. anonymous /health: liveness and the build, never where the data lives on the server
    h = anon.get("/health"); assert h.status_code == 200 and h.json()["ok"] is True
    assert not _leaks(h.text) and "path" not in (h.json().get("persist") or {}), h.text
    assert "boots" in (h.json().get("persist") or {})              # the redeploy-survival marker itself is kept

    # 2. anonymous /api/health in production: nothing about the ledger, the cap, the index or the model
    monkeypatch.setenv("OPERATOR_ENV", "production")
    monkeypatch.delenv("OPERATOR_DRAFT_PREVIEW_OPEN", raising=False)
    A._API_HEALTH.clear()
    r = anon.get("/api/health"); body = r.json()
    assert r.status_code == 200 and body.get("ok") is True
    assert set(body) <= {"ok"}, body
    for word in ("ledger", "cap_usd", "remaining_usd", "chunks", "embeddings", "llm", "blocked_reason", "supplier"):
        assert word not in r.text, (word, r.text[:300])


def test_public_health_minimal_owner_still_sees_detail(monkeypatch):
    from operator_ai import auth, db
    A = _app(); c = _client(None)
    with db.use(db.DB):
        auth.create_user("audit596-owner", "owner", "Audit Owner", pw="audit596-owner-password", demo=False)
    monkeypatch.setenv("OPERATOR_ENV", "production")
    A._API_HEALTH.clear()
    assert c.post("/api/auth/login", json={"username": "audit596-owner", "password": "audit596-owner-password"}).status_code == 200
    body = c.get("/api/health").json()
    assert "chunks" in body and "ai" in body and "ledger" in body["ai"], body
    A._API_HEALTH.clear()
    assert set(TestClient(A.app).get("/api/health").json()) <= {"ok"}   # and the owner's answer is never served to the next anonymous caller


def test_public_health_minimal_no_cap_without_a_ledger():
    """No spend ledger has been set up: the status must not show a $40 cap (or any cap) as if one were in force."""
    from operator_ai import ai_ledger, llm
    assert ai_ledger.health()["code"] == "ledger_missing"          # this test's data dir has no ledger
    led = llm.status(probe=False)["ledger"]
    assert led["health"] == "ledger_missing" and led["state"] == "HELD", led
    assert led.get("cap_usd") is None and led.get("remaining_usd") is None, led
    assert "40" not in json.dumps({k: led.get(k) for k in ("cap_usd", "remaining_usd", "unknown_usd")}), led


def test_public_health_minimal_owner_notes_carry_no_server_path(monkeypatch):
    from operator_ai import config, corpus, kb_sources
    c = _client("owner")
    inside = str(Path(config.DATA_DIR) / "kb" / "owner_notes" / "call-2026-10-20.md")
    docs = [{"doc_id": "owner-1to1-call", "title": "/workspace/refs/mbang_all/owner_call_2026-10-20.md", "visibility": kb_sources.OWNER_ONLY, "path": inside}]
    text = ("Pricing notes from the call. Source file /workspace/strategy/offer_and_bio_2026-10-18.md and the copy at "
            f"{inside}; also C:\\Users\\box\\notes\\pricing.txt. See https://example.com/a/b for the public page, and/or ask 1/2 the team.")
    monkeypatch.setattr(kb_sources, "list_documents", lambda *a, **k: list(docs))
    monkeypatch.setattr(corpus, "chunk_document", lambda d: [NS(title=d["title"], line_start=1, line_end=4, text=text)])
    r = c.get("/api/owner/notes?q=pricing"); assert r.status_code == 200, r.text
    raw = r.text
    assert "/workspace" not in raw and "C:\\\\Users" not in raw and "/home/" not in raw, raw
    assert not _leaks(raw), raw
    body = r.json(); res = body["results"][0]
    assert "owner_call_2026-10-20.md" in body["docs"][0] and "offer_and_bio_2026-10-18.md" in res["text"]   # the file names stay
    assert "Pricing notes from the call." in res["text"] and "https://example.com/a/b" in res["text"] and "and/or ask 1/2 the team" in res["text"]


# ============================================================================================================== 24 env vars
_PY_READ = re.compile(r"""(?:environ(?:\.get|\.setdefault|\.pop)?\s*[\(\[]\s*|getenv\s*\(\s*|\b_?(?:int_|bool_|float_)?env\w*\(\s*|_num\(\s*)["']([A-Z][A-Z0-9_]{2,})["']""")
_PY_IN = re.compile(r"""["']([A-Z][A-Z0-9_]{2,})["']\s+(?:not\s+)?in\s+(?:_?os\.)?environ""")
_SH_READ = re.compile(r"""\$\{([A-Z][A-Z0-9_]{2,}):?[-=?]""")

def _env_reads():
    """{NAME: 'file:line'} for every environment variable read in operator_ai/ and scripts/: os.environ[...] / .get / .setdefault,
    os.getenv, the *_env(...) helpers, and ${NAME:-default} in the shell scripts."""
    out = {}
    for d in ("operator_ai", "scripts"):
        for p in sorted((ROOT / d).rglob("*")):
            if p.suffix not in (".py", ".sh") or "__pycache__" in p.parts: continue
            for i, line in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                pats = (_PY_READ, _PY_IN) if p.suffix == ".py" else (_SH_READ,)
                for pat in pats:
                    for m in pat.finditer(line): out.setdefault(m.group(1), f"{p.relative_to(ROOT).as_posix()}:{i}")
    return out


def _doc_rows():
    """{NAME: row text} from the tables of docs/ENV_VARS.md (first cell is `NAME`)."""
    rows = {}
    for line in DOC.read_text(encoding="utf-8").splitlines():
        m = re.match(r"^\|\s*`([A-Z][A-Z0-9_]+)`\s*\|(.*)\|\s*$", line)
        if m: rows[m.group(1)] = m.group(2)
    return rows


def test_env_vars_documented_and_test_switches_block_ready(ready_ok, monkeypatch):
    # 1. every variable the code reads is in docs/ENV_VARS.md with a default cell and a purpose
    reads = _env_reads(); assert len(reads) > 300, len(reads)       # the scan itself works (about 400 names at 596beae5)
    assert DOC.is_file(), "docs/ENV_VARS.md does not exist"
    rows = _doc_rows()
    missing = sorted(n for n in reads if n not in rows)
    assert not missing, f"{len(missing)} environment variables are read in code but not in docs/ENV_VARS.md: " + ", ".join(f"{n} ({reads[n]})" for n in missing[:40])
    thin = sorted(n for n in reads if len([c for c in rows[n].split("|") if c.strip()]) < 2 or len(rows[n].split("|")[-1].strip()) < 12)
    assert not thin, f"rows without a default cell and a one-line purpose: {thin[:20]}"
    for name in ("OPERATOR_SECRET_KEY", "OPERATOR_ALLOWED_ORIGINS", "OPERATOR_DRAFT_PREVIEW_OPEN", "OPERATOR_LLM_STUB", "THROTTLE_MIN_FREE_MB"):
        assert name in rows, name
    assert "/ready" in rows["OPERATOR_DRAFT_PREVIEW_OPEN"] and "/ready" in rows["OPERATOR_LLM_STUB"]
    assert "required" in rows["OPERATOR_SECRET_KEY"].lower()

    # 2. /ready fails in production while a test switch is on
    _switches_block_ready(monkeypatch)


def test_env_vars_documented_and_test_switches_block_ready_in_production(ready_ok, monkeypatch):
    """The /ready half on its own (it fails on 596beae5 for its own reason, whatever the state of the doc)."""
    _switches_block_ready(monkeypatch)


def _switches_block_ready(monkeypatch):
    c = _client(None)
    monkeypatch.delenv("OPERATOR_DRAFT_PREVIEW_OPEN", raising=False); monkeypatch.delenv("OPERATOR_LLM_STUB", raising=False)
    monkeypatch.setenv("OPERATOR_ENV", "production")
    assert c.get("/ready").status_code == 200, c.get("/ready").text      # control: production, no switch
    for name in ("OPERATOR_DRAFT_PREVIEW_OPEN", "OPERATOR_LLM_STUB"):
        monkeypatch.setenv(name, "1")
        r = c.get("/ready"); body = r.json()
        assert r.status_code == 503 and body["ready"] is False, (name, body)   # was 200: a test switch left on in production still read "ready"
        assert body.get("status") == "test_switch_on" and name in body["reason"], (name, body)
        monkeypatch.delenv(name)
        assert c.get("/ready").status_code == 200, name
    monkeypatch.delenv("OPERATOR_ENV")                                   # outside production the switches are what tests and staging use
    monkeypatch.setenv("OPERATOR_DRAFT_PREVIEW_OPEN", "1"); monkeypatch.setenv("OPERATOR_LLM_STUB", "1")
    assert c.get("/ready").status_code == 200


def test_env_vars_documented_and_test_switches_block_ready_secret_key_required(monkeypatch):
    """google_signin._sign: OPERATOR_SECRET_KEY or nothing. No fallback to the Google client secret, none to the literal "opai"."""
    import hashlib, hmac
    from operator_ai import google_signin as G
    monkeypatch.setenv("OPERATOR_GOOGLE_CLIENT_ID", "cid.apps.googleusercontent.com"); monkeypatch.setenv("OPERATOR_GOOGLE_CLIENT_SECRET", "client-secret-x")
    monkeypatch.setenv("OPERATOR_PUBLIC_URL", "https://app.example.test"); monkeypatch.delenv("GOOGLE_OAUTH_READY", raising=False)
    monkeypatch.delenv("OPERATOR_SECRET_KEY", raising=False)
    with pytest.raises(RuntimeError, match="OPERATOR_SECRET_KEY"): G._sign("state.nonce")     # was: signed with the client secret
    assert G.configured() is False and G.enabled() is False                                    # feature off, not half on
    chk = G.oauth_check(); assert chk["button_shown"] is False and chk.get("secret_key_set") is False
    assert any("OPERATOR_SECRET_KEY" in n for n in chk["notes"]), chk["notes"]
    c = TestClient(_app().app); c.__enter__()
    r = c.get("/api/auth/google/start", follow_redirects=False)
    assert r.status_code == 302 and "google=off" in r.headers["location"] and "accounts.google.com" not in r.headers["location"]
    forged = "s.n.v.signin." + str(int(time.time()))
    for key in (b"client-secret-x", b"opai"):                    # a cookie signed with either old fallback key is not accepted
        req = NS(cookies={G.COOKIE: forged + "." + hmac.new(key, forged.encode(), hashlib.sha256).hexdigest()[:32]})
        assert G._read_cookie(req) is None
    monkeypatch.setenv("OPERATOR_SECRET_KEY", "a-real-signing-key")
    assert G.configured() and G.enabled()
    want = hmac.new(b"a-real-signing-key", b"state.nonce", hashlib.sha256).hexdigest()[:32]
    assert G._sign("state.nonce") == want
    for key in (b"client-secret-x", b"opai"):
        req = NS(cookies={G.COOKIE: forged + "." + hmac.new(key, forged.encode(), hashlib.sha256).hexdigest()[:32]})
        assert G._read_cookie(req) is None
    good = NS(cookies={G.COOKIE: forged + "." + G._sign(forged)})
    assert G._read_cookie(good) == {"state": "s", "nonce": "n", "verifier": "v", "intent": "signin"}


# ============================================================================================================== 28 index build at start
def test_ready_while_index_builds(ready_ok, monkeypatch):
    from operator_ai import index
    A = ready_ok
    monkeypatch.setenv("OPERATOR_ENV", "production")
    monkeypatch.delenv("OPERATOR_DRAFT_PREVIEW_OPEN", raising=False); monkeypatch.delenv("OPERATOR_LLM_STUB", raising=False)
    monkeypatch.delenv("RENDER", raising=False); monkeypatch.delenv("OPERATOR_INDEX_BACKGROUND", raising=False)
    real = index.get_index; go = threading.Event(); calls = []
    BUILD_S = 4.0
    def slow_build(*a, **k):                                      # a cold build: minutes on a fresh production disk, 4 s here
        calls.append(threading.current_thread().name)
        if not go.is_set(): go.wait(BUILD_S)
        return real(*a, **k)
    monkeypatch.setattr(index, "get_index", slow_build)
    c = TestClient(A.app, raise_server_exceptions=False)
    t0 = time.time()
    try:
        c.__enter__()                                             # the startup handlers: after this the port is open
        opened = time.time() - t0
        assert opened < BUILD_S - 1.0, f"the app only started answering after {opened:.1f} s: startup waited for the index build"
        h = c.get("/health"); assert h.status_code == 200 and h.json()["ok"] is True     # liveness answers during the build
        r = c.get("/ready"); body = r.json()
        assert r.status_code == 503 and body["ready"] is False, body
        assert body.get("status") == "building_index" and "building index" in body["reason"].lower(), body
        assert time.time() - t0 < BUILD_S, "the /ready answer itself waited for the build"
        go.set()                                                   # the build finishes
        end = time.time() + 20
        while time.time() < end and A.index_build_state()["state"] != "ready": time.sleep(0.05)
        assert A.index_build_state()["state"] == "ready", A.index_build_state()
        r = c.get("/ready"); assert r.status_code == 200 and r.json()["ready"] is True, r.text
    finally:
        go.set()
        try: c.__exit__(None, None, None)
        except Exception: pass


def test_ready_while_index_builds_failed_build_is_said(ready_ok, monkeypatch):
    """A build that raises must not leave /ready on 'building index' for ever, and must not read as ready."""
    A = ready_ok
    A._INDEX_BUILD.update(state="failed", error="FileNotFoundError", since=time.time())
    try:
        r = TestClient(A.app).get("/ready"); body = r.json()
        assert r.status_code == 503 and body.get("status") == "index_failed" and "FileNotFoundError" in body["reason"], body
    finally: A._INDEX_BUILD.update(state="ready", error=None)


def test_ready_while_index_builds_tests_and_dev_keep_the_blocking_start(monkeypatch):
    """Outside production the index is still loaded before the first request (what every other test relies on)."""
    A = _app()
    monkeypatch.delenv("OPERATOR_ENV", raising=False); monkeypatch.delenv("OPERATOR_INDEX_BACKGROUND", raising=False)
    assert A.index_in_background() is False
    monkeypatch.setenv("OPERATOR_ENV", "production"); monkeypatch.delenv("RENDER", raising=False)
    assert A.index_in_background() is True
    monkeypatch.setenv("OPERATOR_INDEX_BACKGROUND", "0"); assert A.index_in_background() is False
    monkeypatch.delenv("OPERATOR_ENV"); monkeypatch.setenv("OPERATOR_INDEX_BACKGROUND", "1"); assert A.index_in_background() is True


def test_ready_while_index_builds_health_timer_and_docs_agree():
    """The systemd health timer restarts after OPERATOR_WD_FAILS missed /health answers; the docs say what a cold start looks like."""
    timer = (ROOT / "deploy" / "systemd" / "operator-ai-health.timer").read_text(encoding="utf-8")
    hc = (ROOT / "deploy" / "healthcheck.sh").read_text(encoding="utf-8")
    assert "OnBootSec=3min" in timer and "OnUnitActiveSec=30s" in timer and '"$BASE/health"' in hc and "OPERATOR_WD_FAILS:-4" in hc
    for doc in ("docs/DEPLOYMENT_LINUX.md", "deploy/README.md"):
        t = (ROOT / doc).read_text(encoding="utf-8")
        assert "building index" in t and "OPERATOR_INDEX_BACKGROUND" in t, doc


# ============================================================================================================== 29 docs drift
def _code_default(rel, name):
    """The default the code gives `name` in file `rel`: the second argument of its environ.get / _env call, as written."""
    src = (ROOT / rel).read_text(encoding="utf-8")
    m = re.search(r"""(?:environ\.get|_env)\(\s*["']""" + re.escape(name) + r"""["']\s*,\s*["']([^"']*)["']""", src)
    assert m, f"{name}: no string default found in {rel}"
    return m.group(1)


def test_docs_defaults_match_code(monkeypatch):
    from operator_ai import config
    dep = (ROOT / "docs" / "DEPLOYMENT_LINUX.md").read_text(encoding="utf-8")
    lrr = (ROOT / "docs" / "LINUX_RUNTIME_REQUIREMENTS.md").read_text(encoding="utf-8")
    secrets_default = _code_default("operator_ai/config.py", "OPERATOR_SECRETS_FILE")
    ocr_default = _code_default("operator_ai/threads.py", "OPERATOR_OCR_PY")
    monkeypatch.delenv("OPERATOR_SECRETS_FILE", raising=False)
    assert Path(secrets_default) == Path(config._env("OPERATOR_SECRETS_FILE", secrets_default))

    # the code no longer has a /home/box default for the OCR python or anything else in the package
    assert "/home/box" not in ocr_default, ocr_default
    hits = [f"{p.relative_to(ROOT).as_posix()}:{i}" for p in sorted((ROOT / "operator_ai").rglob("*.py"))
            for i, l in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1) if "/home/box" in l]
    assert not hits, hits

    # DEPLOYMENT_LINUX.md: the defaults it states for the secrets file and the OCR python are the code's
    assert "/home/box/.config/growthops/secrets.env" not in dep, "DEPLOYMENT_LINUX.md still cites the old SECRETS_FILE default"
    assert "/home/box/.venvs/ocr" not in dep and "/home/box/.venvs/ocr" not in lrr, "the old OCR default is still documented"
    assert not re.search(r"agent_ops\.py`?\s+`?YTDLP", dep), "DEPLOYMENT_LINUX.md still cites a /home/box YTDLP default in agent_ops.py"
    row = {m.group(1): m.group(0) for m in re.finditer(r"^\|\s*`([A-Z_]+)`[^\n]*$", dep, re.M)}
    assert ocr_default in row["OPERATOR_OCR_PY"], row["OPERATOR_OCR_PY"]
    xai = next(l for l in dep.splitlines() if l.startswith("| `XAI_API_KEY` or `OPERATOR_SECRETS_FILE`"))
    assert secrets_default in xai, xai
    assert f"`{_code_default('operator_ai/config.py', 'OPERATOR_PORT')}`" in row["OPERATOR_PORT"]
    # the YTDLP statement that replaces it is true: the app reads OPERATOR_YTDLP only; no default path in operator_ai
    assert "OPERATOR_YTDLP" in dep
    assert not re.search(r"""["']/[^"']*yt-dlp["']""", (ROOT / "operator_ai" / "agent_ops.py").read_text(encoding="utf-8"))

    # docs/ENV_VARS.md states the same defaults as the code for the variables this audit names
    rows = _doc_rows()
    for rel, name in (("operator_ai/config.py", "OPERATOR_SECRETS_FILE"), ("operator_ai/threads.py", "OPERATOR_OCR_PY"),
                      ("operator_ai/config.py", "OPERATOR_PORT"), ("operator_ai/throttle.py", "THROTTLE_MIN_FREE_MB"),
                      ("operator_ai/app.py", "OPERATOR_READY_MIN_DISK_MB"), ("operator_ai/config.py", "OPERATOR_LLM_TIMEOUT"),
                      ("operator_ai/kbstore.py", "OPERATOR_KB_BUILDER"), ("operator_ai/auth.py", "OPERATOR_SESSION_DAYS")):
        d = _code_default(rel, name)
        assert f"`{d}`" in rows[name].split("|")[0], (name, d, rows[name])

    # the release checklist says plainly what has never been run
    said = [p.name for p in list((ROOT / "docs").glob("*CHECKLIST*.md")) + [ROOT / "docs" / "RELEASE_RUNBOOK.md"]
            if re.search(r"Docker image has never been built", p.read_text(encoding="utf-8"))
            and re.search(r"Shape A has never run on a real host", p.read_text(encoding="utf-8"))]
    assert "RELEASE_RUNBOOK.md" in said and "PRODUCTION_FLIP_CHECKLIST.md" in said, said
