"""grokparity-v4: installed-package list for the member computer, the code-task finish guard (no 'Done' on failing tests or a missing
README/zip), no 'ready' claim for a file nothing made, and fast parallel research reads."""
import http.server, os, re, tempfile, threading, time
from pathlib import Path
import pytest
os.environ.setdefault("OPERATOR_DATA_DIR", tempfile.mkdtemp())
from operator_ai.agentpc import runner, sandbox as sb, tools as T
from operator_ai import agent, browser_service as bs, research, db

SCAFFOLD = "Scaffold a Python FastAPI project for a booking API with models, routes, tests and a README, run the tests, and give me the code as a zip."

@pytest.fixture()
def base(tmp_path, monkeypatch):
    (tmp_path / "members").mkdir(); monkeypatch.setenv("OPERATOR_AGENTPC_BASE", str(tmp_path)); return tmp_path

class _Turn:
    def __init__(s): s.steps = []; s.said = []
    def step(s, *a, **k): s.steps.append(k)
    def say(s, x): s.said.append(x)

def _ctx(key, text, files=()):
    class C:
        pass
    c = C(); c.key, c.text, c.files, c.cfg, c.n, c.t_end = key, text, list(files), {"agentpc_task_steps": 24}, 0, 9e18
    c.turn = _Turn(); return c

# ---- (1) installed packages
def test_doc_lists_installed_packages_and_no_pip():
    for p in ("sqlalchemy", "python-multipart", "jinja2", "requests", "fastapi", "pytest", "httpx"): assert p in T.PACKAGES
    assert "ONLY these" in T.DOC and "pip install" in T.DOC and "never create a venv" in T.DOC

VENV = Path("/opt/mbang-agentpc/venv/bin/python")
@pytest.mark.skipif(not VENV.exists(), reason="no member-computer venv on this box")
def test_every_listed_package_imports_in_the_computer_venv():
    import subprocess
    mods = {"PIL/Pillow": "PIL", "python-docx": "docx", "python-pptx": "pptx", "bs4": "bs4", "email-validator": "email_validator", "python-multipart": "multipart",
            "sqlalchemy (2.x)": "sqlalchemy", "python-dotenv": "dotenv", "pyyaml": "yaml", "python-dateutil": "dateutil", "requests (no internet though)": "requests"}
    names = [mods.get(x.strip(), x.strip()) for x in T.PACKAGES.split(",")]
    r = subprocess.run([str(VENV), "-c", "import " + ", ".join(names)], capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr[-400:]

# ---- (2) finish guard
def test_test_result_parsing():
    assert runner._test_ok("exit 0 in 1.2s\nSTDOUT:\n5 passed in 0.3s")
    assert not runner._test_ok("exit 1 in 1s\nSTDOUT:\n1 failed, 4 passed")
    assert not runner._test_ok("exit 0 in 1s\nSTDOUT:\n2 failed, 3 passed")           # a wrapper that swallowed pytest's exit code
    assert not runner._test_ok("exit 2 in 1s\nSTDERR:\nModuleNotFoundError: No module named 'sqlalchemy'")
    assert not runner._test_ok("exit 0 in 1s\nSTDOUT:\nno tests ran in 0.01s")
    assert runner.TEST_CMD.search("cd booking_api && python3 -m pytest -q") and not runner.TEST_CMD.search("ls -la")

def test_ctx_run_records_last_test(base, monkeypatch):
    from operator_ai import tenancy
    c = runner.Ctx(_Turn(), "s1", {"username": "demo"}, {"agentpc_task_steps": 24, "agentpc_task_minutes": 5}, SCAFFOLD)
    monkeypatch.setitem(T.TOOLS, "shell", lambda ctx, a: "exit 1 in 1s\nSTDOUT:\nFAILED tests/test_api.py::test_book - assert 500 == 201\n1 failed")
    c.run("shell", {"cmd": "cd booking_api && python3 -m pytest -q"})
    assert c.last_test["ok"] is False
    monkeypatch.setitem(T.TOOLS, "shell", lambda ctx, a: "exit 0 in 1s\nSTDOUT:\n6 passed")
    c.run("shell", {"cmd": "ls"})                      # not a test run: the last test result stands
    assert c.last_test["ok"] is False
    c.run("shell", {"cmd": "cd booking_api && python3 -m pytest -q"})
    assert c.last_test["ok"] is True

def _put(key, *paths):
    for p in paths:
        f = sb.store(key) / p; f.parent.mkdir(parents=True, exist_ok=True); f.write_text("x")

def test_unmet_lists_every_gap(base):
    k = "c" * 32; sb.store(k)
    c = _ctx(k, SCAFFOLD, ["booking_api/main.py"])
    assert runner.unmet(c) == ["the tests were never run", "there is no README yet", "the zip hasn't been made yet"]
    c.last_test = {"ok": False, "cmd": "pytest", "obs": "exit 1\nFAILED x"}
    _put(k, "booking_api/README.md"); c.files.append("booking_api/README.md")
    assert runner.unmet(c) == ["the last test run failed", "the zip hasn't been made yet"]
    c.last_test = {"ok": True, "cmd": "pytest", "obs": "exit 0"}; _put(k, "booking_api.zip"); c.files.append("booking_api.zip")
    assert runner.unmet(c) == []

def test_claimed_file_that_does_not_exist_is_not_counted(base):
    k = "d" * 32; sb.store(k)
    c = _ctx(k, "make the project and give me a zip", ["proj.zip"])      # touched but never really written
    assert runner.unmet(c) == ["the zip hasn't been made yet"]

def test_non_code_tasks_are_untouched(base):
    k = "e" * 32; sb.store(k)
    assert runner.unmet(_ctx(k, "Make me a Word doc explaining compound interest")) == []

def test_finish_pushback_then_honest_partial(base, monkeypatch):
    """The model says finish while tests fail: it is told what's missing (twice at most); if still not fixed, the task is partial, never 'Done'."""
    from operator_ai import llm
    k = "f" * 32; sb.store(k); _put(k, "booking_api/main.py")
    c = _ctx(k, SCAFFOLD, ["booking_api/main.py"]); c.last_test = {"ok": False, "cmd": "python3 -m pytest -q", "obs": "exit 1\nE   ModuleNotFoundError: No module named 'sqlalchemy'"}
    prompts = []
    def chat(sysm, prompt, **kw):
        prompts.append(prompt); return {"tool": "finish", "args": {"summary": "Done. All tests pass and the zip is ready."}}, 0
    monkeypatch.setattr(llm, "chat", chat); monkeypatch.setattr(T, "list_files", lambda ctx: "booking_api/main.py")
    out = runner.ai_loop(c)
    assert len(prompts) == 6 and "NOT FINISHED: the last test run failed; there is no README yet." in prompts[1]
    assert "python3 -m pytest -q" in prompts[1] and "booking_api/README.md" in prompts[1] and "ModuleNotFoundError" in prompts[1] and "zipped for you" in prompts[1]
    assert out.startswith("Done.")                      # the loop hands back the model's words; run() applies the guard
    gaps = runner.unmet(c); s = runner.honest_partial(c, gaps)
    assert s.startswith("Not finished yet: the last test run failed; there is no README yet; the zip hasn't been made yet.")
    assert "ModuleNotFoundError" in s and "Done" not in s and "booking_api/main.py" in s

def test_run_forces_partial_and_zip_net(base, monkeypatch):
    from operator_ai import llm, tenancy
    from operator_ai.agentpc import recipes as R
    turn = type("T", (), {})(); turn.steps, turn.said, turn.emitted = [], [], []
    turn.step = lambda *a, **k: turn.steps.append(k); turn.say = turn.said.append; turn.emit = turn.emitted.append
    monkeypatch.setattr(sb, "check_quota", lambda *a: None); monkeypatch.setattr(sb, "task_open", lambda *a: 1); monkeypatch.setattr(sb, "task_close", lambda *a: None)
    monkeypatch.setattr(R, "pick", lambda t, c: None)
    monkeypatch.setattr(llm, "available", lambda: True); monkeypatch.setattr(llm, "_stub_on", lambda: False)
    def loop(ctx):
        _put(ctx.key, "booking_api/main.py", "booking_api/README.md"); ctx.touched("booking_api/main.py"); ctx.touched("booking_api/README.md")
        ctx.last_test = {"ok": True, "cmd": "pytest", "obs": "exit 0\n4 passed"}
        return "Done. Tests pass; the zip is below."
    monkeypatch.setattr(runner, "ai_loop", loop); monkeypatch.setattr(runner, "_app_safety_net", lambda c: "")
    zips = []
    def fake_py(ctx, a):
        zips.append(a["code"]); _put(ctx.key, "booking_api.zip"); ctx.touched("booking_api.zip"); return "exit 0 in 0.1s\nSTDOUT:\nbooking_api.zip"
    monkeypatch.setitem(T.TOOLS, "run_python", fake_py)
    cfg = {"agentpc_task_steps": 24, "agentpc_task_minutes": 5}
    r = runner.run(turn, "s", {"username": "demo"}, SCAFFOLD, cfg=cfg)
    assert r["status"] == "done" and zips and "zipfile" in zips[0] and "'booking_api'" in zips[0] and "__pycache__" in zips[0] and "booking_api.zip" in r["files"]
    # tests failing: partial, the model's 'Done' is replaced
    def loop2(ctx):
        _put(ctx.key, "api2/main.py"); ctx.touched("api2/main.py"); ctx.last_test = {"ok": False, "cmd": "pytest", "obs": "exit 1\nFAILED test_x - boom"}
        return "Done. All tests pass."
    monkeypatch.setattr(runner, "ai_loop", loop2); zips.clear(); turn.said.clear()
    r = runner.run(turn, "s", {"username": "demo2"}, SCAFFOLD, cfg=cfg)
    card = [e for e in turn.emitted if e.get("kind") == "computer"][-1]
    assert r["status"] == "partial" and card["status"] == "partial"
    assert turn.said[-1].startswith("Not finished yet: the last test run failed; there is no README yet.") and "All tests pass" not in turn.said[-1]

# ---- (3) no 'ready' claim for a file nothing made
def test_unbacked_ready_claim_removed_after_review():
    res = [{"tool": "review_work", "score": 71, "summary": "Strong hook", "top_fixes": ["Cut the intro"]}]
    t = "Your ad scores 71/100: the hook is strong. The watercolour version is ready above to download. Want me to tighten the intro?"
    out = agent.unbacked_claims(t, res)
    assert "watercolour version is ready" not in out and "71/100" in out and "tighten the intro" in out and "haven't made a new file" in out

def test_real_files_and_plain_replies_kept(tmp_path, monkeypatch):
    from operator_ai import config
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    t = "Your AI image is ready above: download it."
    assert agent.unbacked_claims(t, [{"tool": "creative", "status": "done", "source": "xai", "job": "hf1"}]) == t
    assert agent.unbacked_claims("Your review is in the card above. Fix the hook first.", [{"tool": "review_work"}]) == "Your review is in the card above. Fix the hook first."
    # a named file the tools never reported and that isn't anywhere a member could open it
    t2 = "Done: hero_watercolour.png is saved in your files."
    assert "hero_watercolour.png" not in agent.unbacked_claims(t2, [{"tool": "computer", "files": ["hero.png"]}])
    (tmp_path / "creatives" / "files").mkdir(parents=True); (tmp_path / "creatives" / "files" / "hero_watercolour.png").write_bytes(b"x")
    assert agent.unbacked_claims(t2, [{"tool": "computer", "files": ["hero.png"]}]) == t2

# ---- (4) research speed
SLOW = []
class _H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        if self.path == "/robots.txt": self.send_response(404); self.end_headers(); return
        if self.path.startswith("/slow"): SLOW.append(1); time.sleep(4)
        body = ("<title>Wage %s</title><nav>Home Menu Pricing Login</nav><main>" % self.path + "<p>The National Living Wage is twelve pounds an hour for workers aged twenty one and over.</p>" * 12 + "</main><footer>Cookies</footer>")
        self.send_response(200); self.send_header("Content-Type", "text/html"); self.end_headers(); self.wfile.write(body.encode())

@pytest.fixture()
def site(monkeypatch):
    db.init()
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _H); port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    bs.ALLOW_TEST_HOSTS.add(f"127.0.0.1:{port}"); monkeypatch.setattr(bs, "HOST_GAP_S", 0)
    class NoBrowser:
        def __init__(self, *a, **k): pass
        def __enter__(self): raise bs.BrowseError("All browsers are busy right now.", "busy")
        def __exit__(self, *a): pass
    monkeypatch.setattr(bs, "Session", NoBrowser)
    yield f"http://127.0.0.1:{port}"
    srv.shutdown()

def test_reads_run_in_parallel_within_a_deadline(site, monkeypatch):
    monkeypatch.setattr(research, "READ_DEADLINE_S", 2.0)
    hits = [{"title": "S", "url": site + "/slow1", "snippet": ""}] + [{"title": f"P{i}", "url": site + f"/p{i}", "snippet": ""} for i in range(4)]
    t0 = time.time()
    r = research.run("national living wage per hour", max_sources=3, shots=True, search=lambda q, n: hits)
    took = time.time() - t0
    assert took < 3.5, took                                # five reads, one of them 4 s slow: bounded by the deadline, not summed
    assert [s["url"].rsplit("/", 1)[-1] for s in r["sources"]] == ["p0", "p1", "p2"] and [s["n"] for s in r["sources"]] == [1, 2, 3]
    assert "Menu Pricing" not in r["sources"][0]["text"] and "Cookies" not in r["sources"][0]["text"] and "National Living Wage" in r["sources"][0]["text"]
    assert re.search(r"\[[123]\]", r["summary"])

def test_main_html_falls_back_to_whole_page():
    assert "Menu" not in bs.main_html("<nav>Menu</nav><main><p>Body</p></main>") and "Body" in bs.main_html("<p>Body</p>")


# ---- gp5: found by the live retest
def test_thrash_note_after_three_rewrites_without_running():
    c = _ctx("a" * 32, SCAFFOLD, ["booking_api/app.py"])
    h = [{"tool": "write_file", "args": {"path": "booking_api/test_app.py"}}] * 2
    note = runner._thrash_note(c, h, "write_file", {"path": "booking_api/test_app.py"})
    assert "written booking_api/test_app.py 3 times" in note and "cd booking_api && python3 -m pytest -q" in note
    assert runner._thrash_note(c, [h[0], {"tool": "shell", "args": {}}, h[0]], "write_file", {"path": "booking_api/test_app.py"}) == ""
    assert runner._thrash_note(_ctx("a" * 32, "make me a word doc"), h, "write_file", {"path": "booking_api/test_app.py"}) == ""

def test_carry_on_after_partial_goes_back_to_the_computer(monkeypatch):
    from operator_ai.agentpc import chat
    from operator_ai import agent as A
    partial = "Not finished yet: the tests were never run; there is no README yet. Saved so far: booking_api/app.py. Ask me to carry on and I'll fix those first."
    rows = [{"role": "user", "text": SCAFFOLD}, {"role": "assistant", "text": partial}, {"role": "user", "text": "Carry on: fix what's left and give me the zip."}]
    monkeypatch.setattr(A, "_hist", lambda tid, n=10: [dict(r, deliverables=[], meta={}) for r in rows])
    monkeypatch.setattr(chat, "enabled_for", lambda u: True)
    r, why = chat.route("Carry on: fix what's left and give me the zip.", 7, {"username": "m"})
    req = r["calls"][0]["request"]
    assert why == "computer" and req.startswith(SCAFFOLD) and "Carry on from where you stopped" in req
    assert runner.CARRY_ON.search(req) and runner.WANTS_README.search(req)
    # a second carry-on still finds the original task
    rows[2:] = [{"role": "user", "text": "carry on"}, {"role": "assistant", "text": partial}, {"role": "user", "text": "ok keep going"}]
    assert chat.carry_on("ok keep going", 7).startswith(SCAFFOLD)
    # 'continue' after a normal finished reply is not hijacked
    rows[:] = [{"role": "user", "text": "Write me a poem"}, {"role": "assistant", "text": "Roses are red."}, {"role": "user", "text": "continue"}]
    assert chat.carry_on("continue", 7) is None
    assert chat.carry_on("Carry on", None) is None

def test_carry_on_task_finds_the_first_runs_folder(base):
    k = "b" * 32; sb.store(k); _put(k, "booking_api/app.py", "booking_api/test_app.py")
    c = _ctx(k, SCAFFOLD + "\n\nCarry on from where you stopped: carry on")
    assert runner._project_dir(c) == "booking_api"

def test_made_up_download_link_and_green_tests_removed():
    t = ("Here's the completed scaffold with tests now passing, a full README, and the updated zip containing everything.\n\n"
         "Download the zip here: [booking_api_complete.zip](https://demo.s3.example.com/booking_api_complete.zip) (tests run and all green). Let me know what to tweak next.")
    out = agent.unbacked_claims(t, [])
    assert "booking_api_complete.zip" not in out and "green" not in out and "Let me know what to tweak next." in out and "haven't made a new file" in out
    for ok in ("Here's the updated version: Struggling with your garden?", "Once you fix the import, the tests pass.", "Here is your new hook: Tired of mud?"):
        assert agent.unbacked_claims(ok, [{"tool": "answer"}]) == ok
    assert agent.unbacked_claims("Done: all 6 tests pass.", [{"tool": "computer", "status": "done", "files": ["a/app.py"]}]) == "Done: all 6 tests pass."
    assert "pass" not in agent.unbacked_claims("All 6 tests pass now.", [{"tool": "computer", "status": "partial", "files": []}])

# ---- gp6 (live retest 03:53 GMT) ----
def test_carry_on_skips_this_turns_empty_reply_row(monkeypatch):
    from operator_ai.agentpc import chat
    from operator_ai import agent as A
    partial = "Scaffolding FastAPI booking API\n\nNot finished yet: the last test run failed. Ask me to carry on and I'll fix those first."
    ask = "Carry on: fix what's left, run the tests until they pass, add the README and give me the zip."
    rows = [{"role": "user", "text": SCAFFOLD}, {"role": "assistant", "text": partial}, {"role": "user", "text": ask}, {"role": "assistant", "text": ""}]
    monkeypatch.setattr(A, "_hist", lambda tid, n=10: [dict(r, deliverables=[], meta={}) for r in rows])
    assert chat.carry_on(ask, 4).startswith(SCAFFOLD)

def test_live_made_up_scaffold_reply_is_cut():
    t = ("Here's the fixed and complete FastAPI booking API scaffold.\nDownload and unzip to get the full project with models, routes, SQLite DB, tests and docs.")
    out = agent.unbacked_claims(t, [])
    assert "scaffold." not in out and "unzip" not in out and "haven't made a new file" in out
    for ok in ("Here's the hook for your video ad: Tired of mud?", "Here's the plan to grow your video views.", "Here's your new hook: Tired of mud?"):
        assert agent.unbacked_claims(ok, [{"tool": "answer"}]) == ok

def test_pushbacks_do_not_eat_the_step_budget(base, monkeypatch):
    """gp6: finish-pushbacks used to count against the step loop; pushbacks no longer use up loop iterations."""
    from operator_ai import llm
    k = "c" * 32; sb.store(k); _put(k, "booking_api/main.py")
    c = _ctx(k, SCAFFOLD, ["booking_api/main.py"]); c.cfg = {"agentpc_task_steps": 8}
    c.last_test = {"ok": False, "cmd": "python3 -m pytest -q", "obs": "exit 1"}
    ran = []
    def fake_run(tool, args):
        c.n += 1; ran.append(tool); return f"ok {c.n}"
    c.run = fake_run
    calls = []
    def chat(sysm, prompt, **kw):
        calls.append(prompt)
        return ({"tool": "finish", "args": {"summary": "Done."}} if len(calls) % 2 else {"tool": "read_file", "args": {"path": f"x{len(calls)}"}}), 0
    monkeypatch.setattr(llm, "chat", chat); monkeypatch.setattr(T, "list_files", lambda ctx: "booking_api/main.py")
    runner.ai_loop(c)
    assert len(ran) == 5 and c.n == 5   # old loop: 4 runs (pushbacks ate iterations)

def test_research_summary_knows_today(monkeypatch):
    import datetime
    from operator_ai import research, llm
    from operator_ai import browser_service as bs
    seen = {}
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(bs, "ask_llm", lambda sys, user, **kw: seen.setdefault("sys", sys) and "Rate is X [1]. Bottom line: X [1]")
    research.summarise("current UK NLW", [{"n": 1, "title": "t", "url": "u", "text": "x"}])
    assert datetime.date.today().strftime("%B %Y") in seen["sys"] and "in force on today's date" in seen["sys"]

def test_repeated_step_while_tests_fail_gets_pushback_not_stop(base, monkeypatch):
    """gp7 live: 'carry on' re-read one file three times and stopped after 1 step with the tests still failing."""
    from operator_ai import llm
    k = "d" * 32; sb.store(k); _put(k, "booking_api/app.py")
    c = _ctx(k, SCAFFOLD, ["booking_api/app.py"]); c.last_test = {"ok": False, "cmd": "python3 -m pytest -q", "obs": "exit 2\nE   ImportError"}
    ran, calls = [], []
    def fake_run(tool, args):
        c.n += 1; ran.append(tool); return "import pytest"
    c.run = fake_run
    def chat(sysm, prompt, **kw):
        calls.append(prompt)
        if len(calls) <= 3: return {"tool": "read_file", "args": {"path": "booking_api/app.py"}}, 0
        if len(calls) == 4: return {"tool": "shell", "args": {"cmd": "cd booking_api && python3 -m pytest -q"}}, 0
        return {"tool": "finish", "args": {"summary": "x"}}, 0
    monkeypatch.setattr(llm, "chat", chat); monkeypatch.setattr(T, "list_files", lambda ctx: "booking_api/app.py")
    runner.ai_loop(c)
    assert "STOP REPEATING" in calls[3] and ran[:2] == ["read_file", "shell"]

# ---- gp7: no invented first-person stories, no internal tool names ----
def test_invented_story_becomes_placeholder():
    from operator_ai import story_guard as sg
    t = ("Hook: Tired of staring at a messy garden?\nMy wife and I spent three summers staring at mud. Then we found a plan. Book your free call.\n"
         "I went from zero ideas to a garden we love.")
    out = sg.scrub_stories(t, member="")
    assert "My wife and I" not in out and "I went from" not in out and sg.PLACEHOLDER in out
    assert "Hook: Tired of staring" in out and "Book your free call." in out and out.count(sg.PLACEHOLDER) == 2
    # the member's own story is kept
    mine = "My wife and I spent three summers staring at mud before I designed our garden."
    assert sg.scrub_stories(mine, member="story: my wife and I spent three summers staring at mud") == mine
    # coaching about it, and code, are left alone
    for ok in ('Avoid lines like "My wife and I loved it" unless it is your real story.', "```\n# I went from 1 to 2\n```", "Your hook names the buyer."):
        assert sg.scrub_stories(ok, member="") == ok

def test_story_guard_wired_into_chat_and_ad_text(monkeypatch):
    from operator_ai import mbang, story_guard as sg
    sg.MEMBER_TEXT.set("")
    assert sg.PLACEHOLDER in agent.safe("Try this body: My husband and I were stuck for years. Now our garden is a joy.")
    assert "My husband and I" not in mbang._ad_safe("**Body:** My husband and I were stuck for years. Book now.")
    assert "My husband and I" not in mbang._scrub_claims("My husband and I were stuck for years. Book now.")

def test_internal_tool_names_scrubbed_from_replies():
    from operator_ai import story_guard as sg
    t = "I used ai_image to restyle it, then `review_work` scored it. Saved to watercolour_ad_final.jpg. I ran the run_python tool."
    out = sg.scrub_tool_names(t)
    for bad in ("ai_image", "review_work", "run_python"): assert bad not in out
    assert "watercolour_ad_final.jpg" in out and "AI image editing" in out
    assert sg.scrub_tool_names("```\nwrite_file('a')\n```") == "```\nwrite_file('a')\n```"
    assert "ai_image" not in agent.safe("Done with ai_image: your watercolour ad is saved.")
    assert sg.scrub_tool_names("ad_research") == "ad_research" and agent.safe("review_work") == "review_work"   # data values untouched

def test_persona_forbids_invented_stories():
    from operator_ai import tools
    p = tools.persona("copy")
    assert "[your story here]" in p and "first-person personal stories" in p

def test_owner_narrative_from_live_ad_run_is_cut():
    from operator_ai import story_guard as sg
    live = ("**Hook:** I used to stare at my own tiny Bristol backyard and feel totally stuck.\n"
            "Every weekend I'd buy a few plants hoping it would work. I wasted time and money with zero plan. "
            "That's when I learned how to design a small garden properly. Now I teach the exact steps in DEMO Bloom.\n"
            "| 0-5s | Messy garden | \"Staring at your tiny garden\" | I used to stare at my own tiny Bristol backyard. |\n"
            "So I created DEMO Bloom. Tried every app, but I had zero confidence.")
    out = sg.scrub_stories(live, member="")
    for bad in ("I used to", "Every weekend I'd", "I wasted", "I learned", "So I created", "I had zero", "my own tiny"):
        assert bad not in out, bad
    assert sg.PLACEHOLDER in out and "Now I teach the exact steps in DEMO Bloom." in out and out.count("|") == 5
    # buyer voice in an ICP 'in their words' section is kept
    icp = "## Pains and desires in their words\n\"I used to love my garden, now it's a mess and I was overwhelmed by it.\"\n## Offer\nDEMO Bloom."
    assert sg.scrub_stories(icp, member="") == icp
    # and through the deliverable cleaner
    from operator_ai import mbang
    assert "I used to" not in mbang._clean("I used to stare at my own tiny Bristol backyard and feel stuck. Book a call.", [], allow_refs=False, ads=True)
    # the agent's normal working lines are untouched
    for ok in ("I learned from your last upload that the logo is green, so I kept it.", "I ran the tests: 4 passed.", "I'll fix the README next."):
        assert sg.scrub_stories(ok, member="") == ok, ok

def test_story_guard_curly_quotes_and_overlay():
    from operator_ai import story_guard as sg
    out = sg.scrub_stories("That\u2019s why I created DEMO Bloom.\n- **Ad 1** · First 3s: quick cut to the redesign · Overlay: \"I redesigned my tiny garden\"", member="")
    assert "I created" not in out and "I redesigned my" not in out
    assert sg.scrub_stories('Avoid lines like "I used to be broke" unless they are yours.', member="").startswith("Avoid lines like")

def test_story_guard_v8_residuals_from_live():
    from operator_ai import story_guard as sg
    for bad in ("Everything I tried looked messy.", "I created a simple system that changed everything.",
                "**Hook:** Used to feel totally stuck with my tiny Bristol garden", "I built a simple system with weekly live feedback."):
        assert sg.PLACEHOLDER in sg.scrub_stories(bad, member=""), bad
    out = sg.scrub_stories("I used to dread my garden. I had to rip it all out. I found a better way. DEMO Bloom shows you how.", member="")
    assert out.startswith(sg.PLACEHOLDER) and "rip it" not in out and "DEMO Bloom shows you how." in out
    assert sg.scrub_stories("I tried the build twice and it passed.", member="") == "I tried the build twice and it passed."
    assert sg.scrub_stories(sg.PLACEHOLDER + " No clue how to make it work for my family.", member="") == sg.PLACEHOLDER


def test_story_guard_v9_residuals_from_live():
    from operator_ai import story_guard as sg
    for bad in ("That was me a few years back.", "**Hook:** My tiny Bristol backyard had me totally stuck...",
                "**Hook:** From clueless in my Bristol backyard to teaching garden design", 'with text "My old backyard" on the left'):
        assert sg.PLACEHOLDER in sg.scrub_stories(bad, member=""), bad
    keep = "## Pains in their words\nMy garden is a boring mess, I'm stuck."
    assert sg.scrub_stories(keep, member="") == keep
    assert sg.scrub_stories("Your small garden had you stuck? DEMO Bloom fixes that.", member="") == "Your small garden had you stuck? DEMO Bloom fixes that."

def test_carry_on_with_no_new_work_does_not_offer_to_make_existing_files(monkeypatch):
    from operator_ai import agent
    monkeypatch.setattr(agent, "_file_exists", lambda n, user=None: n == "booking_api.zip")   # l48: _file_exists is member-scoped (name, user)
    out = agent.unbacked_claims("Here is the full fixed project. Download booking_api.zip below.", [])
    assert "say the word" not in out and "still in your files" in out
