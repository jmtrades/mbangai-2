"""No network or live orders. Use the real tenant, compositor and API with an isolated data directory."""

import copy
import shutil
import subprocess

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from operator_ai import (
    agent,
    api_films,
    film_edit as edit,
    film_plan as plan,
    film_studio as studio,
)
from operator_ai import client_memory, member_context as mc, tenancy, workers
from tests.exec_fakes import OWNER, tenant

REQUEST = dict(
    brief="Close-up of a cedar shaving\nSlow pull back over a hand-carved bowl",
    aspect="9:16",
    duration=6,
    script=True,
)
MEDIA = pytest.mark.skipif(not edit.available(), reason="requires video tools")


@pytest.fixture
def project(monkeypatch, tmp_path):
    monkeypatch.setattr(studio, "root", lambda: tmp_path / "films")
    monkeypatch.setattr(studio.jobs.M, "configured", lambda: False)
    with tenancy.use(tenant(fund=True)), mc.for_saved_client(OWNER, None):
        workers.init()
        workers.put_profile(
            "boss",
            {"offer": "Woodturning classes", "avatar": "First-time makers"},
            "test",
            demo=True,
        )
        yield studio.create(OWNER, REQUEST)


def test_revisions_and_boundaries(project):
    other = dict(OWNER, username="other")
    with pytest.raises(LookupError):
        studio.get(other, project["id"])
    assert not studio.library(other)
    stale = copy.deepcopy(project)
    updated = studio.save(OWNER, project)
    assert updated["revision"] == 2
    with pytest.raises(studio.Conflict):
        studio.save(OWNER, stale)
    c, _ = client_memory.add(OWNER, "Arden", research=False)
    client_memory.set_fields(OWNER, c["id"], {"offer": "Pressed botanical prints"})
    with mc.for_saved_client(OWNER, c["id"]):
        assert not studio.library(OWNER)
        with pytest.raises(LookupError):
            studio.get(OWNER, project["id"])
        p = studio.create(OWNER, REQUEST)["plan"]
        assert "Pressed botanical prints" in p["world"] and "Woodturning" not in str(p)
    with tenancy.use(tenant()):
        assert not studio.library(OWNER)


@pytest.mark.parametrize("duration", [6, 7, 10, 11, 14, 15, 16, 23, 29, 30, 45, 56, 60])
def test_timings_and_distinct_prompts(project, duration, monkeypatch):
    monkeypatch.setattr(plan.llm, "budget_zero", lambda: True)
    p, mode = plan.draft(OWNER, dict(REQUEST, script=False, duration=duration))
    assert mode == "outline" and sum(s["seconds"] for s in p["shots"]) == duration
    assert len({s["prompt"] for s in p["shots"]}) == len(p["shots"])
    assert all(len(plan.prompt(p, s)) <= 900 for s in p["shots"])
    assert all(3 <= s["seconds"] <= 5 for s in p["shots"])


def test_guidance_and_content_checks(project, monkeypatch):
    monkeypatch.setattr(plan.llm, "budget_zero", lambda: False)
    monkeypatch.setattr(plan.llm, "available", lambda: True)
    monkeypatch.setattr(
        plan.member_method, "writer_notes", lambda task, brief: "video rules"
    )
    calls = []

    def writer(notes, system, data, **opts):
        calls.append((notes, data))
        return project["plan"], {}

    monkeypatch.setattr(plan.member_method, "writer_chat", writer)
    p, mode = plan.draft(OWNER, dict(REQUEST, script=False))
    assert mode == "guided" and calls[0][0] == "video rules"
    assert "Woodturning" in str(calls[0][1]["facts"])
    with pytest.raises(ValueError):
        plan.validate(dict(p, shots=[p["shots"][0]] * 2))
    with pytest.raises(ValueError):
        plan.validate(dict(p, narration="Guaranteed income"))
    with pytest.raises(ValueError):
        plan.validate(dict(p, cta="Buy and download"))
    with pytest.raises(ValueError):
        studio.revise(
            OWNER,
            project,
            {
                "plan": dict(
                    p, shots=[dict(p["shots"][0], upload="unknown"), p["shots"][1]]
                )
            },
        )


def test_agent_saves_only_plan(project, monkeypatch):
    monkeypatch.setattr(agent.Turn, "persist", lambda self: None)
    monkeypatch.setattr(
        studio.jobs, "start", lambda *args, **kw: pytest.fail("unexpected paid render")
    )
    turn = agent.Turn(None, None, OWNER)
    turn.user_text = "Make a full 25-second video ad for woodturning classes"
    result = agent.t_creative(turn, "s", dict(kind="video"), OWNER)
    assert result["status"] == "planned" and result["final"]
    card = next(e for e in turn.events if e.get("kind") == "film_plan")
    f = studio.get(OWNER, card["film"])
    assert len(f["plan"]["shots"]) == 5
    assert not plan.requested("Make a single shot video ad")
    assert not plan.requested("Make an AI presenter video ad")
    assert not plan.requested("Make a 5-second video ad")


def test_offline_does_not_order(project, monkeypatch):
    q = studio.quote(project)
    assert q["batch"] == 0 and q["missing"] == 2
    with pytest.raises(studio.Conflict):
        studio.render(OWNER, project, q)


def test_partial_checkpoint_resume_and_reuse(project, monkeypatch, tmp_path):
    calls = []
    jobs = {}
    monkeypatch.setattr(studio.creatives, "FILES", tmp_path)
    monkeypatch.setattr(studio.jobs, "get", jobs.get)
    monkeypatch.setattr(edit, "check", lambda *a, **kw: None)
    monkeypatch.setattr(edit, "assemble", lambda *a, **kw: None)

    def start(kind, aspect, prompt, **kw):
        assert kind == "video" and kw["pro"] and not kw["fallback"]
        calls.append(prompt)
        jid = str(len(calls))
        (tmp_path / jid).write_text(jid)
        jobs[jid] = dict(
            id=jid, status="failed" if jid == "2" else "done", source="pro", file=jid
        )
        return jobs[jid]

    monkeypatch.setattr(studio.jobs, "start", start)
    studio._worker(OWNER, None, project, 2)
    assert project["status"] == "paused" and studio.public(project)["ready"] == [0]
    assert studio.quote(project)["missing"] == 1
    studio._worker(OWNER, None, project, 1)
    assert project["status"] == "done" and len(calls) == 3 and calls[1] == calls[2]
    shots = project["plan"]["shots"]
    shots[0]["caption"] = "How is this made?"
    shots.reverse()
    assert studio.quote(project)["missing"] == 0
    shots[0]["prompt"] = "Track a different carving tool."
    assert studio.quote(project)["scenes"] == [0]


def test_changed_quote_and_limit(project, monkeypatch):
    monkeypatch.setattr(studio.jobs.M, "configured", lambda: True)
    monkeypatch.setattr(
        studio.media_approval, "usage", lambda tid: dict(on=True, left=1, global_left=3)
    )
    monkeypatch.setattr(studio.studio_video, "is_paid", lambda tid: True)
    monkeypatch.setattr(studio.studio_video, "balance", lambda tid: dict(total=2))
    q = studio.quote(project)
    assert q["batch"] == 1 and q["studio"] and q["missing"] == 2
    with pytest.raises(studio.Conflict):
        studio.render(OWNER, project, dict(q, credits=999))


def test_api_validation(project):
    app = FastAPI()
    app.include_router(api_films.router)
    app.dependency_overrides[api_films.member.dependency] = lambda: OWNER
    c = TestClient(app)
    url = "/api/mbang/agent/films/" + project["id"]
    assert c.post(url, json={"revision": 0}).status_code == 409
    assert c.post(url + "/attach/0?revision=1", content=b"x").status_code == 422
    assert (
        c.post(url + "/attach/0?revision=1&rights=true", content=b"x").status_code
        == 422
    )
    assert c.get(url + "/file/final").status_code == 404
    assert c.get(url + "/file/0?v=0").status_code == 204
    assert c.get(url + "/file/final?v=0").status_code == 204
    assert c.get(url + "/file/0?v=1").status_code == 404
    layer = c.get(url + "/file/titles-0?v=1")
    assert layer.headers["content-type"] == "image/png" and layer.content.startswith(
        b"\x89PNG"
    )
    assert c.get(url).json()["plan"]["aspect"] == "9:16"
    assert c.get(url + "?client=missing").status_code == 404


def media(*args):
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", *map(str, args)],
        check=True,
    )


@MEDIA
def test_real_composition_and_track(project, tmp_path):
    folder = studio.folder(project)
    folder.mkdir()
    p = project["plan"]
    p["aspect"] = "1:1"
    for i, color in enumerate(["blue", "green"]):
        path = folder / f"{i}.mp4"
        media(
            f"color=c={color}:s=360x640:d=3", "-c:v", "libx264", "-threads", "1", path
        )
        project = studio.attach(OWNER, project, str(i), path)
    with pytest.raises(edit.EditError):
        edit.check(path, 4)
    music = folder / "test.wav"
    media("sine=f=220:d=6", music)
    project = studio.attach(OWNER, project, "music", music)
    assert studio.quote(project)["missing"] == 0
    studio._worker(OWNER, None, project, 0)
    assert project["status"] == "done", project["message"]
    out = folder / "final.mp4"
    stream, duration = edit.inspect(out)
    assert duration == pytest.approx(6, abs=0.05)
    assert (stream["width"], stream["height"]) == (1080, 1080)
    assert edit.inspect(out, True)[0]["codec_name"] == "aac"
    shutil.copyfile(path, folder / "0.mp4")
    with pytest.raises(ValueError, match="identical"):
        studio.quote(project)


def test_cap_the_order_and_show_voice_estimate(project, monkeypatch):
    monkeypatch.setattr(studio.jobs.M, "configured", lambda: True)
    monkeypatch.setattr(
        studio.media_approval, "usage", lambda tid: dict(on=True, left=4, global_left=4)
    )
    monkeypatch.setattr(studio.studio_video, "is_paid", lambda tid: False)
    monkeypatch.setattr(
        studio.credits, "balance", lambda: dict(charged=True, available=500)
    )
    monkeypatch.setattr(studio.credits, "cost", lambda *args: 60)
    monkeypatch.setattr(studio.voice, "available", lambda: True)
    monkeypatch.setattr(studio.voice, "status", lambda: dict(tts_left=1200))
    from operator_ai import ai_ledger

    monkeypatch.setattr(ai_ledger, "estimate_units", lambda *args: 0.002)
    project["voice"] = True
    project["plan"]["narration"] = "How is this made?"
    q = studio.quote(project, one=True)
    assert q["batch"] == 1 and q["credits"] == 60 and q["voice_estimate"] == 0.002
    assert studio.quote(project)["credits"] == 120


def test_chat_price_and_script(project):
    from operator_ai import chat_quote

    assert (
        "storyboard" in chat_quote.quote("Make me a video ad for woodturning")["label"]
    )
    assert (
        "storyboard"
        not in chat_quote.quote("Write a 30-second video ad script")["label"]
    )
    assert "storyboard" not in chat_quote.quote("Create a 5-second video ad")["label"]


def test_titles_balance_and_preview(project):
    font = edit.ImageFont.truetype(edit.face("Editorial"), 68)
    lines = edit._lines("What does dusk smell like?", font, 788)
    assert len(lines[-1].split()) > 1
    for aspect in plan.SIZE:
        for style in ("Bold", "Clean", "Editorial"):
            p = dict(project["plan"], aspect=aspect, style=style)
            image = edit.slate(p, p["shots"][0], True)
            assert image.size == plan.SIZE[aspect] and image.getbbox()


@MEDIA
def test_one_scene_runs_actual_member_queue_and_gate(project, monkeypatch, tmp_path):
    """Substitute only vendor I/O and approval/entitlement inputs. Exercise the real worker and media gate."""
    import time

    sample = tmp_path / "fixture.mp4"
    media(
        "testsrc2=size=1080x1920:duration=5:rate=12",
        "-threads",
        2,
        "-preset",
        "ultrafast",
        "-c:v",
        "libx264",
        sample,
    )
    m = studio.jobs.M
    calls = []
    settled = []
    monkeypatch.setattr(m, "configured", lambda: True)
    monkeypatch.setattr(
        studio.media_approval, "usage", lambda tid: dict(on=True, left=5, global_left=5)
    )
    monkeypatch.setattr(
        studio.media_approval,
        "params",
        lambda purpose: dict(mode="std", duration=5, sound="off"),
    )
    monkeypatch.setattr(studio.studio_video, "is_paid", lambda tid: False)

    def submit(kind, params, prompt, **kw):
        calls.append((kind, params, prompt, kw, studio.jobs._tenant_id()))
        return dict(request_id="test-order")

    monkeypatch.setattr(m, "submit", submit)
    monkeypatch.setattr(
        m, "status", lambda rid: dict(status="completed", video=dict(url="offline.mp4"))
    )
    monkeypatch.setattr(m, "download", lambda url, dest: shutil.copyfile(sample, dest))
    monkeypatch.setattr(m, "finish_job", lambda sub, ok, why: settled.append(ok))
    q = studio.quote(project, one=True)
    assert q["batch"] == 1
    rev = project["revision"]
    studio.render(OWNER, project, q)
    with pytest.raises(studio.Conflict):
        studio.get(OWNER, project["id"], rev)
    for _ in range(350):
        current = studio.get(OWNER, project["id"])
        if current["status"] != "rendering":
            break
        time.sleep(0.1)
    assert current["status"] == "paused", current["message"]
    assert studio.public(current)["ready"] == [0], current["message"]
    assert len(calls) == 1 and settled == [True]
    kind, params, prompt, options, tid = calls[0]
    assert kind == "video" and tid == tenancy.current()["id"]
    assert params["duration"] == 5 and params["mode"] == "std"
    assert (
        "cedar shaving" in prompt
        and "Woodturning classes" in prompt
        and "No people" in prompt
    )
    assert options["credit"] == ("media_render", 1)
    assert studio.quote(current)["scenes"] == [1]
    # The test provider repeats the first clip for a different prompt.
    # Do not settle a second success or turn it into placeholder motion.
    studio._worker(OWNER, None, current, 1)
    assert settled == [True, False]
    assert current["status"] == "paused" and "repeated" in current["message"]
    assert studio.public(current)["ready"] == [0]


def test_outline_uses_confirmed_action_order_and_honours_the_brand(
    project, monkeypatch
):
    monkeypatch.setattr(plan.llm, "budget_zero", lambda: True)
    monkeypatch.setattr(
        plan,
        "facts_for",
        lambda u: dict(
            offer="Ceramics",
            mechanism="Wedge clay → Throw a bowl → Trim the foot",
            brand_style="Editorial #bf7311",
            funnel="Book a bench",
        ),
    )
    p, mode = plan.draft(
        OWNER, dict(REQUEST, brief="Show a ceramic workshop", script=False, duration=15)
    )
    assert mode == "outline"
    assert p["accent"] == "#bf7311" and p["style"] == "Editorial"
    assert p["cta"] == "Book a bench"
    assert all(
        step in s["prompt"]
        for step, s in zip(("Wedge clay", "Throw a bowl", "Trim the foot"), p["shots"])
    )
    next_p, _ = plan.draft(
        OWNER,
        dict(
            REQUEST,
            brief="Show a ceramic workshop",
            script=False,
            duration=15,
            avoid=p["shots"][0]["prompt"],
        ),
    )
    assert next_p["shots"][0]["prompt"] != p["shots"][0]["prompt"]


def test_remove_retires_only_detached_files(project, monkeypatch):
    monkeypatch.setattr(edit, "check", lambda *args: None)
    folder = studio.folder(project)
    folder.mkdir()
    clip = folder / "source.mp4"
    clip.write_bytes(b"clip")
    music = folder / "mix.mp3"
    music.write_bytes(b"music")
    f = studio.attach(OWNER, project, "0", clip)
    f = studio.attach(OWNER, f, "music", music)
    f = studio.attach(OWNER, f, "0", None)
    assert music.exists() and not clip.exists() and not f["uploads"]
    studio.attach(OWNER, f, "music", None)
    assert not music.exists()


def test_member_coach_cannot_start_a_paid_film(project, monkeypatch):
    monkeypatch.setattr(agent.Turn, "persist", lambda self: None)
    coach = dict(OWNER, role="coach")
    turn = agent.Turn(None, None, coach)
    turn.user_text = "Make me a video ad for woodturning classes"
    assert (
        agent.t_creative(turn, "s", dict(kind="video"), coach)["status"]
        == "not_allowed"
    )


def test_brand_faces_saved_and_reusable(project, monkeypatch):
    from operator_ai import film_direction as direction

    kit = {
        "fonts": {"heading": "Playfair Display", "body": "Inter Tight"},
        "colours": {"accent": "#235664"},
        "vibe": "editorial",
    }
    monkeypatch.setattr(direction.brand_kit, "active_design", lambda user, profile: kit)
    f = studio.create(OWNER, REQUEST)
    p = f["plan"]
    assert p["titles"]["head"] == "playfair" and p["titles"]["body"] == "intertight"
    assert p["accent"] == "#235664" and p["style"] == "Editorial"
    a = studio.key(p, p["shots"][0])
    p["titles"].update(
        head="syne", body="dmsans", entry="Cut", layout="Lower third", scale="Large"
    )
    f = studio.revise(OWNER, f, dict(plan=p))
    saved = studio.get(OWNER, f["id"])["plan"]
    assert saved["titles"] == p["titles"] and a == studio.key(saved, saved["shots"][0])
    with pytest.raises(ValueError):
        plan.validate(dict(p, titles=dict(p["titles"], head="../unknown")))
    with pytest.raises(ValueError):
        plan.validate(dict(p, titles=dict(p["titles"], entry="unknown")))


def test_all_fonts_and_title_compositions(project):
    from operator_ai import film_direction as direction
    from hashlib import sha256

    p = project["plan"]
    hashes = set()
    for family in direction.design.FONTS:
        font = direction.load_font(family, 72, 620, "Mixed type", edit.face("Bold"))
        hashes.add(sha256(bytes(font.getmask("Mixed type"))).digest())
    assert len(hashes) == len(direction.design.FONTS)
    for aspect in plan.SIZE:
        treatments = set()
        for layout in direction.LAYOUTS:
            settings = dict(p["titles"], layout=layout, scale="Large")
            image = edit.slate(
                dict(p, aspect=aspect, titles=settings), p["shots"][0], True
            )
            treatments.add(sha256(image.tobytes()).digest())
        assert len(treatments) == len(direction.LAYOUTS)


def test_same_brief_different_public_context_and_private_scope(project, monkeypatch):
    from operator_ai import film_direction as direction

    monkeypatch.setattr(direction.brand_kit, "active_design", lambda user, profile: {})
    cases = [
        ("Cedar perfume", "Luxurious editorial"),
        ("Trail running shoes", "Bold high energy"),
        ("Interior design", "Minimal"),
    ]
    ideas = [
        direction.identity(
            OWNER, dict(offer=offer, brand_style=style), "Reveal the hero"
        )
        for offer, style in cases
    ]
    assert [i["category"] for i in ideas] == ["detail", "rhythm", "space"]
    assert len({i["direction"] for i in ideas}) == 3
    assert ideas[0]["titles"]["head"] != ideas[1]["titles"]["head"]
    assert (
        len(
            {
                direction.identity(dict(OWNER, username=f"creator{n}"), {}, "Reveal")[
                    "titles"
                ]["head"]
                for n in range(30)
            }
        )
        > 1
    )


@MEDIA
def test_frozen_and_repeated_generations(tmp_path):
    still = tmp_path / "static.mp4"
    motion = tmp_path / "moving.mp4"
    media(
        "testsrc=size=480x480:rate=1:duration=1",
        "-vf",
        "tpad=stop_mode=clone:stop_duration=3,fps=12",
        "-c:v",
        "libx264",
        "-threads",
        1,
        still,
    )
    media(
        "testsrc2=size=480x480:rate=12:duration=4",
        "-c:v",
        "libx264",
        "-threads",
        1,
        motion,
    )
    with pytest.raises(edit.EditError, match="frozen"):
        edit.inspect_generated(still, 3)
    fingerprint = edit.inspect_generated(motion, 3)
    with pytest.raises(edit.EditError, match="repeated"):
        edit.inspect_generated(motion, 4, [fingerprint])


def test_typography_stays_with_its_client(project):
    chosen = []
    for i in range(5):
        c, _ = client_memory.add(OWNER, f"Wood studio {i}", research=False)
        with mc.for_saved_client(OWNER, c["id"]):
            f = studio.create(OWNER, REQUEST)
            head = f["plan"]["titles"]["head"]
            chosen.append(head)
            second = studio.create(OWNER, REQUEST)
            assert head == second["plan"]["titles"]["head"]
            assert f["plan"]["titles"]["entry"] != second["plan"]["titles"]["entry"]
    assert len(set(chosen)) == len(chosen)


@MEDIA
@pytest.mark.parametrize("position", ["top", "bottom"])
def test_non_overlapping_selections_from_longer_clip_and_frame_position(
    project, monkeypatch, position
):
    folder = studio.folder(project)
    folder.mkdir()
    clip = folder / "combined.mp4"
    media(
        "color=c=blue:s=720x360:d=6,drawbox=x=360:y=0:w=360:h=360:color=red:t=fill",
        "-c:v",
        "libx264",
        "-threads",
        1,
        clip,
    )
    f = studio.attach(OWNER, project, "0", clip)
    p = f["plan"]
    p["aspect"] = "1:1"
    for i, shot in enumerate(p["shots"]):
        shot.update(
            upload=clip.name, start=i * 3, focus=("left", "right")[i], caption="", position=position
        )
    f = studio.revise(OWNER, f, dict(plan=p))
    assert studio.quote(f)["upscale"] == [1, 2]
    p["shots"][1]["start"] = 4
    with pytest.raises(edit.EditError):
        studio.revise(OWNER, f, dict(plan=p))
    monkeypatch.setitem(edit.SIZE, "1:1", (360, 360))
    studio._worker(OWNER, None, f, 0)
    assert f["status"] == "done", f["message"]

    def pixel(t, y):
        return tuple(
            subprocess.check_output(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-ss",
                    str(t),
                    "-i",
                    str(folder / "final.mp4"),
                    "-vf",
                    f"crop=2:2:180:{y},scale=1:1,format=rgb24",
                    "-frames:v",
                    "1",
                    "-f",
                    "rawvideo",
                    "-",
                ]
            )
        )

    # The final call to action remains even with empty captions. Its gradient
    # can cover the centre of a 360px frame, depending on the selected font.
    clear, shaded = (340, 20) if position == "top" else (20, 340)
    left, right = pixel(1, clear), pixel(4, clear)
    assert left[2] > 200 and left[0] < 40
    assert right[0] > 200 and right[2] < 40
    assert pixel(4, shaded)[0] < right[0] - 80


def test_replacing_film_during_playback_keeps_original_range(tmp_path):
    path = tmp_path / "active.mp4"
    path.write_bytes(b"original")
    app = FastAPI()
    stream = path.open("rb")

    @app.get("/movie")
    def movie():
        response = api_films.FilmResponse(stream)
        path.unlink()
        path.write_bytes(b"replacement")
        return response

    result = TestClient(app).get("/movie", headers={"Range": "bytes=1-4"})
    assert result.status_code == 206 and result.content == b"rigi"
    assert result.headers["content-range"] == "bytes 1-4/8"
    assert stream.closed


def test_unbranded_studios_vary_without_losing_a_saved_face(project, monkeypatch):
    from operator_ai import film_direction as direction

    monkeypatch.setattr(direction.brand_kit, "active_design", lambda user, profile: {})
    specs = [
        direction.identity(dict(OWNER, username=f"s{i}"), {}, "A bike repair")
        for i in range(200)
    ]
    assert len({v["titles"]["head"] for v in specs}) >= 15
    assert len({v["titles"]["body"] for v in specs}) >= 7
    assert len({v["direction"] for v in specs}) >= 6
    clean = direction.identity(
        OWNER, {"brand_style": "Clean sans-serif"}, "A bike repair"
    )
    assert clean["style"] == "Clean"
    again = direction.identity(OWNER, {}, "Another brief", saved=specs[0]["titles"])
    assert again["titles"]["head"] == specs[0]["titles"]["head"]
    assert again["titles"]["body"] == specs[0]["titles"]["body"]


@MEDIA
def test_uploaded_sound_respects_trim_silence_and_level(project, monkeypatch):
    import array
    import statistics

    folder = studio.folder(project)
    folder.mkdir()
    clip = folder / "spoken.mp4"
    media("color=blue:s=360x360:d=9", "-f", "lavfi", "-i",
          "sine=f=550:d=9", "-af", "volume=enable='lt(t,3)':volume=0",
          "-c:v", "libx264", "-threads", 1, "-c:a", "aac", clip)
    f = studio.attach(OWNER, project, "0", clip)
    plan = f["plan"]
    plan["aspect"] = "1:1"
    plan["shots"].append(dict(plan["shots"][1], prompt="Box on a wooden shelf"))
    for shot, start, sound in zip(plan["shots"], [3, 0, 6], ["original", "mute", "background"]):
        shot.update(upload=clip.name, start=start, sound=sound, caption="")
    f = studio.revise(OWNER, f, dict(plan=plan))
    monkeypatch.setitem(edit.SIZE, "1:1", (360, 360))
    assert studio.quote(f)["missing"] == 0
    studio._worker(OWNER, None, f, 0)
    assert f["status"] == "done", f["message"]
    pcm = array.array("h", subprocess.check_output([
        "ffmpeg", "-v", "error", "-i", str(folder / "final.mp4"),
        "-ac", "1", "-ar", "8000", "-f", "s16le", "-",
    ]))
    assert abs(len(pcm) - 72000) < 400
    a, b, c = [statistics.mean(map(abs, pcm[t*8000:(t+1)*8000])) for t in (1, 4, 7)]
    assert a > 400 and b < 5 and .12 < c / a < .23


@MEDIA
def test_choose_clip_sound_before_spending_and_reset_when_replaced(project):
    folder = studio.folder(project)
    folder.mkdir()
    clip = folder / "silent.mp4"
    media("color=blue:s=360x360:d=3", "-c:v", "libx264", "-threads", 1, clip)
    f = studio.attach(OWNER, project, "0", clip)
    p = copy.deepcopy(f["plan"])
    p["shots"][0]["sound"] = "original"
    with pytest.raises(edit.EditError, match="Scene 1 has no usable audio"):
        studio.revise(OWNER, f, dict(plan=p))
    f["plan"] = p
    updated = studio.attach(OWNER, f, "0", clip)
    assert "sound" not in updated["plan"]["shots"][0]


@pytest.mark.parametrize("duration,expected", [(6, [0, 3]), (12, [0, 1, 2, 3])])
def test_short_spot_keeps_payoff_and_longer_cut_teaches_each_action(project, monkeypatch, duration, expected):
    steps = ["Cut the board", "Join the frame", "Sand the corners", "Show the completed frame"]
    monkeypatch.setattr(plan.llm, "budget_zero", lambda: True)
    monkeypatch.setattr(plan, "facts_for", lambda u: dict(offer="Frame making", mechanism=";".join(steps)))
    film, mode = plan.draft(OWNER, dict(REQUEST, script=False, duration=duration))
    assert mode == "outline" and len(film["shots"]) == len(expected)
    assert sum(s["seconds"] for s in film["shots"]) == duration
    for i, shot in zip(expected, film["shots"]):
        assert steps[i] in shot["prompt"]
    assert "starting conditions" in film["shots"][0]["prompt"]
