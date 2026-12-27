"""Paid creative flows use a mock transport and isolated ledger."""
import json
import logging

import httpx
import pytest

from operator_ai import creative_jobs as jobs
from operator_ai import media_providers as provider
from operator_ai.live import net
from tests import _spend_fixture as fixture


@pytest.fixture
def engine(tmp_path, monkeypatch):
    fixture.setup(tmp_path, monkeypatch)
    fixture.verified_supplier(monkeypatch)
    monkeypatch.setenv("HIGGSFIELD_API_KEY", "dummy:offline")
    monkeypatch.setattr(jobs, "_SLEEP", lambda s: None)
    monkeypatch.setattr(net, "_SLEEP", lambda s: None)
    yield
    net.set_transport(None)


@pytest.mark.parametrize("problem,count", [("validation error", 1), ("content policy", 1),
                                             ("overloaded", 3), ("unexplained", 1)])
def test_single_ten_second_order(engine, problem, count, caplog):
    orders = []

    def reply(req):
        if req.method == "POST":
            orders.append(json.loads(req.content))
            return httpx.Response(200, json={"request_id": f"clip{len(orders)}", "status": "queued"})
        return httpx.Response(200, json={"status": "failed", "request_id": f"clip{len(orders)}",
                                         "message": problem + " https://example.org/?token=private123"})

    net.set_transport(httpx.MockTransport(reply))
    caplog.set_level(logging.WARNING)
    job = jobs.start("video", "9:16", "a spinning bowl, cut from 30 seconds", seconds=10, sync=True)
    assert job["status"] == "failed" and not job.get("charged")
    assert len(orders) == count
    assert all(o["duration"] == 10 and o["multi_shots"] is False and "part 1" not in o["prompt"] for o in orders)
    assert "private123" not in caplog.text and "spinning bowl" not in caplog.text
    assert "clip1" in caplog.text and "/std/text-to-video" in caplog.text
    assert "upstream_fail" not in job and "nothing was charged" in job["message"].lower()


def test_reject_insecure_frames_and_strip_unknown_settings():
    args = {"mode": "std", "aspect_ratio": "9:16", "duration": "999", "multi_prompt": ["x"], "other": "y"}
    _, body = provider.body_for("video", {**args, "last_image_url":"https://example.org/end"}, "A cup")
    assert set(body) == {"prompt", "duration", "aspect_ratio", "multi_shots", "sound"}
    assert body["duration"] == 15
    for bad in ["http://example.org", "", "https://", "https://name@example.org/img"]:
        with pytest.raises(ValueError):
            provider.body_for("video", {**args, "image_url": bad}, "A cup")
    _, body = provider.body_for("video", {**args, "image_url":"https://example.org/start",
                                "last_image_url":"https://example.org/end", "duration":-1}, "A cup")
    assert body["duration"] == 3 and "aspect_ratio" not in body and body["last_image_url"].endswith("/end")


def test_300_second_plan_and_recovery(engine):
    from operator_ai import video_long as vl
    assert vl.parse_seconds("a 4 minute 45 second film") == 285
    for seconds in range(3,301):
        assert sum(vl.plan(seconds)) == seconds
        assert all(3 <= n <= 15 for n in vl.plan(seconds))
    j = {"id":"ad-201", "long_form":vl.plan(300), "kind":"video", "brief":"Show the bowl",
         "copy":{"vo":"A first sentence. A second sentence."}}
    assert jobs._prepare_film(j) > 0 and len(j["shots"]) == 20
    assert j["shots"][0]["dialogue"].endswith("sentence.")
    jobs._set(j["id"], shots=j["shots"], deadline=1e12)
    jobs._checkpoint(j["id"], 0, state="submitted", request_id="prev")
    assert jobs._film_order(j["id"], 0, lambda _: pytest.fail("ordered twice"))["request_id"] == "prev"
    jobs._checkpoint(j["id"], 1, state="submitting")
    with pytest.raises(jobs.RenderUnconfirmed):
        jobs._film_order(j["id"], 1, lambda _: pytest.fail("uncertain order repeated"))


@pytest.mark.parametrize("tenant,limit", [("owner",4), ("demo-studio",2)])
def test_parent_attempts(engine, tenant, limit, monkeypatch):
    from operator_ai import ai_ledger as ledger
    monkeypatch.setattr(provider,"configured",lambda:True)
    model = "higgsfield:/kling-video/v3.0/std/image-to-video"
    def reserve(i):
        with ledger.binding(tenant=tenant, member=tenant, ad="ad-201", segment=i):
            ledger.reserve("video", .357, provider="higgsfield", model=model, unit="job")
    for index in range(20):
        reserve(index)
    for _ in range(1,limit):
        reserve(2)
    with pytest.raises(ledger.LedgerOverCap) as err:
        reserve(2)
    assert err.value.code == "over_attempts"


def test_different_streams_and_continuation(tmp_path):
    from PIL import Image
    from operator_ai import video_long as vl
    a,b = tmp_path/"a.mp4", tmp_path/"b.mp4"
    vl._ff("-f","lavfi","-i","testsrc2=s=320x180:r=24:d=1","-threads","1",a)
    vl._ff("-f","lavfi","-i","testsrc2=s=480x270:r=25:d=1","-f","lavfi","-i","sine=duration=1","-threads","1",b)
    joined = vl.stitch([a,b], tmp_path/"out.mp4")
    vl.verify(joined,2,"16:9",True)
    v,sound,_ = vl.probe(joined)
    assert v["pix_fmt"] == "yuv420p" and sound["sample_rate"] == "48000"
    with Image.open(vl.last_frame(joined,tmp_path/"frame.jpg","9:16")) as frame:
        assert frame.size == (1080,1920)


@pytest.mark.parametrize("aspect",["1:1","4:5","9:16","16:9"])
def test_static_placement(tmp_path, aspect):
    from PIL import Image
    from operator_ai import static_ad, creative_gate
    src = tmp_path/"base.png"
    Image.effect_noise((800,800),60).convert("RGB").save(src)
    dest = tmp_path/"art.png"
    plan = static_ad.plan({"aspect":aspect,"copy":{"headline":"Compare the glaze in daylight","cta":"See the samples","sub":"Stoneware test tiles"}})
    report = static_ad.compose(src,dest,plan,{"colours":{"accent":"#ffc425"}})
    assert report["accent"] == "#ffc425"
    with Image.open(dest) as im:
        assert im.size == static_ad.SIZES[aspect]
    assert {x["field"] for x in report["items"]} == {"headline","sub","cta"}
    with pytest.raises(ValueError):
        creative_gate.check_static(dest,{**plan,"cta":"Wrong text"},report)
    report["items"][0]["contrast"]=2
    with pytest.raises(ValueError):
        creative_gate.check_static(dest,plan,report)


@pytest.mark.parametrize("status,reason,word", [
    ("nsfw", "", "declined"),
    ("failed", "content policy", "declined"),
    ("failed", "invalid input", "format"),
    ("canceled", "", "canceled"),
])
def test_rejected_still_never_buys_a_replacement(engine, monkeypatch, status, reason, word):
    requests = []

    def reply(req):
        requests.append(req.method)
        if req.method == "POST":
            return httpx.Response(200, json={"request_id":"still001", "status":"queued"})
        return httpx.Response(200, json={"request_id":"still001", "status":status, "message":reason})

    net.set_transport(httpx.MockTransport(reply))
    monkeypatch.setattr(jobs, "run_inhouse", lambda *a: pytest.fail("Rejected still switched to a paid fallback"))
    job = jobs.start("image", "1:1", "Glaze samples in daylight", fallback=True, sync=True)
    assert requests == ["POST", "GET"]
    assert job["status"] == "failed" and not job["charged"]
    assert word in job["message"].lower() and "nothing was charged" in job["message"].lower()


def test_text_free_request_never_substitutes_a_typographic_ad(engine, monkeypatch):
    monkeypatch.setattr(provider, "configured", lambda: False)
    monkeypatch.setattr(jobs, "run_inhouse", lambda *a: pytest.fail("Text-free order used a layout"))
    job = jobs.start("image", "4:5", "Clay on a wheel", chat_card=True, sync=True, fallback=True,
                     copy={"headline":"", "text_free":True})
    assert job["status"] == "unavailable" and job["charged"] == 0
    assert "text-free" in job["message"] and "nothing was charged" in job["message"].lower()
