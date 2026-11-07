"""Video ad pipeline on a self-made, clearly labelled DEMO test clip (ffmpeg colour bars + tone; never real footage).
Speech-to-text is a fake (word timings injected), so this runs offline. Covers: hooks + reasons, filler/dead-air removal,
crops/lengths/captions/thumbnail renders, edge cases (wrong format, audio-only, too short, silent, music-only, claims),
and the A/B hook test behind the approval gate on the PRACTICE Meta account (incl. a failed upload rolling back)."""
import json, shutil, subprocess, time, uuid, pytest
from pathlib import Path
from operator_ai import video_ads as VA

CAPS = VA.capabilities()
# Honest about the toolchain: tests that render or probe real files skip (with the reason) when ffmpeg isn't installed; pure-Python logic still runs.
needs_ffmpeg = pytest.mark.skipif(CAPS["ffmpeg"] != "available" or CAPS["ffprobe"] != "available", reason="ffmpeg: unavailable on this machine (media probing/rendering BLOCKED)")

def _mk(path, secs, audio="sine", size="640x360"):
    """A self-made DEMO clip (colour bars + tone). The on-screen DEMO label needs a font ffmpeg can load on this OS; without one the clip is
    still named DEMO and the test still runs (the label is a courtesy, not what is under test)."""
    if CAPS["ffmpeg"] != "available": pytest.skip("ffmpeg: unavailable on this machine")
    a = {"sine": ["-f", "lavfi", "-i", f"sine=frequency=330:duration={secs}"], "none": [], "silent": ["-f", "lavfi", "-i", f"anullsrc=r=44100:cl=mono:d={secs}"]}[audio]
    path = Path(path); font = VA.font_file()
    if font: shutil.copy(font, path.parent / "font.ttf")   # relative names only inside the filter graph (cwd), which is the one form every OS accepts
    vf = ["-vf", "drawtext=fontfile=font.ttf:text='DEMO TEST VIDEO':fontsize=36:fontcolor=white:x=20:y=20"] if font else []
    cmd = ["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-f", "lavfi", "-i", f"testsrc2=size={size}:rate=25:duration={secs}", *a, *vf,
           "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p"] + (["-c:a", "aac", "-shortest"] if a else []) + [path.name]
    subprocess.run(cmd, check=True, capture_output=True, cwd=str(path.parent)); return path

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

@needs_ffmpeg
def test_probe_and_edge_cases(tmp_path, clip):
    i = VA.probe(clip); assert i["has_audio"] and 29 < i["duration"] < 31 and (i["width"], i["height"]) == (640, 360)
    bad = tmp_path / "x.mp4"; bad.write_bytes(b"not a video" * 200)
    with pytest.raises(VA.VideoError) as e: VA.probe(bad)
    assert e.value.kind == "format" and "MP4" in e.value.fix
    with pytest.raises(VA.VideoError) as e: VA.probe(tmp_path / "gone.mp4")          # expired / never uploaded: its own honest reason
    assert e.value.kind == "missing"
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
    # 30s of speech supports the 15s and 30s cuts (not 60s): every hook's default render is the 30s 9:16 cut, and no 60s cut is planned
    m30 = VA.matrix(hooks, 30, "speech")
    assert [x[2] for x in m30 if x[1] == "9:16"][:len(hooks)] == [30] * len(hooks) and 60 not in {x[2] for x in m30} and 15 in {x[2] for x in m30}

def test_captions_come_from_the_input_word_timings_no_padding():
    """Every caption word in a plan is an input word, in order, with the SAME spoken length it had in the source (remapped to the cut's
    clock); fillers are gone and nothing is invented or stretched to fill the cut."""
    w = words_for(); sents = VA.sentences(w); hooks, _ = VA.find_hooks(sents)
    p = VA.plan(hooks[0], sents, 15, 30)
    src = {(x["w"], round(x["e"] - x["s"], 3)) for x in w}
    assert p["captions"] and all((c["w"], round(c["e"] - c["s"], 3)) in src for c in p["captions"])
    assert all(VA._norm(c["w"]) not in VA.FILLERS for c in p["captions"])
    assert all(b["s"] >= a["s"] for a, b in zip(p["captions"], p["captions"][1:]))          # monotonic on the cut's clock
    assert p["captions"][-1]["e"] <= p["duration"] + 1e-6                                     # nothing runs past the cut
    kept = sum(e - s for s, e in p["clips"]); assert abs(kept - p["duration"]) < 1e-6         # duration is the kept footage, not a target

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

@needs_ffmpeg
def test_full_pipeline_renders_crops_lengths_thumbs(clip):
    from operator_ai import tenancy
    with tenancy.use(_tenant()):
        p = _pkg(clip)
        assert p["status"] == "rendering" and p["kind"] == "speech" and len(p["hooks"]) >= 3
        # modalities really accessed so far: probe + transcript, never "visual"/"edit"/"generate"; hooks carry time evidence; limits say the picture wasn't watched
        assert p["modalities_accessed"] == ["probe", "transcript"] and all(h["evidence"]["modality"] == "transcript" and h["evidence"]["t"][0] == round(h["s"], 2) for h in p["hooks"])
        assert any("no frame of the picture was inspected" in l for l in p["review_limits"])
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
        # each DONE cut was verified on disk by ffprobe (not assumed from its filename) and records that it was edited + probed
        assert all(v["verified"]["bytes"] > 0 and abs(v["verified"]["duration"] - v["duration"]) < 1.5 and v["modalities_accessed"] == ["edit", "probe"] for v in out["variants"])
        assert "edit" in out["modalities_accessed"] and "generate" not in out["modalities_accessed"]
        # the hook test holds copy fixed to the control (single factor) unless asked for a multivariate comparison
        crs = VA.launch_creatives(out, "9:16"); assert len(crs) >= 3 and crs[0]["control"] and VA.comparison_label(crs) == "single_factor:hook"
        assert len({(c["headline"], c["text"], c["cta"]) for c in crs}) == 1 and len({c["hook_text"] for c in crs}) == len(crs)
        mv = VA.launch_creatives(out, "9:16", hold_copy_fixed=False); assert VA.comparison_label(mv) == "multivariate"

@needs_ffmpeg
def test_music_only_and_silent(tmp_path, fake_stt):
    from operator_ai import tenancy
    fake_stt["words"] = []
    with tenancy.use(_tenant()):
        p = _pkg(_mk(tmp_path / "music.mp4", 20))
        assert p["kind"] == "music" and any("No speech" in w for w in p["warnings"]) and p["hooks"][0]["overlay"]
        assert "visual" in p["modalities_accessed"] and "transcript" not in p["modalities_accessed"]   # scene detection ran; nothing was transcribed
        assert any("scene-change detection only" in l for l in p["review_limits"]) and p["hooks"][0]["evidence"]["modality"] == "visual"
        assert all(v["plan"]["captions"] == [] for v in p["variants"])
        p2 = _pkg(_mk(tmp_path / "mute.mp4", 12, audio="none"))
        assert p2["kind"] == "silent" and any("no sound" in w for w in p2["warnings"])
        out = VA.render_all("boss", p2["id"], only={p2["variants"][0]["key"]})
        assert out["variants"][0]["status"] == "done"

@needs_ffmpeg
def test_stt_off_falls_back_to_visual_cuts(tmp_path, monkeypatch):
    from operator_ai import tenancy
    def boom(mp3): raise VA.VideoError("Speech-to-text isn't connected right now.", "I'll cut on pauses instead.", "stt_off")
    monkeypatch.setattr(VA, "STT", boom)
    with tenancy.use(_tenant()):
        p = _pkg(_mk(tmp_path / "c.mp4", 12))
        assert p["status"] == "rendering" and any("isn't connected" in w for w in p["warnings"])

@needs_ffmpeg
def test_all_claims_refuses(tmp_path, fake_stt):
    from operator_ai import tenancy
    fake_stt["words"] = words_for([("I made £10k last month.", 0.5), ("Guaranteed results in a week.", 3.0), ("You'll earn 5 figures.", 6.0), ("Quit your job now.", 9.0)])
    with tenancy.use(_tenant()):
        with pytest.raises(VA.VideoError) as e: _pkg(_mk(tmp_path / "c.mp4", 12))
        assert e.value.kind == "claims"

@needs_ffmpeg
def test_transcript_cached(tmp_path, clip, fake_stt):
    info = VA.probe(clip); c = tmp_path / "w.json"
    VA.transcribe(clip, info, c); VA.transcribe(clip, info, c); assert fake_stt["calls"] == 1

def test_without_ffmpeg_everything_is_blocked_not_faked(tmp_path, monkeypatch):
    """No ffmpeg/ffprobe on the box -> capability flag says so and probing raises a 'tools' VideoError; no duration or caption is ever invented."""
    monkeypatch.setattr(VA.shutil, "which", lambda name, *a, **k: None)
    caps = VA.capabilities(); assert caps["ffmpeg"] == "unavailable" and caps["ffprobe"] == "unavailable" and not caps["can_render"] and not caps["can_burn_text"]
    f = tmp_path / "DEMO_clip.mp4"; f.write_bytes(b"\x00" * 5000)
    with pytest.raises(VA.VideoError) as e: VA.probe(f)
    assert e.value.kind == "tools" and "unavailable" in e.value.msg
    r = VA.review(f, "DEMO_clip.mp4"); assert r["status"] == "BLOCKED" and r["modalities_accessed"] == [] and r["capabilities"]["ffmpeg"] == "unavailable"

def test_package_is_bound_to_its_tenant_and_rights_can_be_withdrawn(tmp_path):
    from operator_ai import tenancy
    t1, t2 = _tenant(), _tenant()
    with tenancy.use(t1):
        p = VA.create("boss", {"id": "20261031abcdef0123", "name": "DEMO_clip.mp4"}, tmp_path / "DEMO_clip.mp4", thread_id=7)
        assert p["tenant"] == t1 and p["rights"]["asserted_by_uploader"] and not p["rights"]["revoked"]
        assert VA.get("boss", p["id"])["id"] == p["id"] and VA.latest("boss", 7)["id"] == p["id"]
        p["variants"] = [{"key": "h1-9x16-30", "hook": 1, "aspect": "9:16", "status": "done", "file": "h1-9x16-30.mp4", "thumb": "h1-9x16-30.jpg", "hook_text": "A",
                          "copy": {"headline": "H", "text": "T", "cta": "Learn More"}}]
        VA._save(p); assert len(VA.launch_creatives(p, "9:16")) == 1
        VA.revoke_rights("boss", p["id"], "member withdrew consent")
        q = VA.get("boss", p["id"]); assert q["rights"]["revoked"] and VA.launch_creatives(q, "9:16") == [] and any("withdrawn" in w for w in q["warnings"])
        assert VA.public(q)["rights"]["revoked"]
    with tenancy.use(t2):   # another workspace: the package does not exist here, even with the same username and id
        assert VA.get("boss", p["id"]) is None and VA.latest("boss", 7) is None
        import json as _j
        d = VA._pdir("boss", p["id"]); d.mkdir(parents=True, exist_ok=True)
        (d / "pkg.json").write_text(_j.dumps({**p, "tenant": t1}))      # a package file recorded under tenant 1 that somehow sits in tenant 2's folder is still invisible
        assert VA.get("boss", p["id"]) is None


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
