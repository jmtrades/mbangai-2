"""Fictional marks. No remote assets or live workspaces."""
import base64
import io
import re

import pytest
from PIL import Image, ImageDraw
from operator_ai import brand_kit, member_context, sites, site_identity, vslfunnel, webinarrun
from tests.exec_fakes import tenant
from operator_ai import tenancy


def symbol(wide=False, light=False):
    image = Image.new("RGBA", (1024 if wide else 320, 320))
    draw = ImageDraw.Draw(image)
    colour = "#f8f8fa" if light else "#133137"
    for i in range(3):
        x = 22 + i * (340 if wide else 94)
        draw.polygon([(x, 266), (x + 30, 52), (x + (278 if wide else 82), 266)], fill=colour)
    data = io.BytesIO()
    image.save(data, "PNG")
    return data.getvalue()


@pytest.fixture
def site(tmp_path, monkeypatch):
    monkeypatch.setattr(sites, "root", lambda: tmp_path)
    monkeypatch.setattr(brand_kit, "enabled", lambda: True)
    monkeypatch.setattr(member_context, "profile", lambda _: {"business_name": "DEMO Moss & Pine"})
    slug = "70aa21d2ff03"
    directory = tmp_path / slug
    directory.mkdir()
    with tenancy.use(tenant()):
        yield {"slug": slug, "username": "demo-brand", "copy": {"brand": "Moss & Pine"}}, directory


def markup(m):
    return sites.finish(m, sites._shell(m["copy"], "Workshop", "<main></main>"))


@pytest.mark.parametrize("wide,light", [(True, True), (False, False)])
def test_frozen_logo_is_portable_accessible_and_not_a_live_kit_lookup(site, monkeypatch, wide, light):
    m, directory = site
    initial = markup(m)
    asset = brand_kit.add_asset(m["username"], "private-name.png", symbol(wide, light), role="logo")
    assert markup(m) == initial
    before = webinarrun.content_hash(m)
    site_identity.capture(m, directory)
    assert before != webinarrun.content_hash(m)
    assert m["site_logo"]["wide"] is wide and m["site_logo"]["dark"] is light
    brand_kit.asset_path(m["username"], asset["id"]).unlink()
    monkeypatch.setattr(brand_kit, "get", lambda *a: pytest.fail("public lookup"))
    for doc in (markup(m), vslfunnel._shell(m, {"download": True}, "Watch", "<main></main>")):
        assert doc.count("data:image/png;base64,") == 1
        assert ("alt=\"Moss &amp; Pine\"" in doc) is wide
        assert "private-name" not in doc and asset["id"] not in doc
        raw = base64.b64decode(re.search('base64,([^"]+)', doc)[1])
        assert len(raw) <= 61440 and Image.open(io.BytesIO(raw)).width <= 360
        assert site_identity.render(m, doc) == doc
    (directory / "brand-mark.png").write_bytes(b"changed")
    assert markup(m) == initial


@pytest.mark.parametrize("source,role,subject", [
    ("public", "logo", "me"), ("upload", "photo", "me"), ("upload", "logo", "client-elsewhere")
])
def test_no_third_party_images_or_misfiled_assets(site, source, role, subject):
    m, directory = site
    asset = brand_kit.add_asset(m["username"], "demo.png", symbol(), role=role, source=source, subject=subject)
    kit = brand_kit.get(m["username"])
    kit["logo"] = asset["id"]
    brand_kit._save(m["username"], kit)
    site_identity.capture(m, directory)
    assert "site_logo" not in m and not list(directory.iterdir())


def test_active_client_never_inherits_agency_logo(site, monkeypatch):
    m, directory = site
    brand_kit.add_asset(m["username"], "agency.png", symbol(True), role="logo")
    monkeypatch.setattr(member_context, "_client", lambda *args: {"name": "Moss & Pine"})
    tok = member_context.FOR_CLIENT.set("demo-workspace")
    try:
        site_identity.capture(m, directory)
        assert "site_logo" not in m
        brand_kit.add_asset(m["username"], "client.png", symbol(), role="logo", subject=brand_kit.subject_key("Moss & Pine"))
        site_identity.capture(m, directory)
        assert not m["site_logo"]["wide"]
    finally:
        member_context.FOR_CLIENT.reset(tok)
    m["copy"]["brand"] = "Another brand"
    assert "site-signature" not in markup(m)


@pytest.mark.parametrize("header", ['<div class="mast"><b>', '<a class="ff-logo" href="#start">', '<a class="stamp" href="#start">'])
def test_composed_header_embeds_the_mark_once(site, header):
    m, directory = site
    brand_kit.add_asset(m["username"], "demo.png", symbol(), role="logo")
    site_identity.capture(m, directory)
    doc = "<head></head>" + header + "Moss &amp; Pine"
    assert site_identity.render(m, doc).count("data:image/png;base64,") == 1
