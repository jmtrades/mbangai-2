"""Fix prompt 13 Nov, P0 ads: a member gets an ad or a truthful failure, and is never charged for a failure.

- chrome_bin finds Chromium (Debian path or Playwright's) instead of only /usr/bin/google-chrome;
- with no Chrome the ad still comes back, laid out by Pillow, labelled as the simple in-house layout;
- a render that delivers no file says why (type + plain sentence, no server path) and gives the credits back (reserved = 0);
- a buyer workspace owner can call POST /api/mbang/creatives/generate (was 404); the job JSON carries `error` when it fails."""
import struct, time, uuid
import pytest
from operator_ai import chrome_bin, inhouse_ad as ia, inhouse_basic as ib, creative_jobs as cj, credits, tenancy, db
from tests.exec_fakes import net  # noqa: F401
from tests.test_api_exec import app, owner  # noqa: F401

PW = "correct-horse-battery-1"


def _png_size(p):
    b = open(p, "rb").read(32); assert b[:8] == b"\x89PNG\r\n\x1a\n"; return struct.unpack(">II", b[16:24])


def test_chrome_bin_finds_playwright_chromium(tmp_path, monkeypatch):
    monkeypatch.delenv("OPERATOR_CHROME", raising=False)
    monkeypatch.setattr(chrome_bin, "_linux", lambda: True)
    monkeypatch.setattr(chrome_bin, "_LINUX_FIXED", (str(tmp_path / "nope"),))
    monkeypatch.setattr(chrome_bin, "LINUX", str(tmp_path / "nope"))   # path()'s fallback; a host with real /usr/bin/google-chrome made "nothing there" True
    monkeypatch.setattr(chrome_bin.shutil, "which", lambda n: None)
    monkeypatch.setenv("PLAYWRIGHT_BROWSERS_PATH", str(tmp_path))
    # hermetic: a host that really has Playwright's Chromium (~/.cache/ms-playwright, /opt/ms-playwright) must not leak into "nothing there"
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    _isdir = chrome_bin.os.path.isdir
    monkeypatch.setattr(chrome_bin.os.path, "isdir", lambda d: False if d == "/opt/ms-playwright" else _isdir(d))
    assert not chrome_bin.available(), chrome_bin.path()                     # nothing there: honest
    exe = tmp_path / "chromium-1200" / "chrome-linux" / "chrome"; exe.parent.mkdir(parents=True); exe.write_text("x")
    assert chrome_bin.path() == str(exe) and chrome_bin.available()
    monkeypatch.setenv("OPERATOR_CHROME", str(tmp_path / "custom")); assert chrome_bin.path() == str(tmp_path / "custom")


def test_no_chrome_still_delivers_a_labelled_image(tmp_path, monkeypatch):
    monkeypatch.setattr(ia, "CHROME", str(tmp_path / "no-chrome"))
    monkeypatch.setattr(ia.C, "FILES", tmp_path)
    c = ia.default_copy("12-week coaching", "busy dads")
    out = ia.make("image", "1:1", c, "hftest1", user="u")
    assert out["renderer"] == "basic" and "headless browser" in out["renderer_note"] and "simple layout" in out["spec"]
    assert _png_size(tmp_path / out["file"]) == (1080, 1080)
    assert {v["aspect"] for v in out["variants"]} == {"4:5", "9:16"}
    for v in out["variants"]: assert _png_size(tmp_path / v["file"]) == ia.SIZES[v["aspect"]]


def test_explain_has_no_paths_and_never_says_quality_check():
    for e in (FileNotFoundError("/usr/bin/google-chrome"), Exception("Executable doesn't exist at /root/.cache/ms-playwright/x"),
              RuntimeError("boom /data/secret"), MemoryError()):
        code, text = ia.explain(e)
        assert code and text and "/" not in text and "quality check" not in text.lower(), (code, text)
    assert ia.explain(Exception("Executable doesn't exist at /x"))[0] == "renderer_missing"


@pytest.fixture
def member(monkeypatch):
    monkeypatch.setenv("OPERATOR_BILLING_V2", "1")
    with db.use(db.DB): db.init()
    t = f"ad{uuid.uuid4().hex[:8]}"; tenancy.provision(t, "Ads Co (TEST)", "client", owner_username="boss", owner_password=PW)
    with tenancy.use(t):
        credits.set_plan("growth"); credits._wallet()
        yield t


def test_failed_render_charges_nothing_and_says_why(member, tmp_path, monkeypatch):
    monkeypatch.setattr(ia, "CHROME", str(tmp_path / "no-chrome"))
    monkeypatch.setattr(ia.C, "FILES", tmp_path)
    def boom(*a, **k): raise OSError("disk full at /data/files")
    monkeypatch.setattr(ib, "render_images", boom)
    b0 = credits.balance(); assert b0["charged"]
    with pytest.raises(ia.RenderFailed) as ei:
        ia.make("image", "1:1", ia.default_copy("Coaching", "dads"), "hftest2", user="boss")
    assert ei.value.code == "renderer_missing" and "/" not in ei.value.text
    b1 = credits.balance()
    assert b1["balance"] == b0["balance"] and b1["reserved"] == 0                     # nothing kept, nothing held
    assert not db.q("SELECT 1 FROM credit_holds WHERE status IN ('held','committed') AND detail LIKE '%hftest2%'")


def test_successful_fallback_render_is_charged_once(member, tmp_path, monkeypatch):
    monkeypatch.setattr(ia, "CHROME", str(tmp_path / "no-chrome"))
    monkeypatch.setattr(ia.C, "FILES", tmp_path)
    b0 = credits.balance()["balance"]
    ia.make("image", "1:1", ia.default_copy("Coaching", "dads"), "hftest3", user="boss")
    b1 = credits.balance(); cost = credits.cost("media_render", 1)
    assert b1["reserved"] == 0 and abs((b0 - b1["balance"]) - cost) < 1e-6 and cost > 0


def test_job_failure_is_labelled_in_the_job_json(member, tmp_path, monkeypatch):
    monkeypatch.setattr(ia, "CHROME", str(tmp_path / "no-chrome"))
    monkeypatch.setattr(ia.C, "FILES", tmp_path)
    monkeypatch.setattr(ib, "render_images", lambda *a, **k: (_ for _ in ()).throw(OSError("x")))
    jid = f"hf{int(time.time() * 1000)}{uuid.uuid4().int % 900 + 100}"
    cj._set(jid, id=jid, kind="image", aspect="1:1", status="queued", user="boss", tenant=member, created=time.time(),
            copy=ia.default_copy("Coaching", "dads"), want_aspect="1:1", ask="")
    cj._run_inhouse(jid, "inhouse")
    j = cj.get(jid)
    assert j["status"] == "failed" and j["error"]["type"] == "renderer_missing" and "hit a snag" not in j["message"]
    assert "render was not charged" in j["message"] and "quality check" not in j["message"]   # fix prompt v2: itemised wording
    assert credits.balance()["reserved"] == 0


def test_buyer_owner_can_call_generate(app, net, monkeypatch):
    started = []
    monkeypatch.setattr(cj, "start", lambda kind, aspect, prompt, **kw: started.append((kind, kw.get("inhouse"))) or {"id": "hf1", "status": "queued"})
    c, tid = owner(app)
    r = c.post("/api/mbang/creatives/generate", json={"kind": "image", "aspect": "1:1", "prompt": "Ad for my coaching offer"})
    assert r.status_code == 200, r.text
    assert started == [("image", True)]                                               # a member's ad is made in-house
    assert c.post("/api/assistant/creatives/generate", json={"kind": "image", "prompt": "x"}).status_code == 200


def test_copy_gate_drops_stock_phrases():
    c = ia.norm_copy({"headline": "Stop guessing. Start booking", "vo": "Stop guessing. Book a call today.", "hook_lines": ["Stop guessing", "a", "b", "c", "d"],
                      "bullets": ["Unlock your potential", "Weekly check-ins"]})
    blob = " ".join([c["headline"], c["vo"], *c["hook_lines"], *c["bullets"]]).lower()
    assert "stop guessing" not in blob and "unlock your" not in blob and "Book a call today" in c["vo"] and "Weekly check-ins" in c["bullets"]
    assert "stop guessing" not in str(ia.default_copy()).lower()


@pytest.mark.skipif(not __import__("shutil").which("ffmpeg"), reason="needs ffmpeg")
def test_no_chrome_still_delivers_a_labelled_video(tmp_path, monkeypatch):
    monkeypatch.setattr(ia, "CHROME", str(tmp_path / "no-chrome"))
    monkeypatch.setattr(ia.C, "FILES", tmp_path)
    monkeypatch.setattr(ia, "add_voiceover", lambda *a, **k: False)
    out = ia.make("video", "9:16", ia.default_copy("Coaching", "dads"), "hftestv", dur=8.0, user="u")
    assert out["renderer"] == "basic" and out["file"].endswith(".mp4") and (tmp_path / out["file"]).stat().st_size > 10_000
    assert "simple" in out["spec"] and (tmp_path / "hftestv.srt").exists()


def test_studio_ads_text_brief_does_not_500_and_says_copy_only(app, net):
    c, tid = owner(app)
    for body in ({"brief": "Ads for my 12-week coaching programme for busy dads"}, {"brief": {"business": 5}}, {}, {"brief": {"business": "FitLife"}}):
        r = c.post("/api/studio/ads", json=body)
        assert r.status_code == 200, (body, r.text)
        j = r.json(); assert j["copy_only"] is True and j["renders"] == 0 and "doesn't render" in j["copy_note"]


def test_refund_script_returns_a_kept_render_charge_once(member):
    from scripts import refund_render as RR
    b0 = credits.balance()["balance"]
    credits.charge("media_render", 1, "inhouse image hfold777")                          # the pre-fix behaviour: charged, no file
    cj._set("hfold777", id="hfold777", kind="image", status="failed", tenant=member, created=time.time())
    assert credits.balance()["balance"] < b0
    rows, _ = RR.refund(member, ["hfold777"]); assert rows[0]["result"] == "would refund (dry run)"
    rows, bal = RR.refund(member, ["hfold777"], apply=True)
    assert rows[0]["result"] == "refunded" and bal["balance"] == b0 and bal["reserved"] == 0
    rows, bal = RR.refund(member, ["hfold777"], apply=True)
    assert "nothing to refund" in rows[0]["result"] and bal["balance"] == b0          # never twice


def test_enterprise_card_fallback_keeps_full_wallet(member, tmp_path, monkeypatch):
    """Keep the paid standalone renderer tests above. The chat fallback is included, even when its copy uses tokens."""
    from operator_ai import usage
    monkeypatch.setattr(ia, "CHROME", str(tmp_path / "no-chrome"))
    monkeypatch.setattr(ia.C, "FILES", tmp_path)
    def copy(job):
        usage.record("tokens", 12500, "DEMO copy")
        return ia.default_copy("DEMO Coaching", "dads")
    monkeypatch.setattr(cj, "_copy_for", copy)
    jid = "hf" + uuid.uuid4().hex[:16]
    cj._set(jid, id=jid, kind="image", aspect="1:1", status="queued", user="boss", tenant=member, created=time.time(), ask="DEMO")
    before = credits.balance()["balance"]
    cj._run_inhouse(jid, "no_credits")
    row = cj._load()[jid]
    assert row["status"] == "done" and (tmp_path / row["file"]).is_file()
    assert row["source"] == "inhouse" and row["charged"] == 0 and row["copy_credits"] == 0
    assert credits.balance()["balance"] == before and credits.balance()["reserved"] == 0
