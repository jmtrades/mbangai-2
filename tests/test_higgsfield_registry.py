"""Public API contract and money boundaries. No outbound traffic."""
from copy import deepcopy
from collections import Counter
import json
from pathlib import Path

import httpx
import pytest

from operator_ai import ai_ledger as ledger, higgsfield_registry as registry
from operator_ai import media_providers as media, media_approval
from operator_ai.live import net
from tests import _spend_fixture as fixture

ROOT=Path(registry.__file__).parent
PRICES=json.loads((ROOT/"ai_pricing.json").read_text())
APPROVALS=json.loads((ROOT/"media_approval.json").read_text())


def test_inventory_and_bad_entry_isolation():
    data=deepcopy(registry.DATA)
    assert len(registry.ENTRIES) == len(data["endpoints"]) == 49
    assert len({(x["kind"],x["id"]) for x in data["catalogue"]}) == 194
    assert Counter(x["kind"] for x in data["catalogue"]) == {"video":75,"image":64,"audio":13,"3d":42}
    for x in data["catalogue"]:
        assert x.get("routes") or x.get("reason")
        for slug in x.get("routes",[]):
            assert registry.ENTRIES["/"+slug]["catalogue_id"]==x["id"]
    data["endpoints"][0]["path"]="/invalid/unknown"
    assert len(registry.validate(data,PRICES,APPROVALS))==len(registry.ENTRIES)-1


def inputs(row):
    frame="https://example.org/f.jpg"
    base={"_contract":row["path"],"duration":999,"aspect_ratio":"9:16","malformed":"never",
          "multi_prompt":[{"duration":999}],"profile":"private"}
    if "start" in row["roles"]:
        base["image_url"]=frame
    if "end" in row["roles"]:
        base["last_image_url"]=frame
    if row["capabilities"][0]=="reference":
        if "video_urls" in row["required"]:
            base["video_urls"]=["https://example.org/v.mp4"]
        else:
            base["image_urls"]=[frame]
    return base


@pytest.mark.parametrize("path",list(registry.ENTRIES))
def test_registered_model(path,tmp_path,monkeypatch):
    row=registry.ENTRIES[path]
    assert row["source"].startswith("https://docs.higgsfield.ai/docs/")
    assert row["member_enabled"]
    model=row["pricing_key"]
    assert PRICES["models"][model]["verification"]["verified"] is True
    approval=APPROVALS["quoted_models" if row["quote_required"] else "models"][model]
    assert row["kind"] in approval["purpose"]
    setup=inputs(row)
    endpoint,body=media.body_for(row["kind"],setup,"A cobalt bowl")
    assert endpoint==path
    assert set(row["required"])<=body.keys()<=row["fields"].keys()
    assert "multi_prompt" not in body and "profile" not in body
    if row["kind"]=="video":
        assert type(body["duration"]) is int and 3<=body["duration"]<=row["max_units"]
        if "/v3.0/" in path and "image-to-video" in path:
            assert "aspect_ratio" not in body and body["image_url"].startswith("https:")
    else:
        assert row["output"]=="images[].url"
    for k,v in body.items():
        f=row["fields"][k]
        if f.get("enum"):
            assert str(v) in f["enum"]
        assert type(v) is {"integer":int,"string":str,"array":list,"boolean":bool}[f["type"]]
    fixture.setup(tmp_path,monkeypatch,activate=False)
    monkeypatch.setenv("HIGGSFIELD_API_KEY","offline:offline")
    url="https://example.org/output"
    def reply(req):
        if req.method=="POST":
            assert req.url.path==path and json.loads(req.content)==body
            return httpx.Response(200,json={"request_id":"one","status":"queued"})
        return httpx.Response(200,json={"request_id":"one","status":"completed","images":[{"url":url}],"video":{"url":url}})
    net.set_transport(httpx.MockTransport(reply))
    holds=[]
    from operator_ai import credits
    monkeypatch.setattr(credits,"reserve_action",lambda *a,**k:"test-hold")
    monkeypatch.setattr(credits,"release",lambda hid,why:holds.append(hid))
    q=registry.quote(path,body.get("duration",1))
    assert q["credits"]>0
    binding=dict(quoted_model=model,quoted_credits=q["credits"],quoted_usd=q["usd"]) if row["quote_required"] else {}
    try:
        with ledger.binding(tenant="demo",member="demo",ad="ad-1",**binding):
            sub=media.submit(row["kind"],setup,"A cobalt bowl","one",credit=(q["action"],q["qty"]))
        assert media.output_url(media.status(sub["request_id"]),row["kind"])==url
        media.finish_job(sub,False,"Delivery declined")
        assert holds==["test-hold"]
        assert any(r["approval_id"]==media_approval.approval_id() for r in ledger._state().values())
    finally:
        net.set_transport(None)


def test_advanced_request_needs_binding(tmp_path, monkeypatch):
    fixture.setup(tmp_path, monkeypatch, activate=False)
    path=registry.choose("video","4k",5,"9:16")[0]
    with ledger.binding(tenant="demo", member="demo", ad="test"):
        with pytest.raises(ledger.LedgerHeld):
            ledger.reserve("video",.3,provider="higgsfield",model="higgsfield:"+path,unit="job")
        with pytest.raises(ledger.LedgerHeld):
            ledger.reserve("video",.3,provider="higgsfield",model="higgsfield:/unknown",unit="job")


@pytest.mark.parametrize("mode", ["std","std_i2v"])
def test_standing_audio_preset_stays_inside_approved_ceiling(mode):
    path=registry.MODES[("video",mode)]
    row=registry.ENTRIES[path]
    approved=APPROVALS["models"][row["pricing_key"]]
    options=inputs(row)
    silent=registry.adapt(path,"Ceramic bowl on a worktop",options)
    assert silent["duration"]==15 and silent["sound"]==approved["params"]["sound"]=="off"
    assert media_approval.estimate(row["pricing_key"],seconds=15) <= approved["max_cost_usd"]
    speech=registry.adapt(path,"Fictional adult speaking",{**options,"sound":"on"})
    assert speech["sound"]=="on"
    presenter=row["pricing_key"]+"#presenter"
    assert media_approval.estimate(presenter,seconds=15)==pytest.approx(1.6065)
    assert approved["max_cost_usd"] < 1.6065 <= APPROVALS["models"][presenter]["max_cost_usd"]


@pytest.mark.parametrize("mode", ["flare", "sunburst"])
def test_reference_edit_matches_approved_member_price_even_with_owner_defaults(mode, monkeypatch):
    from operator_ai import creatives
    path = registry.MODES[("image", mode)]
    row = registry.ENTRIES[path]
    locked = creatives.locked("image", "9:16")
    assert locked["resolution"] == "4k"
    kwargs = {"_contract": path, "image_urls":["https://example.org/tiles.jpg"], "aspect_ratio":"9:16"}
    _, quoted = media.body_for("image", kwargs, "Glaze sampler")
    _, running = media.body_for("image", {**locked, **kwargs}, "Glaze sampler")
    assert running == quoted
    assert (running["resolution"], running["quality"]) == ("2k", "high")
    assert running["image_urls"] == kwargs["image_urls"]
    changed = deepcopy(APPROVALS)
    changed["models"][row["pricing_key"]]["params"]["resolution"] = "4k"
    monkeypatch.setattr(media_approval, "record", lambda: changed)
    with pytest.raises(ValueError, match="pricing changed"):
        media.body_for("image", {**locked, **kwargs}, "Glaze sampler")


def test_unquoted_owner_image_settings_are_not_member_approval(monkeypatch):
    from operator_ai import credits, creatives
    monkeypatch.setattr(media, "_hdr", lambda *_: {})
    monkeypatch.setattr(credits, "reserve_action", lambda *a, **k: pytest.fail("unapproved hold"))
    monkeypatch.setattr(net, "request", lambda *a, **k: pytest.fail("unapproved order"))
    with ledger.binding(tenant="demo-studio",member="demo",ad="ad-27"):
        with pytest.raises(media.SpendBlocked) as error:
            media.submit("image", creatives.locked("image","1:1"), "Tile samples", "demo")
    assert error.value.code == "no_approval"
