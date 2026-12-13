"""In-app Higgsfield API jobs, HTTP fully mocked (no network, no credits): fresh job per press, polling, gate, fallbacks."""
import json, os, tempfile
from pathlib import Path
os.environ.setdefault("OPERATOR_DATA_DIR", tempfile.mkdtemp())
import httpx, pytest
from PIL import Image
from operator_ai import creative_jobs as J, media_providers as M, creatives as C
from operator_ai.live import net

FIX = Path(__file__).resolve().parents[1] / "operator_ai" / "static" / "creatives"
TMP = Path(tempfile.mkdtemp())
GOOD = TMP / "g.jpg"; Image.open(FIX / "ad1_square_scale-coaching.png").convert("RGB").resize((3072, 3072), Image.BILINEAR).save(GOOD, quality=90)
LOW = (FIX / "ad1_square_scale-coaching.png").read_bytes()          # 1024px: fails the gate

class Fake:
    def __init__(self, out=GOOD.read_bytes(), statuses=("in_progress", "completed"), kind="image"):
        self.out, self.statuses, self.kind, self.calls, self.n = out, list(statuses), kind, [], 0
    def __call__(self, req):
        self.calls.append((req.method, str(req.url), dict(req.headers), req.content))
        u = str(req.url)
        if req.method == "POST":
            self.n += 1; rid = f"r{self.n}"
            return httpx.Response(200, json={"status": "queued", "request_id": rid, "status_url": f"https://api.higgsfield.ai/requests/{rid}/status"})
        if "/requests/" in u:
            st = self.statuses[0] if len(self.statuses) == 1 else self.statuses.pop(0)
            d = {"status": st, "request_id": u.split("/")[-2]}
            if st == "completed":
                d.update({"video": {"url": "https://cdn.higgsfield.ai/o/x.mp4"}} if self.kind == "video" else {"images": [{"url": "https://cdn.higgsfield.ai/o/x.png"}]})
            return httpx.Response(200, json=d)
        if "cdn.higgsfield.ai" in u: return httpx.Response(200, content=self.out)
        raise AssertionError("unexpected network call " + u)

@pytest.fixture(autouse=True)
def env(monkeypatch, tmp_path):
    monkeypatch.setenv("HIGGSFIELD_API_KEY", "kid:ksecret")
    from tests import _spend_fixture as F   # Package 42: Higgsfield jobs are chargeable; the controlled fixture opens the gate
    F.setup(tmp_path, monkeypatch); F.verified_supplier(monkeypatch)
    monkeypatch.setattr(J, "_SLEEP", lambda s: None); monkeypatch.setattr(net, "_SLEEP", lambda s: None)
    if J.JOBS.exists(): J.JOBS.unlink()
    yield
    net.set_transport(None)

def test_press_runs_fresh_job_at_locked_settings_and_passes_gate():
    f = Fake(); net.set_transport(httpx.MockTransport(f))
    a = J.start("image", "1:1", "a brief", sync=True); b = J.start("image", "1:1", "a brief", sync=True)
    assert a["id"] != b["id"] and a["status"] == b["status"] == "done", (a, b)
    posts = [c for c in f.calls if c[0] == "POST"]
    assert len(posts) == 2                                    # every press = a new generation
    assert posts[0][1] == "https://api.higgsfield.ai/marketing-studio/image/flare"
    body = json.loads(posts[0][3]); assert body["quality"] == "max" and body["resolution"] == "4k" and body["aspect_ratio"] == "1:1"
    assert posts[0][2]["authorization"] == "Key kid:ksecret" and posts[0][2]["idempotency-key"] != posts[1][2]["idempotency-key"]
    assert a["url"].startswith(("/api/mbang/creatives/", "/api/assistant/creatives/")) and (C.FILES / a["file"]).is_file()
    assert "ksecret" not in json.dumps(J._load())             # never stored

def test_bad_output_retries_ladder_then_fails_honestly():
    f = Fake(out=LOW); net.set_transport(httpx.MockTransport(f))
    j = J.start("image", "1:1", "a brief", sync=True)
    posts = [json.loads(c[3]) for c in f.calls if c[0] == "POST"]
    assert len(posts) == 1 + C.HIGGSFIELD_QUALITY["max_retries"]
    assert all(p["quality"] == "max" and p["resolution"] == "4k" for p in posts)
    assert [c[1].rsplit("/", 1)[1] for c in f.calls if c[0] == "POST"] == ["flare", "sunburst", "flare"]
    assert j["status"] == "failed" and "didn't come out at ad quality" in j["message"] and not j.get("url")
    assert not any(p.name.startswith(j["id"]) for p in C.FILES.glob("*"))     # nothing bad kept

def test_video_uses_kling_1080p_by_default_and_failed_status_is_honest():
    f = Fake(statuses=("failed",), kind="video"); net.set_transport(httpx.MockTransport(f))
    j = J.start("video", "9:16", "a brief", sync=True)
    posts = [c for c in f.calls if c[0] == "POST"]
    assert posts[0][1] == "https://api.higgsfield.ai/kling-video/v3.0/std/text-to-video"
    assert j["settings"]["profile"] == "1080p"
    b = json.loads(posts[0][3]); assert b["duration"] == 10 and b["sound"] == "on" and b["aspect_ratio"] == "9:16" and b.get("multi_shots") is True
    assert j["status"] == "failed" and j["message"]

def test_missing_key_gives_friendly_fallback_and_no_network(monkeypatch):
    for k in ("HIGGSFIELD_API_KEY", "HF_API_KEY_ID", "HF_API_KEY_SECRET"): monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(M, "_secret", lambda n: "")
    net.set_transport(httpx.MockTransport(lambda r: (_ for _ in ()).throw(AssertionError("network used"))))
    j = J.start("image", None, "a brief", sync=True)
    # MASTER_f630 LB-13 (F-29/N19): the member's card never names the provider or its env key; the owner gets that via ops alerts
    assert j["status"] == "needs_key" and "isn't switched on" in j["message"]
    assert "HIGGSFIELD" not in j["message"] and "Higgsfield" not in j["message"] and "Higgsfield" not in j.get("stage", "")

def test_busy_guard_and_unsupported_aspect_falls_back():
    J._save({"x": {"id": "x", "kind": "video", "status": "generating", "created": 1, "updated": __import__("time").time()}})
    assert J.start("video", "9:16", "a brief")["status"] == "busy"
    path, body = M.body_for("image", C.locked("image", "1:1"), "p"); assert body["aspect_ratio"] == "1:1"
    with pytest.raises(ValueError): M.body_for("image", C.locked("image", "4:5"), "p")
