"""Fictional voice and image fixtures. Real file upload, decoder and chat persistence."""

import io
import json
import subprocess
from types import SimpleNamespace

import pytest
from PIL import Image
from operator_ai import (
    agent_video,
    attachment_review as review,
    llm,
    uploads,
    video_ads,
)
from tests.test_chat_media_edits import A, chat, post, photo  # noqa: F401


@pytest.fixture
def clip(tmp_path):
    path = tmp_path / "demo.mov"
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-nostdin",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=c=blue:s=352x256:r=20:d=2",
            "-c:v",
            "libx264",
            "-threads",
            "1",
            str(path),
        ],
        check=True,
    )
    return path.read_bytes()


def put(c, clip, name="phone.mov"):
    resp = c.post(
        A + "/uploads?name=" + name + "&review=true",
        content=clip,
        headers={"Content-Type": "video/quicktime"},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


@pytest.mark.parametrize(
    "text",
    [
        "What do you see in this clip?",
        "Review the ad hook.",
        "Critique my edits",
        "Is this ad clear?",
        "What would you cut from this video?",
        "What does this video say?",
        "How would you change the captions?",
        "Rate these reels",
    ],
)
def test_questions_never_create_an_edit(text):
    assert review.review_intent(text)
    assert not agent_video.wants_cut(
        SimpleNamespace(atts=[dict(ext="mov", video=True)], raw_text=text)
    )


@pytest.mark.parametrize(
    "text",
    [
        "Cut this into ads",
        "make 3 reels with captions from this",
        "Create a 30 second clip",
        "Turn this into a video ad",
        "Edit the ad and explain what you changed",
    ],
)
def test_requested_cut_still_runs(text):
    assert not review.review_intent(text)
    assert agent_video.wants_cut(
        SimpleNamespace(atts=[dict(ext="mov", video=True)], raw_text=text)
    )


def test_phone_blob_short_silent_movie_is_not_a_call_and_visual_review_uses_actual_frames(
    chat, clip, monkeypatch
):
    f = put(chat, clip, "blob")
    assert f["ext"] == "mov" and f["video"] and f["secs"] == 2 and not f["has_audio"]
    assert chat.get(A + "/uploads/" + f["id"]).content == clip
    seen = []

    def vision(system, prompt, images, **kwargs):
        seen.append(json.loads(prompt))
        assert len(images) == len(seen[-1]["material"]["sample_times_seconds"])
        for b, m in images:
            im = Image.open(io.BytesIO(b))
            assert im.width <= 768 and im.height <= 768
            assert m == "image/jpeg" and im.getpixel((50, 50))[2] > 220
        return "A blue background fills the frame."

    monkeypatch.setattr(llm, "real_available", lambda: True)
    monkeypatch.setattr(llm, "vision", vision)
    tid, m = post(chat, "", [f["id"]])
    assert seen and seen[0]["question"] == "Review this video.", m["text"]
    assert len(seen[0]["material"]["sample_times_seconds"]) == 3
    assert (
        "blue background" in m["text"]
        and "no audio track" in m["text"]
        and "stills" in m["text"]
    )
    assert all(
        s not in m["text"].lower()
        for s in ("sales call", "watched", "transcribe", "fitness")
    )
    assert not any(e.get("kind") == "video_ads" for e in m["meta"]["events"])
    _, m = post(chat, "What is visible in that video at 1 second?", [], tid)
    assert len(seen) == 2 and seen[1]["material"]["sample_times_seconds"] == [1]
    assert "blue background" in m["text"]
    _, m = post(chat, "What did the speaker say in that clip?", [], tid)
    assert len(seen) == 2 and "no audio track" in m["text"]
    _, m = post(chat, "What is visible in that video at 1:45?", [], tid)
    assert len(seen) == 2 and "screenshot" in m["text"]


def test_no_vision_gives_an_actionable_message_instead_of_guessing(chat, clip):
    f = put(chat, clip)
    _, m = post(chat, "Review the hook in my ad", [f["id"]])
    assert "screenshot" in m["text"] and "no audio track" in m["text"]
    assert "call" not in m["text"].lower()


@pytest.mark.parametrize(
    "bad",
    [
        "I watched the whole video. Buy now!",
        "The speaker says you had 91 sales.",
        "A blue mug. https://invented.invalid",
        "Grok was here. I heard music.",
    ],
)
def test_no_speech_or_fake_work_in_visual_answers(chat, clip, monkeypatch, bad):
    f = put(chat, clip)
    monkeypatch.setattr(llm, "real_available", lambda: True)
    monkeypatch.setattr(llm, "vision", lambda *args, **kw: bad)
    _, m = post(chat, "What do you see in this ad?", [f["id"]])
    assert "screenshot" in m["text"] and "no audio track" in m["text"]
    assert bad not in m["text"] and "Grok" not in m["text"]


def test_actual_photo_question_uses_only_the_selected_file(chat, monkeypatch):
    monkeypatch.setattr(llm, "real_available", lambda: True)
    labels = iter(["Blue cup", "Green plate"])
    monkeypatch.setattr(llm, "vision", lambda *args, **k: next(labels))
    files = [
        chat.post(A + "/uploads?name=sample.png", content=photo(colour)).json()["id"]
        for colour in [(0, 0, 255), (0, 255, 0)]
    ]

    def answer(sys, prompt, **kw):
        seen = json.loads(prompt)
        assert "Green plate" in str(seen) and "Blue cup" not in str(seen)
        return "The plate is green.", {}

    monkeypatch.setattr(llm, "chat", answer)
    _, msg = post(chat, "What colour is the second photo?", files)
    assert "plate is green" in msg["text"] and "attachment 2" in msg["text"]


def test_short_review_never_changes_ad_cut_minimum(tmp_path, clip):
    path = tmp_path / "sample.mov"
    path.write_bytes(clip)
    with pytest.raises(video_ads.VideoError) as error:
        video_ads.probe(path)
    assert error.value.kind == "too_short"


def test_partial_metadata_is_not_a_complete_transcript(monkeypatch):
    from operator_ai import agent

    monkeypatch.setattr(
        uploads,
        "load",
        lambda *args: dict(kind="recording", text="First sentence", partial=True),
    )
    states = []
    text = agent._att_text(
        {"attachments": [dict(owner="fictional", id="a")]}, statuses=states
    )
    assert (
        states == ["partial"] and "Partial reading" in text and "First sentence" in text
    )


def test_store_followup_selects_the_requested_hook_without_importing_a_second_client(
    monkeypatch,
):
    from operator_ai import offer_scope as offers, member_method as method

    brief = dict(offer="Stoneware mugs", niche="ecommerce", funnel="Shop now")
    meta = dict(status="done", product_brief=brief, chat_client=None)
    copy = "Three hooks to test\n\n- Glazes in focus\n- See the mugs from the potter’s wheel to your table\n- Inside the box"
    ask = "Make the second one shorter."
    assert offers.resolve(ask, brief) == brief
    seen = []
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(method, "writer_notes", lambda *a: ())

    def shorten(notes, system, data, **kw):
        seen.append(data)
        return "Mugs from wheel to table.", {}

    monkeypatch.setattr(method, "writer_chat", shorten)
    assert offers.revise_hook(ask, brief, copy, meta) == "Mugs from wheel to table."
    assert seen[0]["line"] == "See the mugs from the potter’s wheel to your table"
    assert "Glazes" not in str(seen)
    for change in [
        dict(chat_client="other"),
        dict(feedback={"rating": -1}),
        dict(status="stopped"),
        dict(deliverables=[{"id": 1}]),
    ]:
        assert offers.revise_hook(ask, brief, copy, dict(meta, **change)) is None
    assert len(seen) == 1
    for bad in (
        "Book fitness coaching and buy mugs",
        "100% guaranteed mugs",
        "Mugs https://made-up.invalid",
        "Buy shoes",
    ):
        monkeypatch.setattr(method, "writer_chat", lambda *a, ans=bad, **kw: (ans, {}))
        assert "couldn’t verify" in offers.revise_hook(ask, brief, copy, meta)
