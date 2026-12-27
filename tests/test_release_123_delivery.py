"""Offline negative proof for each bound adapter and reference delivery from the member Library."""
import json
import re
import shutil

import httpx
import pytest
from PIL import Image

from operator_ai import agent, ai_ledger, creative_jobs as jobs, credits, db, static_ad
from operator_ai.live import net
from scripts.higgsfield_smoke import BRIEF, registry, sample
from tests.test_higgsfield_worker_delivery import media_files as media_files, member_studio as member_studio


PRIVATE = re.compile(r"\b(?:higgsfield|kling|seedance|wan|veo|anthropic|openai|gpt|grok|xai|claude|"
                     r"highlevel|gohighlevel|ghl|haynes|sops?|lessons?|modules?|citations?|cited)\b"
                     r"|programme library|the course.s|https?://", re.I)


def safe(data):
    for k in ("stage", "status", "message", "error", "title", "spec", "file", "description"):
        assert not PRIVATE.search(str(data.get(k, ""))), k


def run(user, mid, order):
    assert order["status"] == "queued"
    jid = order["id"]
    event = agent._late_event(mid, {"t":"card", "kind":"creative", "job":order})
    assert event and agent.saved_creative(mid, jid, user["username"])
    jobs._set(jid, card_mid=mid, card_at=event["at"], awaiting_card=False)
    jobs.run(jid)
    jobs.run(jid)
    result = jobs.get(jid)
    safe(result)
    return result


@pytest.mark.parametrize("path", list(registry.ENTRIES))
def test_failed_member_delivery_releases_entire_hold(path, member_studio):
    user, mid = member_studio
    row = registry.ENTRIES[path]
    opts, _, quote = sample(row)
    calls = []
    def reply(req):
        calls.append(req.method)
        if req.method == "POST":
            assert req.url.path == path
            return httpx.Response(200, json={"request_id":"demo001","status":"queued"})
        assert req.url.path.endswith("/demo001/status")
        assert db.q("SELECT status FROM credit_holds") == [{"status":"held"}]
        return httpx.Response(200, json={"request_id":"demo001", "status":"nsfw",
                                         "message":"Higgsfield Kling rejected this request"})
    net.set_transport(httpx.MockTransport(reply))
    try:
        with ai_ledger.binding(tenant="demo-studio", member=user["username"]):
            before = credits.balance()["balance"]
            inputs = {k:v for k,v in opts.items() if k.endswith(("_url","_urls")) or k == "sound"}
            order = jobs.start(row["kind"], "9:16", BRIEF, user=user["username"], pro=True, defer=True,
                               seconds=quote["units"] if row["kind"] == "video" else None,
                               studio_inputs=inputs, studio_paths=[path], confirmed_credits=quote["credits"])
            result = run(user, mid, order)
            assert calls == ["POST", "GET"]
            assert result["status"] == "failed" and not result.get("url")
            assert db.q("SELECT status FROM credit_holds") == [{"status":"released"}]
            assert credits.balance()["balance"] == before
            assert not any(c["id"] == order["id"] for c in agent.library(user))
    finally:
        net.set_transport(None)


@pytest.mark.parametrize("case", ["1:1", "9:16", "4:5", "16:9", "video", "image", "presenter"])
def test_member_placements_and_saved_references(case, member_studio, media_files, monkeypatch, tmp_path):
    user, mid = member_studio
    monkeypatch.setenv("OPERATOR_PUBLIC_URL", "https://example.org")
    static = case in static_ad.SIZES
    calls = []
    if static:
        aspect = case
        sizes = {"1:1":(2048,2048), "4:5":(1536,2048), "9:16":(1152,2048), "16:9":(2048,1152)}
        file = tmp_path / "art.png"
        with Image.open(media_files(None)) as src:
            src.resize(sizes[aspect]).save(file)
    else:
        aspect = "9:16"
        file = media_files(5)
        if case != "presenter":
            old = media_files(5 if case == "video" else None)
            jobs.C.FILES.mkdir(exist_ok=True)
            shutil.copyfile(old, jobs.C.FILES / old.name)
            jobs._set("ad-111", id="ad-111", user=user["username"], tenant="demo-studio",
                      kind=case, status="done", file=old.name, aspect=aspect, source="ai")
    def reply(req):
        if req.method == "POST":
            assert req.url.path in registry.ENTRIES
            body = json.loads(req.content)
            if static:
                assert body["aspect_ratio"] == ("3:4" if case == "4:5" else case)
                assert body["resolution"] == "2k" and body["quality"] == "high"
            elif case == "presenter":
                assert body["sound"] == "on" and body["duration"] == 5
            else:
                assert "/creative-frame/" in str(body)
                ref = re.search(r"/creative-frame/([0-9a-f]+)", str(body))[1]
                assert jobs.continuation(ref) == jobs.C.FILES / old.name
                assert ("video_urls" in registry.ENTRIES[req.url.path]["required"]) == (case == "video")
            calls.append("submit")
            return httpx.Response(200, json={"request_id":"demo001", "status":"queued"})
        if req.url.host == "example.org":
            calls.append("download")
            return httpx.Response(200, content=file.read_bytes())
        assert req.url.path.endswith("/demo001/status")
        calls.append("poll")
        asset = {"url":"https://example.org/" + file.name}
        return httpx.Response(200, json={"request_id":"demo001","status":"completed",
                                         **({"images":[asset]} if static else {"video":asset})})
    net.set_transport(httpx.MockTransport(reply))
    try:
        with ai_ledger.binding(tenant="demo-studio", member=user["username"]):
            opts = dict(user=user["username"], chat_card=True)
            if static:
                copy = {"headline":"Which glaze suits your kiln?", "cta":"View samples", "sub":"Stoneware in daylight"}
                order = jobs.start("image", aspect, BRIEF, **opts, pro=True, copy=copy, ai=True)
            elif case == "presenter":
                monkeypatch.setattr(jobs, "presenter_consent", lambda *args: True)
                order = jobs.start_presenter("Compare three glaze samples in daylight.", **opts, seconds=5)
            else:
                opts.update(seconds=5, pro=True, reference_jobs=["ad-111"])
                quote = jobs.start("video", aspect, BRIEF, **opts)
                assert quote["status"] == "needs_confirmation" and not calls
                order = jobs.start("video", aspect, BRIEF, **opts, confirmed_credits=quote["credit_estimate"])
            result = run(user, mid, order)
            assert calls == ["submit","poll","download"]
            assert result["status"] == "done" and result["aspect"] == aspect
            assert agent.saved_creative(mid, order["id"], user["username"], result)
            item, = [c for c in agent.library(user) if c["id"] == order["id"]]
            assert item["message_id"] == mid and item["url"] == result["url"]
            safe(item)
            assert db.q("SELECT status FROM credit_holds") == [{"status":"committed"}]
            if static:
                assert result["copy"]["headline"] == copy["headline"]
                with Image.open(jobs.C.FILES / result["file"]) as image:
                    assert image.size == static_ad.SIZES[aspect]
    finally:
        net.set_transport(None)
