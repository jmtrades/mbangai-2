"""grokparity-v1: Grok-style capabilities. Owner-gated xAI images (off by default), member-computer routing for files/code,
preview links (traversal-safe, sandboxed), proxy allow-list."""
import base64, io, json, os, tempfile
from pathlib import Path
import pytest
os.environ.setdefault("OPERATOR_DATA_DIR", tempfile.mkdtemp())
from operator_ai import media_providers as M
from operator_ai.agentpc import chat, tools as T, sandbox as sb

PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==") + b"\0" * 2000

@pytest.fixture()
def xoff(monkeypatch):
    monkeypatch.delenv("OPERATOR_IMAGE_PROVIDER", raising=False)
    real = M._secret; monkeypatch.setattr(M, "_secret", lambda n: "" if n == "OPERATOR_IMAGE_PROVIDER" else real(n))

@pytest.fixture()
def xon(monkeypatch, tmp_path):
    """Owner switched xAI images on. Package 42: a paid image also needs the mandatory spend gate open, so this uses the
    controlled spend fixture (temp ledger + verified-in-test pricing COPY + approval + fake supplier; tests/_spend_fixture.py)."""
    from tests import _spend_fixture as F
    monkeypatch.setenv("OPERATOR_IMAGE_PROVIDER", "xai"); monkeypatch.setenv("OPERATOR_XAI_IMAGE_DAILY", "3")
    monkeypatch.setattr(M, "_secret", lambda n: "test-key" if n == "XAI_API_KEY" else "")
    F.setup(tmp_path, monkeypatch); F.verified_supplier(monkeypatch)
    calls = []
    class R:
        def __init__(s, b): s.b = b
        def read(s): return s.b
        def __enter__(s): return s
        def __exit__(s, *a): pass
    def fake(req, timeout=0):
        calls.append({"url": req.full_url, "body": json.loads(req.data), "auth": req.headers.get("Authorization")})
        return R(json.dumps({"data": [{"b64_json": base64.b64encode(PNG).decode()}]}).encode())
    import urllib.request
    monkeypatch.setattr(urllib.request, "urlopen", fake)
    return calls

def test_off_by_default_everything_refused(xoff):
    assert not M.xai_image_on()
    with pytest.raises(M.BlockedProvider): M.guard_url("https://api.x.ai/v1/images/generations")
    with pytest.raises(M.BlockedProvider): M.xai_image("x", "/tmp/x.png")
    with pytest.raises(M.BlockedProvider): M.generate("image", "x", provider="xai")

def test_on_allows_only_image_endpoints(xon):
    assert M.xai_image_on()
    M.guard_url("https://api.x.ai/v1/images/generations"); M.guard_url("https://api.x.ai/v1/images/edits")
    for bad in ("https://api.x.ai/v1/videos/generations", "https://api.x.ai/v1/images/variations", "https://api.openai.com/v1/images/generations",
                "https://evil.example/api.x.ai/v1/images/generations"):
        with pytest.raises(M.BlockedProvider): M.guard_url(bad)
    with pytest.raises(M.BlockedProvider): M.generate("image", "x", provider="xai")   # the Higgsfield generate() entry stays Higgsfield-only

def test_generate_and_edit_write_file_and_ledger(xon, tmp_path):
    out = M.xai_image("a cosy garden cafe", tmp_path / "a.png", aspect="16:9")
    assert Path(out["path"]).read_bytes() == PNG and out["usd"] == 0.02
    assert xon[0]["url"].endswith("/images/generations") and xon[0]["body"]["aspect_ratio"] == "16:9" and xon[0]["auth"] == "Bearer test-key"
    e = M.xai_image("make the sky purple", tmp_path / "b.png", image_bytes=PNG)
    assert xon[1]["url"].endswith("/images/edits") and xon[1]["body"]["image"]["url"].startswith("data:image/png;base64,") and e["usd"] == 0.022
    u = M.xai_usage(); assert u["n"] == 2 and abs(u["usd"] - 0.042) < 1e-9 and "test-key" not in json.dumps(u)

def test_daily_cap(xon, tmp_path):
    for i in range(3): M.xai_image("x", tmp_path / f"{i}.png")
    with pytest.raises(M.XaiCap): M.xai_image("x", tmp_path / "4.png")

def test_creative_job_uses_xai_when_on_and_falls_back(xon, monkeypatch, tmp_path):
    from operator_ai import creative_jobs as J, creatives as C
    monkeypatch.setattr(C, "FILES", tmp_path / "files")
    j = J.start("image", "1:1", "a garden cafe at dawn", user="t", sync=True, ai=True, inhouse=True, fallback=True)
    assert j["source"] == "ai" and j["status"] == "done" and (tmp_path / "files" / j["file"]).exists()
    assert J._load()[j["id"]]["source"] == "xai"
    called = []
    monkeypatch.setattr(M, "xai_image", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    monkeypatch.setattr(J, "run_inhouse", lambda jid, why: called.append(why))
    J.start("image", "1:1", "x", user="t", sync=True, ai=True, inhouse=True, fallback=True)
    assert called == ["xai_failed"]

def test_creative_job_without_ai_flag_unchanged(xon, monkeypatch):
    from operator_ai import creative_jobs as J
    seen = []; monkeypatch.setattr(J, "run_inhouse", lambda jid, why=None: seen.append(why))
    j = J.start("image", "1:1", "x", user="t", sync=True, inhouse=True)
    assert j.get("source") != "xai"

@pytest.fixture()
def base(tmp_path, monkeypatch):
    (tmp_path / "members").mkdir(); monkeypatch.setenv("OPERATOR_AGENTPC_BASE", str(tmp_path)); return tmp_path

class Ctx:
    def __init__(s, key): s.key, s.n, s.links, s.t = key, 1, [], []; s.cfg = {"agentpc_disk_mb": 50}
    def touched(s, p): s.t.append(p)

def test_ai_image_tool_off_and_on(base, xoff):
    c = Ctx("c" * 32); assert "switched off" in T.ai_image(c, {"prompt": "x"})

def test_ai_image_tool_edits_upload(base, xon):
    k = "d" * 32; (sb.store(k) / "uploads").mkdir(parents=True); (sb.store(k) / "uploads" / "p.png").write_bytes(PNG)
    c = Ctx(k); r = T.ai_image(c, {"prompt": "purple sky", "edit": "uploads/p.png", "save_as": "images/edited.png"})
    assert "AI edit" in r and (sb.store(k) / "images" / "edited.png").exists() and xon[0]["url"].endswith("/edits")
    with pytest.raises(Exception): T.ai_image(c, {"prompt": "x", "edit": "../../etc/passwd"})

@pytest.mark.skipif(os.name == "nt", reason="creates a symlink: needs a privilege Windows dev machines lack; runs on Linux CI and Render")
def test_publish_preview_and_serve(base):
    k = "e" * 32; d = sb.store(k) / "site"; d.mkdir(parents=True)
    (d / "index.html").write_text("<h1>hi</h1>"); (d / "app.js").write_text("1"); (d / ".env").write_text("SECRET")
    os.symlink("/etc/passwd", d / "pw.css")
    c = Ctx(k)
    with pytest.raises(T.ToolError): T.publish_preview(c, {"dir": "site"})
    (d / "pw.css").unlink(); T.publish_preview(c, {"dir": "site"})
    tok = c.links[0].rstrip("/").split("/")[-1]
    assert tok.isalnum() and T.preview_file(tok, "index.html").read_text() == "<h1>hi</h1>"
    for bad in (".env", "pw.css", "../files/site/index.html", "../../x"):
        try: r = T.preview_file(tok, bad)
        except Exception: r = None
        assert r is None, bad
    try: r = T.preview_file("nosuchtoken123", "index.html")
    except Exception: r = None
    assert r is None

def test_proxy_preview_regex():
    from operator_ai import public_proxy as P
    assert P.PREVIEW_RE.match("/p/AbCdEf123456/") and P.PREVIEW_RE.match("/p/AbCdEf123456/js/app.js")
    for bad in ("/p/short/", "/p/AbCdEf123456/../x", "/p/AbCdEf123456/.env", "/p/AbCd-f123456/", "/api/x"):
        assert not P.PREVIEW_RE.match(bad), bad

def test_routing_grok_style(monkeypatch):
    monkeypatch.setattr(chat, "enabled_for", lambda u: True)
    yes = ["Make me a Word doc explaining compound interest for beginners", "Create a 5-slide PowerPoint deck on cold email basics",
           "Build me an Excel spreadsheet budget tracker with formulas", "Run some Python to simulate 10,000 coin flips and tell me the result",
           "Scaffold a FastAPI project for a booking API with tests and give me a zip",
           "Make me a 30-second voice note welcoming new members to the programme"]
    no = ["Export my ad audit as Excel", "make me a spreadsheet of my leads", "give me a word doc of the offer", "write my webinar script", "Make the hook punchier"]
    for t in yes: assert chat.wants(t, {"username": "m"}), t
    for t in no: assert not chat.wants(t, {"username": "m"}), t
    assert chat.wants_image_edit("Make the background of this image blue", [{"name": "a.png", "ext": "png"}])
    assert not chat.wants_image_edit("Review this ad and score it", [{"name": "a.png", "ext": "png"}])

def test_voice_note_tool(base, monkeypatch):
    from operator_ai import voice as V
    monkeypatch.setattr(V, "tts", lambda t: (b"ID3" + b"\0" * 500, "audio/mpeg"))
    k = "f" * 32; sb.store(k); c = Ctx(k)
    assert "Saved audio/welcome.mp3" in T.voice_note(c, {"text": "Welcome in.", "save_as": "audio/welcome"})
    assert (sb.store(k) / "audio" / "welcome.mp3").read_bytes()[:3] == b"ID3"
    monkeypatch.setattr(V, "tts", lambda t: (_ for _ in ()).throw(V.VoiceError("cap")))
    with pytest.raises(T.ToolError, match="limit"): T.voice_note(c, {"text": "x"})


def test_ai_loop_repeat_guard(monkeypatch):
    """A model that repeats the exact same step is not re-run and the task finishes (no TTS / step burn)."""
    from operator_ai import llm
    from operator_ai.agentpc import runner, tools as T
    calls = []
    class Ctx:
        cfg = {"agentpc_task_steps": 24}; text = "voice note"; n = 0; t_end = 9e18; files = ["a.mp3"]
        class turn:
            @staticmethod
            def say(x): pass
        def run(self, tool, args):
            calls.append(tool); self.n += 1; return "Saved a.mp3"
    monkeypatch.setattr(T, "list_files", lambda ctx: "a.mp3")
    monkeypatch.setattr(llm, "chat", lambda *a, **k: ({"tool": "voice_note", "args": {"text": "hi"}}, 0))
    out = runner.ai_loop(Ctx())
    assert calls == ["voice_note"] and out.startswith("Done.") and "a.mp3" in out


def test_partial_summary_survives_safe_filter():
    """'I made <file with a number>' read as an income claim and was stripped; the partial/auto-finish wording must survive agent.safe."""
    from operator_ai import agent
    from operator_ai.agentpc import runner
    class Ctx: files = ["ad_budget_3months.xlsx"]
    s = runner._auto_finish(Ctx())
    assert "ad_budget_3months.xlsx" in agent.safe(s)
    s2 = "Saved so far: ad_budget_3months.xlsx. I ran out of steps before a final check, so ask me to carry on if anything's missing or broken."
    assert "ad_budget_3months.xlsx" in agent.safe(s2)


def test_ai_loop_same_result_nudges_finish(monkeypatch):
    from operator_ai import llm
    from operator_ai.agentpc import runner, tools as T
    seen = []
    class Ctx:
        cfg = {"agentpc_task_steps": 30}; text = "sheet"; n = 0; t_end = 9e18; files = ["a.xlsx"]
        class turn:
            @staticmethod
            def say(x): pass
        def run(self, tool, args):
            self.n += 1; return "exit 0\nSTDOUT:\nBudget rebuilt"
    monkeypatch.setattr(T, "list_files", lambda ctx: "a.xlsx")
    def chat(sysm, prompt, **k):
        seen.append(prompt)
        if "The work is done: call finish now" in prompt: return {"tool": "finish", "args": {"summary": "Saved a.xlsx"}}, 0
        return {"tool": "run_python", "args": {"code": f"print({len(seen)})"}}, 0
    monkeypatch.setattr(llm, "chat", chat)
    assert runner.ai_loop(Ctx()) == "Saved a.xlsx" and len(seen) == 4

def test_per_member_cap_and_owner_status(xon, monkeypatch, tmp_path):
    monkeypatch.setenv("OPERATOR_XAI_IMAGE_DAILY", "10"); monkeypatch.setenv("OPERATOR_XAI_IMAGE_MEMBER_DAILY", "2")
    for i in range(2): M.xai_image("x", tmp_path / f"a{i}.png", member="t-a")
    with pytest.raises(M.XaiCap): M.xai_image("x", tmp_path / "a3.png", member="t-a")
    M.xai_image("x", tmp_path / "b0.png", member="t-b")   # another member still has room
    s = M.xai_status()
    assert s["on"] and s["today"] == 3 and s["cap_global"] == 10 and s["cap_member"] == 2
    assert {r["member"]: r["n"] for r in s["by_member"]} == {"t-a": 2, "t-b": 1}
    assert "test-key" not in json.dumps(s)

def test_image_refused_when_spend_gate_closed(xon, monkeypatch, tmp_path):
    """Package 42: with the activation record gone the same call is refused before any request, the slot is returned."""
    monkeypatch.delenv("OPERATOR_AI_LEDGER_ACTIVATION")
    with pytest.raises(M.SpendBlocked, match="AI spend blocked"): M.xai_image("x", tmp_path / "n.png", member="t-a")
    assert xon == [] and M.xai_usage()["n"] == 0

def test_caps_default_and_refused_call_not_counted(xon, monkeypatch, tmp_path):
    monkeypatch.delenv("OPERATOR_XAI_IMAGE_DAILY"); assert M.xai_caps() == {"global": 50, "member": 20}
    import urllib.request, urllib.error
    def bad(req, timeout=0): raise urllib.error.HTTPError(req.full_url, 400, "bad", {}, io.BytesIO(b'{"error":"nope"}'))
    monkeypatch.setattr(urllib.request, "urlopen", bad)
    with pytest.raises(RuntimeError): M.xai_image("x", tmp_path / "z.png", member="t-a")
    assert M.xai_usage()["n"] == 0 and (M.xai_usage().get("by") or {}).get("t-a", 0) == 0

def test_ai_restyle_with_attachment_routes_to_computer():
    from operator_ai.agentpc import chat as CH
    a = [{"ext": "png"}]
    assert CH.wants_image_edit("Use the AI image editor on this uploaded image: restyle it as a soft watercolour illustration.", a)
    assert CH.wants_image_edit("Redraw it in the style of a vintage poster", a)
    assert CH.wants_image_edit("turn this into a cartoon", a)
    assert not CH.wants_image_edit("What does this image say and what would you change to make it a better ad?", a)
    assert not CH.wants_image_edit("restyle it as a watercolour", [{"ext": "pdf"}])
