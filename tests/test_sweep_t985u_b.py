"""Sweep t985u, Part B (agentic jobs). All local: temp data dir, practice ad account behind a mock transport, no network.

B3 Autopilot: a stopped job stays stopped (pause then resume used to start it again).
B4 Goal runs: a step that was working when the run was stopped stays stopped, and what it made is kept.
B5 Meta launch: any failure part-way cleans up, and "nothing is left running" is only said when that was confirmed.
B9 Undo: an action with no automatic undo is refused in plain words, never marked rolled back; undo never deletes a contact that already existed."""
import json, time

import httpx
import pytest

from operator_ai import db, actions


# ---------------------------------------------------------------- B3 Autopilot
def test_a_stopped_autopilot_job_cannot_be_paused_or_resumed_back_to_life():
    from tests.test_v2 import client
    from tests.test_operator_brain import ADS
    from operator_ai import operator_brain as B
    c = client("owner"); B.init(); now = time.time()
    jid = B.start("owner", "ads", "Booked calls", goal={"target_cpr": 50}, caps={"daily_budget_cap": 100}, source=ADS, now=now)
    assert c.post(f"/api/operator/jobs/{jid}/pause").json()["status"] == "paused"          # a live job pauses and resumes as before
    assert c.post(f"/api/operator/jobs/{jid}/resume").json()["status"] != "paused"
    assert c.post(f"/api/operator/jobs/{jid}/stop").json()["status"] == "stopped"
    r = c.post(f"/api/operator/jobs/{jid}/pause")
    assert r.status_code == 409 and "stopped" in r.json()["detail"] and B.job(jid)["status"] == "stopped"
    assert B.pause(jid, "owner") is False and B.resume(jid, "owner") is False and B.job(jid)["status"] == "stopped"
    assert c.post(f"/api/operator/jobs/{jid}/resume").status_code == 409 and B.job(jid)["status"] == "stopped"
    before = db.q("SELECT COUNT(*) n FROM brain_decisions WHERE job_id=?", (jid,), one=True)["n"]
    B.tick_due(now + 5 * B.DAY)                                                               # and the ticker never picks it up again
    assert db.q("SELECT COUNT(*) n FROM brain_decisions WHERE job_id=?", (jid,), one=True)["n"] == before


# ---------------------------------------------------------------- B4 Goal runs
def test_a_step_working_when_the_run_is_stopped_stays_stopped_and_keeps_its_result(monkeypatch):
    from operator_ai import goals, tenancy
    from tests.exec_fakes import tenant, OWNER
    box = {}
    def stop_during_research(q, n=5):
        if not box.get("stopped"):                                                           # the member taps Stop while a step is working
            box["was"] = [s["tool"] for s in db.q("SELECT tool FROM goal_steps WHERE status='running'")]
            box["stopped"] = goals.stop_runs(OWNER["username"])
        return [{"title": "R", "url": "https://ex.org/1", "snippet": "s"}]
    monkeypatch.setattr(goals, "_search", stop_during_research)
    monkeypatch.setattr(goals, "cap", lambda: 1)
    with tenancy.use(tenant()):
        r = goals.start(OWNER, "Get me 3 booked calls from fitness coaches"); rid = r["id"]
        goals.drive(rid)
        assert box.get("stopped") == [rid]
        steps = {s["tool"]: s for s in db.q("SELECT tool, status, output FROM goal_steps WHERE run_id=?", (rid,))}
        assert len(box["was"]) == 1, box
        mid = steps[box["was"][0]]
        assert mid["status"] == "skipped", mid                                                # was: flipped back to done
        assert mid["output"]                                                                  # what it had already made is kept
        assert all(s["status"] in ("done", "skipped") for s in steps.values()) and steps["report"]["status"] == "skipped"
        assert db.q("SELECT status FROM goal_runs WHERE id=?", (rid,), one=True)["status"] == "stopped"


# ---------------------------------------------------------------- B5 Meta launch
from tests.test_meta_run_ads import env, tenant as ads_tenant, launch, OWNER as ADS_OWNER   # noqa: E402,F401  (env is a fixture)


def _statuses(fake):
    """Last status written to each object id by a POST to that id."""
    out = {}
    for r in fake.requests:
        if r["method"] == "POST" and r["args"].get("status") and r["path"].rsplit("/", 1)[-1].replace("_", "").isalnum() and not r["path"].endswith(("campaigns", "adsets", "ads", "adcreatives", "adimages", "advideos")):
            out[r["path"].rsplit("/", 1)[-1]] = r["args"]["status"]
    return out


def test_a_dropped_connection_while_switching_on_removes_everything_created(env, monkeypatch):
    from operator_ai import meta_ads, meta_graph, tenancy
    real_update = meta_graph.Graph.update; n = {"active": 0}
    def flaky(self, obj_id, op, **data):
        if data.get("status") == "ACTIVE":
            n["active"] += 1
            if n["active"] == 2: raise httpx.ReadError("connection reset")                   # not one of the errors the client wraps
        return real_update(self, obj_id, op, **data)
    monkeypatch.setattr(meta_graph.Graph, "update", flaky)
    with tenancy.use(ads_tenant()):
        _, a = launch(env)
        meta_ads.decide(a["id"], "approved", ADS_OWNER)
        row = db.q("SELECT status, error FROM meta_actions WHERE id=?", (a["id"],), one=True)
        assert row["status"] == "failed"
        err = json.loads(row["error"])
        assert "connection to Meta dropped" in err["message"] and "nothing is left running" in err["fix"]
        st = _statuses(env["fake"])
        assert st and "ACTIVE" not in st.values() and set(st.values()) == {"DELETED"}, st      # the one ad switched on before the error is gone too
        assert meta_ads.campaigns() == []


def test_when_the_clean_up_cannot_be_confirmed_the_member_is_told_to_check(env, monkeypatch):
    from operator_ai import meta_ads, meta_graph, tenancy
    real_update = meta_graph.Graph.update; n = {"active": 0}
    def down(self, obj_id, op, **data):
        if data.get("status") == "ACTIVE":
            n["active"] += 1
            if n["active"] == 2: raise httpx.ReadError("connection reset")
        if data.get("status") in ("DELETED", "PAUSED") and n["active"] >= 2: raise httpx.ReadError("still down")
        return real_update(self, obj_id, op, **data)
    monkeypatch.setattr(meta_graph.Graph, "update", down)
    with tenancy.use(ads_tenant()):
        _, a = launch(env)
        meta_ads.decide(a["id"], "approved", ADS_OWNER)
        err = json.loads(db.q("SELECT error FROM meta_actions WHERE id=?", (a["id"],), one=True)["error"])
        assert err["kind"] == "rollback_incomplete" and "Ads Manager" in err["fix"]
        assert "nothing is left running" not in (err["message"] + err["fix"]).lower()
        assert db.q("SELECT 1 FROM audit WHERE action='meta_rollback_incomplete'", one=True)


# ---------------------------------------------------------------- B9 Undo
def test_undo_refuses_what_it_cannot_take_back_and_never_says_rolled_back():
    from operator_ai.adapters.crm import MockCRM
    c = actions.propose("crm", "upsert_contact", {"name": "Pat (DEMO)", "email": "pat@example.invalid"}, "test", account="crm")
    cid = c["result"]["id"]
    for op, params in (("add_note", {"body": "Called, no answer"}), ("create_task", {"title": "Call back", "assignee": "owner", "due": "2026-12-09"})):
        a = actions.propose("crm", op, params, "test", target=cid, account="crm")
        assert a["status"] == "executed"
        with pytest.raises(actions.CannotUndo) as e: actions.rollback(a["id"])
        assert "still on the contact" in str(e.value)
        assert actions.get(a["id"])["status"] == "executed"                                   # was: marked rolled_back with the note/task still there
        assert MockCRM().get(cid) is not None                                                 # was: create_task's undo deleted "contact None"
    assert not db.q("SELECT 1 FROM audit WHERE action='crm_action_rolled_back'", one=True)


def test_undo_of_an_update_restores_the_contact_instead_of_deleting_it():
    from operator_ai.adapters.crm import MockCRM
    first = actions.propose("crm", "upsert_contact", {"name": "Lee (DEMO)", "email": "lee@example.invalid", "stage": "new"}, "test", account="crm")
    cid = first["result"]["id"]
    second = actions.propose("crm", "upsert_contact", {"name": "Lee Renamed (DEMO)", "email": "lee@example.invalid", "stage": "booked"}, "test", account="crm")
    assert second["result"]["id"] == cid and MockCRM().get(cid)["name"] == "Lee Renamed (DEMO)"
    actions.rollback(second["id"])
    got = MockCRM().get(cid)
    assert got is not None and got["name"] == "Lee (DEMO)" and got["stage"] == "new"         # was: the existing contact was deleted
    actions.rollback(first["id"]); assert MockCRM().get(cid) is None                          # undoing the creation still removes what it created


def test_undo_route_answers_in_plain_words():
    from tests.test_v2 import client
    c = client("owner")
    con = actions.propose("crm", "upsert_contact", {"name": "Kim (DEMO)", "email": "kim@example.invalid"}, "test", account="crm")
    a = actions.propose("crm", "add_note", {"body": "hello"}, "test", target=con["result"]["id"], account="crm")
    r = c.post(f"/api/actions/{a['id']}/rollback")
    assert r.status_code == 409 and "can't take a note back automatically" in r.json()["detail"]


# ---------------------------------------------------------------- B1 Sales-call review: files, recordings with no speaker names, one charge
import base64, io, zipfile   # noqa: E402

TURNS = [("Closer", "Thanks for jumping on, Sam. Tell me about the gym and what is going on right now with your trial bookings."),
         ("Prospect", "We have about one hundred and twenty members and we want two hundred. Most trial leads from Instagram never show up."),
         ("Closer", "What have you tried so far to fix the no-shows, and what does it cost you each month when they do not show?"),
         ("Prospect", "Reminder texts, that is about it. It probably costs us four thousand a month."),
         ("Closer", "So the programme is twelve weeks. We install the booking system and the follow-up for you. Does that fit what you need?"),
         ("Prospect", "That is a lot. I need to think about it and talk to my business partner before I decide anything."),
         ("Closer", "Other than talking to your partner, is there anything else holding you back from starting this month?"),
         ("Prospect", "No, that is the only thing. If she agrees we can start.")]
LABELLED = "\n".join(f"{w}: {t}" for w, t in TURNS)
BARE = " ".join(t for _, t in TURNS)                      # what a transcription of a recording gives: the words, no names
PARTIES = [{"name": "Ana", "role": "rep", "consented": True, "method": "verbal_on_recording", "at": "2026-12-07T10:00:00"},
           {"name": "Sam", "role": "prospect", "consented": True, "method": "verbal_on_recording", "at": "2026-12-07T10:00:00"}]


def _b64(b): return base64.b64encode(b).decode()


def _docx(text):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("word/document.xml", "<w:document><w:body>" + "".join(f"<w:p><w:r><w:t>{l}</w:t></w:r></w:p>" for l in text.splitlines()) + "</w:body></w:document>")
    return buf.getvalue()


def _ab(units):
    """A model answer for the labelling pass: who said each numbered sentence, read off the fixture."""
    out = ""
    for line in units.splitlines():
        s = line.split(". ", 1)[-1] if line[:1].isdigit() else None
        if s is None: continue
        out += next("A" if w == "Closer" else "B" for w, t in TURNS if s[:40] in t)
    return out


def _calls_client():
    from tests.test_v2 import client
    c = client("owner")
    cid = c.post("/api/calls/consent", json={"call_ref": "Sam gym call", "parties": PARTIES}).json()["consent_id"]
    return c, cid


def test_speaker_names_are_worked_out_without_changing_a_word():
    from operator_ai import call_review as CR
    assert CR.needs_labels(BARE) and CR.needs_labels("\n".join(f"Speaker: {t}" for _, t in TURNS)) and not CR.needs_labels(LABELLED)
    asked = []
    def chat(system, user, **k):
        asked.append(user); return {"labels": _ab(user)}, 0.1
    out = CR.label_speakers("\n".join(f"Speaker: {t}" for _, t in TURNS), _chat=chat)
    assert [l.split(": ", 1) for l in out.splitlines()] == [["Rep" if w == "Closer" else "Prospect", t] for w, t in TURNS]   # every word as recorded
    assert CR.check_transcript(out) and len(asked) == 1
    for bad in ({"labels": "AB"}, {"labels": "A" * 12}, {}, "nonsense"):       # wrong length, one voice only, no answer: refused in plain words
        with pytest.raises(ValueError) as e: CR.label_speakers(BARE, _chat=lambda *a, _b=bad, **k: (_b, 0.1))
        assert "doesn't say who is speaking" in str(e.value) and "nothing was charged" in str(e.value)
    with pytest.raises(ValueError): CR.label_speakers(BARE)                    # the model is off in tests: an honest refusal, never a guess


@pytest.mark.parametrize("name,make", [("call.docx", lambda: _docx(LABELLED)),
                                         ("call.vtt", lambda: ("WEBVTT\n\n" + "\n\n".join(f"{i}\n00:0{i}:00.000 --> 00:0{i}:30.000\n<v {w}>{t}</v>" for i, (w, t) in enumerate(TURNS, 1))).encode()),
                                         ("call.srt", lambda: "\n\n".join(f"{i}\n00:0{i}:00,000 --> 00:0{i}:30,000\n{w}: {t}" for i, (w, t) in enumerate(TURNS, 1)).encode())])
def test_a_transcript_file_is_reviewed_and_its_working_copy_removed(name, make):
    from operator_ai import uploads
    c, cid = _calls_client()
    r = c.post("/api/calls/review", json={"consent_id": cid, "rep": "Closer", "file_b64": _b64(make()), "file_name": name})
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["source"] == "transcript file" and j["turns"] == 8 and j["speaker"]["rep_label"] == "Closer" and j["cost_credits"] == 0
    assert [s["key"] for s in j["stage_card"]] == ["opener", "discovery", "pain", "pitch", "objections", "close"]
    assert {o["type"] for o in j["objections"]} >= {"think", "partner"} and j["drills"]
    assert c.get(f"/api/calls/{j['call_id']}").json()["result"]["overall"] == j["overall"]            # viewable again later
    assert not list(uploads._dir(c.get("/api/me").json().get("username") or "owner_demo").glob("*.*"))  # only the transcript is kept, under the consent


def test_a_recording_is_transcribed_labelled_and_reviewed(monkeypatch):
    from operator_ai import voice, llm
    monkeypatch.setattr(voice, "_to_mp3", lambda data, ext: data); monkeypatch.setattr(voice, "stt", lambda mp3, ct: {"text": BARE})
    monkeypatch.setattr(llm, "available", lambda: True)
    def chat(system, user, **k):
        if "lost its speaker names" in system: return {"labels": _ab(user)}, 0.1
        raise llm.LLMError("off")                                                                      # the full AI review stays off here
    monkeypatch.setattr(llm, "chat", chat)
    c, cid = _calls_client()
    r = c.post("/api/calls/review", json={"consent_id": cid, "rep": "Ana", "file_b64": _b64(b"ID3 fake audio"), "file_name": "call.m4a"})
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["source"] == "recording (transcribed)" and j["turns"] == 8                               # was: 400 "no usable speaker turns" for every recording
    assert j["speaker"]["basis"] == "inferred" and j["speaker"]["rep_label"] == "Rep" and "exactly as recorded" in j["speaker"]["note"]
    assert j["quote_check"]["verified"] and any(o["type"] == "partner" for o in j["objections"])


def test_a_recording_that_cannot_be_reviewed_says_why_and_stores_nothing(monkeypatch):
    from operator_ai import voice
    monkeypatch.setattr(voice, "_to_mp3", lambda data, ext: data); monkeypatch.setattr(voice, "stt", lambda mp3, ct: {"text": BARE})
    c, cid = _calls_client()
    n = db.q("SELECT COUNT(*) n FROM calls", one=True)["n"]
    r = c.post("/api/calls/review", json={"consent_id": cid, "rep": "Ana", "file_b64": _b64(b"ID3 fake audio"), "file_name": "call.mp3"})
    assert r.status_code == 400 and "doesn't say who is speaking" in r.json()["detail"] and "nothing was charged" in r.json()["detail"]
    monkeypatch.setattr(voice, "stt", lambda mp3, ct: {"text": "hello hello"})
    r = c.post("/api/calls/review", json={"consent_id": cid, "rep": "Ana", "file_b64": _b64(b"ID3 fake audio"), "file_name": "call.mp3"})
    assert r.status_code == 400 and "enough words" in r.json()["detail"]
    r = c.post("/api/calls/review", json={"consent_id": cid, "rep": "Ana", "file_b64": _b64(b"MZ\x90\x00 not a call"), "file_name": "call.exe"})
    assert r.status_code == 400 and "file type" in r.json()["detail"]
    assert db.q("SELECT COUNT(*) n FROM calls", one=True)["n"] == n
    r = c.post("/api/calls/review", json={"consent_id": None, "file_b64": _b64(_docx(LABELLED)), "file_name": "call.docx"})
    assert r.status_code == 412                                                                        # no consent: the file is never opened


def test_calls_page_takes_every_file_type_and_shows_progress():
    from pathlib import Path
    src = (Path(__file__).resolve().parents[1] / "web/src/views/Calls.tsx").read_text(encoding="utf-8")
    assert ".docx,.pdf,audio/*,video/*" in src and "file_b64" in src and "audio_b64" not in src
    assert 'role="status"' in src and "progressLine(isRec, secs)" in src and "no paid AI" not in src


# ---------------------------------------------------------------- B2 The other reviews: right type, email rubric, no silent hang
EMAIL = ("Subject: quick question about your trial no-shows\n\nHi Sam,\n\nYou said most of your Instagram trial leads never show up. "
         "We fixed that for a gym your size with one follow-up message.\n\nWant me to send you the message we use? Reply yes and I'll send it over.\n\nAna")
AD = "Gym owners: tired of trial no-shows? Our follow-up system gets your booked trials to turn up. Book a free call today."


def test_work_is_reviewed_as_what_it_is():
    from operator_ai import rubrics
    assert rubrics.detect(LABELLED) == "sales_call"                       # a pasted call of any length (was: under 3,000 characters = "ad")
    assert rubrics.detect(LABELLED + "\nCloser: Fill in the application on your website after this call?") == "sales_call"   # not a funnel page / Loom
    assert rubrics.detect(EMAIL) == "email" and "email" in rubrics.RUBRICS
    assert rubrics.detect(AD) == "ad" and rubrics.detect("Hey Sam, saw your post about the gym. Want the checklist we use?") == "dm_script"
    assert rubrics.detect("Headline: Stop no-shows\nCTA: Register now for the free training and save my seat") == "funnel_page"
    keys = [c["key"] for c in rubrics.RUBRICS["email"]["criteria"]]
    assert keys[0] == "subject" and "cta" in keys and sum(c["w"] for c in rubrics.RUBRICS["email"]["criteria"]) == 100


def _wait_run(c, rid, secs=90):
    t0 = time.time()
    while time.time() - t0 < secs:
        r = c.get(f"/api/runs/{rid}").json()
        if r["status"] != "running": return r
        time.sleep(0.3)
    raise AssertionError("run did not finish")


def test_an_email_review_runs_end_to_end_against_the_email_rules():
    from tests.test_v2 import client
    c = client("owner")
    assert "email" in c.get("/api/config").json()["rubrics"]              # the Reviewer page's type list
    for kind in ("auto", "email"):
        rid = c.post("/api/review", json={"text": EMAIL, "kind": kind}).json()["run_id"]
        o = _wait_run(c, rid)["output"]
        assert o["type"] == "email" and [x["key"] for x in o["criteria"]][0] == "subject", o.get("type")
    rid = c.post("/api/review", json={"text": LABELLED, "kind": "auto"}).json()["run_id"]
    assert _wait_run(c, rid)["output"]["type"] == "sales_call"


def test_a_call_recording_link_on_the_reviewer_page_is_reviewed_as_a_call(monkeypatch):
    from tests.test_v2 import client
    from operator_ai import review_input
    c = client("owner"); seen = {}
    monkeypatch.setattr(review_input, "resolve", lambda url: {"url": url, "kind": "video", "title": "Call", "words": 120, "text": seen.get("text", LABELLED)})
    from operator_ai.agents import reviewer
    real = reviewer.run
    def spy(text, kind="auto", *a, **k): seen["kind"] = kind; return real(text, kind, *a, **k)
    monkeypatch.setattr(reviewer, "run", spy)
    for url, text, want in (("https://fathom.video/share/abc123", BARE, "sales_call"), ("https://www.loom.com/share/abc123", LABELLED, "sales_call"),
                            ("https://www.loom.com/share/def456", BARE, "vsl")):
        seen["text"] = text
        r = c.post("/api/review", json={"text": f"review this {url}", "kind": "auto"})
        assert r.status_code == 200, r.text
        _wait_run(c, r.json()["run_id"]); assert seen["kind"] == want, (url, seen["kind"])


def test_a_run_cut_off_by_a_restart_is_settled_instead_of_polled_for_ever(monkeypatch):
    from tests.test_v2 import client
    from operator_ai import app as A
    c = client("owner")
    old = db.x("INSERT INTO runs(agent,title,status,input,started) VALUES('reviewer','Review (auto): x','running','{}',?)", (time.time() - A.RUN_STALE_S - 5,))
    new = db.x("INSERT INTO runs(agent,title,status,input,started) VALUES('reviewer','Review (auto): y','running','{}',?)", (time.time() - 30,))
    assert c.get(f"/api/runs/{new}").json()["status"] == "running"         # a run that is simply still going is left alone
    r = c.get(f"/api/runs/{old}").json()
    assert r["status"] == "error" and r["finished"]
    assert db.q("SELECT COUNT(*) n FROM audit WHERE action='run_interrupted' AND target=?", (f"run:{old}",), one=True)["n"] == 1
    c.get(f"/api/runs/{old}"); assert db.q("SELECT COUNT(*) n FROM audit WHERE action='run_interrupted'", one=True)["n"] == 1   # settled once


def test_reviewer_page_never_ends_in_silence():
    from pathlib import Path
    root = Path(__file__).resolve().parents[1] / "web/src"
    api, agent, rev = (root / "lib/api.ts").read_text(encoding="utf-8"), (root / "components/agent.tsx").read_text(encoding="utf-8"), (root / "views/Reviewer.tsx").read_text(encoding="utf-8")
    assert "++misses >= 20" in api and "We lost the connection while this was running" in api and "e.status === 404" in api
    assert 'r.status === "error" && !r.output' in agent and "That didn't finish, so nothing was charged" in agent
    assert "useElapsed(busy)" in rev and "{secs}s" in rev


# ---------------------------------------------------------------- B10 Owner command centre: the agentic work is visible
from tests.test_api_exec import app as cc_app   # noqa: E402,F401  (fixture)


def test_command_centre_counts_autopilot_goals_ads_undo_and_reviews(cc_app):
    from operator_ai import tenancy, operator_brain as B, call_review, meta_ads
    from tests.test_owner_command import owner
    from tests.test_operator_brain import ADS
    from fastapi.testclient import TestClient
    from operator_ai import auth
    c, tid = owner(cc_app)
    with tenancy.use(tid):
        B.init(); call_review.init()
        for s in meta_ads.SCHEMA: db.x(s)
        j1 = B.start("m", "ads", "Calls", goal={"target_cpr": 50}, caps={"daily_budget_cap": 100}, source=ADS)
        j2 = B.start("m", "ads", "Calls 2", goal={"target_cpr": 50}, caps={"daily_budget_cap": 100}, source=ADS)
        B.pause(j2, "m")
        db.x("INSERT INTO meta_actions(id,kind,status) VALUES('a1','launch','awaiting')"); db.x("INSERT INTO meta_actions(id,kind,status) VALUES('a2','launch','failed')")
        con = actions.propose("crm", "upsert_contact", {"name": "Z (DEMO)", "email": "z@example.invalid"}, "test", account="crm"); actions.rollback(con["id"])
        db.x("INSERT INTO runs(agent,title,status,input,started) VALUES('reviewer','r','done','{}',?)", (time.time(),))
        db.x("INSERT INTO runs(agent,title,status,input,started) VALUES('reviewer','r','error','{}',?)", (time.time(),))
        cid = call_review.record_consent("Sam gym call", PARTIES, "m"); call_review.review(cid, "Closer", "m", transcript=LABELLED)
        want = {"autopilot_running": B.job(j1)["status"] == "running" and 1 or 0, "autopilot_paused": 1, "ads_waiting": 1, "ads_failed": 1, "undone": 1,
                "calls_reviewed": 1, "reviews": 1, "reviews_failed": 1}
    with db.use(db.DB):
        try: auth.create_user("owner-cc2", "owner", "Owner", pw="owner-cc-password-2", demo=False)
        except Exception: pass
    boss = TestClient(cc_app); boss.__enter__()
    assert boss.post("/api/auth/login", json={"username": "owner-cc2", "password": "owner-cc-password-2"}).status_code == 200
    d = boss.get("/api/owner/command").json()
    m = next(x for x in d["members"] if x["id"] == tid)
    for k, v in want.items(): assert m["agentic"][k] == v, (k, m["agentic"])
    assert all(d["agentic"][k] >= v for k, v in want.items()) and set(d["agentic"]) == set(m["agentic"])   # the top tiles are the sum of the rows
    assert "message" not in json.dumps(m["agentic"]) and all(isinstance(v, int) for v in m["agentic"].values())   # counts only
    src = (__import__("pathlib").Path(__file__).resolve().parents[1] / "web/src/views/OwnerCommand.tsx").read_text(encoding="utf-8")
    assert "<Agentic d={d} />" in src and 'id="cc-agentic"' in src


def test_autopilot_page_refreshes_while_a_job_is_live():
    src = (__import__("pathlib").Path(__file__).resolve().parents[1] / "web/src/views/Autopilot.tsx").read_text(encoding="utf-8")
    assert "window.setInterval(() => { if (document.visibilityState === \"visible\" && busy === 0) { jobs.reload(); rep.reload(); } }, 20000)" in src
