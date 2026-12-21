"""New local creative exports must keep the current client's art and the complete message."""
import base64
import io
import json
import shutil
import subprocess

from PIL import Image, ImageDraw
import pytest

from operator_ai import ad_design, inhouse_ad as studio, inhouse_basic as basic


def _uri(colour, size):
    output = io.BytesIO()
    Image.new("RGB", size, colour).save(output, format="PNG")
    return "data:image/png;base64," + base64.b64encode(output.getvalue()).decode("ascii")


def _kit():
    return {
        "name": "DEMO Tideway Studio", "head_font": "fraunces", "body_font": "inter",
        "ink": "#102625", "paper": "#fff5ea", "accent": "#ff9870", "style": "editorial",
        "images": {"logo": _uri("#ef417e", (320, 64)), "photo": _uri("#35bf87", (384, 240))},
    }


def _copy():
    return {**studio.default_copy(), "headline": "A sunset in three inks", "eyebrow": "Saturday workshop",
            "offer": "Coastal printmaking", "sub": "Turn a sketch into a print you can take home.",
            "cta": "Choose your workshop", "bullets": ["Mix the inks", "Carve the shapes", "Pull your first print"],
            "hook_lines": ["A sunset in three inks", "Mix the inks", "Carve the shapes", "Pull your first print",
                           "Choose your workshop"]}


@pytest.mark.parametrize("size", studio.VIDEO_SIZES.values())
def test_backup_art_is_brand_scoped_and_legible(size):
    kit = _kit()
    card = basic.card(_copy(), size, kit)
    colours = card.getcolors(maxcolors=500_000)
    counts = {rgb: count for count, rgb in colours}
    assert card.size == size
    assert counts[239, 65, 126] > 200   # mark
    assert counts[53, 191, 135] > 5000  # photo
    second = basic.card(_copy(), size, {**kit, "name": "Another studio", "images": {}})
    assert not any(rgb in [(239, 65, 126), (53, 191, 135)] for _, rgb in second.getcolors(maxcolors=500_000))
    assert kit["name"].startswith("DEMO ")  # metadata is never edited by export


@pytest.mark.parametrize("bad", ["https://example.invalid/photo", "/tmp/photo", "data:image/png;base64,!!!!",
                                 "data:image/svg+xml;base64,PHN2Zy8+", "data:image/png;base64,AAAA", None])
def test_no_urls_local_paths_or_malformed_art_in_creative(bad):
    kit = {**_kit(), "images": {"photo": bad, "logo": bad}}
    assert basic.artwork(kit, "photo") is None
    doc, _ = studio._video_html(_copy(), kit=kit)
    assert 'class="product"' not in doc and '<img' not in doc
    if bad:
        assert bad not in doc
    assert basic.card(_copy(), (1080, 1080), kit).size == (1080, 1080)


def test_art_must_be_eligible_and_bounded(monkeypatch):
    kit = _kit()
    assert basic.artwork({**kit, "independent_artwork": True}, "logo") is None
    assert basic.artwork({"images": {"photo": "data:image/png;base64," + "a"*8_000_150}}, "photo") is None
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 100)
    assert basic.artwork(kit, "photo") is None


@pytest.mark.parametrize("size", studio.VIDEO_SIZES.values())
def test_long_copy_stays_inside_safe_area_without_missing_words(monkeypatch, size):
    copy = _copy()
    copy.update(headline="The workshop for independent illustrators designing their first collection",
                cta="Choose a small group workshop date",
                bullets=[("A different shade changes the feel of a print. " * 3) + token
                         for token in ("Indigo", "Umber", "Vermilion")])
    drawn = []
    original = ImageDraw.ImageDraw.text

    def record(self, xy, text, *args, **kwargs):
        box = self.textbbox(xy, text, font=kwargs["font"])
        drawn.append((text, box))
        return original(self, xy, text, *args, **kwargs)

    monkeypatch.setattr(ImageDraw.ImageDraw, "text", record)
    basic.card(copy, size, _kit())
    text = " ".join(t for t, _ in drawn)
    assert "DEMO" not in text and "Tideway Studio" in text
    for part in [copy["headline"], *copy["bullets"], copy["cta"]]:
        assert part in text
    for _, (left, top, right, bottom) in drawn:
        assert 0 <= left < right <= size[0]
        assert 0 <= top < bottom <= size[1] * .95
    for (_, before), (_, after) in zip(drawn, drawn[1:]):
        assert before[3] <= after[1]


def test_inaccessible_palette_gets_contrast_without_modifying_identity():
    kit = {**_kit(), "ink": "#ffffff", "paper": "#ffffff", "accent": "#eeeeee"}
    k = studio._motion_kit(kit)
    assert all(ad_design.contrast(k["ink"], k[other]) >= 4.5 for other in ("paper", "accent"))
    assert k["name"] == "Tideway Studio" and kit["name"] == "DEMO Tideway Studio"
    assert k["images"] == kit["images"]


def test_one_shot_never_replaces_the_three_frame_story():
    kit = _kit()
    shots = [_uri(colour, (120, 97)) for colour in ("red", "blue", "green")]
    doc, caps = studio._video_html(_copy(), kit={**kit, "frames": shots})
    assert all(shot in doc for shot in shots) and 'class="product"' not in doc
    assert len(caps) == 3 and caps[-1][-1].endswith(_copy()["cta"])


def test_same_caption_plan_and_closing_action_in_both_renderers():
    copy = _copy()
    copy["hook_lines"] = ["First", "Select the inks and mix a warm orange", "Third", "Fourth", "Fifth", "Sixth", copy["cta"]]
    doc, caps = studio._video_html(copy, dur=12, kit=_kit())
    assert caps == basic.motion_captions(copy, 12)
    assert [t for _, _, t in caps] == copy["hook_lines"]
    assert caps[0][0] == 0 and caps[-1][1] == 12
    assert caps[1][1] - caps[1][0] > caps[0][1]
    assert all(a[1] == b[0] for a, b in zip(caps, caps[1:]))
    assert "DEMO" not in doc and "Tideway Studio" in doc and 'class="product"' in doc
    assert len([t for _, _, t in caps if t == copy["cta"]]) == 1


def test_motion_product_logo_and_text_fit_every_export():
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser = studio._browser(p)
        try:
            for w, h in studio.VIDEO_SIZES.values():
                doc, caps = studio._video_html(_copy(), w, h, dur=10, kit=_kit())
                page = browser.new_page(viewport={"width": w, "height": h})
                page.set_content(doc, wait_until="load")
                studio._fit_motion_text(page)
                assert page.locator(".product,.brand img").count() == 2
                assert page.evaluate("Array.from(document.images).every(i=>i.complete && i.naturalWidth>0)")
                assert page.evaluate("document.querySelector('.brand').scrollWidth<=document.querySelector('.brand').clientWidth+1")
                for t in (caps[0][1]*.7, 9.8):
                    page.evaluate("time=>document.getAnimations().forEach(a=>a.currentTime=time)", t*1000)
                    assert page.evaluate("""() => {
                        const art=document.querySelector('.product').getBoundingClientRect();
                        const within=r=>r.left>=0 && r.right<=innerWidth+1 && r.top>=0 && r.bottom<=innerHeight+1;
                        const box=[...document.querySelectorAll('.sc,.end,.cap,.brand')].filter(
                          el=>Number(getComputedStyle(el).opacity)>.5).map(el=>el.getBoundingClientRect());
                        return within(art) && box.length>=3 && box.every(r=>within(r) &&
                           (r.bottom<=art.top+1 || r.top>=art.bottom-1 || r.left>=art.right-1));
                    }""")
                page.close()
        finally:
            browser.close()


@pytest.mark.parametrize("failure", ["encoder", "truncated", "format", "empty", "colour"])
def test_bad_encode_does_not_replace_a_previous_delivery(tmp_path, monkeypatch, failure):
    mp4, srt = tmp_path / "demo.mp4", tmp_path / "demo.srt"
    mp4.write_bytes(b"previous")
    srt.write_text("previous captions")

    def run(cmd, **kwargs):
        if "ffmpeg" in cmd:
            assert cmd.count("-threads") == 2 and "-filter_threads" in cmd
            if failure == "encoder":
                raise subprocess.CalledProcessError(1, cmd)
            from pathlib import Path
            Path(cmd[-1]).write_bytes(b"partial")
            return
        stream = dict(codec_name="h264", width=640, height=360, nb_frames=192, duration=8,
                      pix_fmt="yuv420p", color_range="tv", color_space="bt709")
        if failure == "colour":
            stream["color_range"] = "pc"
        if failure == "truncated":
            stream["nb_frames"] = 15
        if failure == "format":
            stream["width"] = 400
        return subprocess.CompletedProcess(cmd, 0, json.dumps({"streams": [] if failure == "empty" else [stream]}))

    monkeypatch.setattr(basic.subprocess, "run", run)
    with pytest.raises((subprocess.CalledProcessError, ValueError)):
        basic.encode(tmp_path, "demo", [], [(0, 8, "DEMO")], 8, 24, (640, 360), 20)
    assert mp4.read_bytes() == b"previous" and srt.read_text() == "previous captions"
    assert set(tmp_path.iterdir()) == {mp4, srt}


def test_backup_file_decodes_and_matches_the_caption_ending(tmp_path):
    assert shutil.which("ffmpeg") and shutil.which("ffprobe")
    mp4, srt = basic.render_video(_copy(), "DEMO", tmp_path, dur=8, fps=10, size=(640, 360), kit=_kit())
    subprocess.run(["ffmpeg", "-v", "error", "-xerror", "-i", str(mp4), "-f", "null", "-"], check=True, timeout=30)
    assert srt.read_text().strip().endswith("Choose your workshop")
    assert "00:00:08,000" in srt.read_text()


@pytest.mark.parametrize("phrase,script", [
    ("Tideway. Подготовьте эскиз", "CYRILLIC"),
    ("Tideway. اصنع نسختك", "ARABIC"),
    ("Tideway. 版画教室", "CJK"),
    ("Tideway. 試してみよう", "CJK"),
])
def test_mixed_language_uses_system_fallback_instead_of_latin_brand_face(monkeypatch, phrase, script):
    calls = []
    factory = basic._brand_font

    def select(kit, size, display, language):
        calls.append((display, language))
        return factory(kit, size, display, language)

    monkeypatch.setattr(basic, "_brand_font", select)
    data = {**_copy(), "headline": phrase}
    assert basic.card(data, (1080, 1080), _kit()).size == (1080, 1080)
    assert (True, script) in calls
    assert (False, "") in calls


def test_very_thin_or_transparent_marks_cannot_break_the_export():
    hidden = io.BytesIO()
    Image.new("RGBA", (64, 64), (0, 0, 0, 0)).save(hidden, format="PNG")
    for logo in [_uri("red", (1, 3000)), _uri("red", (3000, 1)),
                 "data:image/png;base64," + base64.b64encode(hidden.getvalue()).decode("ascii")]:
        kit = {**_kit(), "images": {"logo": logo}}
        assert basic.artwork(kit, "logo") is None
        assert basic.card(_copy(), (1080, 1080), kit).size == (1080, 1080)


def test_short_heading_balances_whole_words_without_breaking_the_offer():
    draw = ImageDraw.Draw(Image.new("RGB", (8, 8)))
    face = basic.font(44)
    text = "A sunset in three inks"
    width = int(draw.textlength("A sunset in three", font=face)) + 6
    original = basic._block(draw, text, face, width)[1]
    balanced = basic._block(draw, text, face, width, balance=True)[1]
    assert len(balanced) == len(original) == 2
    assert original[-1][0] == "inks" and balanced[-1][0].endswith("three inks")
    assert " ".join(row[0] for row in balanced) == text
    assert all(row[3] <= width for row in balanced)


@pytest.mark.parametrize("size", studio.VIDEO_SIZES.values())
def test_photo_edges_and_portrait_details_survive_every_format(size):
    for w, h in [(200, 300), (470, 185)]:
        photo = Image.new("RGB", (w, h), "#35bf87")
        d = ImageDraw.Draw(photo)
        corners = ["#df2141", "#480b82", "#391ece", "#b1cf34"]
        for colour, (x, y) in zip(corners, [(0,0), (w-14,0), (0,h-14), (w-14,h-14)]):
            d.rectangle((x, y, x+13, y+13), fill=colour)
        buf = io.BytesIO()
        photo.save(buf, "PNG")
        uri = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
        card = basic.card(_copy(), size, {**_kit(), "images": {"photo": uri}})
        pixels = {rgb: n for n, rgb in card.getcolors(maxcolors=500_000)}
        for colour in corners:
            assert pixels[tuple(bytes.fromhex(colour[1:]))] > 5
        if size == (1080, 1350) and w < h:
            assert pixels[53, 191, 135] > 275_000


def test_trimming_the_transparent_canvas_must_not_create_a_one_pixel_strip():
    logo = Image.new("RGBA", (300, 300))
    ImageDraw.Draw(logo).line((0, 100, 299, 100), fill="black")
    buf = io.BytesIO()
    logo.save(buf, "PNG")
    uri = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
    assert basic.artwork({"images": {"logo": uri}}, "logo") is None
