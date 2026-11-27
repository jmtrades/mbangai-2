"""Quality gate: bad/blank/corrupt/low-res creatives are rejected; retries follow the locked ladder; failure is honest."""
import os, tempfile
from pathlib import Path
os.environ.setdefault("OPERATOR_DATA_DIR", tempfile.mkdtemp())
from PIL import Image
from operator_ai import creative_gate as G

D = Path(tempfile.mkdtemp())
FIX = Path(__file__).resolve().parents[1] / "operator_ai" / "static" / "creatives"

def _good(name="good.png", size=(2400, 3000)):
    p = D / name.replace(".png", ".jpg")      # JPEG: fast to write, keeps the test light on CPU
    Image.open(FIX / "ad2_4x5_audience-ready.png").convert("RGB").resize(size, Image.BILINEAR).save(p, quality=90); return p

def test_good_image_passes():
    r = G.check(_good(), "image", "4:5", "completed"); assert r["ok"], r

def test_low_res_fails():
    r = G.check(FIX / "ad1_square_scale-coaching.png", "image", "1:1", "completed")
    assert not r["ok"] and any("resolution" in x for x in r["reasons"])

def test_blank_and_corrupt_and_status_fail():
    p = D / "blank.png"; Image.new("RGB", (3200, 3200), (10, 20, 60)).save(p)
    assert any("blank" in x or "colour" in x for x in G.check(p, "image", "1:1")["reasons"])
    c = D / "bad.png"; c.write_bytes(b"\x89PNG" + os.urandom(80000))
    assert any("corrupt" in x for x in G.check(c, "image")["reasons"])
    assert not G.check(_good("g2.png"), "image", "4:5", "failed")["ok"]
    assert not G.check(D / "missing.png", "image")["ok"]

def test_wrong_aspect_fails():
    assert any("aspect" in x for x in G.check(_good("g3.png"), "image", "9:16")["reasons"])

def test_video_low_res_fails(monkeypatch):
    from tests import _tools                    # the suite's minimal PATH leaves out ffmpeg's own folder on Windows
    d = _tools.ffmpeg_dir()
    if d: monkeypatch.setenv("PATH", d + os.pathsep + os.environ.get("PATH", ""))
    r = G.check(FIX / "ad4_9x16_desk-video_5s.mp4", "video", "9:16", "completed")
    assert not r["ok"] and r["stats"]["duration"] >= 4.5 and any("resolution" in x for x in r["reasons"])

def test_retry_ladder_then_honest_failure():
    calls = []
    def gen(params):
        calls.append(params); p = D / f"try{len(calls)}.png"; Image.new("RGB", (100, 100)).save(p); return p, "completed", f"j{len(calls)}"
    r = G.run_with_retries(gen, "image", "4:5")
    assert not r["ok"] and len(calls) == 3 and "nothing returned" in r["message"] and "path" not in r
    assert all(c["quality"] == "max" and c["resolution"] == "4k" for c in calls) and calls[1]["variant"] == "sunburst"
    assert not any((D / f"try{i}.png").exists() for i in (1, 2, 3))

def test_retry_succeeds_on_second_attempt():
    n = []
    def gen(params):
        n.append(1)
        if len(n) == 1: p = D / "b.png"; Image.new("RGB", (3000, 3750)).save(p); return p, "completed", "a"
        return _good("ok2.png"), "completed", "b"
    r = G.run_with_retries(gen, "image", "4:5"); assert r["ok"] and r["job_id"] == "b" and len(r["attempts"]) == 2

def test_4k_square_passes_but_sub_4k_square_fails():
    assert G.check(_good("sq.png", (2880, 2880)), "image", "1:1", "completed")["ok"]
    r = G.check(_good("sq2.png", (2048, 2048)), "image", "1:1", "completed"); assert not r["ok"] and any("resolution" in x for x in r["reasons"])
    assert not G.check(_good("tall.png", (2304, 2880)), "image", "4:5", "completed")["ok"]   # tall/wide still need a 3000px long side

def test_no_credits_aborts_ladder_without_retries():
    from operator_ai import creative_jobs as J
    calls = []
    def gen(params):
        calls.append(params)
        raise J.NoCredits("Your credit balance is too low to complete this request.")
    try:
        G.run_with_retries(gen, "image", "1:1"); assert False, "should abort"
    except J.NoCredits: pass
    assert len(calls) == 1
    assert J.CREDIT_RX.search("Your credit balance is too low to complete this request. Please top up your balance")
    assert not J.CREDIT_RX.search("job status is 'failed', not completed")
