"""agentpc-v1: the member computer. Unit checks run everywhere; the real-sandbox escape checks only where the root launcher,
bwrap and a STAGING base exist (never the live base)."""
import json, os, subprocess, sys, pytest
from pathlib import Path
from operator_ai.agentpc import sandbox as sb, egress, chat, tools as T

KEY = "a" * 32

@pytest.fixture()
def base(tmp_path, monkeypatch):
    (tmp_path / "members").mkdir(); monkeypatch.setenv("OPERATOR_AGENTPC_BASE", str(tmp_path)); return tmp_path

def make_link(target, link):
    """Plant a directory link for an escape test -> 'symlink' | 'junction' | None. Symlink creation needs a privilege Windows usually
    withholds (WinError 1314); a junction is the Windows reparse point anyone can make and is exactly what the escape check must catch."""
    try: os.symlink(str(target), str(link), target_is_directory=True); return "symlink"
    except (OSError, NotImplementedError, AttributeError): pass
    if os.name == "nt":
        try:
            import _winapi; _winapi.CreateJunction(str(target), str(link)); return "junction"
        except Exception: pass
    return None

def test_safe_path_refuses_escapes(base, tmp_path):
    """Portable (package 39): the planted link is a symlink where that works and a junction on Windows; if NEITHER can be made the
    test fails rather than skipping, because the escape check would then be unexercised."""
    root = sb.store(KEY)
    (root / "ok.txt").write_text("x")
    assert sb.safe_path(KEY, "ok.txt") == root / "ok.txt"
    assert sb.safe_path(KEY, "/ok.txt") == root / "ok.txt"          # leading slash = inside the store, never the host root
    for bad in ("../x", "a/../../x", "..", "", "a\x00b", "..\\x", "a\\..\\..\\x", "C:\\Windows\\win.ini", "c:/windows/win.ini",
                "\\\\server\\share\\x", "//server/share/x", "./", "."):
        with pytest.raises(sb.ComputerError): sb.safe_path(KEY, bad)
    outside = tmp_path / "outside"; outside.mkdir(); (outside / "passwd").write_text("HOST-SECRET")
    kind = make_link(outside, root / "lnk")
    assert kind is not None, "neither a symlink nor a junction could be planted: the link-escape check cannot be exercised here (refusing, not skipping)"
    assert sb.is_reparse(root / "lnk")
    with pytest.raises(sb.ComputerError): sb.safe_path(KEY, "lnk/passwd")
    with pytest.raises(sb.ComputerError): sb.safe_path(KEY, "lnk")
    assert "lnk" not in {f["path"].split("/")[0] for f in sb.list_files(KEY)}
    assert (outside / "passwd").read_text() == "HOST-SECRET"
    with pytest.raises(sb.ComputerError): sb.store("../../etc")

@pytest.mark.skipif(os.name == "nt", reason="POSIX symlink case; Windows is covered by the junction in test_safe_path_refuses_escapes")
def test_safe_path_refuses_symlink_escape_posix(base):
    root = sb.store(KEY)
    os.symlink("/etc", root / "lnk")
    with pytest.raises(sb.ComputerError): sb.safe_path(KEY, "lnk/passwd")
    assert "lnk" not in {f["path"] for f in sb.list_files(KEY)}

@pytest.mark.skipif(os.name != "nt", reason="Windows junction (reparse point) case")
def test_safe_path_refuses_junction_escape_windows(base, tmp_path):
    import _winapi
    root = sb.store(KEY); outside = tmp_path / "out"; outside.mkdir(); (outside / "s.txt").write_text("S")
    _winapi.CreateJunction(str(outside), str(root / "j"))
    assert not os.path.islink(root / "j") and sb.is_reparse(root / "j")    # islink misses junctions: that is why is_reparse exists
    with pytest.raises(sb.ComputerError): sb.safe_path(KEY, "j/s.txt")
    assert sb.list_files(KEY) == []

def test_member_keys_are_per_tenant_and_user():
    a, b, c = sb.member_key("t1", "amy"), sb.member_key("t2", "amy"), sb.member_key("t1", "bob")
    assert len({a, b, c}) == 3 and all(len(k) == 32 for k in (a, b, c))

def test_wipe_only_touches_that_member(base):
    sb.store(KEY).joinpath("f").write_text("1"); other = "b" * 32; sb.store(other).joinpath("g").write_text("2")
    sb.wipe(KEY)
    assert sb.list_files(KEY) == [] and [f["path"] for f in sb.list_files(other)] == ["g"]

@pytest.mark.parametrize("h", ["localhost", "mbang-ai.tail9865a9.ts.net", "x.ngrok-free.app", "metadata.google.internal", "box.local", "", "foo.svc"])
def test_egress_denies_internal_names(h): assert egress.host_denied(h)

@pytest.mark.parametrize("h", ["example.com", "www.gov.uk", "en.wikipedia.org"])
def test_egress_allows_public_names(h): assert not egress.host_denied(h)

def test_settings_clamped(monkeypatch):
    s = sb.settings()
    assert 1 <= s["agentpc_max_concurrent"] <= 6 and s["agentpc_mem_mb"] <= 2048 and s["agentpc_task_minutes"] <= 30

def test_routing_narrow(monkeypatch):
    monkeypatch.setattr(chat, "enabled_for", lambda u: True)
    yes = ["Computer: build a content calendar", "use your computer to make me a spreadsheet", "scrape https://example.com/x into a CSV",
           "research my competitors and give me a report file", "go to https://www.gov.uk/x and summarise it", "run this code\n```python\nprint(1)\n```"]
    no = ["make me a spreadsheet of my leads", "write my webinar script", "what should I post today?", "export to csv", "give me a word doc of the offer"]
    for t in yes: assert chat.route(t, 1, {"username": "m"}), t
    for t in no: assert chat.route(t, 1, {"username": "m"}) is None, t

def test_inner_guard_stops_recursion(monkeypatch):
    monkeypatch.setattr(chat, "enabled_for", lambda u: True)
    tok = T.INNER.set(True)
    try: assert chat.route("Computer: anything", 1, {"username": "m"}) is None
    finally: T.INNER.reset(tok)

def test_off_when_sandbox_unavailable():
    assert not sb.available()                 # conftest points the base at a missing dir
    assert chat.route("Computer: build a calendar", 1, {"username": "m"}) is None

def test_quota_blocks_after_daily_tasks(base, monkeypatch):
    cfg = dict(sb.settings(), agentpc_daily_tasks=1)
    sb.check_quota(KEY, cfg)
    tid = sb.task_open(KEY, "owner", "m", "x"); sb.task_close(tid, "done", 1, 0, "ok")
    with pytest.raises(sb.QuotaHit): sb.check_quota(KEY, cfg)

# ---------------- API
@pytest.fixture(scope="module")
def client():
    from fastapi.testclient import TestClient
    from operator_ai.app import app
    c = TestClient(app); c.__enter__(); return c

def test_api_requires_login(client):
    from fastapi.testclient import TestClient
    from operator_ai.app import app
    anon = TestClient(app)
    for p in ("/api/agentpc/status", "/api/agentpc/files", "/api/agentpc/settings", "/api/agentpc/capabilities"): assert anon.get(p).status_code == 401
    assert anon.get("/api/agentpc/files/download", params={"path": "x"}).status_code == 401
    assert anon.post("/api/agentpc/tasks/cancel").status_code == 401

# ---------------- real sandbox (staging base only)
STAGE = "/var/lib/mbang-agentpc-stage"
REAL = os.path.exists(sb.LAUNCHER) and os.path.isdir(STAGE + "/members") and subprocess.run(["sudo", "-n", "true"], capture_output=True).returncode == 0

@pytest.mark.skipif(not REAL or os.environ.get("AGENTPC_REAL") != "1", reason="needs the root launcher + staging base (set AGENTPC_REAL=1)")
def test_real_sandbox_escapes(monkeypatch):
    monkeypatch.setenv("OPERATOR_AGENTPC_BASE", STAGE)
    k = sb.member_key("pytest", "escape"); other = sb.member_key("pytest", "other")
    sb.store(other).joinpath("secret.txt").write_text("OTHER")
    code = r'''
import os, socket, glob
out = {}
out["workspace"] = os.path.exists("/workspace"); out["home_box"] = os.path.exists("/home/box")
out["env"] = sorted(os.environ)
out["other"] = bool(glob.glob("/**/secret.txt", recursive=False)) or os.path.exists("/var/lib/mbang-agentpc-stage")
try: socket.create_connection(("127.0.0.1", 8850), 2); out["8850"] = "open"
except Exception as e: out["8850"] = type(e).__name__
print(__import__("json").dumps(out))
'''
    sb.store(k).joinpath("t.py").write_text(code)
    r = sb.run_job(k, ["/opt/venv/bin/python", "t.py"], timeout_s=30, tenant="pytest", username="escape")
    o = json.loads(r["stdout"].strip().splitlines()[-1])
    assert not o["workspace"] and not o["home_box"] and not o["other"] and o["8850"] != "open"
    assert not any(x for x in o["env"] if "KEY" in x or "TOKEN" in x or "SECRET" in x or x.startswith("OPERATOR"))
    sb.wipe(k); sb.wipe(other)

def test_member_workspaces_can_reach_their_computer():
    from operator_ai import app as A
    assert A.client_path_ok("/api/agentpc/files") and A.client_path_ok("/api/agentpc/files/download")

def test_live_bus_is_per_tenant(monkeypatch):
    """Message ids restart in every tenant DB: two members' running turns with the same id must never share the live bus."""
    from operator_ai import agent, tenancy
    cur = {"t": {"id": "tenant-a", "kind": "client"}}
    monkeypatch.setattr(tenancy, "current", lambda: cur["t"])
    a = agent.Turn(1, 987654, {"username": "a"}); a.text = "alpha only"
    cur["t"] = {"id": "tenant-b", "kind": "client"}
    b = agent.Turn(1, 987654, {"username": "b"}); b.text = "bravo only"
    assert agent.live(987654) is b
    cur["t"] = {"id": "tenant-a", "kind": "client"}
    assert agent.live(987654) is a and agent.live(987654).text == "alpha only"
    a.done = b.done = True

def _fake_run(monkeypatch, recipe, loop):
    from operator_ai.agentpc import runner
    from operator_ai import llm
    for n, v in {"check_quota": lambda *a: None, "task_open": lambda *a: 1, "task_close": lambda *a: None, "list_files": lambda k: []}.items():
        monkeypatch.setattr(runner.sb, n, v)
    monkeypatch.setattr(llm, "available", lambda: True); monkeypatch.setattr(llm, "_stub_on", lambda: False)
    monkeypatch.setattr(runner.R, "pick", lambda t, c: recipe); monkeypatch.setattr(runner.R, "research", lambda c: "RESEARCH")
    monkeypatch.setattr(runner, "ai_loop", loop)
    class Tn:
        said = []
        def emit(self, e): pass
        def step(self, *a, **k): pass
        def say(self, s): self.said.append(s)
    cfg = {"agentpc_task_minutes": 1, "agentpc_task_steps": 5}
    return runner.run(Tn(), "s1", {"username": "m"}, "x", cfg=cfg)

def test_known_recipe_runs_even_with_ai_on(monkeypatch):
    def loop(c): raise AssertionError("AI loop must not run for a proven recipe")
    r = _fake_run(monkeypatch, ("competitor", lambda c: "REPORT"), loop)
    assert r["status"] == "done"

def test_free_form_model_dropout_is_partial_not_unrelated_recipe(monkeypatch):
    from operator_ai import llm
    def loop(c):
        c.n += 2; raise llm.LLMError("down")
    r = _fake_run(monkeypatch, None, loop)
    assert r["status"] == "partial"
