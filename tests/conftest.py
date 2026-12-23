import os, sys, tempfile
_tmp = tempfile.mkdtemp(prefix="opai_test_")
os.environ["OPERATOR_DATA_DIR"] = _tmp            # never touch the live data dir
os.environ.setdefault("OPERATOR_KB_DIR", os.path.join(_tmp, "kb"))   # R12: the suite's KB is its own (empty) dir, named explicitly, so a gate run that sets OPERATOR_KNOWLEDGE_STORE does not pull the full live library into every test
os.environ.setdefault("OPERATOR_DEMO_DB", os.path.join(_tmp, "operator.db"))   # older test files: one file (tests/test_demo_split.py splits it)
os.environ.setdefault("OPERATOR_AGENTPC_BASE", os.path.join(_tmp, "agentpc-off"))   # agentpc-v1: suite never touches a real member-computer base
os.environ["OPERATOR_AD_CAPS_DEFAULT"] = '{"max_daily_budget": 1000000, "max_increase_pct": 1000000, "max_changes_per_day": 200}'   # legacy tests; test_spend_guard sets strict caps
os.environ["OPERATOR_DISABLE_LLM"] = "1"          # offline + deterministic: exercises the fallback paths
os.environ.setdefault("OPERATOR_UPKEEP", "0")    # P9 addendum O3: no automatic backup / drill / store verify loop in the suite (tests call operator_ai.upkeep directly)
os.environ.setdefault("OPERATOR_TEMPLATE_FALLBACK", "1")   # stress test 12 Nov: builds refuse when AI is off; the offline suite keeps template mode (tests/test_copy_gate.py unsets it)
os.environ.setdefault("OPERATOR_PW_ITERATIONS", "1000")   # G3: fast password hashing offline (auth clamps to 600,000 on a public host)
os.environ.setdefault("OPERATOR_GOOGLE_SENSITIVE_SCOPES", "1")   # G28: older tests connect Calendar/Gmail/Sheets/Ads; tests/test_addendum_g_data_a11y.py unsets it
os.environ.setdefault("OPERATOR_DRAFT_PREVIEW_OPEN", "1")   # launch v2 CP-01: older tests preview drafts anonymously; tests/test_lockdown.py unsets it
os.environ.setdefault("OPERATOR_PAYWALL", "0")   # t909u: older suites use free member workspaces; tests/test_paywall_t909u.py turns the paywall on
os.environ.setdefault("OPERATOR_SECRET_KEY", "test-only-state-signing-key")   # audit 596 item 24: Google sign-in needs a signing key (no fallback); tests/test_audit_596_infra.py unsets it
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import atexit, shutil as _shutil
atexit.register(_shutil.rmtree, _tmp, True)       # don't leave a data dir in /tmp for every test run

# ent-v1: pytest used to exit 134 ("terminate called without an active exception"): daemon threads (job queue, agent turns,
# embeddings) were still writing to the temp data dir while atexit deleted it and the interpreter tore down native libraries
# under them. After the session ends we delete the temp dir and leave with pytest's own exit status, skipping that teardown.
_EXIT = {"status": 0}
def pytest_sessionfinish(session, exitstatus):
    _EXIT["status"] = int(exitstatus)
def pytest_unconfigure(config):
    if os.environ.get("OPERATOR_TEST_HARD_EXIT", "1") == "1":
        import sys as _sys
        try: _sys.stdout.flush(); _sys.stderr.flush()
        except Exception: pass
        _shutil.rmtree(_tmp, True)
        os._exit(_EXIT["status"])


# hardening2: approving an ad change needs a person's tap on that exact card (spend_guard.human_tap), which only the HTTP
# decide routes open. Older feature tests call decide() straight from Python to stand for "the owner tapped Approve", so
# this test-only fixture opens that tap around those direct calls. tests/test_spend_guard.py marks itself real_guard and
# runs with the production behaviour (no tap -> refused).
import pytest as _pytest

@_pytest.fixture(autouse=True)
def _paid_plans_open_in_tests(monkeypatch):
    # Launch FINAL A-3 closes member top-ups/subscriptions unless OPERATOR_PAID_PLANS_OPEN=1. The billing suites test the open path;
    # tests/test_launch_final_section_a.py removes this to prove the closed one.
    monkeypatch.setenv("OPERATOR_PAID_PLANS_OPEN", "1")
    # CM d2: paid checkout also needs the trader details + recorded legal review; billing suites assume those are done.
    # tests/test_cm_d2_legal_gate.py restores the real check (legal._checkout_ready).
    try:
        from operator_ai import legal as _legal
        monkeypatch.setattr(_legal, "checkout_ready", lambda: (True, []))
    except Exception: pass
    yield

@_pytest.fixture(autouse=True)
def _owner_tap_for_direct_decides(request, monkeypatch):
    if request.node.get_closest_marker("real_guard"):
        yield; return
    try:
        from operator_ai import spend_guard as SG, meta_ads, exec_hub, db as _db
    except Exception:
        yield; return
    def wrap(fn, refmaker, usermaker):
        def inner(*a, **kw):
            if SG._TAP.get(): return fn(*a, **kw)
            with SG.human_tap(usermaker(*a, **kw), "test", refmaker(*a, **kw)):
                return fn(*a, **kw)
        inner.__wrapped__ = fn
        return inner
    def _u(a, kw, i):
        u = a[i] if len(a) > i else kw.get("user") or kw.get("u")
        return u if isinstance(u, dict) else {"username": str(u or "owner"), "role": "owner"}
    monkeypatch.setattr(meta_ads, "decide", wrap(meta_ads.decide, lambda *a, **k: f"meta:{a[0]}", lambda *a, **k: _u(a, k, 2)))
    monkeypatch.setattr(exec_hub, "decide", wrap(exec_hub.decide, lambda *a, **k: f"ex:{a[0]}", lambda *a, **k: _u(a, k, 2)))
    monkeypatch.setattr(_db, "decide", wrap(_db.decide, lambda *a, **k: f"queue:{a[0]}",
                                            lambda *a, **k: {"username": str(a[2] if len(a) > 2 else k.get("by", "owner")), "role": "owner"}))
    yield

@_pytest.fixture(autouse=True)
def _pre_t941u_setup_tap(request, monkeypatch):
    # t941u: internal setup writes now run without a tap in production (exec_hub.SETUP_RUNS_NOW). The suites written before that
    # assert the old one-tap flow for every write; they keep it here. Tests of the new policy are marked setup_runs_now.
    if request.node.get_closest_marker("setup_runs_now"):
        yield; return
    try:
        from operator_ai import exec_hub as _eh
        monkeypatch.setattr(_eh, "SETUP_RUNS_NOW", False)
    except Exception: pass
    yield

def pytest_configure(config):
    config.addinivalue_line("markers", "setup_runs_now: t941u policy: internal setup writes run without a tap")
    config.addinivalue_line("markers", "real_guard: run with the production spend approval guard (no test tap)")
    config.addinivalue_line("markers", "browser: needs a local Chromium (Playwright); skipped when none can launch")

@_pytest.hookimpl(optionalhook=True)
def pytest_xdist_make_scheduler(config, log):
    """File isolation gives each test file its own data dir. xdist's default 'load' interleaves files on one worker, so a
    later file's directory lands under a test that is still running (missing tables, a stale /ready body, a Chrome dial
    blamed on the wrong test). Group by file unless the run asked for a different --dist.

    optionalhook: pytest-xdist is not in requirements.lock. Without this mark, pytest 9 refuses to collect the suite
    (unknown hook pytest_xdist_make_scheduler) on a clean install. When xdist is installed the hook still runs."""
    if config.getvalue("dist") != "load":
        return None
    from xdist.scheduler.loadfile import LoadFileScheduling
    return LoadFileScheduling(config, log)


# Shared-process isolation (2026-11-09). When several test files share one pytest process, each file now gets what it has when it runs
# alone: its own data dir and databases, the environment as it was after collection, and no background loop left over from an earlier file.
# A single-file run skips all of this, so per-file behaviour is unchanged. The recurring loops stay off in a shared run (a leftover thread
# ticking the next file's database is exactly the pollution this removes); their ticks are tested by calling them directly.
_ISO = {"multi": False, "env": None, "n": 0}

def pytest_collection_finish(session):
    _ISO["multi"] = len({str(i.fspath) for i in session.items}) > 1
    _ISO["env"] = dict(os.environ)

def _iso_set_paths(root):
    from pathlib import Path
    from operator_ai import config, db
    root = Path(root); root.mkdir(parents=True, exist_ok=True)
    os.environ["OPERATOR_DATA_DIR"] = str(root); os.environ["OPERATOR_DEMO_DB"] = str(root / "operator.db")
    prev = _ISO.get("root") or Path(_tmp)
    for name, m in list(sys.modules.items()):   # every path a module worked out at import from the previous data dir (ROOT, QUEUE, LIVE, ERR_LOG...)
        if not name.startswith("operator_ai") or m is None: continue
        for attr, val in list(vars(m).items()):
            if isinstance(val, Path) and val.is_relative_to(prev): setattr(m, attr, root / val.relative_to(prev))
    _ISO["root"] = root
    config.DATA_DIR = root; db.DB = root / "operator.db"; db.DEMO_DB = root / "operator.db"

def _iso_quiet_loops():
    """No recurring background loop in a shared run; the job workers are stopped and restarted per file by the app's own startup."""
    import importlib
    for mod, attr in (("agent_schedules", "start"), ("goals", "start_ticker"), ("api_v3", "start_scheduler"), ("app", "_start_ops_worker")):
        m = importlib.import_module("operator_ai." + mod); real = getattr(m, attr)
        if getattr(real, "_iso_quiet", False): continue
        def noop(*a, **k): return None
        noop._iso_quiet = True; noop.__wrapped__ = real   # inspect.getsource still reads the real function
        setattr(m, attr, noop)

def _iso_stop_workers():
    from operator_ai import jobs, leader
    jobs.stop(); jobs._workers.clear(); jobs._stop.clear()
    try: leader.release()
    except Exception: pass
    leader._state["started"] = False

# Many tests switch time.sleep off (monkeypatch) so a retry doesn't really wait. That is the one time module of the whole process, so a
# background loop that woke meanwhile ("while True: time.sleep(15); sweep()") span with no pause and starved the test: 0.3 s became
# 22 minutes in a one-process run (2026-12-23). These loops keep the real sleep; everything else gets the test's.
_LOOP_THREADS = {"agent-stall-monitor", "flows-worker", "owner-command-refresh", "browser-reaper", "leader-wait", "leader-fallback"}
def _install_loop_safe_sleep():
    import threading, time
    real, orig = time.sleep, _pytest.MonkeyPatch.setattr
    def setattr_(self, target, name, *a, **kw):
        if target is time and name == "sleep" and a and callable(a[0]):
            fake = a[0]
            def sleep(s): return (real if threading.current_thread().name in _LOOP_THREADS else fake)(s)
            a = (sleep, *a[1:])
        return orig(self, target, name, *a, **kw)
    _pytest.MonkeyPatch.setattr = setattr_
_install_loop_safe_sleep()


@_pytest.fixture(scope="module", autouse=True)
def _file_isolation():
    if not _ISO["multi"]:
        yield; return
    os.environ.clear(); os.environ.update(_ISO["env"]); os.environ["OPERATOR_FLOWS_WORKER"] = "0"
    _ISO["n"] += 1
    _iso_stop_workers(); _iso_set_paths(os.path.join(_tmp, f"file{_ISO['n']}")); _iso_quiet_loops()
    oc = sys.modules.get("operator_ai.owner_command")
    if oc is not None: oc._MEMO.update(ver=-1, at=0.0, out=None)   # its 5-second answer memo would otherwise carry over from the previous file
    app = sys.modules.get("operator_ai.app")
    if app is not None:   # a cached ready:true from the previous file must not answer this file's /ready
        if hasattr(app, "_READY"): app._READY.update(at=0.0, body=None, code=200)
        if hasattr(app, "_READYZ"): app._READYZ.update(at=0.0, body=None)
    cfg = sys.modules.get("operator_ai.config")
    if cfg is not None: cfg.DISABLE_LLM = os.environ.get("OPERATOR_DISABLE_LLM") == "1"
    llm = sys.modules.get("operator_ai.llm")
    if llm is not None: llm._OFF.on, llm._DEMO.on = False, None   # a file that switched the model off for its own tests doesn't switch it off for the rest of the run
    yield
    _iso_stop_workers()


# Launch v2 CP-01: POST /api/auth/demo is deleted from the app. Older tests signed in a seeded pitch user through it; this TEST-ONLY
# shim keeps them working by minting that session directly (exactly what the route used to do). It never exists in the product,
# and tests/test_lockdown.py proves the real app answers 404 for the old path.
def _install_demo_signin_shim():
    import httpx
    from starlette.testclient import TestClient as _TC
    _orig = _TC.post
    def post(self, url, *a, **kw):
        if str(url).split("?")[0] != "/api/auth/demo" or getattr(self, "real_demo_route", False):
            return _orig(self, url, *a, **kw)
        from operator_ai import auth, db
        body = kw.get("json") or {}
        role = body.get("role", "owner") if isinstance(body, dict) else None
        req = httpx.Request("POST", "http://testserver/api/auth/demo")
        if not isinstance(role, str) or role not in auth.ROLES: return httpx.Response(400, json={"detail": "bad role"}, request=req)
        with db.use(db.DEMO_DB if db.split() else db.DB):
            db.init()
            u = db.q("SELECT * FROM users WHERE role=? AND demo=1 ORDER BY id LIMIT 1", (role,), one=True)
            if not u: return httpx.Response(403, json={"detail": "no seeded user for that role"}, request=req)
            t = auth._session(u)
        self.cookies.set("opai_session", t)
        return httpx.Response(200, json={"ok": True}, request=req, headers={"set-cookie": f"opai_session={t}; Path=/"})
    _TC.post = post
_install_demo_signin_shim()


# Launch day P0-09: the app refuses a signed-in write that doesn't repeat the opai_csrf cookie in X-CSRF-Token
# (operator_ai/csrf_guard.py). The web app sends it on every write (web/src/lib/csrf.ts). This TEST-ONLY helper makes the test
# client do the same, so the suites keep testing the routes rather than the guard. It never touches Origin, Referer or
# Sec-Fetch-Site (a cross-site request is still refused), it keeps a token header the test set itself, and a client with
# `csrf_raw = True` gets nothing added (tests/test_p0_09_csrf.py proves the guard that way).
def _install_csrf_echo():
    import re as _re
    import httpx
    from starlette.testclient import TestClient as _TC
    _orig = _TC.request
    _TOK = "test-client-csrf-token-0123456789abcdefghij"
    def request(self, method, url, *a, **kw):
        if str(method).upper() in ("POST", "PUT", "PATCH", "DELETE") and not getattr(self, "csrf_raw", False):
            h = httpx.Headers(kw.get("headers") or {})
            if "x-csrf-token" not in h:
                ck = h.get("cookie")
                if ck is not None:   # the test wrote its own Cookie header: put the token beside it
                    m = _re.search(r"(?:^|;\s*)opai_csrf=([^;]+)", ck)
                    tok = m.group(1) if m else _TOK
                    if not m: h["cookie"] = (ck + "; " if ck.strip() else "") + "opai_csrf=" + tok
                else:
                    try: tok = self.cookies.get("opai_csrf")
                    except Exception: tok = None   # the same name on two paths: start again with one
                    if not tok or len(tok) < 32:
                        try: self.cookies.delete("opai_csrf")
                        except Exception: pass
                        tok = _TOK; self.cookies.set("opai_csrf", tok)
                h["x-csrf-token"] = tok
                kw["headers"] = h
        return _orig(self, method, url, *a, **kw)
    _TC.request = request
_install_csrf_echo()


@_pytest.fixture(autouse=True)
def _review_gated_providers_ready_in_tests(monkeypatch):
    # Launch FINAL A-4 keeps Google and TikTok Ads "Coming soon" until OPERATOR_PROVIDERS_READY names them (O-2 done).
    # The OAuth suites test the connected path; tests/test_launch_final_a4_connectors.py removes this to prove the gate.
    # sweep t981u: Figma, ClickFunnels and Square are gated the same way, and Google Calendar / Ads are off unless OPERATOR_GOOGLE_AREAS
    # names them; tests/test_sweep_t981u_connections.py removes both to prove the defaults.
    monkeypatch.setenv("OPERATOR_PROVIDERS_READY", "google,tiktok,figma,clickfunnels,square")
    monkeypatch.setenv("OPERATOR_GOOGLE_AREAS", "sheets,email_send,booking,google_ads")



@_pytest.fixture(autouse=True)
def _platform_mail_dns_in_tests(monkeypatch):
    # JI-10: platform sending is fail-closed on the sender domain's SendGrid DNS. Tests never touch real DNS: every domain answers with
    # SendGrid DKIM + return-path records and the event-webhook key is present, so suites that send keep their behaviour.
    # tests/test_ji10_platform_mail_readiness.py replaces DNS and the env to prove each BLOCKED case.
    from operator_ai import readiness as _rd
    def _dns(name, rtype, timeout=3.0):
        n = str(name).lower()
        if rtype == "CNAME" and n.split(".", 1)[0] in ("s1", "s2") and "._domainkey." in n: return [n.split(".", 1)[0] + ".domainkey.u1.wl.sendgrid.net."]
        if rtype == "CNAME": return ["u1.wl.sendgrid.net."]
        return []
    monkeypatch.setattr(_rd, "DNS", _dns)
    if not os.environ.get("SENDGRID_EVENT_PUBLIC_KEY"): monkeypatch.setenv("SENDGRID_EVENT_PUBLIC_KEY", "test-event-key")
    _rd._MAIL_CACHE.clear()
    yield
    _rd._MAIL_CACHE.clear()


@_pytest.fixture
def lead_auto_add_on(monkeypatch):
    # JI-04: found leads are "suggested" until a member approves each one (lead_search.auto_add() defaults to False). Suites that test what
    # happens AFTER a lead is in Leads (openers, goal steps, follow-ups) use this: the owner's "Add found leads automatically" switch on.
    # The suppression / fail-closed / opt-out checks still run. tests/test_ji04_lead_auto_add_off.py proves the default.
    from operator_ai import lead_search as _ls
    monkeypatch.setattr(_ls, "auto_add", lambda: True)
    yield


# G1.3 (v5): no test opens a socket to a real network host. Loopback stays open (local fake servers, the gate's 127.0.0.1:9 proxy
# trick; the in-process TestClient uses no socket at all). A blocked call raises "real network call blocked in tests"; because code
# under test often swallows network errors, each attempt is also recorded and the autouse fixture fails the test at teardown.
import socket as _socket, ipaddress as _ipaddress, asyncio as _asyncio

class _NetGuard:
    MSG = "real network call blocked in tests"
    LOCAL = {"localhost", "testserver", "", "0.0.0.0", "::"}
    def __init__(self): self.violations = []
    def local(self, host):
        if isinstance(host, (bytes, bytearray)): host = host.decode("ascii", "replace")
        h = str(host or "").strip().strip("[]").lower().split("%", 1)[0]
        if h in self.LOCAL or h.endswith(".localhost"): return True
        try: return _ipaddress.ip_address(h).is_loopback
        except ValueError: return False
    def check(self, address, how):
        if not isinstance(address, tuple) or not address: return      # AF_UNIX path, Bluetooth...: not an internet host
        if self.local(address[0]): return
        what = f"{how} -> {address[0]}:{address[1] if len(address) > 1 else ''} [{self.origin()}]"
        self.violations.append(what)
        raise RuntimeError(f"{self.MSG}: {what}")
    def origin(self):
        """Who tried: the thread's name and the nearest product / test frames. A call from a background thread started by an EARLIER test
        fails whichever test is running when it fires, so the blamed test alone does not say where to look."""
        import sys, threading
        t = threading.current_thread(); out = []
        f = sys._getframe(2)
        while f is not None and len(out) < 4:
            fn = f.f_code.co_filename.replace(chr(92), "/")
            if ("/operator_ai/" in fn or "/tests/" in fn or "/scripts/" in fn) and not fn.endswith("tests/conftest.py"):
                out.append(f"{fn.rsplit('/', 1)[-1]}:{f.f_lineno} {f.f_code.co_name}")
            f = f.f_back
        return ("main thread" if t is threading.main_thread() else f"background thread {t.name}") + (" via " + " < ".join(out) if out else "")
    def failure_text(self):
        return f"{self.MSG}: " + "; ".join(self.violations[:5]) if self.violations else ""

NET_GUARD = _NetGuard()

def _install_net_guard():
    if getattr(_socket, "_opai_net_guard", False): return
    _inet = {_socket.AF_INET, _socket.AF_INET6}
    _connect, _connect_ex, _create = _socket.socket.connect, _socket.socket.connect_ex, _socket.create_connection
    class _GuardedSocket(_socket.socket):
        def connect(self, address):
            if self.family in _inet: NET_GUARD.check(address, "socket.connect")
            return _connect(self, address)
        def connect_ex(self, address):
            if self.family in _inet: NET_GUARD.check(address, "socket.connect_ex")
            return _connect_ex(self, address)
    def create_connection(address, *a, **kw):
        NET_GUARD.check(address, "socket.create_connection")
        return _create(address, *a, **kw)
    _socket.socket = _GuardedSocket; _socket.create_connection = create_connection
    _loop_create = _asyncio.base_events.BaseEventLoop.create_connection
    async def _guarded_loop_create(self, protocol_factory, host=None, port=None, *a, **kw):
        if host is not None: NET_GUARD.check((host, port), "asyncio.create_connection")
        return await _loop_create(self, protocol_factory, host, port, *a, **kw)
    _asyncio.base_events.BaseEventLoop.create_connection = _guarded_loop_create
    _socket._opai_net_guard = True
_install_net_guard()

@_pytest.fixture
def net_guard():
    return NET_GUARD

_BG_LOOPS = ("goal-runner", "agent-schedules", "exec-hub-tick", "trigger-scheduler", "ops-worker", "upkeep", "ops-alerts", "leader-hb")

@_pytest.fixture(autouse=True, scope="module")
def _background_stops_with_each_test_file():
    # Linux review of b789e869, item 8: in one long pytest process the app's timer loops and chat turns started by one test file kept
    # running, and calling out, while later files ran; the hook below then failed whichever test was running. At the end of every test
    # file the same stop the app's own shutdown handler gives (operator_ai/shutdown.py) is given here: loops end, live turns halt.
    # A new file is a new start: the signal is cleared before its first test (a file that never starts the app must not inherit the
    # previous file's stop), and every app start clears it too.
    import threading as _th, time as _tm
    from operator_ai import shutdown as _sd
    _sd.reset()
    yield
    _sd.request()
    end = _tm.time() + 2.0
    while _tm.time() < end and any(t.name in _BG_LOOPS and t.is_alive() for t in _th.enumerate()): _tm.sleep(0.02)


@_pytest.fixture(autouse=True, scope="session")
def _offline_search_engines():
    # 8 Dec 2026 (test hygiene 6b): a goal started by a test (goals.start: tests/test_intent_t988u_live.py
    # test_pause_autopilot_pauses_a_goal_just_started, and others) runs its research step on a background thread: goals._search ->
    # browse.search -> the keyless engines (html.duckduckgo.com, lite.duckduckgo.com, bing.com). That thread outlives the test that
    # started it, so a per-test stand-in is already undone when it fires: the hook blocked the call and failed whichever test was running
    # by then (the test_intent_t988u_live flake, two "errors" on tests that never search). The three engines are stood in for the WHOLE
    # run: the same error the blocked call gave ("Web search didn't answer just now."), with no socket opened. A test that puts its own
    # engines in (tests/test_agentic_fixes.py, tests/test_b06_agentic_fixes.py) replaces these, and gets these back afterwards.
    # The hook is unchanged: any other real connection is still blocked and still fails the test.
    from operator_ai import browse as _br
    def _no_engine(q, n, hx): raise RuntimeError("web search engines are not called in tests (offline stand-in in tests/conftest.py)")
    real = {k: getattr(_br, k) for k in ("_ddg_html", "_ddg_lite", "_bing")}
    for k in real: setattr(_br, k, _no_engine)
    yield
    for k, v in real.items(): setattr(_br, k, v)


@_pytest.fixture(autouse=True)
def _offline_name_checks(monkeypatch):
    # Linux review of b789e869, item 8. On a box whose resolver is a fake-IP egress tunnel (the review box), every check of a public URL
    # goes on to read the real records over DNS-over-HTTPS (operator_ai/egress_dns._doh -> dns.google, cloudflare-dns.com). In the suite
    # that was a real outbound attempt in many tests: the hook below blocked it, the code swallowed the error ("couldn't be checked") and
    # the test then failed at teardown. The resolver now has an offline stand-in for every test: the same "no answer" the blocked call
    # gave, with no socket opened. Tests of the resolver itself (tests/test_egress_dns.py) put their own answers in after this.
    # The hook is unchanged: any other real connection is still blocked and still fails the test.
    from operator_ai import egress_dns as _ed
    def _no_answer(host): raise RuntimeError("DNS-over-HTTPS is not called in tests (offline stand-in in tests/conftest.py)")
    monkeypatch.setattr(_ed, "_doh", _no_answer)
    _ed._CACHE.clear()
    # t966u: the link guard (browser_service.guard_url) resolves a public name through the system resolver. On a box with no DNS (this
    # suite is run offline in a network namespace) every public test name such as loom.com answered "That address doesn't resolve",
    # so the Loom / Fathom / Drive link tests failed for a reason that has nothing to do with the code. A name that cannot be resolved
    # here now "resolves" to a public documentation address (the same stand-in several tests set themselves); nothing is connected to.
    # Reserved names (.invalid, .test, .local, localhost ...) stay unresolvable, and a test that sets its own _resolve replaces this.
    from operator_ai import browser_service as _bsv
    _real_resolve = _bsv._resolve
    def _resolve_offline(host):
        try: return _real_resolve(host)
        except _bsv.BrowseError:
            if host.endswith((".invalid", ".test", ".local", ".localhost", ".internal", ".example.invalid")) or host == "localhost": raise
            return {"93.184.216.34"}
    monkeypatch.setattr(_bsv, "_resolve", _resolve_offline)
    # Adding a client starts its research on a background thread (client_memory.start_research: a web search, then the site's page).
    # Any test that adds a client without replacing SEARCH / FETCH made that thread call the search engines for real; the hook blocked
    # it and failed whichever test was running by then. Same stand-in idea: the error the blocked call gave, with no socket opened.
    # Tests of the research itself set their own SEARCH / FETCH (after this), exactly as before.
    from operator_ai import client_memory as _cm
    def _no_web(*a, **k): raise RuntimeError("web research is not called in tests (offline stand-in in tests/conftest.py)")
    if _cm.SEARCH is None: monkeypatch.setattr(_cm, "SEARCH", _no_web)
    if _cm.FETCH is None: monkeypatch.setattr(_cm, "FETCH", _no_web)
    # Domain ideas in a chat turn look names up at the registry (rdap.org) and the registrar's price feed (api.porkbun.com) on a
    # thread pool. A test that passes its own client is untouched; one that does not gets the "no answer" the blocked call gave
    # (status "unknown", no price), with no socket opened.
    from operator_ai import domains as _dm
    import httpx as _hx
    class _OfflineHttp:
        def get(self, *a, **k): raise _hx.ConnectError("domain lookups are not called in tests (offline stand-in in tests/conftest.py)")
        post = get
    if _dm.httpx is _hx: monkeypatch.setattr(_dm, "httpx", _OfflineHttp())
    # The live provider client (operator_ai/live/net.py: Google Calendar, Meta ...) takes a transport; None means the real network.
    # A connection check that ran after a fake OAuth connect (tests/test_oauth_connect.py) refreshed a Google token for real. With
    # no transport set by the test, calls now end in the same RuntimeError the hook raised, before any socket. A test that sets its
    # own fake server (net.set_transport) replaces this, as before.
    from operator_ai.live import net as _ln
    def _no_provider(request): raise RuntimeError(f"live provider call is not made in tests: {request.method} {request.url.host} (offline stand-in in tests/conftest.py)")
    if _ln._TRANSPORT is None: monkeypatch.setattr(_ln, "_TRANSPORT", _hx.MockTransport(_no_provider))
    yield
    _ed._CACHE.clear()


@_pytest.fixture(autouse=True)
def _no_real_network():
    NET_GUARD.violations.clear()
    yield
    text = NET_GUARD.failure_text()
    NET_GUARD.violations.clear()
    if text: _pytest.fail(text, pytrace=False)


# S15 (sandbox wiring run): the recorded GoHighLevel + Google Ads stand-ins. A test that takes `standins` has BOTH HTTP layers
# (requests, and httpx through live/net.py) pointed at them; any other host raises before a socket. The fixture fails the test when a
# request named a location or customer outside the allowlist and the test did not account for it (standins.clear_violations()).
@_pytest.fixture
def standins(monkeypatch):
    from tests.standins import Standins
    s = Standins().install(monkeypatch)
    yield s
    if s.violations: _pytest.fail("stand-in: request(s) outside the sandbox allowlist: " + "; ".join(s.violations[:5]), pytrace=False)
