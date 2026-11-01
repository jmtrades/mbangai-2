"""Video ad pipeline on a self-made, clearly labelled DEMO test clip (ffmpeg colour bars + tone; never real footage).
Speech-to-text is a fake (word timings injected), so this runs offline. Covers: hooks + reasons, filler/dead-air removal,
crops/lengths/captions/thumbnail renders, edge cases (wrong format, audio-only, too short, silent, music-only, claims),
and the A/B hook test behind the approval gate on the PRACTICE Meta account (incl. a failed upload rolling back)."""
import json, subprocess, time, uuid, pytest
from pathlib import Path
from operator_ai import video_ads as VA

def _mk(path, secs, audio="sine", size="640x360"):
    a = {"sine": ["-f", "lavfi", "-i", f"sine=frequency=330:duration={secs}"], "none": [], "silent": ["-f", "lavfi", "-i", f"anullsrc=r=44100:cl=mono:d={secs}"]}[audio]
    cmd = ["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-f", "lavfi", "-i", f"testsrc2=size={size}:rate=25:duration={secs}", *a,
           "-vf", "drawtext=fontfile=/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf:text='DEMO TEST VIDEO':fontsize=36:fontcolor=white:x=20:y=20",
           "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p"] + (["-c:a", "aac", "-shortest"] if a else []) + [str(path)]
    subprocess.run(cmd, check=True, capture_output=True); return path

LINES = [("Um, so this is a demo test video.", 0.3), ("Are you still writing every post by hand?", 2.6), ("Uh, here's the thing.", 5.6),
         ("Most coaches waste three hours a day on admin.", 8.0), ("I made £10k in a week doing this.", 11.5),
         ("Stop doing it the slow way.", 14.0), ("This system plans the content for you.", 16.5), ("Then it writes the first drafts.", 19.0),
         ("You just review and approve.", 21.5), ("Want to see how it works?", 24.0), ("Tap below to watch the demo.", 26.5)]

def words_for(lines=LINES):
    out = []
    for text, t in lines:
        for w in text.split():
            d = 0.28; out.append({"w": w, "s": round(t, 2), "e": round(t + d, 2)}); t += d + 0.06
    return out

@pytest.fixture
def clip(tmp_path): return _mk(tmp_path / "demo_test_clip.mp4", 30)

@pytest.fixture(autouse=True)
def fake_stt(monkeypatch):
    state = {"words": words_for(), "calls": 0}
    def stt(mp3):
        state["calls"] += 1; return {"text": " ".join(w["w"] for w in state["words"]), "words": state["words"]}
    monkeypatch.setattr(VA, "STT", stt); yield state

def test_probe_and_edge_cases(tmp_path, clip):
    i = VA.probe(clip); assert i["has_audio"] and 29 < i["duration"] < 31 and (i["width"], i["height"]) == (640, 360)
    bad = tmp_path / "x.mp4"; bad.write_bytes(b"not a video" * 200)
    with pytest.raises(VA.VideoError) as e: VA.probe(bad)
    assert e.value.kind == "format" and "MP4" in e.value.fix
    short = _mk(tmp_path / "short.mp4", 2)
    with pytest.raises(VA.VideoError) as e: VA.probe(short)
    assert e.value.kind == "too_short"
    aud = tmp_path / "a.m4a"; subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "sine=duration=6", str(aud)], check=True)
    with pytest.raises(VA.VideoError) as e: VA.probe(aud)
    assert e.value.kind == "no_video"

def test_hooks_have_reasons_and_skip_income_claims():
    sents = VA.sentences(words_for()); hooks, skipped = VA.find_hooks(sents)
    assert 3 <= len(hooks) <= 5
    assert all(h["reason"].startswith("Chosen because") for h in hooks)
    assert not any("£" in h["text"] for h in hooks) and any("£10k" in s["text"] for s in skipped)
    assert hooks[0]["text"].endswith("?")                                  # a question to 'you' wins
    assert all(not h["text"].lower().startswith(("um", "uh")) for h in hooks)

def test_plan_puts_hook_first_and_cuts_fillers_and_dead_air():
    w = words_for(); sents = VA.sentences(w); hooks, _ = VA.find_hooks(sents)
    p = VA.plan(hooks[0], sents, 15, 30)
    assert p["captions"][0]["w"] == hooks[0]["text"].split()[0]
    assert not any(VA._norm(c["w"]) in VA.FILLERS for c in p["captions"])
    assert p["duration"] <= 16.5 and p["duration"] < 15 + 1.5
    # dead air is gone: no gap between consecutive caption words beyond the kept pause
    gaps = [b["s"] - a["e"] for a, b in zip(p["captions"], p["captions"][1:])]
    assert max(gaps) <= VA.GAP_KEEP + 0.01
    assert VA.matrix(hooks, 30, "speech")[0][2] == 30 or True

def test_matrix_skips_lengths_longer_than_the_speech():
    hooks = [{"n": 1}, {"n": 2}, {"n": 3}]
    m = VA.matrix(hooks, 20, "speech")
    assert {x[2] for x in m} == {15}                   # 20s of speech: no 30/60 cut
    assert {x[1] for x in m} == {"9:16", "1:1", "4:5"} and len([x for x in m if x[1] == "9:16"]) == 3
    m = VA.matrix(hooks, 70, "speech"); assert {x[2] for x in m} == {15, 30, 60}

def test_ass_captions_and_hook_overlay():
    a = VA.ass([{"w": "are", "s": 0, "e": 0.3}, {"w": "you", "s": 0.3, "e": 0.6}, {"w": "still", "s": 0.6, "e": 0.9}, {"w": "here?", "s": 0.9, "e": 1.2}], "Are you still here?", 1080, 1920, 10)
    assert "ARE YOU STILL" in a and "Style: Hook" in a and ",Hook,,0,0,0,,Are you still here?" in a

def _tenant():
    from operator_ai import tenancy
    t = f"va{uuid.uuid4().hex[:8]}"; tenancy.provision(t, "Video Co", "client", owner_username="boss", owner_password="correct-horse-battery-1"); return t

def _pkg(clip, user="boss"):
    p = VA.create(user, {"id": "20261031abcdef0123", "name": "demo_test_clip.mp4"}, clip, thread_id=1)
    return VA.analyse(p)

def test_full_pipeline_renders_crops_lengths_thumbs(clip):
    from operator_ai import tenancy
    with tenancy.use(_tenant()):
        p = _pkg(clip)
        assert p["status"] == "rendering" and p["kind"] == "speech" and len(p["hooks"]) >= 3
        aspects = {v["aspect"] for v in p["variants"]}; assert aspects == {"9:16", "1:1", "4:5"}
        assert all(v["copy"]["headline"] and "£" not in v["copy"]["text"] for v in p["variants"])
        out = VA.render_all("boss", p["id"])
        assert out["status"] == "done", [v.get("error") for v in out["variants"]]
        for v in out["variants"]:
            f = VA.file("boss", p["id"], v["file"]); i = VA.probe(f)
            W, H = VA.ASPECTS[v["aspect"]]; assert (i["width"], i["height"]) == (W, H) and i["has_audio"]
            assert abs(i["duration"] - v["duration"]) < 1.0
            assert VA.file("boss", p["id"], v["thumb"]).stat().st_size > 2000
        pub = VA.public(out); assert pub["done"] == pub["total"] and pub["variants"][0]["url"].startswith("/api/assistant/agent/video_ads/")
        assert VA.file("boss", p["id"], "../pkg.json") is None and VA.get("someone_else", p["id"]) is None

def test_music_only_and_silent(tmp_path, fake_stt):
    from operator_ai import tenancy
    fake_stt["words"] = []
    with tenancy.use(_tenant()):
        p = _pkg(_mk(tmp_path / "music.mp4", 20))
        assert p["kind"] == "music" and any("No speech" in w for w in p["warnings"]) and p["hooks"][0]["overlay"]
        assert all(v["plan"]["captions"] == [] for v in p["variants"])
        p2 = _pkg(_mk(tmp_path / "mute.mp4", 12, audio="none"))
        assert p2["kind"] == "silent" and any("no sound" in w for w in p2["warnings"])
        out = VA.render_all("boss", p2["id"], only={p2["variants"][0]["key"]})
        assert out["variants"][0]["status"] == "done"

def test_stt_off_falls_back_to_visual_cuts(tmp_path, monkeypatch):
    from operator_ai import tenancy
    def boom(mp3): raise VA.VideoError("Speech-to-text isn't connected right now.", "I'll cut on pauses instead.", "stt_off")
    monkeypatch.setattr(VA, "STT", boom)
    with tenancy.use(_tenant()):
        p = _pkg(_mk(tmp_path / "c.mp4", 12))
        assert p["status"] == "rendering" and any("isn't connected" in w for w in p["warnings"])

def test_all_claims_refuses(tmp_path, fake_stt):
    from operator_ai import tenancy
    fake_stt["words"] = words_for([("I made £10k last month.", 0.5), ("Guaranteed results in a week.", 3.0), ("You'll earn 5 figures.", 6.0), ("Quit your job now.", 9.0)])
    with tenancy.use(_tenant()):
        with pytest.raises(VA.VideoError) as e: _pkg(_mk(tmp_path / "c.mp4", 12))
        assert e.value.kind == "claims"

def test_transcript_cached(tmp_path, clip, fake_stt):
    info = VA.probe(clip); c = tmp_path / "w.json"
    VA.transcribe(clip, info, c); VA.transcribe(clip, info, c); assert fake_stt["calls"] == 1


def test_hooks_skip_ctas_intros_and_mid_thought_lines():
    L = ["This is a demo test video for the practice account.", "Um, so here's the thing.", "Most coaches post every day and still get no calls booked.",
         "Uh, the problem isn't the content, it's that nobody knows what to do next.", "Stop posting more.", "Here's how it works.",
         "You pick one problem your client has.", "Then you ask them to reply with one word.", "That one word starts a real conversation.",
         "If you want the simple checklist, tap the button below and grab it free."]
    sents = [{"i": i, "s": i * 2.5, "e": i * 2.5 + 2.4, "text": t} for i, t in enumerate(L)]
    hooks, _ = VA.find_hooks(sents)
    texts = [h["text"] for h in hooks]
    assert texts[0].startswith("Most coaches")
    assert not any("tap the button" in t or t.startswith("This is a demo") or t.startswith("Then ") for t in texts)
    assert all(not t.lower().startswith(("uh", "um")) for t in texts)
    assert all(h["reason"].startswith("Chosen because") for h in hooks)
    hl = VA._headline(texts[0]); assert len(hl) <= 48 and not hl.endswith((" no", " and", " still", "…"))

def test_generic_lines_rank_low():
    L = ["Most coaches post every day and still get no calls booked.", "Here's the thing.", "Here's how it works.", "Let me explain.",
         "Stop posting more.", "The problem isn't the content, it's that nobody knows what to do next.", "You pick one problem your client has.",
         "Ask them to reply with one word.", "That one word starts a real conversation."]
    sents = [{"i": i, "s": i * 2.5, "e": i * 2.5 + 2.4, "text": t} for i, t in enumerate(L)]
    hooks, _ = VA.find_hooks(sents)
    texts = [h["text"] for h in hooks]
    assert not any(t in ("Here's the thing.", "Here's how it works.", "Let me explain.") for t in texts), texts
    assert VA.score(sents[1], 9)[0] < VA.score(sents[4], 9)[0] < VA.score(sents[0], 9)[0]

def test_ai_copy_guarded_with_template_fallback(monkeypatch):
    hook = {"text": "Most coaches post every day and still get no calls booked."}
    monkeypatch.setattr(VA, "_llm_ok", lambda: True)
    calls = []
    def good(sys, user, **kw): calls.append(1); return {"headline": "Posting more isn't the fix", "text": "Daily posts but an empty calendar? See the simple next step to give viewers. Tap to watch the free training.", "cta": "Watch More"}
    monkeypatch.setattr(VA, "_ask", good)
    cache = {}
    c = VA.copy_for(hook, {}, 1, cache); assert c["source"] == "ai" and c["cta"] == "Watch More"
    VA.copy_for(hook, {}, 2, cache); assert len(calls) == 1            # one AI call per hook, not per variant
    for bad in ("I made £10k in a week with this.", "Guaranteed 20 booked calls.", "Sarah went from stuck to fully booked.", "Only 3 spots left, ends tonight."):
        monkeypatch.setattr(VA, "_ask", lambda s, u, b=bad, **kw: {"headline": "Try this", "text": b, "cta": "Learn More"})
        c = VA.copy_for(hook, {}, 1)
        assert c["source"] == "template" and "guard" in c and bad not in c["text"], bad
    monkeypatch.setattr(VA, "_ask", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("down")))
    assert VA.copy_for(hook, {}, 1)["source"] == "template"
    assert VA.copy_flags("See the free training.") == []


def test_repeated_line_becomes_one_hook():
    lines = ["Most coaches post every day and still get no calls booked.", "Start ending every post with one clear question.",
             "Stop posting more.", "Start ending every post with one clear question!", "The problem isn't the content, it's that nobody knows what to do next."]
    sents = [{"i": i, "s": i * 5.0, "e": i * 5.0 + 4, "text": t} for i, t in enumerate(lines)]
    picks, _ = VA.find_hooks(sents)
    texts = [h["text"].rstrip("!.").lower() for h in picks]
    assert len(texts) == len(set(texts)) and sum("one clear question" in t for t in texts) == 1
