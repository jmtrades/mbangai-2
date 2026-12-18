import io

import pytest
from PIL import Image

from tests.test_api_exec import app, owner  # noqa: F401
from operator_ai import tenancy, sites, page_composer as pc, page_stories


@pytest.fixture
def builder(app, monkeypatch):
    monkeypatch.setenv("OPERATOR_TEMPLATE_FALLBACK", "1")
    c, tid = owner(app)
    with tenancy.use(tid):
        slug = sites.build("vsl", {"role": "owner", "username": "builder"}, "# Elm\n\nA workshop on making pots",
                           "Elm", ask="a landing page for a ceramics workshop programme")["slug"]
    endpoint = f"/api/assistant/sites/{slug}/visual"
    return c, tid, slug, endpoint


def test_editor_preview_change_and_restore(builder, app):
    c, tid, slug, path = builder
    first = c.get(path)
    assert first.status_code == 200, first.text[:180]
    model = first.json()["model"]
    assert model["layout"] == "agenda"
    q = {**model, "layout": "atlas", "headline": "Learn the potter’s wheel", "font": "editorial", "accent": "#bc5123",
         "order": ["note", "method"], "note_title": "Materials", "note": "Clay and a wooden rib"}
    other, _ = owner(app)
    assert other.get(path).status_code == 404
    assert other.post(path+"/preview", json=q).status_code == 404
    r = c.post(path+"/preview", json=q)
    assert r.status_code == 200, r.text[:180]
    preview = r.json()
    assert "Learn the potter" in preview["html"] and 'id="part-occasion"' not in preview["html"]
    assert preview["html"].index('id="part-note"') < preview["html"].index('id="part-method"')
    assert c.get(path).json()["model"] == model
    assert c.post(path, json={"model": q, "preview": "wrong"}).status_code == 409
    saved = c.post(path, json={"model": q, "preview": preview["revision"]})
    assert saved.status_code == 200, saved.text[:120]
    assert c.get(path).json()["model"]["headline"] == q["headline"]
    assert c.post(path+"/preview", json=q).status_code == 400
    restored = c.post(path.replace("/visual", "/restore"), json={"index": 0})
    assert restored.status_code == 200
    assert c.get(path).json()["model"]["headline"] == model["headline"]


def test_photo_upload_and_live_review(builder, app):
    c, tid, slug, path = builder
    f = io.BytesIO()
    Image.new("RGB", (420, 280), "#eebb88").save(f, "JPEG", exif=b"Exif\x00\x00private")
    assert c.post(path+"/photo", content=b"bad").status_code == 400
    res = c.post(path+"/photo", content=f.getvalue())
    assert res.status_code == 200, res.text[:90]
    other, _ = owner(app)
    assert other.post(path+"/photo", content=f.getvalue()).status_code == 404
    key = res.json()["photo"]
    with tenancy.use(tid):
        assert b"private" not in pc._photo_path(slug, key).read_bytes()
        m = sites._meta(slug)
        m["published"] = {"url": "/s/"+slug+"/landing", "at": 1}
        sites._save_site(sites.root()/slug/"site.json", m)
    model = c.get(path).json()["model"]
    q = {**model, "layout": "atlas", "photo": key, "alt": 'Plate"><script>attack()</script>'}
    assert c.post(path+"/preview", json={**q, "photo": "../path"}).status_code == 400
    result = c.post(path+"/preview", json=q).json()
    assert pc.MIME in result["html"] and pc.MARKER not in result["html"]
    assert "<script>attack" not in result["html"]
    payload = {"model": q, "preview": result["revision"]}
    assert c.post(path, json=payload).status_code == 409
    assert c.get(path).json()["model"]["photo"] == ""
    saved = c.post(path, json={**payload, "confirm": True})
    assert saved.status_code == 200, saved.text[:140]
    assert c.get(path).json()["model"]["photo"] == key
    assert pc.MIME in c.get("/s/"+slug+"/landing").text


def test_all_story_shapes(builder):
    c, tid, slug, path = builder
    data = c.get(path).json()
    for layout in pc.STORIES:
        doc = c.post(path+"/preview", json={**data["model"], "layout": layout}).json()["html"]
        assert 'class="sheet '+layout+'"' in doc and 'href="#start"' in doc and 'class="studio"' not in doc
    assert c.post(path+"/preview", json={**data["model"], "layout": "custom<script>"}).status_code == 400
    assert c.post(path+"/preview", json={**data["model"], "accent": "red;display:none"}).status_code == 400
    assert page_stories.CSS


def test_generated_images_are_scoped_by_user_and_client(builder, app, monkeypatch, tmp_path):
    from operator_ai import creative_jobs, creatives, client_memory
    c, tid, slug, path = builder
    job = {"kind":"image", "status":"done", "file":"hf1.jpg", "tenant":tid, "user":"builder", "for_client":"abc"}
    with tenancy.use(tid):
        m = sites._meta(slug)
        m["for_client"] = "abc"
        jobs = {1: job, 2:dict(job, file="hf2.jpg", tenant="other"), 3:dict(job, file="hf3.jpg", user="other"),
                4:dict(job, file="hf4.jpg", for_client="different"), 5:dict(job, file="hf5.jpg", preview=True)}
        monkeypatch.setattr(creative_jobs, "_view", lambda:jobs)
        monkeypatch.setattr(creative_jobs, "owned_by_current", lambda name:True)
        monkeypatch.setattr(client_memory, "get", lambda *a:{"name":"Client"})
        image = tmp_path / "test.jpg"
        image.write_bytes(b"x")
        monkeypatch.setattr(creatives, "path", lambda n:image)
        assert pc.images(m, {"username":"builder"}) == ["hf1.jpg"]
        assert not pc.images(m, {"username":"different"})
    other, _ = owner(app)
    assert other.get(path+"/images").status_code == 404

def test_same_market_rotates_layouts_and_honours_requested_format(builder):
    _, tid, _, _ = builder
    with tenancy.use(tid):
        briefing = dict(experience="learning", flow=0, composition="poster")
        scope = (tid, "builder")
        recent = [pc.suggest(briefing, "a ceramics workshop", {}, scope) for _ in range(8)]
        assert all(len(set(recent[i:i+4])) == 4 for i in range(5))
        assert pc.suggest(briefing,"a workshop programme",{},scope) == "agenda"
        assert pc.suggest(briefing,"a workshop programme",{},scope) == "agenda"
        assert pc.suggest(briefing,"a ceramics workshop",{},(tid,"second")) == recent[0]
