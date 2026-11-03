"""polish1: reply/zip/currency/tier/citation polish (deterministic, no AI)."""
import os, subprocess, sys, zipfile


def test_no_fake_footage():
    from operator_ai.agent import no_fake_footage
    assert no_fake_footage("Text burned over the calm lake footage.") == "Text burned over the animated brand background."
    out = no_fake_footage("It uses b-roll and some stock clips. Done.")
    assert "b-roll" not in out and "stock clip" not in out and out.startswith("It uses")
    assert no_fake_footage("Burned over calm lake footage.") == "Burned over an animated brand background."
    assert no_fake_footage("A video with b-roll of a lake.") == "A video with an animated brand background of a lake."
    assert no_fake_footage("Created a 1-second AI video of a paper boat.") == "Created a 1-second AI video of a paper boat."


def test_scrub_build_notes():
    from operator_ai.story_guard import scrub_build_notes
    s = scrub_build_notes("Created a 1-second AI video of a paper boat (replaced the placeholder). File: paper_boat_pond.mp4. Task complete.")
    assert "placeholder" not in s and "Task complete" not in s and "paper_boat_pond.mp4" in s
    assert "[your story here] placeholder" in scrub_build_notes("Fill in the [your story here] placeholder before you post.")
    code = "```\n# replaced the placeholder\n```"
    assert scrub_build_notes(code) == code


def test_zip_excludes_junk(tmp_path):
    from operator_ai.agentpc.runner import _ZIP_CODE, ZIP_JUNK
    import shutil
    proj = tmp_path / "app"; (proj / "__pycache__").mkdir(parents=True); (proj / ".pytest_cache").mkdir()
    (proj / "main.py").write_text("print(1)"); (proj / "__pycache__" / "main.cpython-312.pyc").write_bytes(b"x")
    (proj / ".pytest_cache" / "README.md").write_text("x")
    old = tmp_path / "old"; shutil.copytree(proj, old); shutil.make_archive(str(old), "zip", tmp_path, "old")
    code = _ZIP_CODE % (ZIP_JUNK, "app", ["old.zip"])
    subprocess.run([sys.executable, "-c", code], cwd=tmp_path, check=True, capture_output=True)
    for z in ("app.zip", "old.zip"):
        names = zipfile.ZipFile(tmp_path / z).namelist()
        assert any(n.endswith("main.py") for n in names), names
        assert not any("__pycache__" in n or ".pytest_cache" in n or n.endswith(".pyc") for n in names), names


def test_ad_stats_currency():
    from operator_ai.agentpc import recipes
    import json
    class C:
        def run(self, *a, **k):
            return "STDOUT:\n" + json.dumps({"rows": 3, "groups": 2, "totals": {"spend": 200.5, "ctr_pct": 3.0, "cpc": 2.23, "cost_per_lead": 33.42, "roas": 1.5}, "key": "cost_per_lead", "cur": "£"})
    s = recipes.ad_stats(C())
    assert "Spend £200.50" in s and "CPC £2.23" in s and "cost per lead £33.42" in s and "CTR 3.00%" in s and "ROAS 1.50x" in s
    assert "MONEY" in recipes.AD_CODE and '"cur"' in recipes.AD_CODE


def test_no_invented_tiers():
    from operator_ai.agents.coach import no_invented_tiers
    out = no_invented_tiers("Run an early-bird price of £129 for 72 hours, then £149 founding price, then full price £179.", "My programme is £179.")
    assert "£129" not in out and "£149" not in out and "£179" in out and "[your early-bird price]" in out
    assert no_invented_tiers("Your early-bird is £129 as you said.", "I'll do an early bird at £129") == "Your early-bird is £129 as you said."


def test_method_citations_strips_framework_tags_without_ev():
    from operator_ai import tools
    s = tools.method_citations("Contact every booking within minutes [Pre-call nurture and show-rate stack]. Reconfirm same day.", [], "show rate", set())
    assert "[Pre-call" not in s and s.startswith("Contact every booking within minutes.")


def test_method_citations_noop_when_already_on_method():
    from operator_ai import tools
    ev = [{"ref": "S1", "doc_id": "sop:show_rate_sales_guide", "quote": "reconfirm the call the same day"}]
    t = "Reconfirm the call the same day by text. [S1]"
    assert tools.method_citations(t, ev, "show rate", {"sop:show_rate_sales_guide"}) == t


def test_shell_report_hints_lifespan_table():
    from operator_ai.agentpc import tools as t
    out = t._report({"exit": 1, "secs": 0.9, "stdout": "FF.\n" + "x\n" * 3000 + "E   sqlite3.OperationalError: no such table: bookings\n"})
    assert "HINT:" in out and "with TestClient(app) as client" in out
    assert "HINT" not in t._report({"exit": 0, "secs": 0.5, "stdout": "3 passed"})


def test_attach_note_refs_tags_supported_sentences_only():
    from operator_ai import tools
    ev = [{"ref": "S1", "quote": "Send a reminder ladder: text the prospect a day before, an hour before and reconfirm the call on the day."},
          {"ref": "S2", "quote": "Scale ad budgets by twenty percent when cost per lead holds."}]
    txt = "Run a reminder ladder: text the prospect a day before and reconfirm the call on the day. Pick a colour you like. Your move today: text five prospects."
    out = tools.attach_note_refs(txt, ev)
    assert "on the day. [S1]" in out and "like. [S" not in out and "prospects. [S" not in out
    assert tools.attach_note_refs("", ev) == "" and tools.attach_note_refs(txt, []) == txt


def test_carry_on_after_finished_build_is_a_true_reply(monkeypatch):
    from operator_ai import agent
    from operator_ai.agentpc import chat
    card = {"t": "card", "kind": "computer", "status": "done", "files": [{"path": "booking_api.zip"}, {"path": "booking_api/app.py"}]}
    hist = [{"role": "user", "text": "Build a FastAPI booking API", "meta": {}},
            {"role": "assistant", "text": "Scaffolded it; tests pass.", "meta": {"events": [card]}}]
    monkeypatch.setattr(agent, "_hist", lambda tid, n=10: list(hist))
    msg = "Carry on: fix what's left, run the tests until they pass, add the README and give me the zip."
    r = chat.already_done(msg, "t1")
    assert r and "already finished" in r and "booking_api.zip" in r and "booking_api/app.py" in r
    assert chat.carry_on(msg, "t1") is None
    hist[-1] = {"role": "assistant", "text": "Not finished yet: tests failed. Ask me to carry on and I'll fix those first.", "meta": {"events": [dict(card, status="partial")]}}
    assert chat.already_done(msg, "t1") is None and chat.carry_on(msg, "t1")


def test_no_fake_discount_when_member_said_no_discount():
    from operator_ai.agents.coach import no_fake_discount
    t = "Say: 'Doors close Friday at midnight – after that the bonuses go and the price returns to full.'"
    out = no_fake_discount(t, "I want urgency without discounting the course.")
    assert "price" not in out and "the bonuses go." in out
    assert no_fake_discount(t, "Can I run an early-bird discount?") == t

def test_story_resolution_beat_is_scrubbed():
    from operator_ai import story_guard as sg
    out = sg.scrub_stories("**Hook:** No idea where to start. Now my backyard finally feels right.", member="")
    assert "my backyard" not in out and sg.PLACEHOLDER in out
    keep = "Show them what their garden finally looks like after week 6."
    assert sg.scrub_stories(keep, member="") == keep


# ---- polish2 (live smoke 2026-11-03): xlsx rebuilt 27 times; "[course author] method" / "(step 27)" in the agent's own line
def test_doc_rebuild_loop_is_nudged_then_stopped():
    from types import SimpleNamespace
    from operator_ai.agentpc import runner as R
    ctx = SimpleNamespace(text="Make me an Excel budget spreadsheet for my next 3 months of ads with formulas.")
    code = "import openpyxl\nwb = openpyxl.Workbook()\nwb.save('ad_budget_3months.xlsx')\n"
    step = lambda: {"tool": "run_python", "args": {"code": code}, "obs": "exit 0 in 0.4s"}
    hist = [step()]
    assert R._polish_note(ctx, hist, "run_python", {"code": code}, "exit 0 in 0.4s") == ""
    hist.append(step())
    assert "built 3 times" in R._polish_note(ctx, hist, "run_python", {"code": code}, "exit 0 in 0.4s")
    hist += [step(), step(), step()]
    assert R._polish_note(ctx, hist, "run_python", {"code": code}, "exit 0 in 0.4s") == "stop"
    # a failed build or a code project is never cut short
    assert R._polish_note(ctx, hist, "run_python", {"code": code}, "exit 1 in 0.4s") == ""
    code_ctx = SimpleNamespace(text="Scaffold a FastAPI project and run the tests")
    assert R._polish_note(code_ctx, hist, "run_python", {"code": code}, "exit 0 in 0.4s") == ""


def test_agent_line_has_no_whitelabel_placeholder_or_step_log():
    from operator_ai import story_guard as sg
    t = ("Built and refined ad_budget_3months.xlsx over multiple iterations. It uses [course author] method: monthly goal. "
         "Last version (step 27) has clean layout.\n\nWrite your hook here: [your story here: what changed]")
    out = sg.scrub_internal_notes(t)
    assert "[course author]" not in out and "(step 27)" not in out and "iterations" not in out
    assert "the programme's method" in out and "[your story here: what changed]" in out
    assert sg.scrub_internal_notes("```\n# (step 2)\n```") == "```\n# (step 2)\n```"


def test_voice_note_same_text_is_not_re_recorded(monkeypatch, tmp_path):
    from types import SimpleNamespace
    from operator_ai.agentpc import tools as T
    from operator_ai import voice as V
    calls = []
    monkeypatch.setattr(V, "tts", lambda text: (calls.append(text) or b"ID3" + b"0" * 100, "audio/mpeg"))
    monkeypatch.setattr(T, "_store_room", lambda ctx, n: None)
    monkeypatch.setattr(T.sb, "safe_path", lambda key, rel: tmp_path / rel)
    class L:
        def __enter__(self): return self
        def __exit__(self, *a): return False
    monkeypatch.setattr(T.sb, "member_lock", lambda key: L())
    ctx = SimpleNamespace(n=1, key="k", files=[]); ctx.touched = lambda p: ctx.files.append(p)
    assert T.voice_note(ctx, {"text": "Welcome to Bloom, let's design your garden."}).startswith("Saved audio/voice_note_1.mp3")
    ctx.n = 2
    out = T.voice_note(ctx, {"text": "welcome to bloom   let's design your garden"})
    assert out.startswith("ALREADY RECORDED: audio/voice_note_1.mp3") and len(calls) == 1
    for i in range(3): ctx.n += 1; T.voice_note(ctx, {"text": f"line {i} for the reel"})
    import pytest
    with pytest.raises(T.ToolError): ctx.n += 1; T.voice_note(ctx, {"text": "one more"})
    assert len(calls) == 4


def test_test_hint_sits_above_long_output():
    from operator_ai.agentpc import tools as T
    o = T._report({"exit": 1, "secs": 0.5, "stdout": "x" * 3000 + "\nE   assert 400 == 201\nE   sqlite3.OperationalError: no such table: bookings", "stderr": ""})
    assert o.startswith("exit 1") and "HINT:" in o[:1800] and "no such table" in o[:1800] and "response.json()['detail']" in o[:1800]


def test_quoted_copy_for_the_member_keeps_their_first_person():
    from operator_ai import voice_style as v
    out = v.depersonalise('Use something like: "I built a simple 6-week course that walks you through designing your garden in 6 weeks."')
    assert '"I built a simple 6-week course' in out and "the programme built" not in out
    assert "the programme" in v.depersonalise("I built my agency to 40 clients in a year.")


def test_stale_sqlite_file_is_named_when_tests_fail(monkeypatch):
    # live3: booking_api/bookings.db kept an old schema (email NOT NULL, no booking_time); 31 steps of app rewrites never deleted it
    from types import SimpleNamespace
    from operator_ai.agentpc import tools as T
    monkeypatch.setattr(T.sb, "list_files", lambda key, limit=500: [{"path": "booking_api/app.py", "bytes": 1, "mtime": 1}, {"path": "booking_api/bookings.db", "bytes": 9, "mtime": 1}])
    ctx = SimpleNamespace(key="k")
    res = {"exit": 1, "secs": 0.6, "stdout": "x" * 3000 + "\nE   assert 400 == 201", "stderr": ""}
    monkeypatch.setattr(T, "_job", lambda ctx, argv, **kw: res)
    o = T.shell(ctx, {"cmd": "cd booking_api && python3 -m pytest -q"})
    assert o.startswith("exit 1") and "booking_api/bookings.db" in o[:1800] and "OLD schema" in o[:1800]
    assert T._stale_db_hint(ctx, {"exit": 0, "stdout": "assert 400 == 201"}) == ""
    assert T._stale_db_hint(ctx, {"exit": 1, "stdout": "AssertionError: 3 != 4"}) == ""


def test_agent_line_drops_created_in_step_n_but_keeps_member_steps():
    from operator_ai import story_guard as g
    assert g.scrub_internal_notes("The voice note was created in step 1 and saved as audio/voice_note_1.mp3.") == "The voice note was created and saved as audio/voice_note_1.mp3."
    assert g.scrub_internal_notes("In step 2 of your launch, email the list.") == "In step 2 of your launch, email the list."
    assert g.scrub_internal_notes("Done in step 3 of the funnel.") == "Done in step 3 of the funnel."


def test_422_gets_its_own_hint_not_the_blanket_except_one():
    # live4: PUT {"status": ...} against a model with required fields -> 422; the 400-style hint sent the model the wrong way for 30 steps
    from operator_ai.agentpc import tools as T
    o = T._report({"exit": 1, "secs": 0.6, "stdout": "x" * 3000 + "\nE       assert 422 == 200", "stderr": ""})
    assert "422 means FastAPI rejected the request" in o[:1800] and "blanket" not in o and "except Exception" not in o
    assert "except Exception" in T._hint("E   assert 400 == 201")
    assert not T._DB_FAIL.search("assert 422 == 200") and T._DB_FAIL.search("assert 500 == 200")
