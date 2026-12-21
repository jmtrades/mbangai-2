"""Offline creative tests. Assets, facts and ledger state belong to a fictional DEMO shop."""
import json
from types import SimpleNamespace

import pytest

from operator_ai import creative_jobs as jobs, creative_director as director
from tests import _spend_fixture as fixture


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
