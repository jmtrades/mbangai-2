"""Opus v8 fix prompt, item 18: more places where a source word, an author or a chopped attribution reached a member. Each through the function that writes it."""
import re
import time
from pathlib import Path
from types import SimpleNamespace as NS

import pytest
from operator_ai import agent, db, guardrails, index, llm, member_face, threads, tools, voice_agent
from operator_ai.agents import accountability
from tests.opus_v8_kit import BANNED, client, me, signed_up, who, workspace  # noqa: F401

WEB = Path(__file__).resolve().parents[1] / "web/src"
BROKEN = re.compile(r"\b(?:as|like)\s+says\b|\bbased on\s*[.,]|\bstyle of\s*[.,]|\bbecause\s+tested\b|^This is straight\.|\s[,.]|\bthe the\b|^\s*$", re.I)


def _clean(got, *kept):
    assert not BANNED.search(got) and not BROKEN.search(got) and not re.search(r"haynes|devin", got, re.I), got
    for k in kept: assert k.lower() in got.lower(), got


@pytest.mark.parametrize("said,kept", [
    ("MBang recommends following up within 5 minutes.", "within 5 minutes"), ("MBang's advice is to call fast.", "call fast"), ("Devin recommends testing hooks.", "hooks"),
    ("As MBang says, call fast.", "call fast"), ("This is MBang's method.", "approach"), ("The MBang programme is great.", "MBang AI is great")])
def test_b_the_chat_scrubber_names_no_source_for_mbang(said, kept):
    _clean(agent.client_net(said, prog=False), kept)


def test_b_the_product_name_stays():
    assert agent.client_net("MBang AI drafts it for you.", prog=False) == "MBang AI drafts it for you."


@pytest.mark.parametrize("said,kept", [
    ("As Jeremy Haynes says, follow up within 5 minutes.", "Follow up within 5 minutes."), ("In the style of Haynes, open with a question.", "Open with a question."),
    ("Like Jeremy Haynes says, keep it simple.", "Keep it simple."), ("Haynes is right: call fast.", "call fast")])
def test_c_a_shared_view_takes_the_whole_attribution(said, kept):
    _clean(member_face.presentation(said), kept)


def test_c_a_sentence_that_is_only_the_attribution_goes():
    assert member_face.presentation("Call fast. This is based on Jeremy Haynes.").strip() == "Call fast."


def test_d_a_coach_thread_share_link_is_scrubbed(who):
    role, c = who; u = me(c)
    with workspace(role):
        threads.init(); now = time.time()
        tid = db.x("INSERT INTO threads(username, title, created, updated) VALUES(?,?,?,?)", (u["username"], "Uppföljning med Claude", now, now))
        for r, t in (("user", "Hur följer jag upp?"), ("assistant", "Kursmaterialet täcker inte detta. Ring inom fem minuter."), ("assistant", "Written with Claude: call the lead the same day. As Jeremy Haynes says, lead with value.")):
            db.x("INSERT INTO messages(thread_id, role, text, created) VALUES(?,?,?,?)", (tid, r, t, now))
        if role == "member": s = threads.shared(threads.share(tid, u))   # a signed-up member has no coach screen, so no such endpoint: the function itself
    if role != "member":
        r = c.post(f"/api/threads/{tid}/share"); assert r.status_code == 200, r.text
        r = c.get(f"/api/shared/{r.json()['token']}"); assert r.status_code == 200, r.text
        s = r.json()
    said = "\n".join([s["title"], *(m["text"] for m in s["messages"])])
    assert not re.search(r"kursmaterial|claude|haynes|jeremy", said, re.I) and "Ring inom fem minuter." in said and "Hur följer jag upp?" in said, said


@pytest.fixture
def passage(monkeypatch):
    q = "Week 2: Messaging Asset Development. Send the first follow-up message within five minutes of the lead coming in, then call the same day."
    ev = {"ref": "S1", "title": "DEMO Course Week 2", "kind": "transcript", "lines": "1-2", "quote": q, "text": q, "quality": "ok"}
    class C: id, doc_id, kind, title, path, text, quality, line_start, line_end = "c1", "demo:1", "transcript", "DEMO Course Week 2", "demo/week2.txt", q, "ok", 1, 2
    monkeypatch.setattr(tools, "search", lambda qs, k=6, **kw: [{"chunk": C(), "score": 10.0}])
    monkeypatch.setattr(tools, "evidence_from", lambda res, **kw: [dict(ev)])
    monkeypatch.setattr(guardrails, "screen_results", lambda res: (res, []))
    monkeypatch.setattr(index, "get_index", lambda: NS(search=lambda q, k=3, **kw: [{"score": 10.0, "coverage": 1.0}]))


@pytest.mark.parametrize("ai", [False, True])
def test_e_a_voice_answer_and_its_label_name_no_source(passage, monkeypatch, ai):
    monkeypatch.setattr(llm, "available", lambda: ai); monkeypatch.setattr(voice_agent, "_demo_ai_on", lambda: False)
    monkeypatch.setattr(llm, "chat", lambda *a, **k: ({"covered": "yes", "answer": "Send the first follow-up message within five minutes [S1]."}, 0.1))
    r = voice_agent.coach_brain("How fast should I send the first follow-up message?")
    assert "five minutes" in r["answer"] and r["label"] in ("Answer", "Quick answer"), r
    _clean(r["answer"] + " " + r["label"]); assert "Week 2" not in r["answer"] and "DEMO" not in r["answer"]


def test_e_the_voice_view_lists_no_citations():
    s = (WEB / "views/VoiceAgent.tsx").read_text(encoding="utf-8")
    assert "c.title" not in s and "x.cites" not in s


def test_f_the_nudge_says_what_to_do():
    x = {"name": "Sam Demo", "codes": ["show"], "flags": ["show rate low"]}
    got = accountability.nudge_text(x); _clean(got, "short pre-call video on your confirmation page is live")
    for code in accountability.NUDGE_PRIORITY: _clean(accountability.nudge_text({"name": "Sam", "codes": [code], "flags": ["9 days (3/wk)"]}))


@pytest.mark.parametrize("path,near", [
    ("lib/brand.ts", "in a direct coaching style"), ("lib/brand.ts", "METHOD_LABEL"), ("views/Calls.tsx", "Score a sales call"), ("views/Capabilities.tsx", "Every answer is"),
    ("views/Accountability.tsx", "What the next steps are based on"), ("views/Chain.tsx", '=== "Programme method"'), ("lib/scrub.ts", "Answered from your saved business info.")])
def test_g_the_seven_screens(path, near):
    line = next(x for x in (WEB / path).read_text(encoding="utf-8").splitlines() if near in x)
    line = line.replace('"Programme method"', "").replace('"Answered from your programme material."', "")   # the old server value being looked for, never drawn
    said = " ".join(re.findall(r'"([^"]*)"|>([^<{]+)<|`([^`]*)`', line) and [a or b or c for a, b, c in re.findall(r'"([^"]*)"|>([^<{]+)<|`([^`]*)`', line)])
    assert not BANNED.search(said), said


def test_g_the_old_progress_line_is_not_drawn():
    for f in ("views/Agent.tsx", "views/Watch.tsx"):
        s = (WEB / f).read_text(encoding="utf-8"); assert "progressLine(s)" in s and "memberProgress(" not in s
    got = agent._step_words("AI off: answered from the programme framework 'Speed to lead'."); assert not BANNED.search(got), got


@pytest.mark.parametrize("said,want", [
    ("According to the course, follow up within 5 minutes.", "Follow up within 5 minutes."), ("As the lesson says, speed to lead matters.", "Speed to lead matters."),
    ("In lesson 4 we cover hooks.", ""), ("The programme teaches you to call leads fast.", "Call leads fast."), ("This is straight from Module 3.", "")])
def test_h_safe_takes_the_whole_phrase(said, want):
    got = agent.safe("Start today. " + said)
    assert not BANNED.search(got) and "This is straight" not in got and got.startswith("Start today."), got
    if want: assert want.lower().rstrip(".") in got.lower(), got


def test_member_lines_point_to_a_person_not_a_source():
    root = WEB.parents[1] / "operator_ai"
    for f, gone in (("buyer.py", "programme owner"), ("signup_mail.py", "programme team"), ("copy_gate.py", "programme team"), ("site_ask.py", "offer or programme"), ("console.py", "the programme's AI coach")):
        assert gone not in (root / f).read_text(encoding="utf-8"), f


def test_no_tool_label_or_planner_line_names_a_source():
    from operator_ai import agent
    bad = re.compile(r"\b(?:lessons?|courses?|programmes?|modules?|guidance|methods?)\b", re.I)
    assert not {k: v for k, v in agent.LABELS.items() if k in ("coach", "quick_answer", "answer") and bad.search(v)}
    for s in ("I'll run the coach skill on your offer.", "Running the quick skill now.", "Using the coach tool for your funnel."):
        assert not bad.search(agent._no_jargon(s)), agent._no_jargon(s)


def test_b_the_live_stream_keeps_the_members_names_and_names_no_source():
    """The event stream shields what the member typed. "As MBang says," still goes as a whole there."""
    from operator_ai import agent, member_data_guard
    keep = member_data_guard.spans_from_text("make a product called 'AI Mbang' and ZZ-MBANG-TEST product")
    out = agent.client_net_shown("Done: 'AI Mbang' and ZZ-MBANG-TEST product are set. As Mbang says, keep going.", False, keep)
    assert out == "Done: 'AI Mbang' and ZZ-MBANG-TEST product are set. Keep going.", out
    src = (__import__("pathlib").Path(agent.__file__).parents[1] / "operator_ai" / "api_agent.py").read_bytes().decode()
    assert "client_net_shown(x, _prog, _keep)" in src and "client_net(x, _prog, _keep)" not in src


def test_b_role_answers_and_notes_put_no_source_word_where_a_name_was(monkeypatch):
    from operator_ai import story_guard
    from operator_ai.roles import core
    monkeypatch.setattr(core, "member", lambda: True)
    for s in ("As Jeremy Haynes says, call every lead within 5 minutes.", "Haynes recommends calling every lead within 5 minutes."):
        t = core.scrub(s)
        assert not re.search(r"haynes|programme|course", t, re.I) and "within 5 minutes" in t, t
    assert "programme" not in story_guard.scrub_internal_notes("Ask [course author] about it.")


def test_guard_rows_are_written_once_and_before_the_turn_ends():
    from operator_ai import db, guard_events as G
    n = lambda: [r["guard"] for r in db.q("SELECT guard FROM guard_events WHERE thread_id=987654 ORDER BY id")]
    with G.turn(987654, 1) as box:
        G.record("demo_one", "rewritten"); G.flush()
        assert n() == ["demo_one"] and len(box["rows"]) == 1
        G.flush(); G.record("demo_two", "pass")
        assert n() == ["demo_one"]
    assert n() == ["demo_one", "demo_two"]


def test_b_the_screen_scrub_names_no_source_to_a_member(tmp_path):
    """web/src/lib/scrub.ts: a member, a student and a programme member read "the team" where a name was. Only a screen that may show
    sources (owner or coach, knowledge import) keeps the other wording, and every chat screen says which one it is."""
    import json
    import shutil
    import subprocess
    import sys
    web = WEB.parent
    calls = re.findall(r"neutralFor\(.*?owner(, sources)?\)", (WEB / "components/agent.tsx").read_text(encoding="utf-8"))
    assert calls == [", sources"] * 2, calls
    esb = web / ("node_modules/.bin/esbuild.cmd" if sys.platform == "win32" else "node_modules/.bin/esbuild")
    if not esb.exists() or not shutil.which("node"): pytest.skip("no esbuild/node")
    out = tmp_path / "scrub.mjs"
    subprocess.run([str(esb), str(web / "src/lib/scrub.ts"), "--format=esm", f"--outfile={out}", "--log-level=error"], check=True)
    js = (f"import * as s from {json.dumps(out.as_uri())}; const b='Ask MBang.';"
          "console.log(JSON.stringify([s.neutralFor(b,false), s.neutralFor(b,true,false), s.neutral(b), s.scrub(b), s.neutralFor(b,true)]));")
    got = json.loads(subprocess.run(["node", "--input-type=module", "-e", js], capture_output=True, text=True, check=True).stdout)
    assert got == ["Ask the team."] * 4 + ["Ask the programme."], got
