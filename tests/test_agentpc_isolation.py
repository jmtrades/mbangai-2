"""Package 39: per-member native computer / browser isolation, with honest capability flags.

Everything here runs offline on any host (Windows included). What needs the Linux launcher is reported as unsupported / access_blocked /
unverified by the code under test and the tests assert THAT, instead of pretending a sandbox exists. The real escape check against the
root launcher stays in tests/test_agentpc.py (AGENTPC_REAL=1 on a Linux staging base)."""
import json, os, sys, threading, time
import pytest
from pathlib import Path
from operator_ai import db
from operator_ai.agentpc import sandbox as sb, egress, tools as T, guard as G

A, B = "a" * 32, "b" * 32

@pytest.fixture()
def base(tmp_path, monkeypatch):
    (tmp_path / "members").mkdir(); monkeypatch.setenv("OPERATOR_AGENTPC_BASE", str(tmp_path)); return tmp_path

# ---------------------------------------------------------------- capability flags
def test_states_are_the_four_honest_ones():
    assert sb.STATES == ("available", "unsupported", "access_blocked", "unverified")
    caps = sb.capabilities()
    for k, v in caps.items():
        if k == "platform": continue
        assert v["state"] in sb.STATES and v["why"], k

REQUIRED = ("sandboxed_files", "process_isolation", "network_egress_policy", "browser_readonly", "browser_interactive", "native_desktop",
            "resource_limits", "cancellation", "session_isolation", "egress_allow_list", "fetch_readonly")

def test_flags_cover_every_required_capability():
    caps = sb.capabilities()
    for k in REQUIRED: assert k in caps, k

def test_native_desktop_and_interactive_browser_never_claimed():
    """A read-only headless reader is never dressed up as a native desktop or an interactive browser: unsupported everywhere, whatever the probe says."""
    for p in (_probe_linux_full(), _probe_linux_full(real_verified=True), _probe_windows(), _probe_linux_no_bwrap()):
        caps = sb.capabilities(p)
        assert caps["native_desktop"]["state"] == "unsupported" and caps["browser_interactive"]["state"] == "unsupported"
    from operator_ai import browser_service as bs
    bc = bs.capabilities()
    assert bc["native_desktop"]["state"] == "unsupported" and bc["browser_interactive"]["state"] == "unsupported"
    assert bc["fetch_readonly"]["state"] == "available"

def _probe_windows(**kw):
    p = {"platform": "windows", "linux": False, "bwrap": False, "sudo": True, "sudo_ok": False, "launcher": False, "cgroup2": False,
         "members_dir": True, "af_unix": False, "chrome": False, "chrome_path": "/usr/bin/google-chrome", "playwright": True, "symlink_create": False, "real_verified": False}
    p.update(kw); return p

def _probe_linux_full(**kw):
    p = {"platform": "linux", "linux": True, "bwrap": True, "sudo": True, "sudo_ok": True, "launcher": True, "cgroup2": True,
         "members_dir": True, "af_unix": True, "chrome": True, "chrome_path": "/usr/bin/google-chrome", "playwright": True, "symlink_create": True, "real_verified": False}
    p.update(kw); return p

def _probe_linux_no_bwrap(): return _probe_linux_full(bwrap=False)
def _probe_linux_no_sudo(): return _probe_linux_full(sudo_ok=False)

def test_windows_reports_unsupported_not_error():
    caps = sb.capabilities(_probe_windows())
    assert caps["platform"] == "windows"
    for k in ("process_isolation", "resource_limits", "network_egress_policy", "session_isolation", "browser_readonly"):
        assert caps[k]["state"] == "unsupported", k
    assert caps["sandboxed_files"]["state"] == "available" and caps["cancellation"]["state"] == "available" and caps["egress_allow_list"]["state"] == "available"
    assert caps["symlink_creation"]["state"] == "unsupported"

def test_linux_mapping_unverified_access_blocked_unsupported():
    full = sb.capabilities(_probe_linux_full())
    assert full["process_isolation"]["state"] == "unverified" and full["resource_limits"]["state"] == "unverified"   # never 'available' without the staging run
    assert full["browser_readonly"]["state"] == "unverified"
    real = sb.capabilities(_probe_linux_full(real_verified=True))
    assert real["process_isolation"]["state"] == "available" and real["resource_limits"]["state"] == "available"
    nos = sb.capabilities(_probe_linux_no_sudo())
    assert nos["process_isolation"]["state"] == "access_blocked" and "sudo -n" in nos["process_isolation"]["why"]
    nob = sb.capabilities(_probe_linux_no_bwrap())
    assert nob["process_isolation"]["state"] == "unsupported" and "bwrap" in nob["process_isolation"]["why"]

@pytest.mark.skipif(os.name != "nt", reason="asserts what THIS Windows box really reports")
def test_this_windows_box_is_honest():
    p = sb.probe(); caps = sb.capabilities()
    assert p["platform"] == "windows" and not p["linux"] and not p["af_unix"] and not p["launcher"]
    assert not sb.platform_supported() and not sb.available() and not egress.supported()
    assert caps["process_isolation"]["state"] == "unsupported" and caps["network_egress_policy"]["state"] == "unsupported"
    assert "unsupported" in sb.unavailable_reason()

@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="asserts what a Linux box really reports")
def test_this_linux_box_is_honest():
    caps = sb.capabilities()
    assert caps["process_isolation"]["state"] in ("unverified", "access_blocked", "unsupported") or os.environ.get("AGENTPC_REAL") == "1"

# ---------------------------------------------------------------- blocked launcher stays blocked (no bypass path)
def test_launcher_blocked_even_when_files_look_right(base, monkeypatch, tmp_path):
    """On a host without the Linux primitives nothing makes the launcher 'available': not a members dir, not a file at the launcher path,
    not a sudo binary (Windows ships sudo.exe). run_job refuses with Unsupported; tools return ERROR; apps and chat routing stay off."""
    fake = tmp_path / "apc_run.py"; fake.write_text("print('{}')")
    monkeypatch.setattr(sb, "LAUNCHER", str(fake))
    monkeypatch.setattr(sb, "platform_supported", lambda: False)
    assert not sb.available()
    with pytest.raises(sb.Unsupported): sb.run_job(A, ["python3", "x.py"], cfg=sb.settings())
    with pytest.raises(sb.Unsupported): sb.run_job(A, ["python3", "-I", "/opt/apc/browse_job.py"], kind="browser", net="proxy", cfg=sb.settings())
    assert sb.janitor()["ok"] is False
    from operator_ai.agentpc import apps, chat
    assert not apps.available()
    monkeypatch.setattr(chat, "enabled_for", lambda u: sb.available())
    assert chat.route("Computer: run my script", 1, {"username": "m"}) is None

def test_launcher_blocked_on_linux_without_install(base, monkeypatch):
    monkeypatch.setattr(sb, "platform_supported", lambda: True)
    monkeypatch.setattr(sb, "LAUNCHER", str(base / "nope" / "apc_run.py"))
    assert not sb.available()
    with pytest.raises(sb.ComputerError) as e: sb.run_job(A, ["python3", "x.py"], cfg=sb.settings())
    assert "isn't installed" in str(e.value)

def test_tools_report_blocked_launcher_as_error(mk):
    c = mk("m", "t")
    assert not sb.available()
    assert c.run("shell", {"cmd": "echo hi"}).startswith("ERROR:")
    assert c.run("run_python", {"code": "print(1)"}).startswith("ERROR:")
    assert c.run("publish_app", {"dir": "."}).startswith("ERROR:") and "aren't available" in c.run("publish_app", {"dir": "."})

# ---------------------------------------------------------------- per-member separation: files, memory, versions, vault
@pytest.fixture
def mk(tmp_path, monkeypatch):
    monkeypatch.setenv("OPERATOR_AGENTPC_BASE", str(tmp_path / "apc")); (tmp_path / "apc" / "members").mkdir(parents=True)
    from operator_ai.agentpc import runner as R
    db.init()
    class Turn:
        def __init__(s): s.events, s.deliverables, s.tid, s.user_text, s.steps = [], [], 1, "", []
        def step(s, sid, **kw): s.steps.append(kw)
        def say(s, t): pass
        def emit(s, e): s.events.append(e)
    import itertools, random
    ids = itertools.count(random.randrange(10**9, 2 * 10**9))   # above the id()%10**9 range other agentpc tests use: audit targets never collide across files
    def make(user="m1", tenant="owner"):
        c = R.Ctx(Turn(), "s", {"username": user}, sb.settings(), "t"); c.tenant = tenant; c.key = sb.member_key(tenant, user); c.task_id = next(ids)
        return c
    return make

TRAVERSALS = ("../../{k}/files/{f}", "../{k}/files/{f}", "/../../{k}/files/{f}", "..\\\\..\\\\{k}\\\\files\\\\{f}", "x/../../../{k}/files/{f}", "../{k}/{f}", "../../{k}/{f}")

def test_member_b_cannot_read_member_a_files_memory_versions_or_vault(mk, tmp_path):
    a, b = mk("victim", "tA"), mk("intruder", "tB")
    assert a.key != b.key
    a.run("write_file", {"path": "secret.txt", "content": "A-FILE"}); a.run("write_file", {"path": "secret.txt", "content": "A-FILE-v2"})
    G.remember(a, "A-NOTE")
    vault = sb.store(a.key).parent / "vault.json"; vault.write_text(json.dumps({"token": "DEMO-A-TOKEN"}))   # a credential file beside A's store
    for f in ("secret.txt", "memory.json", "vault.json", "versions/secret.txt"):
        for tpl in TRAVERSALS:
            p = tpl.format(k=a.key, f=f)
            with pytest.raises((sb.ComputerError, T.ToolError)): T.read_file(b, {"path": p})        # the tool functions directly: no step budget
            with pytest.raises((sb.ComputerError, T.ToolError)): T.restore_file(b, {"path": p})
            with pytest.raises((sb.ComputerError, T.ToolError)): T.write_file(b, {"path": p, "content": "x"})
    out = b.run("read_file", {"path": f"../../{a.key}/files/secret.txt"})                              # and through the audited step runner
    assert out.startswith("ERROR") and "A-FILE" not in out
    assert G.recall(b) == [] and G.recall(a)[0]["note"] == "A-NOTE"
    assert (sb.store(a.key) / "secret.txt").read_text() == "A-FILE-v2"
    assert {f["path"] for f in sb.list_files(b.key)} == set()
    assert b.run("write_file", {"path": f"../../{a.key}/files/planted.txt", "content": "x"}).startswith("ERROR")
    assert not (sb.store(a.key) / "planted.txt").exists()
    assert vault.read_text() == json.dumps({"token": "DEMO-A-TOKEN"})

def test_absolute_host_paths_refused_everywhere(mk, tmp_path):
    b = mk("intruder", "tB")
    host_secret = tmp_path / "secrets.env"; host_secret.write_text("XAI_API_KEY=DEMO-NOT-REAL")
    # one call per distinct path: the runner's repeat guard answers "Refused: I've already run that exact step several times" to a
    # repeated identical step (on POSIX the backslash->slash variant is the same path), which is not the path refusal under test
    for p in dict.fromkeys((str(host_secret), str(host_secret).replace("\\", "/"), "/etc/passwd", "C:\\Windows\\win.ini", "\\\\localhost\\c$\\x", "//localhost/c$/x")):
        out = b.run("read_file", {"path": p})
        assert "DEMO-NOT-REAL" not in out and out.startswith("ERROR"), (p, out)

def test_planted_link_inside_store_cannot_be_followed(base, tmp_path):
    """A link planted in A's store (by a job, an upload race, whatever) must not read outside it; realpath + reparse check catch it."""
    from tests.test_agentpc import make_link
    root = sb.store(A); other = sb.store(B); (other / "b.txt").write_text("B-DATA")
    kind = make_link(other, root / "to_b")
    assert kind is not None, "no link could be planted: refusing rather than skipping"
    with pytest.raises(sb.ComputerError): sb.safe_path(A, "to_b/b.txt")
    assert "to_b/b.txt" not in {f["path"] for f in sb.list_files(A)}
    assert T.preview_file("x" * 12, "to_b/b.txt") is None
    sb.wipe(A)                                        # wiping A never deletes through the link into B
    assert (other / "b.txt").read_text() == "B-DATA"

def test_store_itself_as_link_is_refused(base, tmp_path):
    from tests.test_agentpc import make_link
    other = sb.store(B); mdir = base / "members" / A; mdir.mkdir()
    kind = make_link(other, mdir / "files")
    assert kind is not None
    with pytest.raises(sb.ComputerError): sb.store(A)

def test_member_keys_and_session_identity_separate():
    assert sb.member_key("t1", "amy") != sb.member_key("t2", "amy") != sb.member_key("t1", "bob")
    for k in (sb.member_key("t1", "amy"),):
        assert len(k) == 32 and all(c in "0123456789abcdef" for c in k)
    with pytest.raises(sb.ComputerError): sb.store("T1-AMY")        # a human-readable name is never a store key
    with pytest.raises(sb.ComputerError): sb.store(None)

# ---------------------------------------------------------------- the launcher spec and environment carry nothing of the app or other members
def test_job_spec_and_env_carry_no_secrets(monkeypatch):
    monkeypatch.setenv("XAI_API_KEY", "DEMO-KEY-NOT-REAL"); monkeypatch.setenv("OPERATOR_SECRETS_FILE", "C:/nope/secrets.env")
    cfg = sb.settings()
    spec = sb.job_spec(A, ["python3", "x.py"], cfg, kind="code")
    assert set(spec) == {"base", "member", "job", "argv", "cpu", "mem_mb", "pids", "disk_mb", "timeout_s", "net", "mode", "persist"}
    assert spec["member"] == A and spec["net"] == "none" and B not in json.dumps(spec)
    assert "DEMO-KEY-NOT-REAL" not in json.dumps(spec) and "secrets" not in json.dumps(spec).lower()
    env = sb._launcher_env()
    assert not any(k for k in env if "KEY" in k.upper() or "TOKEN" in k.upper() or "SECRET" in k.upper() or k.upper().startswith("OPERATOR") or k == "XAI_API_KEY")
    if os.name != "nt": assert env == {"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"}

def test_resource_limits_clamped_in_spec_and_reported():
    cfg = dict(sb.settings(), agentpc_cpu=99, agentpc_mem_mb=1, agentpc_pids=100000, agentpc_disk_mb=0, agentpc_step_timeout_s=10**9)
    # settings() clamps what comes from the owner's DB; job_spec takes cfg as given, so the clamp must happen before: prove both halves
    clamped = {k: type(sb.DEFAULTS[k])(min(max(float(cfg[k]), lo), hi)) for k, (lo, hi) in sb.CLAMP.items()}
    spec = sb.job_spec(A, ["python3", "x.py"], {**cfg, **clamped})
    assert spec["cpu"] == 2 and spec["mem_mb"] == 256 and spec["pids"] == 512 and spec["disk_mb"] == 32 and spec["timeout_s"] == 600
    bspec = sb.job_spec(A, ["python3", "-I", "/opt/apc/browse_job.py"], sb.settings(), kind="browser")
    assert bspec["pids"] >= 256 and bspec["mem_mb"] == sb.settings()["agentpc_browser_mem_mb"]
    caps = sb.capabilities()
    if not sys.platform.startswith("linux"): assert caps["resource_limits"]["state"] == "unsupported"
    else: assert caps["resource_limits"]["state"] in ("unverified", "access_blocked", "unsupported", "available")

# ---------------------------------------------------------------- egress: allow-list, deny-list, cross-member token
@pytest.fixture
def public_dns(monkeypatch):
    from operator_ai import browser_service as bs
    monkeypatch.setattr(bs, "_resolve", lambda h: {"93.184.216.34"})
    monkeypatch.setattr(bs, "_tunnel", lambda: False)
    from operator_ai import egress_dns
    monkeypatch.setattr(egress_dns, "tunnel_mode", lambda: False)

def test_egress_allow_list_refuses_disallowed_host(public_dns):
    allow = egress.norm_allow(["example.com", ".gov.uk"])
    ok = egress.decide("CONNECT", "example.com:443", {}, allow=allow)
    assert ok["ok"] and ok["host"] == "example.com" and ok["ip"] == "93.184.216.34" and ok["port"] == 443
    assert egress.decide("CONNECT", "www.gov.uk:443", {}, allow=allow)["ok"]
    bad = egress.decide("CONNECT", "evil.example.org:443", {}, allow=allow)
    assert not bad["ok"] and bad["why"] == "not on this job's allow-list"
    bad2 = egress.decide("GET", "http://notexample.com/", {}, allow=allow)
    assert not bad2["ok"] and "allow-list" in bad2["why"]
    assert egress.decide("GET", "http://example.com/x", {}, allow=None)["ok"]          # no allow-list: guard-only policy as before

def test_egress_deny_list_and_ssrf_beat_the_allow_list(public_dns, monkeypatch):
    from operator_ai import browser_service as bs
    allow = egress.norm_allow(["localhost", "metadata.google.internal", "box.ts.net", "10.0.0.7.nip.io", "example.com"])
    for tgt in ("localhost:443", "metadata.google.internal:443", "box.ts.net:443"):
        d = egress.decide("CONNECT", tgt, {}, allow=allow); assert not d["ok"] and d["why"] == "internal or blocked host", tgt
    assert not egress.decide("CONNECT", "10.0.0.7.nip.io:443", {}, allow=allow)["ok"]
    assert not egress.decide("CONNECT", "example.com:8443", {}, allow=allow)["ok"]
    assert not egress.decide("POST", "http://example.com/", {}, allow=allow)["ok"]
    monkeypatch.setattr(bs, "_resolve", lambda h: {"10.0.0.7"})                       # allow-listed name that resolves private: still refused
    d = egress.decide("CONNECT", "example.com:443", {}, allow=allow); assert not d["ok"]

def test_egress_cross_member_token_rejected(public_dns, tmp_path):
    """Each job's proxy can demand its own token; a request carrying another job's token (or none) is refused before any policy check."""
    px_a = egress.Proxy(str(tmp_path), token="TOKEN-A", member=A)
    px_b = egress.Proxy(str(tmp_path), token="TOKEN-B", member=B)
    assert px_a.path != px_b.path
    good = px_a.decide("CONNECT", "example.com:443", {"proxy-authorization": "Bearer TOKEN-A"})
    assert good["ok"]
    for hdrs in ({"proxy-authorization": "Bearer TOKEN-B"}, {"x-apc-token": "TOKEN-B"}, {}, {"proxy-authorization": "Basic TOKEN-A"}):
        d = px_a.decide("CONNECT", "example.com:443", hdrs)
        assert not d["ok"] and d["why"] == "bad or missing job token", hdrs
    assert px_b.decide("GET", "http://example.com/", {"x-apc-token": "TOKEN-B"})["ok"]
    assert not px_b.decide("GET", "http://example.com/", {"x-apc-token": "TOKEN-A"})["ok"]

@pytest.mark.skipif(egress.supported(), reason="Windows-only: the AF_UNIX proxy must report unsupported, not crash")
def test_egress_proxy_unsupported_on_windows(tmp_path):
    with pytest.raises(egress.EgressUnsupported): egress.Proxy(str(tmp_path)).__enter__()
    assert sb.capabilities()["network_egress_policy"]["state"] == "unsupported"

# ---------------------------------------------------------------- cancellation stops a running task
def test_cancel_stops_next_step_and_ends_task(mk):
    c = mk("c1", "tc")
    assert c.run("write_file", {"path": "a.txt", "content": "1"}).startswith("Saved")
    sb.request_cancel(c.key)
    with pytest.raises(sb.Cancelled): c.run("write_file", {"path": "b.txt", "content": "2"})
    assert not (sb.store(c.key) / "b.txt").exists() and c.n == 1
    other = mk("c2", "tc")                                  # another member's task is untouched by c1's cancel
    assert other.run("write_file", {"path": "b.txt", "content": "2"}).startswith("Saved")
    sb.clear_cancel(c.key)
    assert c.run("write_file", {"path": "b.txt", "content": "2"}).startswith("Saved")

def test_cancel_kills_launcher_process_in_flight(base, monkeypatch):
    """A stubbed launcher (this Python, sleeping 30 s) stands in for the root launcher: the cancel flag must kill it within seconds."""
    monkeypatch.setattr(sb, "available", lambda: True)
    monkeypatch.setattr(sb, "_launcher_argv", lambda: [sys.executable, "-c", "import sys,time; sys.stdin.read(); time.sleep(30); print('{\"ok\": true}')"])
    cfg = dict(sb.settings(), agentpc_step_timeout_s=120)
    threading.Timer(1.0, lambda: sb.request_cancel(A)).start()
    t0 = time.time()
    with pytest.raises(sb.Cancelled): sb.run_job(A, ["python3", "x.py"], cfg=cfg)
    assert time.time() - t0 < 15
    row = db.q("SELECT flags FROM agentpc_jobs WHERE member=? ORDER BY id DESC LIMIT 1", (A,), one=True)
    assert row and "cancelled" in row["flags"]
    sb.clear_cancel(A)

def test_runner_reports_cancelled_status(monkeypatch, base):
    from operator_ai.agentpc import runner
    for n, v in {"check_quota": lambda *a: None, "task_open": lambda *a: 7, "task_close": lambda *a: None, "list_files": lambda k, n=500: []}.items():
        monkeypatch.setattr(runner.sb, n, v)
    def recipe(ctx):
        ctx.run("write_file", {"path": "one.txt", "content": "1"})
        sb.request_cancel(ctx.key)                          # a cancel arrives between two steps
        ctx.run("write_file", {"path": "two.txt", "content": "2"})
        return "should not get here"
    monkeypatch.setattr(runner.R, "pick", lambda t, c: ("x", recipe))
    class Tn:
        said = []
        def emit(self, e): self.card = e
        def step(self, *a, **k): pass
        def say(self, s): self.said.append(s)
    tn = Tn()
    r = runner.run(tn, "s1", {"username": "cm"}, "x", cfg=dict(sb.settings(), agentpc_task_minutes=1, agentpc_task_steps=5))
    assert r["status"] == "cancelled" and tn.card["status"] == "cancelled" and r["steps"] == 1
    assert any("cancelled" in s for s in tn.said)
    assert not sb.cancel_requested(sb.member_key("owner", "cm"))   # cleared for the next task

def test_cancel_endpoint_and_capabilities_need_login():
    from fastapi.testclient import TestClient
    from operator_ai.app import app
    anon = TestClient(app)
    assert anon.post("/api/agentpc/tasks/cancel").status_code == 401
    assert anon.get("/api/agentpc/capabilities").status_code == 401

# ---------------------------------------------------------------- browser: read-only vs interactive, honest on this host
def test_browser_service_flags_match_host():
    from operator_ai import browser_service as bs
    caps = bs.capabilities()
    if not Path(bs.CHROME).exists(): assert caps["browser_readonly"]["state"] == "unsupported" and bs.CHROME in caps["browser_readonly"]["why"]
    else: assert caps["browser_readonly"]["state"] in ("unverified", "unsupported")
    assert caps["browser_readonly"]["state"] != "available"            # only the chrome-marked tests may raise it, and they do not set a flag
    assert caps["session_isolation"]["state"] in ("unsupported", "unverified")

def test_browse_tool_refuses_before_any_job_and_never_fakes(mk, monkeypatch):
    # No real network: on a box with a fake-IP egress resolver (198.18/15) the URL guard would otherwise look example.com up over
    # DNS-over-HTTPS (dns.google, cloudflare-dns.com). The name answers a fixed public address here and any DoH call fails the test.
    from operator_ai import browser_service as bs, egress_dns
    def _no_doh(host): raise AssertionError(f"DNS-over-HTTPS lookup in a unit test: {host}")
    monkeypatch.setattr(egress_dns, "_doh", _no_doh); monkeypatch.setattr(egress_dns, "tunnel_mode", lambda: False)
    monkeypatch.setattr(bs, "_tunnel", lambda: False); monkeypatch.setattr(bs, "_resolve", lambda h: {"93.184.216.34"})
    c = mk("w", "tw")
    assert c.run("browse", {"url": "http://169.254.169.254/latest/meta-data/"}).startswith("Refused")
    assert c.run("browse", {"url": "http://localhost:8850/api/me"}).startswith("Refused")
    if sb.available():   # a host with a real launcher must not start a browser against example.com from a unit test
        monkeypatch.setattr(sb, "run_job", lambda *a, **k: {"ok": False, "error": "no launcher in unit tests"})
    out = c.run("browse", {"url": "https://example.com/"})
    assert out.startswith(("ERROR:", "Refused", "The browser didn't finish")) and "PAGE 200" not in out   # no launcher here: no invented page
