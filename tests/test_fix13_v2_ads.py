"""Fix prompt v2 (13 Nov), ads end to end (I-2..I-5): each requested aspect is its own file at its own size, a carousel is real slides,
UGC is an honest refusal with no charge, identical bytes are never billed twice, and the list endpoint shows this workspace's jobs only."""
import struct, time, uuid
import pytest
from PIL import Image, ImageDraw
from operator_ai import inhouse_ad as ia, inhouse_basic as ib, creative_jobs as cj, credits, tenancy, db
from tests.exec_fakes import net  # noqa: F401
from tests.test_api_exec import app, owner  # noqa: F401

PW = "correct-horse-battery-1"


def _png_size(p):
    b = open(p, "rb").read(32); assert b[:8] == b"\x89PNG\r\n\x1a\n"; return struct.unpack(">II", b[16:24])


@pytest.fixture
def nochrome(tmp_path, monkeypatch):
    monkeypatch.setattr(ia, "CHROME", str(tmp_path / "no-chrome"))
    monkeypatch.setattr(ia.C, "FILES", tmp_path)
    return tmp_path


@pytest.fixture
def member(monkeypatch):
    monkeypatch.setenv("OPERATOR_BILLING_V2", "1")
    with db.use(db.DB): db.init()
    t = f"adv{uuid.uuid4().hex[:8]}"; tenancy.provision(t, "Ads V2 Co (TEST)", "client", owner_username="boss", owner_password=PW)
    with tenancy.use(t):
        credits.set_plan("growth"); credits._wallet()
        yield t


def test_video_sizes_cover_every_offered_aspect():
    assert ia.VIDEO_SIZES == {"9:16": (1080, 1920), "1:1": (1080, 1080), "4:5": (1080, 1350), "16:9": (1920, 1080)}


def test_image_aspects_are_distinct_files(nochrome):
    c = ia.default_copy("12-week coaching", "busy dads")
    for a in ("1:1", "4:5", "9:16"):
        out = ia.make("image", a, c, f"hfasp{a.replace(':', '')}", user="u")
        assert _png_size(nochrome / out["file"]) == ia.SIZES[a], a


def test_seed_varies_the_simple_layout(nochrome):
    c = ia.default_copy("Coaching", "dads")
    a = ia.make("image", "1:1", c, "hf1000001", user="u"); b = ia.make("image", "1:1", c, "hf1000002", user="u")
    assert ia._sha(nochrome / a["file"]) != ia._sha(nochrome / b["file"])          # same copy, a new cut is not the same bytes


def test_carousel_is_real_slides(nochrome):
    c = ia.default_copy("Coaching", "dads")
    s = ia.carousel_slides(c); assert 3 <= len(s) <= 7
    out = ia.make("carousel", "4:5", c, "hfcar1", user="u")
    assert out["aspect"] == "4:5" and out["slides"] == len(s) and len(out["variants"]) == len(s) - 1
    for f in [out["file"]] + [v["file"] for v in out["variants"]]:
        assert _png_size(nochrome / f) == ia.SIZES["4:5"]


def test_ugc_is_offered_from_own_footage_and_not_charged():
    # launch v3 L-W1: UGC comes from the member's own footage (chat upload -> footage_ads); this answer renders nothing, charges 0
    r = cj.not_offered("ugc")
    assert r["status"] == "use_footage" and r["charged"] == 0 and "own footage" in r["message"] and "Attach a file" in r["message"]
    assert "isn't available yet. Nothing" not in r["message"].replace("presenter isn't available yet", "")
    for bad in ("Higgsfield", "ffmpeg", "OpenAI"): assert bad not in r["message"]
    with pytest.raises(ValueError): cj.start("ugc", "9:16", "x", user="u", inhouse=True)


def test_generate_ugc_returns_honest_refusal(app, net):
    c, tid = owner(app)
    r = c.post("/api/mbang/creatives/generate", json={"kind": "ugc", "prompt": "x"})
    assert r.status_code == 200 and r.json()["status"] == "use_footage" and r.json()["charged"] == 0


def test_identical_bytes_are_not_billed_twice(member, nochrome, monkeypatch):
    def same(copy, jobs, out_dir, kit=None, sizes=None, seed=0):
        out = []
        for _l, aspect, name in jobs:
            p = out_dir / name; Image.new("RGB", (sizes or ia.SIZES)[aspect], (10, 20, 30)).save(p); out.append(p)
        return out
    monkeypatch.setattr(ib, "render_images", same)
    c = ia.default_copy("Coaching", "dads"); cost = credits.cost("media_render", 1)
    b0 = credits.balance()["balance"]
    j1 = "hfdup1"; o1 = ia.make("image", "1:1", c, j1, user="boss")
    cj._set(j1, id=j1, kind="image", status="done", tenant=member, file=o1["file"], sha256=ia._sha(nochrome / o1["file"]), created=time.time())
    j2 = "hfdup2"; cj._set(j2, id=j2, kind="image", status="generating", tenant=member, created=time.time())
    o2 = ia.make("image", "1:1", c, j2, user="boss")
    assert o2["charged"] == 0 and o2["duplicate_of"] == j1
    b1 = credits.balance(); assert b1["reserved"] == 0 and abs((b0 - b1["balance"]) - cost) < 1e-6   # charged once, not twice


def test_list_shows_this_workspaces_jobs_only(member):
    cj._set("hfmine1", id="hfmine1", kind="image", aspect="4:5", status="done", tenant=member, file="hfmine1.png", created=time.time())
    cj._set("hfother1", id="hfother1", kind="image", aspect="1:1", status="done", tenant="someone-else", file="hfother1.png", created=time.time())
    ids = {j["id"] for j in cj.mine()}
    assert "hfmine1" in ids and "hfother1" not in ids


def test_fit_never_clips_a_long_word():
    from PIL import ImageFont
    im = Image.new("RGB", (400, 400)); d = ImageDraw.Draw(im)
    font, lines = ib._fit(d, "PREPARATIONALLY", 200, 300, 120)[:2]
    for ln in lines: assert d.textlength(ln, font=font) <= 200


def test_failed_render_itemises_the_copy_debit(member):
    msg = cj._itemise("Not enough credits for a render (60 needed, 3 left). Nothing was charged.", 5)
    assert "Nothing was charged" not in msg and "render was not charged" in msg and "5 credits were used to write the copy" in msg
    assert "render was not charged" in cj._itemise("Not enough credits. Nothing was charged.", 0)


def test_story_placeholder_is_dropped_from_ad_chat():
    from operator_ai.agent import drop_story_placeholders as d
    t = d("Your ad is ready above.\n- [your story here: a real moment from your own experience]\nPress Make another.")
    assert "your story here" not in t and "Your ad is ready above." in t and "Press Make another." in t
    assert d("No placeholder here.") == "No placeholder here."


def test_light_webinar_quote_is_not_zero():
    from operator_ai import webinar_system as W
    assert W.LIGHT["credits"] is None and "credits" in W.LIGHT["credits_range"] and "No credits are charged" not in W.LIGHT["message"]


def test_studio_draft_step_matches_the_ledger(monkeypatch):
    from operator_ai import api_v4
    seq = iter([100.0, 83.0]); monkeypatch.setattr(api_v4, "_bal", lambda: next(seq))
    out = api_v4._honest_steps({"steps": [{"key": "draft", "detail": "x"}], "assets": [1, 2]}, api_v4._bal())
    assert "17 credits used" in out["steps"][0]["detail"] and "no AI call" not in out["steps"][0]["detail"]
    seq = iter([100.0, 100.0])
    out = api_v4._honest_steps({"steps": [{"key": "draft", "detail": "x"}], "assets": [1]}, api_v4._bal())
    assert "no AI call" in out["steps"][0]["detail"]
