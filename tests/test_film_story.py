"""Character films use checked shot orders, private stock audio and public reference timings."""

import json
import subprocess
import array

import pytest

from operator_ai import (
    agent,
    film_story as story,
    film_studio as studio,
    film_plan as plan,
    film_edit as edit,
    creative_jobs as jobs,
    link_reader,
    voice,
    ai_ledger,
)
from tests.test_film_studio import project, MEDIA, OWNER, media  # noqa: F401

URL = "https://vm.tiktok.com/StoryDemo/"
SAMPLE = "Make a video like this " + URL


def public_tiktok(monkeypatch):
    def fetch(url, **kwargs):
        assert kwargs["timeout"] <= 5
        if "tiktokcdn" in url:
            return link_reader.Resp(
                200,
                url,
                "WEBVTT\n"
                + "\n".join(
                    f"00:00:{n:02}.123 --> 00:00:{n+1:02}.010\nsource text"
                    for n in range(0, 27, 3)
                ),
            )
        item = dict(
            desc="Source identifying words #aianimation",
            video=dict(
                duration=34,
                width=720,
                height=1280,
                subtitleInfos=[{"Url": "https://video.tiktokcdn-eu.com/track"}],
            ),
        )
        raw = json.dumps(
            {
                "__DEFAULT_SCOPE__": {
                    "webapp.video-detail": {"itemInfo": {"itemStruct": item}}
                }
            }
        )
        return link_reader.Resp(
            200,
            "https://www.tiktok.com/@user/video/12345",
            '<script id="__UNIVERSAL_DATA_FOR_REHYDRATION__">' + raw + "</script>",
        )

    monkeypatch.setattr(link_reader, "HTTP", lambda method, url, **kw: fetch(url, **kw))


@pytest.mark.parametrize(
    "text",
    [
        SAMPLE,
        "Make me one like this " + URL,
        "Make a TikTok like this " + URL,
        "Make me a 34 second 3D animated reel",
        "Create an animated story ad about my offer",
    ],
)
def test_create_routes_to_film(text):
    p, _ = agent.plan(text, 0, OWNER)
    assert p["calls"][0]["tool"] == "creative" and p["calls"][0]["kind"] == "video"
    assert plan.requested(text)


@pytest.mark.parametrize(
    "text",
    [
        "Summarize this video " + URL,
        "Write a 30-second video ad script",
        "Create and publish a TikTok " + URL,
        "Create a single shot video ad",
        "Make a 5s video ad",
        "Make an AI presenter video ad",
        "How do I make a 3D animated short?",
        "Schedule my animated TikTok",
        "Create a campaign for TikTok",
        "Review the animation in this video " + URL,
    ],
)
def test_preserve_other_actions(text):
    assert not story.intent(text)


def test_chat_saves_animated_film_only(project, monkeypatch):
    public_tiktok(monkeypatch)
    monkeypatch.setattr(plan.llm, "budget_zero", lambda: True)
    monkeypatch.setattr(agent.Turn, "persist", lambda self: None)
    monkeypatch.setattr(
        jobs, "start", lambda *a, **k: pytest.fail("paid shot during planning")
    )
    turn = agent.Turn(None, None, OWNER)
    turn.user_text = SAMPLE
    result = agent.t_creative(turn, "s", dict(kind="video"), OWNER)
    assert result["status"] == "planned", result
    card = next(e for e in turn.events if e.get("kind") == "film_plan")
    f = studio.get(OWNER, card["film"])
    assert f["reference"]["seconds"] == 34 and len(f["reference"]["cues"]) == 9
    p = f["plan"]
    assert sum(s["seconds"] for s in p["shots"]) == 34 and len(p["shots"]) == 9
    assert len(p["cast"]) == 2 and {s["speaker"] for s in p["shots"]} >= {"A", "B"}
    assert not f["dialogue"] and not f["jobs"]
    assert "source text" not in json.dumps(
        f
    ) and "Source identifying" not in json.dumps(f)
    assert URL not in json.dumps(f)
    prompt = plan.prompt(p, p["shots"][0])
    assert all(c["look"] in prompt for c in p["cast"])
    assert "No people" not in jobs._provider_prompt(
        dict(brief=prompt, film_take={"animation": True}, kind="video")
    )
    assert "No people" in jobs._provider_prompt(dict(brief=prompt, kind="video"))


def test_timing_and_style_overrides(monkeypatch):
    public_tiktok(monkeypatch)
    body = story.prepare(
        dict(brief=SAMPLE, treatment="cinematic", duration=20, aspect="16:9")
    )
    assert (body["duration"], body["treatment"], body["aspect"]) == (
        20,
        "cinematic",
        "16:9",
    )
    monkeypatch.setattr(
        link_reader, "get", lambda u, **kw: link_reader.Resp(403, u, "")
    )
    body = story.prepare(
        dict(brief=SAMPLE, duration=15, aspect="9:16", match_timing=True)
    )
    assert body["reference"] == {"status": "unavailable"} and body["duration"] == 15


def animation(monkeypatch, n=12):
    monkeypatch.setattr(plan.llm, "budget_zero", lambda: True)
    return studio.create(
        OWNER,
        dict(
            brief="Two designers try a hand-thrown cup",
            duration=n,
            treatment="animation",
            aspect="9:16",
        ),
    )


def test_different_voices_are_validated_and_saved(project, monkeypatch):
    f = animation(monkeypatch)
    p = f["plan"]
    first = p["shots"][0]
    before = studio.key(p, first)
    p["cast"][0]["voice"] = "sal"
    first["line"] = "Keep the groove?"
    p["shots"][1]["speaker"] = "B"
    updated = studio.revise(OWNER, f, dict(plan=p, dialogue=True))
    assert studio.key(updated["plan"], first) == before
    assert studio.public(updated)["dialogue"]
    p["cast"][1]["voice"] = "sal"
    with pytest.raises(ValueError, match="distinct"):
        plan.validate(p)
    p["cast"][1]["voice"] = "rex"
    first["speaker"] = "invalid"
    with pytest.raises(ValueError, match="speaker"):
        plan.validate(p)
    with pytest.raises(voice.VoiceError, match="stock"):
        voice.tts("example", stock_voice="unknown")


@MEDIA
def test_explicit_single_scene_quote_bills_only_approved_lines(project, monkeypatch):
    f = animation(monkeypatch)
    f = studio.revise(OWNER, f, dict(plan=f["plan"], dialogue=True))
    monkeypatch.setattr(
        studio,
        "estimate",
        lambda n: dict(missing=n, batch=n, credits=n * 60, per_scene=60),
    )
    monkeypatch.setattr(voice, "available", lambda: True)
    monkeypatch.setattr(voice, "status", lambda: dict(tts_left=1500))
    monkeypatch.setattr(ai_ledger, "estimate_units", lambda *a: 0.001)
    q = studio.quote(f, True)
    assert (
        q["spoken_scenes"] == [0] and q["voice_estimate"] == 0.001 and q["batch"] == 1
    )
    assert q["narration"] == len(f["plan"]["shots"][0]["line"])
    assert studio.quote(f)["narration"] > q["narration"]
    with pytest.raises(studio.Conflict):
        studio.render(OWNER, f, dict(q, voice_estimate=0))


@MEDIA
def test_dialogue_audio_clip_timing_and_reuse(project, monkeypatch, tmp_path):
    f = animation(monkeypatch, 12)
    p = f["plan"]
    p["shots"][1].update(speaker="", line="")
    f = studio.revise(OWNER, f, dict(plan=p, dialogue=True))
    studio.folder(f).mkdir(exist_ok=True)
    calls = []

    def speak(text, stock_voice):
        calls.append(stock_voice)
        return subprocess.check_output(
            [
                "ffmpeg",
                "-loglevel",
                "error",
                "-f",
                "lavfi",
                "-i",
                f"sine=f={len(calls)*440}:d=1",
                "-f",
                "mp3",
                "pipe:1",
            ]
        ), "audio/mpeg"

    monkeypatch.setattr(voice, "tts", speak)
    studio._speak(f, range(3))
    studio._speak(f, range(3))
    assert calls == ["ara", "rex"]
    out = tmp_path / "sound.m4a"
    edit.dialogue_mix(
        p["shots"],
        {i: d[0] for i, d in studio._dialogue_lines(f, range(3)).items()},
        out,
    )
    assert abs(edit.inspect(out, True)[1] - 12) < 0.06
    clip = studio.folder(f) / "test.mp4"
    media("testsrc2=s=360x640:d=12:r=24", "-c:v", "libx264", "-threads", 1, clip)
    f = studio.attach(OWNER, f, "0", clip)
    for i, shot in enumerate(f["plan"]["shots"]):
        shot.update(upload=clip.name, start=i * 4)
    f = studio.revise(OWNER, f, dict(plan=f["plan"], dialogue=True))
    monkeypatch.setitem(edit.SIZE, "9:16", (360, 640))
    q = studio.quote(f)
    assert q["batch"] == q["narration"] == 0
    from types import SimpleNamespace

    monkeypatch.setattr(
        studio,
        "threading",
        SimpleNamespace(
            Thread=lambda target, args, **kw: SimpleNamespace(
                start=lambda: target(*args)
            )
        ),
    )
    studio.render(OWNER, f, q)
    f = studio.get(OWNER, f["id"])
    assert f["status"] == "done", f["message"]
    assert calls == ["ara", "rex"]
    final = studio.folder(f) / "final.mp4"
    assert edit.inspect(final)[1] == pytest.approx(12, abs=0.06)
    assert edit.inspect(final, True)[0]["codec_name"] == "aac"
    data = array.array(
        "h",
        subprocess.check_output(
            [
                "ffmpeg",
                "-v",
                "error",
                "-i",
                str(final),
                "-ac",
                "1",
                "-ar",
                "8000",
                "-f",
                "s16le",
                "pipe:1",
            ]
        ),
    )

    def peak(t):
        return max(abs(v) for v in data[t * 8000 : t * 8000 + 5000])

    assert peak(0) > 500 and peak(4) < 20 and peak(8) > 500
    with pytest.raises(edit.EditError, match="Shorten"):
        edit.check_line_time(out, 3, 1)


def test_three_character_cuts_and_fallback(project, monkeypatch):
    public_tiktok(monkeypatch)
    monkeypatch.setattr(plan.llm, "budget_zero", lambda: True)
    body = dict(
        brief="Create a 3D animated video with three characters launching a fragrance "
        + URL,
        duration=15,
        aspect="9:16",
        match_timing=True,
    )
    f = studio.create(OWNER, body)
    p = f["plan"]
    assert len(p["cast"]) == 3
    assert {s["speaker"] for s in p["shots"]} >= set("ABC")
    assert "blotter" in p["shots"][0]["prompt"]
    assert len(set(s["seconds"] for s in p["shots"])) > 1
    assert sum(s["seconds"] for s in p["shots"]) == 34
    f = studio.revise(OWNER, f, dict(plan=p, dialogue=True))
    assert studio._dialogue_lines(f, [1])[1][1] == "leo"
    assert "C:" in plan.prompt(p, p["shots"][1])
    f2 = studio.create(
        OWNER, dict(body, brief="Create an animated story about a software launch")
    )
    assert "timer" in f2["plan"]["shots"][0]["prompt"]
    p["cast"].pop()
    with pytest.raises(ValueError, match="speaker"):
        plan.validate(p)


def test_writer_uses_client_facts_and_original_lines(project, monkeypatch):
    import random

    monkeypatch.setattr(plan.llm, "budget_zero", lambda: False)
    monkeypatch.setattr(plan.llm, "available", lambda: True)
    monkeypatch.setattr(
        plan.ad_direction,
        "plan",
        lambda user: dict(references=[dict(pattern="show the first step")]),
    )
    monkeypatch.setattr(plan.member_method, "writer_notes", lambda kind, text: "guide")
    monkeypatch.setattr(
        plan,
        "facts_for",
        lambda user: dict(offer="Cedar classes", mechanism="Split -> shape"),
    )

    def write(notes, system, body, **kwargs):
        assert notes == "guide" and system == story.SYSTEM and body["cast_size"] == 3
        assert body["facts"]["offer"] == "Cedar classes" and body[
            "reference_structures"
        ] == ["show the first step"]
        data = story.outline(
            body["brief"], body["facts"], body["seconds"], random.Random(27)
        )
        data["shots"][0].update(
            line="Follow the grain.",
            caption="",
            prompt="A turns a cedar shaving towards the camera.",
        )
        return data, {}

    monkeypatch.setattr(plan.member_method, "writer_chat", write)
    f = studio.create(
        OWNER,
        dict(
            brief="A claymation film with three characters carving a bowl",
            duration=12,
            aspect="9:16",
        ),
    )
    assert f["mode"] == "guided"
    assert f["plan"]["shots"][0]["caption"] == "Follow the grain."


def test_approval_excludes_changed_scene_set(project, monkeypatch):
    f = animation(monkeypatch)
    monkeypatch.setattr(studio, "estimate", lambda n: dict(batch=n, missing=n))
    monkeypatch.setattr(edit, "available", lambda: True)
    q = studio.quote(f)
    q["scenes"] = list(reversed(q["scenes"]))
    monkeypatch.setattr(
        jobs, "start", lambda *a, **kw: pytest.fail("a changed order may not render")
    )
    studio._worker(OWNER, None, f, q["batch"], q)
    assert f["status"] == "paused" and "changed" in f["message"]


def test_speech_timing_in_bounds():
    ref = dict(
        seconds=34, cues=[0.66, 2.061, 3.062, 4.502, 6.102, 7.502, 11.22, 15.74, 24.74]
    )
    for duration in range(6, 61):
        n = max(3, (duration + 4) // 5, min(9, duration // 3))
        lengths = story.beats(duration, n, ref)
        assert (
            sum(lengths) == duration
            and len(lengths) == n
            and min(lengths) >= 2
            and max(lengths) <= 5
        )


def test_only_current_saved_lines_are_streamed(project, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from operator_ai import api_films

    f = animation(monkeypatch)
    f = studio.revise(OWNER, f, dict(plan=f["plan"], dialogue=True))
    studio.folder(f).mkdir(exist_ok=True)
    path = studio._dialogue_lines(f, [0])[0][0]
    path.write_bytes(b"saved line")
    assert studio.public(f)["spoken"] == [0]
    app = FastAPI()
    app.include_router(api_films.router)
    app.dependency_overrides[api_films.member.dependency] = lambda: OWNER
    c = TestClient(app)
    url = "/api/mbang/agent/films/" + f["id"] + "/file/"
    res = c.get(url + "line-0", headers={"Range": "bytes=0-4"})
    assert res.status_code == 206 and res.content == b"saved"
    assert (
        res.headers["content-type"] == "audio/mpeg"
        and "no-store" in res.headers["cache-control"]
    )
    assert c.get(url + "line-0?client=missing").status_code == 404
    assert c.get(url + "line-0?v=1").status_code == 204
    for slot in ("line-1", "line-99", "titles-99"):
        assert c.get(url + slot).status_code == 404
    f["plan"]["shots"][0]["line"] = "A new line."
    studio.revise(OWNER, f, dict(plan=f["plan"], dialogue=True))
    assert c.get(url + "line-0").status_code == 404
