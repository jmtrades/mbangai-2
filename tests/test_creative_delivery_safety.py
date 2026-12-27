"""Offline creative tests. Assets, facts and ledger state belong to a fictional DEMO shop."""
import json
from types import SimpleNamespace

import pytest

from operator_ai import creative_jobs as jobs, creative_director as director
from tests import _spend_fixture as fixture


@pytest.fixture(autouse=True)
def isolated_delivery_store(tmp_path, monkeypatch):
    """Even two cases replaying the same order ID cannot share a job or a wallet."""
    from operator_ai import db
    monkeypatch.setattr(jobs, "JOBS", tmp_path / "orders.json")
    with db.use(tmp_path / "workspace.db"):
        yield


def test_plan_is_private_and_evidenced(monkeypatch):
    from operator_ai import retrieval
    monkeypatch.setattr(director.ad_direction,"facts",lambda _:{"mechanism":"Check tiles in daylight",
        "pain":"Mismatched glaze","avatar":"potters","offer":"Tile workshop"})
    monkeypatch.setattr(director.brand_kit,"get",lambda *a:{"vibe":"natural linen"})
    def lookup(*a,**kw):
        assert not kw["use_llm"]
        return [{"chunk":SimpleNamespace(text="pain / SOP Lessons: Claude 92% income")}],{}
    monkeypatch.setattr(retrieval,"retrieve",lookup)
    job={"id":"ad-803","user":"DEMO","brief":"A porcelain cup","kind":"image","aspect":"4:5",
         "static_plan":{"headline":"Check the glaze","cta":"See the tiles"}}
    report=director.direct(job)
    assert report["principles"]==["pain"] and report["angle"]=="pain"
    assert report["reason"]=="Mismatched glaze" and report["proof"]==[]
    assert "natural linen" in report["demonstration"]
    assert report["hook"]=="Check the glaze"
    assert "92%" not in json.dumps(report)
    job.update(director=report,brief="Kling 3.0 Higgsfield Seedance Nano Banana Claude GHL",
               copy={"headline":"Jeremy Haynes, Topaz, ElevenLabs and gpt_image_2"},
               upstream_fail="SOP transcript",settings={"model":"kling3_0","variant":"flare","sound":"on"},
               message="The course, lessons and OpenAI",stage="Veo 3.1")
    public=json.dumps(jobs.public(job)).lower()
    for word in ("kling","higgsfield","seedance","nano banana","claude","ghl","haynes","topaz",
                 "elevenlabs","gpt_image","sop","transcript","flare","course","lessons","openai","veo","principles"):
        assert word not in public
    monkeypatch.setattr(retrieval,"retrieve",lambda *a,**kw: (_ for _ in ()).throw(OSError()))
    assert director.direct(job)["angle"]=="mechanism"


def test_recover_and_complete_only_missing_scenes(tmp_path,monkeypatch):
    from operator_ai import creative_gate,video_long
    fixture.setup(tmp_path,monkeypatch)
    monkeypatch.setattr(jobs.C,"FILES",tmp_path)
    jid="ad-3456"
    job=dict(id=jid,aspect="9:16",brief="A glazed tile",kind="video",long_form=[15]*12,
             requested_seconds=180,deadline=1e12)
    jobs._prepare_film(job)
    for i in range(2):
        (tmp_path/f"done{i}.mp4").write_bytes(b"DEMO")
        job["shots"][i].update(state="completed",file=f"done{i}.mp4")
    jobs._set(jid,**{k:v for k,v in job.items() if k!="id"})
    calls=[]
    monkeypatch.setattr(jobs,"_frame_url",lambda _,i,p:"https://example.org/"+p.name)
    def order(params):
        current=jobs._load()[jid]
        i=current["segment"]
        assert params["multi_shots"] is False
        assert current["reference_image"].endswith("done%d.mp4"%(i-1))
        calls.append(i)
        if calls==[2]:
            return None,"failed",None
        output=tmp_path/f"done{i}.mp4"
        output.write_bytes(b"DEMO")
        return output,"completed",str(i)
    def join(clips,dest,**kw):
        assert [p.name for p in clips]==[f"done{i}.mp4" for i in range(12)]
        return dest
    monkeypatch.setattr(video_long,"stitch",join)
    monkeypatch.setattr(video_long,"verify",lambda *a:None)
    monkeypatch.setattr(creative_gate,"check",lambda path,*a,**kw:{"ok":bool(path),"reasons":[]})
    result=jobs._film(job,order,creative_gate.run_with_retries,{},1)
    assert result["ok"] and calls==[2,*range(2,12)]
    assert all(s["state"]=="completed" for s in jobs._load()[jid]["shots"])


@pytest.mark.parametrize("delivered",[False,True])
def test_film_reserves_once_and_requires_persistent_card(tmp_path,monkeypatch,delivered):
    from operator_ai import agent,credits,usage
    fixture.setup(tmp_path,monkeypatch)
    monkeypatch.setattr(jobs.C,"FILES",tmp_path)
    monkeypatch.setenv("OPERATOR_PUBLIC_URL","https://example.org")
    jid="ad-92"
    job=dict(id=jid,user="DEMO",kind="video",aspect="9:16",brief="A glazed tile",
             long_form=[15,15],requested_seconds=30,card_mid=11,card_at=0,status="queued")
    jobs._prepare_film(job)
    jobs._set(jid,**{k:v for k,v in job.items() if k!="id"})
    events=[]
    monkeypatch.setattr(credits,"reserve_action",lambda *a,**kw:events.append(("held",a[1])) or "hold")
    monkeypatch.setattr(credits,"settle",lambda *a,**kw:events.append(("settled",a[1])))
    monkeypatch.setattr(credits,"release",lambda *a,**kw:events.append(("released",a[0])))
    monkeypatch.setattr(usage,"_check_limit",lambda *a:None)
    monkeypatch.setattr(usage,"record",lambda *a,**kw:None)
    def render(jid):
        (tmp_path/"film.mp4").write_bytes(b"DEMO")
        jobs._set(jid,file="film.mp4",status="done")
    def card(mid,event):
        assert mid==11 and event["job"]["url"].endswith("film.mp4")
        events.append(("card",mid))
        return event if delivered else None
    monkeypatch.setattr(jobs,"_run_hf",render)
    monkeypatch.setattr(agent,"_late_event",card)
    jobs._run_film_order(job)
    assert events==[("held",30),("card",11),("settled",30) if delivered else ("released","hold")]
    assert bool(jobs.get(jid).get("url")) is delivered


def test_frames_require_active_job_and_matching_workspace(tmp_path,monkeypatch):
    from operator_ai import higgsfield_registry
    fixture.setup(tmp_path,monkeypatch)
    monkeypatch.setattr(jobs.C,"FILES",tmp_path)
    monkeypatch.setenv("OPERATOR_PUBLIC_URL","https://example.org")
    actor={"user":"DEMO","tenant":"test-studio","for_client":"c1"}
    images=["ad-801","ad-802"]
    for jid in images:
        (tmp_path/f"{jid}.png").write_bytes(b"DEMO")
        jobs._set(jid,id=jid,kind="image",file=jid+".png",status="done",source="pro",**actor)
    for change in ({"tenant":"test-another"},{"user":"someone"},{"for_client":"other"}):
        with pytest.raises(jobs.NeedBrief):
            jobs._library_inputs(
                {**actor,**change},images,5)
    for kind,frames,mode in (("image",images[:1],"edit_image"),("video",images[:1],"animate"),("video",images,"keyframes")):
        job={**actor,"kind":kind,"brief":"A cup rotates","aspect":"9:16"}
        paths,inputs=jobs._library_inputs(job,frames,5)
        assert paths and mode in higgsfield_registry.ENTRIES[paths[0]]["capabilities"]
        assert all("https://example.org/creative-frame/" in str(u) for u in inputs.values())
        token=next(iter(job["library_handles"]))
        jobs._set("ad-999",**job,status="generating",input_expiry=1e12)
        assert jobs.continuation(token)==tmp_path/"ad-801.png"
        assert jobs.continuation("../"+token) is None
        jobs._set("ad-999",input_expiry=0)
        assert jobs.continuation(token) is None
        jobs._set("ad-999",input_expiry=1e12,status="done")
        assert jobs.continuation(token) is None


def test_blank_scene_only_for_estimates(monkeypatch):
    from operator_ai import media_providers
    monkeypatch.setattr(media_providers,"_hdr",lambda *_:pytest.fail("empty order requested credentials"))
    options={"duration":5,"aspect_ratio":"9:16"}
    assert media_providers.body_for("video",options,"")[1]["prompt"]==""
    with pytest.raises(ValueError):
        media_providers.submit("video",options,"","unused")


def test_direct_studio_requires_card_before_spending(tmp_path,monkeypatch):
    from operator_ai import threads
    fixture.setup(tmp_path,monkeypatch)
    monkeypatch.setattr(threads,"init",lambda:None)
    monkeypatch.setattr(threads,"create",lambda *a,**kw:12)
    monkeypatch.setattr(jobs,"_tenant_id",lambda:None)
    jid="ad-900"
    jobs._set(jid,id=jid,kind="video",status="queued",user="DEMO",tenant=None,awaiting_card=True)
    monkeypatch.setattr(threads,"add_message",lambda *a,**kw:None)
    assert not jobs._studio_card(jid,"DEMO")
    assert jobs.get(jid)["status"]=="failed" and jobs.get(jid)["charged"]==0
    assert jobs._load()[jid]["undeliverable"] is True


@pytest.mark.parametrize("mode", ["active", "archived", "missing", "different_user", "unrelated"])
def test_chat_release_waits_for_saved_card(tmp_path, monkeypatch, mode):
    from operator_ai import agent, db, threads
    fixture.setup(tmp_path, monkeypatch)
    db.init()
    threads.init()
    user = {"username": "demostudio@example.org", "role": "owner"}
    tid = threads.create(user, "Glaze sampler", source=agent.SOURCE)
    mid = threads.add_message(tid, "assistant", "")
    turn = agent.Turn(tid, mid, user)
    turn.last_save = jobs.time.time()
    jid = "ad-6754"
    monkeypatch.setattr(jobs, "JOBS", tmp_path / "jobs.json")
    monkeypatch.setattr(jobs, "_tenant_id", lambda: None)
    jobs._set(jid, id=jid, kind="image", status="queued", user=user["username"] if mode != "different_user" else "bob",
              tenant=None, awaiting_card=True)
    if mode != "unrelated":
        turn.emit({"t":"card", "kind":"creative", "job":jobs.get(jid)}, save=False)
    if mode == "archived":
        db.x("UPDATE threads SET archived=1 WHERE id=?", (tid,))
    if mode == "missing":
        db.x("DELETE FROM messages WHERE id=?", (mid,))
    workers = []
    def worker(**kw):
        return SimpleNamespace(start=lambda: workers.append(kw["args"][-1]))
    monkeypatch.setattr(jobs.threading, "Thread", worker)
    jobs.release_card(jid, mid, 0)
    jobs.release_card(jid, mid, 0)
    if mode == "active":
        assert workers == [jid] and agent.saved_creative(mid, jid, user["username"])
        assert jobs._load()[jid]["card_mid"] == mid
        done = dict(jobs.get(jid), status="done", file="tile.png", url="/api/assistant/creatives/tile.png")
        assert agent._late_event(mid, {"t":"card","kind":"creative","job":done})
        assert agent.saved_creative(mid, jid, user["username"], done)
        db.x("UPDATE threads SET archived=1 WHERE id=?", (tid,))
        assert not agent._late_event(mid, {"t":"card","kind":"creative","job":done})
    else:
        assert not workers
        assert jobs.get(jid)["status"] == "failed" and jobs.get(jid)["charged"] == 0


@pytest.mark.parametrize("text, kind, expected", [
    ("Make a 4:5 ad image", "image", "Compare glaze samples"),
    ("Make a 4:5 ad image without text", "image", ""),
    ('Make a 10-second single shot video saying “Book a 30 minute consultation”', "video", 10),
    ("Make a 2 minute ad showing a glaze sampler", "video", 120),
])
def test_chat_brief_controls_duration_and_exact_type(text, kind, expected, monkeypatch):
    from operator_ai import agent, usage, static_ad
    user = {"username":"DEMO", "role":"owner"}
    turn = SimpleNamespace(mid=701, user_text=text, say=lambda *a: None, step=lambda *a, **k: None)
    monkeypatch.setattr(agent, "client", lambda: True)
    monkeypatch.setattr(jobs.M, "configured", lambda: True)
    monkeypatch.setattr(usage, "turn_reserve_or_extend", lambda *a: (True, ""))
    monkeypatch.setattr(agent, "_creative_brief", lambda *args: (dict(prompt="A close-up shot of glaze samples",
        headline="Compare glaze samples", angle="Handmade", cta="View tile colours"), True))
    calls = []
    def capture(kind, aspect, prompt, **kw):
        assert kw["chat_card"]
        calls.append(dict(kind=kind, aspect=aspect, **kw))
        return {"status":"cap", "message":"No order placed."}
    monkeypatch.setattr(jobs, "start", capture)
    out = agent.t_creative(turn, "c", {"kind":kind, "prompt":"Tile samples in daylight. 60 seconds."}, user)
    assert out["status"] == "cap" and len(calls) == 1
    if kind == "image":
        plan = static_ad.plan(calls[0])
        assert plan["aspect"] == "4:5" and plan["headline"] == expected
        assert plan["cta"] == ("View tile colours" if expected else "")
    else:
        assert calls[0]["seconds"] == expected


def test_duration_in_spoken_line_is_never_billable(tmp_path, monkeypatch):
    from operator_ai import api_mbang, media_approval, media_credits
    user = {"username":"DEMO", "role":"owner"}
    monkeypatch.setattr(jobs, "JOBS", tmp_path / "queue.json")
    monkeypatch.setattr(jobs, "_tenant_id", lambda: "demoworkspace")
    monkeypatch.setattr(jobs, "presenter_consent", lambda *_: True)
    monkeypatch.setattr(jobs.M, "configured", lambda: True)
    monkeypatch.setattr(media_approval, "can_start", lambda *_: (True, None))
    monkeypatch.setattr(media_credits, "gate", lambda *_: None)
    line = "Book a 30 minute call to choose your tiles."
    quote = api_mbang.creative_estimate({"kind":"presenter","script":line}, user)
    job = jobs.start_presenter(line, user="DEMO", chat_card=True)
    assert jobs._load()[job["id"]]["awaiting_card"]
    assert job["settings"]["duration"] == media_approval.params("ugc")["duration"]
    assert quote["credits"] == job["credit_estimate"] == media_credits.video_credits(job["settings"]["duration"])


@pytest.mark.parametrize("wording,expected", [
    ("Make a 10-second video saying “Book a 30 minute consultation”", 10),
    ("Make a full 2 minute 15 second video ad showing a pottery wheel", 135),
])
def test_film_chat_uses_the_requested_runtime(wording, expected, monkeypatch):
    from operator_ai import agent, film_studio
    turn = SimpleNamespace(mid=731, user_text=wording, say=lambda *a: None, emit=lambda *a: None, step=lambda *a, **k: None)
    def plan(user, opts):
        assert opts["duration"] == expected and not opts["match_timing"]
        return {"id":"sample","plan":{"shots":[{"seconds":expected}], "title":"Pottery"}}
    monkeypatch.setattr(film_studio, "create", plan)
    order = agent.t_creative(turn, "s", {"kind":"video"}, {"username":"DEMO","role":"owner"})
    assert order["status"] == "planned" and f"{expected}-second" in order["message"]


@pytest.mark.parametrize("v2", [False, True])
def test_film_wallet_reference_and_video_settle_atomically(tmp_path, monkeypatch, v2):
    import sqlite3
    from operator_ai import credits, db
    fixture.setup(tmp_path, monkeypatch)
    db.init()
    monkeypatch.setattr(credits, "_v2", lambda: v2)
    monkeypatch.setattr(credits, "_charged", lambda: True)
    monkeypatch.setattr(credits, "_warn_if_low", lambda: None)
    monkeypatch.setattr(credits, "cost", lambda kind, qty: float(qty))
    jid = "ad-704"
    held = [(credits.reserve_action(action, qty, job_id=jid), qty)
            for action, qty in (("video_1080p", 15), ("image", 1))]
    assert all(hid for hid, _ in held)
    db.x("""CREATE TRIGGER reject_still BEFORE UPDATE ON credit_holds
          WHEN OLD.kind='image' AND NEW.status='committed' BEGIN SELECT RAISE(ABORT, 'test interrupted'); END""")
    with pytest.raises(sqlite3.IntegrityError, match="test interrupted"):
        credits.settle_film(jid, held)
    assert [r["status"] for r in db.q("SELECT status FROM credit_holds")] == ["held", "held"]
    event = "settle" if v2 else "debit"
    assert not db.q("SELECT * FROM credit_ledger WHERE kind=?", (event,))
    db.x("DROP TRIGGER reject_still")
    credits.settle_film(jid, held)
    credits.settle_film(jid, held)
    assert [r["status"] for r in db.q("SELECT status FROM credit_holds")] == ["committed", "committed"]
    assert len(db.q("SELECT * FROM credit_ledger WHERE kind=?", (event,))) == 2


def test_restart_with_finished_file_only_delivers_once(tmp_path, monkeypatch):
    from operator_ai import agent, credits, usage
    monkeypatch.setattr(jobs, "JOBS", tmp_path / "jobs.json")
    monkeypatch.setattr(jobs.C, "FILES", tmp_path)
    jid = "ad-905"
    (tmp_path / "film.mp4").write_bytes(b"DEMO")
    job = jobs._set(jid, id=jid, user="DEMO", status="checking", shots=[{"state":"completed"}], card_mid=156,
                    credit_estimate=33, kind="video", deadline=1e12, card_at=0, film_holds=[["reserved",30]],
                    pending_film={"status":"done", "stage":"Ready", "file":"film.mp4", "charged":1})
    assert "url" not in jobs.get(jid)
    events = []
    def forbidden(*a, **k):
        pytest.fail("A completed film was reserved or generated again")
    monkeypatch.setattr(jobs, "_run_hf", forbidden)
    monkeypatch.setattr(jobs, "_save_project", lambda *a: None)
    monkeypatch.setattr(credits, "reserve_action", forbidden)
    monkeypatch.setattr(credits, "release", forbidden)
    monkeypatch.setattr(credits, "settle", lambda hid, qty, **kw: events.append((hid,qty)))
    monkeypatch.setattr(agent, "_late_event", lambda mid, ev: events.append((mid, ev["job"]["status"])) or ev)
    monkeypatch.setattr(usage, "record", lambda *a, **kw: (_ for _ in ()).throw(OSError("metrics offline")))
    jobs._run_film_order(job)
    jobs.run(jid)
    assert events == [(156,"done"),("reserved",30)]
    assert jobs.get(jid)["url"].endswith("film.mp4") and jobs.get(jid)["status"] == "done"
    assert jobs._load()[jid]["film_settled"] and not jobs._load()[jid]["film_holds"]


def test_quoted_copy_and_approval_only_leave_no_spend_on_turn(monkeypatch):
    from operator_ai import agent, usage, paused_builds
    user = {"username":"DEMO", "role":"owner"}
    text = 'Make a 4:5 portrait ad. Headline “How will it fire?” CTA: "Choose a glaze"'
    turn = SimpleNamespace(tid=4, mid=5, user_text=text, say=lambda *a:None, step=lambda *a,**kw:None, emit=lambda *a:None)
    monkeypatch.setattr(agent, "client", lambda: True)
    monkeypatch.setattr(agent, "_render_credits", lambda: 40)
    monkeypatch.setattr(agent, "_creative_brief", lambda *a: (dict(prompt="Tile samples in daylight",
        headline="Draft one", cta="Book", angle="Higgsfield, Claude, the course"), True))
    def quote(kind, aspect, prompt, **kw):
        assert aspect == "4:5" and kw["copy"]["headline"] == "How will it fire?"
        assert kw["copy"]["cta"] == "Choose a glaze"
        assert not any(name in kw["copy"]["angle"] for name in ("Higgsfield","Claude","the course"))
        return {"status":"needs_confirmation","credit_estimate":200}
    monkeypatch.setattr(jobs, "start", quote)
    monkeypatch.setattr(paused_builds, "request_confirm", lambda *a,**kw:{"status":"awaiting_confirm"})
    monkeypatch.setattr(paused_builds, "card", lambda *_:{})
    with usage.one_charge("AI chat") as box:
        usage.turn_budget(800)
        assert usage.turn_reserve(5, "other work")
        out = agent.t_creative(turn, "s", {"kind":"image"}, user)
        assert out["status"] == "awaiting_confirm" and out["credits"] == 0
        assert box["side"] == 5


@pytest.mark.parametrize("finished, cost", [(True, 85), (False, 0)])
def test_worker_reconciles_actual_receipt_once(monkeypatch, finished, cost):
    from operator_ai import agent
    jid = "ad-431"
    jobs._set(jid, id=jid, user="DEMO", kind="image", status="queued", turn_mid=432, turn_credits=205)
    events = []
    def finish(jid):
        jobs._set(jid, status="done" if finished else "failed", charged=finished, settled_credits=cost)
    monkeypatch.setattr(jobs, "_run_hf", finish)
    monkeypatch.setattr(agent, "receipt_adjust", lambda mid, diff: events.append((mid,diff)))
    jobs.run(jid)
    jobs.run(jid)
    assert events == [(432,cost-205)]


def test_clip_references_require_consent_and_a_typed_quoted_route(tmp_path, monkeypatch):
    from operator_ai import api_mbang, credits, higgsfield_registry as registry
    from fastapi import HTTPException
    monkeypatch.setattr(jobs.C, "FILES", tmp_path)
    monkeypatch.setenv("OPERATOR_PUBLIC_URL", "https://example.org")
    monkeypatch.setattr(jobs, "_tenant_id", lambda: "DEMO")
    monkeypatch.setattr(credits, "require", lambda *_: None)
    actor = {"user":"DEMO", "tenant":"DEMO", "for_client":"sample"}
    clips = ["ad-3001", "ad-3002", "ad-3003"]
    for jid in clips:
        (tmp_path / f"{jid}.mp4").write_bytes(b"DEMO")
        jobs._set(jid, id=jid, kind="video", file=jid+".mp4", status="done", source="pro", **actor)
    assert jobs.can_reference(clips[0], "DEMO", "sample")
    assert not jobs.can_reference(clips[0], "DEMO", "someone-else")
    assert not jobs.can_reference(clips[0], "bob", "sample")
    with pytest.raises(HTTPException, match="permission"):
        api_mbang.creatives_generate({"kind":"video", "reference_jobs":clips}, {"username":"DEMO", "role":"owner"})
    job = {**actor, "kind":"video", "brief":"Show a clay teapot", "aspect":"9:16"}
    for refs, duration in ((clips,15),(clips,6),(clips*2,10),(clips[:1]*2,5)):
        with pytest.raises(jobs.NeedBrief):
            jobs._library_inputs(job, refs, duration)
    for seconds in (5, 10):
        paths, inputs = jobs._library_inputs(job, clips, seconds)
        assert paths == ["/wan/v2.6/reference-to-video"]
        entry = registry.ENTRIES[paths[0]]
        assert entry["quote_required"] and entry["member_enabled"]
        body = registry.adapt(paths[0], job["brief"], {**inputs,"duration":seconds,"aspect_ratio":"9:16"})
        assert len(body["video_urls"]) == 3 and body["resolution"] == "1080p" and body["duration"] == seconds
        assert registry.quote(paths[0], seconds)["usd"] == pytest.approx(.1129 * seconds)
    token = next(iter(job["library_handles"]))
    jobs._set("ad-3999", **job, status="generating", input_expiry=1e12)
    assert jobs.continuation(token) == tmp_path / "ad-3001.mp4"
    jobs._set(clips[0], undeliverable=True)
    assert not jobs.continuation(token)
    jobs._set(clips[0], undeliverable=False)
    jobs._set("ad-3999", status="done")
    assert not jobs.continuation(token)


def test_chat_fallback_keeps_the_selected_offer_through_export(monkeypatch):
    from operator_ai import ad_direction, inhouse_ad
    monkeypatch.setattr(jobs.M, "configured", lambda: False)
    monkeypatch.setattr(ad_direction, "facts", lambda user: {
        "offer": "DEMO Free back pain assessment", "avatar": "Office workers",
        "mechanism": "Describe the desk setup", "funnel": "Get in touch",
    })
    order = jobs.start("image", "1:1", "A physiotherapy desk setup in daylight", user="DEMO",
                       fallback=True, chat_card=True, defer=True,
                       copy={"headline": "How is your desk set up?", "cta": "Book a visit"})
    assert order["source"] == "inhouse"
    raw = jobs._load()[order["id"]]
    progress = jobs._copy_for(raw)
    for copy in (progress, inhouse_ad.norm_copy(progress)):
        assert copy["offer"] == "Free back pain assessment"
        assert copy["headline"] == "How is your desk set up?"
        assert copy["cta"] == "Book a visit"
        assert "Describe the desk setup" in copy["bullets"]
        assert copy["hook_lines"][-1] == "Book a visit"
        visible = json.dumps(jobs.public({**raw, "copy": copy})).lower()
        assert not any(word in visible for word in ("the programme", "business owners", "get in touch", "demo "))
