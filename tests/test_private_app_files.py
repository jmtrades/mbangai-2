from fastapi import HTTPException
import pytest
from operator_ai import app as site


def test_sibling_with_matching_name_is_outside_site(tmp_path, monkeypatch):
    root = tmp_path / "dist"
    root.mkdir()
    (root / "index.html").write_text("DEMO frontend")
    other = tmp_path / "dist-extra"
    other.mkdir()
    (other / "info.txt").write_text("DEMO private")
    monkeypatch.setattr(site, "WEB_DIST", root)
    with pytest.raises(HTTPException) as error:
        site.preview("../dist-extra/info.txt")
    assert error.value.status_code == 404


def test_member_files_cannot_be_served_by_shared_caches(tmp_path, monkeypatch):
    from operator_ai import door_gate

    root = tmp_path / "dist"
    (root / "assets").mkdir(parents=True)
    (root / "index.html").write_text("DEMO frontend")
    for name in ("app", "door"):
        (root / "assets" / f"{name}.js").write_text("DEMO script")
    monkeypatch.setattr(site, "WEB_DIST", root)
    monkeypatch.setattr(door_gate, "door_assets", lambda: {"door.js"})
    for path in ("", "unknown/page", "assets/app.js"):
        response = site.preview(path)
        assert "private" in response.headers["cache-control"]
        assert response.headers["vary"] == "Cookie"
    assert "public" in site.preview("assets/door.js").headers["cache-control"]


@pytest.mark.parametrize("visitor,entry", [(True, "door.html"), (False, "index.html")])
def test_escaped_route_only_opens_the_session_entry(tmp_path, monkeypatch, visitor, entry):
    from operator_ai import door_gate

    root = tmp_path / "dist"
    root.mkdir()
    for name in ("index.html", "door.html"):
        (root / name).write_text("DEMO " + name)
    outside = tmp_path / "dist-extra"
    outside.mkdir()
    target = outside / "content"
    target.write_text("DEMO private")
    monkeypatch.setattr(site, "WEB_DIST", root)
    monkeypatch.setattr(door_gate, "built", lambda _: True)
    monkeypatch.setattr(site, "_anon", lambda _: visitor)
    monkeypatch.setattr(site, "_mail_link", lambda _: False)
    for path in ("../dist-extra/content", "../../outside", "missing/subpage"):
        response = site.preview(path, request=object())
        assert response.path == root / entry
        assert response.path.read_text() == "DEMO " + entry
        assert "private" in response.headers["cache-control"]
    (root / entry).unlink()
    (root / entry).symlink_to(target)
    with pytest.raises(HTTPException) as error:
        site.preview("../dist-extra/content", request=object())
    assert error.value.status_code == 404


@pytest.mark.parametrize("visitor", [False, True])
@pytest.mark.parametrize("missing", ["index.html", "door.html", "door-assets.json"])
def test_incomplete_release_has_no_classic_or_private_fallback(tmp_path, monkeypatch, visitor, missing):
    from operator_ai import door_gate
    root = tmp_path / "dist"
    root.mkdir()
    for name in ("index.html", "door.html", "door-assets.json"):
        if name != missing:
            (root / name).write_text('{"assets":["DEMO.js"]}' if name.endswith("json") else "DEMO private shell")
    monkeypatch.setattr(site, "WEB_DIST", root)
    monkeypatch.setattr(door_gate, "_door", {"mt": None, "set": frozenset()})
    monkeypatch.setattr(site, "_anon", lambda _: visitor)
    monkeypatch.setattr(site, "_mail_link", lambda _: False)
    monkeypatch.setattr(site, "_classic", lambda: pytest.fail("classic interface requested"))
    for response in (site.home(object()), site.preview("", object()), site.preview("index.html", object())):
        assert response.status_code == 503
        assert response.headers["retry-after"] == "5"
        assert "no-store" in response.headers["cache-control"]
        assert "default-src 'none'" in response.headers["content-security-policy"]
        assert b"Try again" in response.body
        assert b"DEMO" not in response.body and b"npm" not in response.body
    with pytest.raises(HTTPException) as exc:
        site.preview("assets/DEMO.js", object())
    assert exc.value.status_code == 404


@pytest.mark.parametrize("visitor,mail,entry", [(True, False, "public"), (False, False, "private"), (False, True, "email")])
def test_only_anonymous_marketing_page_is_indexable(tmp_path, monkeypatch, visitor, mail, entry):
    from operator_ai import door_gate, public_site
    root = tmp_path / "dist"
    root.mkdir()
    (root / "index.html").write_text("DEMO member")
    (root / "door.html").write_text('<meta name="robots" content="noindex" />DEMO public')
    monkeypatch.setattr(site, "WEB_DIST", root)
    monkeypatch.setattr(door_gate, "built", lambda _: True)
    monkeypatch.setattr(public_site, "public_index", lambda _: True)
    monkeypatch.setattr(site, "_anon", lambda _: visitor)
    monkeypatch.setattr(site, "_mail_link", lambda _: mail)
    response = site.home(object())
    assert response.status_code == 200
    assert response.headers["vary"] == "Cookie"
    if entry == "public":
        assert b"index,follow" in response.body and b"DEMO public" in response.body
    else:
        assert response.headers["x-robots-tag"] == "noindex"
        assert "private" in response.headers["cache-control"]
        assert response.path == root / ("door.html" if mail else "index.html")


def test_only_a_missing_public_stylesheet_can_follow_a_new_build(tmp_path, monkeypatch):
    from operator_ai import door_gate, paywall

    root = tmp_path / "dist"
    assets = root / "assets"
    assets.mkdir(parents=True)
    monkeypatch.setattr(site, "WEB_DIST", root)
    monkeypatch.setattr(door_gate, "WEB_DIST", root)
    public = {"Resilience-Current1.css", "door-Current1.js"}
    monkeypatch.setattr(door_gate, "door_assets", lambda *a: public)
    (root / "index.html").write_text("DEMO app")
    (assets / "Resilience-Current1.css").write_text("body { color: black }")
    old = "assets/Resilience-Previous.css"
    assert paywall.member_may("/preview/" + old)
    assert not paywall.member_may("/preview/" + old, "POST")
    response = site.preview(old)
    assert response.status_code == 302 and response.headers["cache-control"] == "no-store"
    assert response.headers["location"] == "/preview/assets/Resilience-Current1.css"
    assert site.preview("assets/Resilience-Current1.css").media_type == "text/css"
    for path in ("assets/Resilience-Previous.js", "assets/app-Previous.css", "assets/door-Previous.js"):
        assert not paywall.member_may("/preview/" + path)
    public.add("Resilience-Current2.css")
    assert not paywall.member_may("/preview/" + old)
    public.remove("Resilience-Current2.css")
    (root / old).write_text("DEMO existing member stylesheet")
    assert not paywall.member_may("/preview/" + old)
    assert "private" in site.preview(old).headers["cache-control"]
    (root / old).unlink()
    (assets / "Resilience-Current1.css").unlink()
    assert not paywall.member_may("/preview/" + old)
    with pytest.raises(HTTPException) as exc:
        site.preview(old)
    assert exc.value.status_code == 404
