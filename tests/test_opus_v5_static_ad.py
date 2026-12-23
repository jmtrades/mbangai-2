"""Opus master fix v5, P0-9: an earlier task never bleeds into a new build, a still-image request has no video cards, 720p clips are lifted to the locked size. Offline."""
import json
import shutil
import subprocess
import time

import pytest
from operator_ai import agent, build_context as B, creative_gate, creative_requests as R, creatives, db, full_build, llm, mbang
from tests.test_chat_media_edits import chat, post  # noqa: F401

ROAS = "My Meta campaigns: A has 0.8 ROAS on $2,000, B has 3.1 ROAS. Kill the losing campaign today and tell me what to scale?"
STATIC = "Make a clean static Meta ad image for my B2B growth consulting offer"


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setattr(llm, "available", lambda *a, **k: False); monkeypatch.setattr(llm, "_proxied", lambda *a, **k: False)


def _build(monkeypatch, user_text, said, **call):
    seen = {}
    def fake(req, *a, _started=None, **k):
        seen["req"], seen["stills"] = req, R.STILLS.get(); raise RuntimeError("stop here")
    monkeypatch.setattr(mbang, "run_chat", fake); monkeypatch.setattr(agent, "_needs_fact", lambda *a, **k: None)
    monkeypatch.setattr(agent, "_hist", lambda tid, n=8: [{"role": "user", "text": x} for x in said] + [{"role": "user", "text": user_text}])
    class T:
        tid = 1; t0 = time.time(); mid = 1; deliverables = []
        def step(self, *a, **k): pass
        def emit(self, *a, **k): pass
        def say(self, *a, **k): pass
    T.user_text = user_text
    with pytest.raises(RuntimeError): agent.t_build(T(), "s1", {"skill": "ads", "request": user_text, **call}, {"username": "client", "role": "client"})
    assert R.STILLS.get() is None
    return seen


def test_a_new_ad_request_does_not_carry_the_roas_question(chat, monkeypatch):
    seen = _build(monkeypatch, STATIC, [ROAS])
    assert "losing campaign" not in seen["req"] and "Earlier in this chat" not in seen["req"] and seen["stills"]["count"] == 1


def test_a_follow_up_still_reads_the_chat(chat, monkeypatch):
    first = "Write a Facebook ad for my 12 week back pain programme for runners"
    assert first in _build(monkeypatch, "make it shorter", [first])["req"]
    assert first in _build(monkeypatch, "Runners over 40", [first], answered=True)["req"]


def test_a_stated_fact_about_the_offer_still_outranks_the_profile(chat, monkeypatch):
    req = _build(monkeypatch, STATIC, [ROAS, "My offer is now called Growth Lab. Which campaign should I pause?"])["req"]
    assert "My offer is now called Growth Lab." in req and "pause" not in req and "losing campaign" not in req


@pytest.mark.parametrize("text,back", [("make it shorter", True), ("Do the same for dentists in Leeds and Bradford please", True), ("Write an email sequence for them about pricing", True),
                                       (STATIC, False), ("Build a landing page that sells my yoga course to new mums", False), ("Write this month's newsletter for my gym members", False)])
def test_refers_back(text, back): assert B.refers_back(text) is back


# ---------------------------------------------------------------- package cards
def _assemble(tmp_path, monkeypatch, spec):
    monkeypatch.setattr(full_build, "FILES", tmp_path)
    ang = lambda i: {"ads": [{"name": f"Ad {i}{j}", "hook": f"Hook {i}{j}", "headline": "Clear plan", "primary_text": "Text", "aspect": "4:5"} for j in range(4)],
                     "video": {"title": "V", "caption": "c", "shots": [{"shot": "desk", "vo": "hello"}]}}
    meta = {"failed_parts": [], "key": "k1"}
    tok = R.STILLS.set(spec)
    try: d = full_build._a_assemble({"title": "Ads", "angles": [{"name": f"A{i}"} for i in range(3)]}, {f"angle{i}": ang(i) for i in range(3)}, meta)
    finally: R.STILLS.reset(tok)
    return d, meta, json.loads((tmp_path / "k1" / "ads.json").read_text())


@pytest.mark.parametrize("text,n", [(STATIC, 1), ("Make 2 static ads for my offer", 2)])
def test_a_still_request_has_no_video_cards(tmp_path, monkeypatch, text, n):
    d, meta, items = _assemble(tmp_path, monkeypatch, R.static_spec(text))
    assert len(items) == n and not [x for x in items if x.get("kind") == "video"] and meta["static_only"] == n
    assert len({x["angle"] for x in items}) == n and "video" not in json.dumps(d["sections"]).lower() and "video" not in d["summary"].lower()


def test_an_ordinary_ad_package_keeps_its_videos(tmp_path, monkeypatch):
    _, meta, items = _assemble(tmp_path, monkeypatch, None)
    assert len([x for x in items if x.get("kind") == "video"]) == 3 and len(items) == 15 and "static_only" not in meta


def test_the_api_hides_video_cards_of_an_older_still_piece(chat, monkeypatch):
    pkg = [{"angle": "A", "aspect": "4:5"}, {"angle": "A", "aspect": "9:16", "kind": "video"}]
    monkeypatch.setattr(full_build, "ad_package", lambda key: list(pkg))
    ids = [mbang.save(chat.get("/api/me").json().get("username") or "owner", "ads", "Ads", t, "# Ads\n\ncopy", [], {"key": "k"}, None, False) for t in (STATIC, "Build my ad package")]
    got = [chat.get(f"/api/mbang/deliverables/{i}/ads").json()["items"] for i in ids]
    assert [len(x) for x in got] == [1, 2]


# ---------------------------------------------------------------- the locked minimum
@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg is not installed here")
def test_a_720p_clip_is_lifted_once_and_passes(tmp_path):
    made = []
    def gen(params):
        p = tmp_path / f"c{len(made)}.mp4"; made.append(p)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=720x1280:rate=24:duration=5", "-pix_fmt", "yuv420p", str(p)], check=True)
        return p, "completed", "j1"
    assert not creative_gate.check(gen({})[0], "video", "9:16", "completed")["ok"]   # the locked minimum itself is unchanged
    made.clear(); out = creative_gate.run_with_retries(gen, "video", "9:16")
    assert out["ok"] and len(made) == 1 and (out["attempts"][0]["stats"]["width"], out["attempts"][0]["stats"]["height"]) == (1080, 1920)
    assert creatives.HIGGSFIELD_QUALITY["video"]["min_short_side"] == 1080


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg is not installed here")
def test_a_tiny_clip_is_still_refused(tmp_path):
    p = tmp_path / "s.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=360x640:rate=24:duration=5", "-pix_fmt", "yuv420p", str(p)], check=True)
    creative_gate.lift_video(p, 1080)
    assert not creative_gate.check(p, "video", "9:16", "completed")["ok"]
