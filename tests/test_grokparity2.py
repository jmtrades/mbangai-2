"""grokparity2-v1: running member apps at /p/<tok>/ (sandboxed, proxied, cookie-free), AI video (off by default, costed),
one-off reminders, routing."""
import json, os, sys, tempfile, time
from datetime import datetime
from pathlib import Path
import pytest
os.environ.setdefault("OPERATOR_DATA_DIR", tempfile.mkdtemp())
from operator_ai import media_video as V, media_providers as M, agent_schedules as S
from operator_ai.agentpc import chat, tools as T, sandbox as sb, apps as A

@pytest.fixture()
def base(tmp_path, monkeypatch):
    (tmp_path / "members").mkdir(); monkeypatch.setenv("OPERATOR_AGENTPC_BASE", str(tmp_path)); return tmp_path

class Ctx:
    def __init__(s, key): s.key, s.n, s.links, s.t = key, 1, [], []; s.cfg = {"agentpc_disk_mb": 50}
    def touched(s, p): s.t.append(p)

def test_routing_apps_and_video(monkeypatch):
    monkeypatch.setattr(chat, "enabled_for", lambda u: True)
    for t in ["Build me a working todo app", "Create a real CRM web app with a database", "make me a full-stack habit tracker", "code me a working snake game"]:
        assert chat.wants(t, {"username": "m"}), t
    for t in ["build me a working funnel", "make an ROI calculator", "build me a tracker for my clients", "make me a lead quiz"]:
        assert not chat.wants(t, {"username": "m"}), t
    monkeypatch.setattr(chat, "_video_on", lambda: False)
    assert not chat.wants("Make me a 6-second video of a sunrise over London", {"username": "m"})
    monkeypatch.setattr(chat, "_video_on", lambda: True)
    assert chat.wants("Make me a 6-second video of a sunrise over London", {"username": "m"})
    assert not chat.wants("cut this video into ads", {"username": "m"}) and not chat.wants("make me a video ad script", {"username": "m"})

def test_proxy_allows_app_methods_on_preview_paths():
    from operator_ai import public_proxy as P
    assert {"POST", "DELETE", "OPTIONS"} <= set(P.APP_METHODS)
    for ok in ("/p/AbCdEf123456", "/p/AbCdEf123456/", "/p/AbCdEf123456/api/todos/3", "/p/AbCdEf123456/static/app.js"):
        assert P.PREVIEW_RE.match(ok), ok
    for bad in ("/p/AbCdEf123456/../x", "/p/AbCdEf123456/.env", "/p/AbCdEf123456/a/.git/config", "/api/x"):
        assert not P.PREVIEW_RE.match(bad), bad

def test_publish_validation(base):
    k = "a" * 32; d = sb.store(k) / "todo"; d.mkdir(parents=True)
    (d / "app.py").write_text("from flask import Flask\napp=Flask(__name__)\n"); (d / ".env").write_text("X=1")
    (d / "venv").mkdir(); (d / "venv" / "big").write_text("x")
    with pytest.raises(A.AppError): A.publish(k, "todo", start="pip install flask && python3 app.py")
    with pytest.raises(A.AppError): A.publish(k, "nope")
    r = A.publish(k, "todo", start="python3 app.py")
    assert r["url"] == f"/p/{r['tok']}/" and A.find(r["tok"]) and r["zip"] == "todo.zip" and (sb.store(k) / "todo.zip").exists()
    src = A.app_dir(k, r["tok"]) / "src"
    assert (src / "app.py").exists() and not (src / ".env").exists() and not (src / "venv").exists()
    assert not A.find("nosuchtoken12345")

@pytest.mark.skipif(sys.platform == "win32", reason="os.symlink needs the SeCreateSymbolicLink privilege on Windows (WinError 1314 for a normal user); the symlink refusal is checked on Linux, the deploy target")
def test_publish_refuses_a_symlink(base):
    """Split out of test_publish_validation (same assertions) so the rest of that test also runs where a symlink can't be made."""
    k = "a" * 32; d = sb.store(k) / "todo"; d.mkdir(parents=True)
    (d / "app.py").write_text("from flask import Flask\napp=Flask(__name__)\n")
    assert A.publish(k, "todo", start="python3 app.py")["tok"]
    os.symlink("/etc/passwd", d / "pw.txt")
    with pytest.raises(A.AppError): A.publish(k, "todo")

def test_proxy_route_strips_cookies_rewrites_location_sets_csp(base, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from operator_ai import api_agentpc
    k = "b" * 32; d = sb.store(k) / "crm"; d.mkdir(parents=True); (d / "app.py").write_text("x")
    tok = A.publish(k, "crm", start="python3 app.py")["tok"]
    seen = []
    class R:
        status_code = 302; content = b"ok"
        headers = {"location": "/done", "set-cookie": "sid=1", "content-type": "text/html", "content-security-policy": "none"}
    def fake(t, method="GET", path="/", body=b"", headers=None, timeout=20):
        seen.append((t, method, path, body, dict(headers or {}))); return R()
    monkeypatch.setattr(A, "request", fake)
    app = FastAPI(); app.include_router(api_agentpc.router); c = TestClient(app)
    r = c.post(f"/p/{tok}/add?x=1", data={"name": "SAMPLE"}, headers={"cookie": "mbang_session=secret", "authorization": "Bearer y"}, follow_redirects=False)
    assert r.status_code == 302 and r.headers["location"] == f"/p/{tok}/done" and "set-cookie" not in r.headers
    assert "sandbox" in r.headers["content-security-policy"] and "allow-same-origin" not in r.headers["content-security-policy"]
    t, m, path, body, h = seen[0]
    assert (t, m, path) == (tok, "POST", "/add?x=1") and b"SAMPLE" in body
    assert "cookie" not in {x.lower() for x in h} and "authorization" not in {x.lower() for x in h} and h["host"] == "localhost"
    assert c.options(f"/p/{tok}/api").status_code == 204
    assert c.get(f"/p/{tok}", follow_redirects=False).headers["location"] == f"/p/{tok}/"
    assert c.get("/p/nosuchtoken12345/").status_code == 404
    def busy(*a, **kw): raise A.AppError("starting")
    monkeypatch.setattr(A, "request", busy)
    r = c.get(f"/p/{tok}/"); assert r.status_code == 503 and "starting" in r.text

def test_video_off_by_default_and_tool_says_so(base, monkeypatch):
    monkeypatch.delenv("OPERATOR_VIDEO_PROVIDER", raising=False)
    real = M._secret; monkeypatch.setattr(M, "_secret", lambda n: "" if n == "OPERATOR_VIDEO_PROVIDER" else real(n))
    assert not V.on() and "off" in V.status_text().lower()
    assert "switched off" in T.ai_video(Ctx("c" * 32), {"prompt": "x"})
    with pytest.raises(Exception): V.generate("x", "/tmp/x.mp4", seconds=1)

def test_video_cost_math():
    assert V.price(1, "grok-imagine-video-1.5-lite", "480p") == 0.02
    assert V.price(6, "grok-imagine-video-1.5-lite", "720p") == 0.18
    assert V.price(8, "grok-imagine-video-1.5", "1080p") == 2.0

def test_video_on_generates_with_cap(base, monkeypatch, tmp_path):
    monkeypatch.setenv("OPERATOR_VIDEO_PROVIDER", "xai"); monkeypatch.setenv("OPERATOR_XAI_VIDEO_DAILY_USD", "0.2")
    monkeypatch.setattr(M, "_secret", lambda n: "test-key" if n == "XAI_API_KEY" else "")
    from tests import _spend_fixture as F   # Package 42: the mandatory spend gate is opened only by the controlled fixture
    F.setup(tmp_path, monkeypatch); F.verified_supplier(monkeypatch)
    calls = []
    def fake(method, url, body=None, timeout=60):
        calls.append((method, url, body))
        if method == "POST": return {"request_id": "r1"}
        return {"status": "done", "video": {"url": "https://vidgen.x.ai/x.mp4", "duration": body and 0 or 6}}
    monkeypatch.setattr(V, "_call", fake)
    import urllib.request
    class Resp:
        def read(s, *a): return b"\x00\x00\x00\x18ftypmp42" + b"\0" * 2000
        def __enter__(s): return s
        def __exit__(s, *a): pass
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: Resp())
    c = Ctx("d" * 32); out = T.ai_video(c, {"prompt": "SAMPLE paper boat", "seconds": 6, "save_as": "videos/boat"})
    assert "videos/boat.mp4" in out and (sb.store(c.key) / "videos" / "boat.mp4").exists()
    assert calls[0][2]["duration"] == 6 and "test-key" not in out
    with pytest.raises(Exception): T.ai_video(c, {"prompt": "again", "seconds": 8})   # 0.12 + 0.16 > 0.20 cap

def test_one_off_reminders():
    now = datetime(2026, 11, 2, 23, 45, tzinfo=S.TZ).timestamp()
    p = S.parse_once("remind me tomorrow at 3pm to call Sam", now)
    assert p["freq"] == "once" and p["title"] == "Reminder: call Sam" and S.label(p).startswith("Once, Tue 03 Nov at 15:00")
    assert S.parse_once("In 2 hours remind me to stretch", now)["at"] == now + 7200
    assert S.parse_once("on Friday at 10am give me 3 hook ideas", now)["kind"] == "prompt"
    for t in ["remind me what my cost per client was", "tomorrow I have a launch, help me plan", "every monday send me my numbers summary"]:
        assert not S.parse_once(t, now), t
    assert S.parse("Weekdays at 8am remind me to send my DMs")["freq"] == "weekdays"
    s = {**p, "runs": []}; assert S.next_run(s, now) == p["at"]
    s["runs"] = [{"at": now}]; assert S.next_run(s, now) is None


def test_video_guard_follows_owner_flag(monkeypatch, tmp_path):
    """Owner flag off: refused. Flag on: polling is allowed, but (Package 42) the billed START is refused unless it runs inside
    an open ai_ledger.charge (verified pricing + bound approval), here via the controlled spend fixture (tests/_spend_fixture.py)."""
    from operator_ai import media_providers as M, ai_ledger
    from tests import _spend_fixture as F
    u = "https://api.x.ai/v1/videos/generations"
    monkeypatch.setattr(M, "xai_video_on", lambda: False)
    with pytest.raises(M.BlockedProvider): M.guard_url(u)
    monkeypatch.setattr(M, "xai_video_on", lambda: True)
    M.guard_url("https://api.x.ai/v1/videos/req_abc123")
    with pytest.raises(M.SpendBlocked, match="AI spend blocked"): M.guard_url(u)
    F.setup(tmp_path, monkeypatch, approvals=F.default_approvals() + [{"id": "apr-v", "tenant": "*", "member": "*", "purpose": "video",
            "provider": "xai", "model": "grok-imagine-video-1.5-lite@480p", "max_cost_usd": 1.0, "max_total_usd": 1.0}])
    F.verified_supplier(monkeypatch)
    with ai_ledger.charge("xai", "grok-imagine-video-1.5-lite@480p", "video_second", 2, purpose="video") as ch:
        M.guard_url(u); ch.sent(); ch.settle()
    with pytest.raises(M.BlockedProvider): M.guard_url("https://api.openai.com/v1/videos")


def test_app_task_safety_net_publishes_once(monkeypatch, tmp_path):
    from operator_ai.agentpc import runner as RN, tools as T, sandbox as sb
    (tmp_path / "todo").mkdir(); (tmp_path / "todo" / "app.py").write_text("from flask import Flask\napp = Flask(__name__)\n")
    (tmp_path / "notes.py").write_text("print('hi')\n")
    monkeypatch.setattr(sb, "safe_path", lambda key, rel: tmp_path / rel)
    calls = []
    def fake_publish(ctx, a):
        calls.append(a); ctx.links.append("/p/TESTTOKEN12345/"); return "LIVE: /p/TESTTOKEN12345/ is serving the running app (GET / -> 200). Page starts: 'x'"
    monkeypatch.setitem(T.TOOLS, "publish_app", fake_publish)
    class Turn:
        def step(self, *a, **k): pass
    ctx = RN.Ctx.__new__(RN.Ctx)
    ctx.turn, ctx.sid, ctx.key, ctx.n, ctx.log, ctx.links = Turn(), "s1", "k", 24, [], []
    ctx.files = ["todo/app.py", "notes.py"]; ctx.cfg = {"agentpc_task_steps": 24}; ctx.t_end = time.time() + 60
    ctx.text = "Build me a working todo app where I can add tasks, saved in a database. Put it live at a link I can use."
    assert "STEPS LEFT" in RN._app_nudge(ctx)
    out = RN._app_safety_net(ctx)
    assert out.startswith("LIVE:") and calls == [{"dir": "todo"}] and ctx.n == 25
    assert RN._app_safety_net(ctx) == "" and len(calls) == 1      # already live: no second publish
    ctx.links = []; ctx.text = "Write me a blog post about roses"
    assert RN._app_safety_net(ctx) == "" and RN._app_nudge(ctx) == ""


def test_app_html_keeps_root_links_inside_prefix():
    from operator_ai import api_agentpc as AP
    tok = "AbCdEfGhIjKlMn12"
    html = b'<html><head><title>x</title></head><body><form action="/add" method="post"></form><a href="/p/AbCdEfGhIjKlMn12/x">x</a>' \
           b'<img src="//cdn.example/x.png"><a href="https://example.com/">e</a><script>fetch("/api/t")</script></body></html>'
    out = AP._app_html(html, tok, "text/html; charset=utf-8").decode()
    assert 'action="/p/AbCdEfGhIjKlMn12/add"' in out and 'href="/p/AbCdEfGhIjKlMn12/x"' in out
    assert 'src="//cdn.example/x.png"' in out and 'href="https://example.com/"' in out
    assert out.index("<script>(function(){var P=\"/p/AbCdEfGhIjKlMn12\"") < out.index("<title>")
    assert AP._app_html(b'{"a": "/x"}', tok, "application/json") == b'{"a": "/x"}'


def test_publish_flags_forms_the_server_cannot_take(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from operator_ai.agentpc import tools as T, apps as A
    app = FastAPI(); deleted = []
    @app.post("/add")
    def add(): return "ok"
    @app.get("/delete/{i}")
    def delete(i: int): deleted.append(i); return "gone"
    c = TestClient(app)
    class R:
        def __init__(self, r): self.status_code, self.headers = r.status_code, {k.lower(): v for k, v in r.headers.items()}
    monkeypatch.setattr(A, "request", lambda tok, method, path, **k: R(c.request(method, path)))
    html = '<form action="/add" method="post"></form><form method="POST" action="/toggle/1"></form><form action="/delete/1" method="post"></form><form action="/search"></form>'
    assert T._missing_form_routes("tok", html) == ["/toggle/1", "/delete/1"]
    assert deleted == []     # the check never runs a route


def test_app_edited_after_publish_is_republished(monkeypatch, tmp_path):
    from operator_ai.agentpc import runner as RN, tools as T, sandbox as sb
    (tmp_path / "todo").mkdir(); f = tmp_path / "todo" / "app.py"; f.write_text("from flask import Flask\n")
    monkeypatch.setattr(sb, "safe_path", lambda key, rel: tmp_path / rel)
    calls = []
    def fake_publish(ctx, a):
        calls.append(a); ctx.links.append("/p/NEWTOKEN123456/"); ctx.app_pub = {"dir": "todo", "t": time.time() + 1, "url": "/p/NEWTOKEN123456/"}
        return "LIVE: /p/NEWTOKEN123456/ is serving the running app. Page starts: 'x'"
    monkeypatch.setitem(T.TOOLS, "publish_app", fake_publish)
    class Turn:
        def step(self, *a, **k): pass
    ctx = RN.Ctx.__new__(RN.Ctx)
    ctx.turn, ctx.sid, ctx.key, ctx.n, ctx.log = Turn(), "s1", "k", 10, []
    ctx.files = ["todo/app.py"]; ctx.cfg = {"agentpc_task_steps": 24}; ctx.t_end = time.time() + 60
    ctx.text = "Build me a working todo app and put it live at a link"
    ctx.links = ["/p/OLDTOKEN1234567/"]; ctx.app_pub = {"dir": "todo", "t": time.time() + 100, "url": "/p/OLDTOKEN1234567/"}
    assert "LIVE at /p/OLDTOKEN1234567/" in RN._app_nudge(ctx)
    assert RN._app_safety_net(ctx) == "" and calls == []          # unchanged since publish: nothing to do
    ctx.app_pub["t"] = time.time() - 100                            # edited after the snapshot
    assert RN._app_safety_net(ctx).startswith("LIVE: /p/NEWTOKEN123456/") and calls == [{"dir": "todo"}]


def test_orphaned_running_turn_is_marked_stopped(tmp_path, monkeypatch):
    import json, time
    from operator_ai import agent, db
    rows = {7: {"id": 7, "role": "assistant", "text": "Working on it", "meta": json.dumps({"status": "running", "ms": 1000}), "created": time.time() - 2000}}
    monkeypatch.setattr(db, "q", lambda sql, args=(), one=False: rows[args[0]] if one else [])
    def x(sql, args=()): rows[args[2]].update(text=args[0], meta=args[1])
    monkeypatch.setattr(db, "x", x)
    monkeypatch.setattr(agent, "live", lambda mid: None)
    r = dict(rows[7]); m = agent._orphan(r, json.loads(r["meta"]))
    assert m["status"] == "stopped" and m["interrupted"] and agent.ORPHAN_NOTE in rows[7]["text"]
    fresh = {"id": 8, "role": "assistant", "text": "", "created": time.time() - 30}
    assert agent._orphan(fresh, {"status": "running", "ms": 5000})["status"] == "running"   # still within the window: untouched


def _video_env(monkeypatch, tmp_path, usd="1", member="3"):
    monkeypatch.setenv("OPERATOR_VIDEO_PROVIDER", "xai"); monkeypatch.setenv("OPERATOR_XAI_VIDEO_DAILY_USD", usd)
    monkeypatch.setenv("OPERATOR_XAI_VIDEO_MEMBER_DAILY", member)
    monkeypatch.setattr(M, "_secret", lambda n: "test-key" if n == "XAI_API_KEY" else "")
    from tests import _spend_fixture as F   # Package 42: a paid clip needs the mandatory spend gate open (controlled fixture)
    F.setup(tmp_path, monkeypatch); F.verified_supplier(monkeypatch)
    def fake(method, url, body=None, timeout=60):
        if method == "POST": return {"request_id": "r1"}
        return {"status": "done", "video": {"url": "https://vidgen.x.ai/x.mp4"}}
    monkeypatch.setattr(V, "_call", fake)
    import urllib.request
    class Resp:
        def read(s, *a): return b"\x00\x00\x00\x18ftypmp42" + b"\0" * 2000
        def __enter__(s): return s
        def __exit__(s, *a): pass
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: Resp())

def test_video_per_member_daily_clip_cap_and_owner_status(monkeypatch, tmp_path):
    _video_env(monkeypatch, tmp_path)
    for i in range(3): V.generate("SAMPLE boat", tmp_path / f"a{i}.mp4", seconds=2, member="demo-a")
    assert not V.room("demo-a") and V.room("demo-b")
    with pytest.raises(V.VideoCap, match="3 clips"): V.generate("SAMPLE boat", tmp_path / "a4.mp4", seconds=1, member="demo-a")
    V.generate("SAMPLE boat", tmp_path / "b.mp4", seconds=1, member="demo-b")
    s = V.status()
    assert s["on"] and s["today"] == 4 and s["usd_today"] == 0.14 and s["cap_usd"] == 1.0 and s["cap_member"] == 3 and s["price_per_s"] == 0.02
    assert s["by_member"][0] == {"member": "demo-a", "n": 3} and "test-key" not in json.dumps(s)

def test_video_not_started_is_not_billed(monkeypatch, tmp_path):
    _video_env(monkeypatch, tmp_path)
    def boom(*a, **k): raise RuntimeError("down")
    monkeypatch.setattr(V, "_call", boom)
    with pytest.raises(RuntimeError): V.generate("x", tmp_path / "x.mp4", seconds=2, member="m")
    u = V.usage(); assert u["usd"] == 0 and u["n"] == 0 and not (u.get("by") or {}).get("m")

def test_video_dollar_cap_blocks(monkeypatch, tmp_path):
    _video_env(monkeypatch, tmp_path, usd="0.05", member="9")
    V.generate("x", tmp_path / "x.mp4", seconds=2, member="m")
    with pytest.raises(V.VideoCap, match="budget"): V.generate("x", tmp_path / "y.mp4", seconds=2, member="n")

def test_chat_video_goes_xai_then_inhouse_at_cap(monkeypatch, tmp_path):
    from operator_ai import creative_jobs as CJ, creatives as Cr
    _video_env(monkeypatch, tmp_path, member="1")
    # The delivery gate now reads the actual frames and duration. The old mock only had an MP4 header.
    import subprocess, urllib.request
    clip = tmp_path / "boat.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=blue:s=180x320:d=1", str(clip)], check=True)
    monkeypatch.setattr(urllib.request, "urlopen", lambda *args, **kwargs: clip.open("rb"))
    monkeypatch.setattr(Cr, "FILES", tmp_path / "files")
    monkeypatch.setattr(CJ, "_tenant_id", lambda: "demo-x")
    seen = []
    monkeypatch.setattr(CJ, "_run_inhouse", lambda jid, reason=None: seen.append(reason))
    assert CJ._want_secs({"ask": "Make me a 2-second video of a boat"}) == 2 and CJ._want_secs({"ask": "a video"}) == 6
    j = CJ.start("video", "9:16", "SAMPLE paper boat", user="m", fallback=True, ask="a 1-second video of a paper boat", inhouse=True, ai=True, sync=True)
    assert j["source"] == "ai" and j["status"] == "done" and j["file"].endswith(".mp4") and "AI video" in j["message"]
    assert CJ._load()[j["id"]]["source"] == "xai_video"
    j2 = CJ.start("video", "9:16", "SAMPLE paper boat", user="m", fallback=True, ask="a 1-second video", inhouse=True, ai=True, sync=True)
    assert seen == ["xai_video_cap"] and "1 clips" in (CJ._load()[j2["id"]].get("cap_note") or "")
    monkeypatch.setenv("OPERATOR_VIDEO_PROVIDER", "off")
    j3 = CJ.start("video", "9:16", "SAMPLE", user="m", fallback=True, ask="video", inhouse=True, ai=True, sync=True)
    assert len(seen) == 2 and CJ._load()[j3["id"]]["source"] == "inhouse"

def test_inhouse_cap_message_is_clear(monkeypatch, tmp_path):
    from operator_ai import creative_jobs as CJ
    assert "AI video limit" in CJ.INHOUSE_WHY["xai_video_cap"]

def test_chat_route_skips_computer_when_no_video_room(monkeypatch):
    monkeypatch.setattr(chat, "enabled_for", lambda u: True); monkeypatch.setattr(chat, "_video_on", lambda: True)
    monkeypatch.setattr(chat, "_video_room", lambda: True)
    assert chat.route("Make me a 2-second video of a sunrise over London", "t", {"username": "m"})
    monkeypatch.setattr(chat, "_video_room", lambda: False)
    assert chat.route("Make me a 2-second video of a sunrise over London", "t", {"username": "m"}) is None

def test_owner_command_shows_ai_video():
    src = (Path(__file__).resolve().parents[1] / "operator_ai" / "owner_command.py").read_text()
    assert 'out["ai_video"] = _mv.status()' in src
    tsx = (Path(__file__).resolve().parents[1] / "web" / "src" / "views" / "OwnerCommand.tsx").read_text()
    assert "<AiVideo d={d} />" in tsx and "cc-aivideo" in tsx
    sh = (Path(__file__).resolve().parents[1] / "scripts" / "watchdog.sh").read_text()
    assert 'OPERATOR_VIDEO_PROVIDER="${OPERATOR_VIDEO_PROVIDER:-xai}"' in sh and 'OPERATOR_XAI_VIDEO_DAILY_USD="${OPERATOR_XAI_VIDEO_DAILY_USD:-1}"' in sh

def test_wrap_says_video_limit_plainly(monkeypatch):
    from operator_ai import agent
    r = {"tool": "creative", "status": "done", "source": "inhouse", "kind": "video", "secs": 8, "reason": "xai_video_cap"}
    said = []
    class T:
        user_text = "Make me a 2-second video"; user = {"username": "m"}; text = ""
        def say(self, t): said.append(t)
        def stream(self, *a, **k): self.text += "Your 8-second motion ad is ready with captions."; return "Your 8-second motion ad is ready with captions."
        def __getattr__(self, k): return lambda *a, **kw: None
    monkeypatch.setattr(agent.llm, "available", lambda: False); monkeypatch.setattr(agent.llm, "_proxied", lambda: False)
    agent._wrap(T(), [r]); assert "AI video limit is reached" in said[0] and "free in-house motion ad" in said[0]
    monkeypatch.setattr(agent.llm, "available", lambda: True)
    t = T(); agent._wrap(t, [r])
    assert "AI video limit is reached" in said[-1] and "free in-house motion ad" in said[-1]   # said as its own line after the wrap-up; text already shown is never rewritten
    assert t.text == "Your 8-second motion ad is ready with captions."

def test_agentpc_download_serves_clips_inline(base, monkeypatch):
    src = (Path(__file__).resolve().parents[1] / "operator_ai" / "api_agentpc.py").read_text()
    assert 'mt.startswith(("image/", "video/", "audio/"))' in src
    tsx = (Path(__file__).resolve().parents[1] / "web" / "src" / "views" / "Agent.tsx").read_text()
    assert 'data-testid="computer-video"' in tsx
