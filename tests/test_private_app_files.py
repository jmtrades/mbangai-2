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
