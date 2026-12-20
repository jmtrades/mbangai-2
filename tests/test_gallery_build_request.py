"""An owner gallery is an explicit action. Unsupported options must not launch browsers."""
import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from operator_ai import design_gallery as gallery

URL = "/api/owner/design-gallery/build"


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setattr(gallery, "root", lambda: tmp_path)
    api = FastAPI()
    api.include_router(gallery.router)
    api.dependency_overrides[gallery._owner] = lambda: {"role": "owner"}
    with TestClient(api) as session:
        yield session


def test_invalid_options_never_start_a_gallery(client, monkeypatch):
    calls = []

    def build(*a, **k):
        calls.append(1)
        return {"ok": True, "pictures": True, "pages": []}

    monkeypatch.setattr(gallery, "build", build)
    for body in ({"page": ["x"], "ok": "yes"}, {"worst": 12}, {"extra": False}, ["page"], "build", 1):
        assert client.post(URL, json=body).status_code == 422
    assert calls == []


def test_render_failure_keeps_gallery_and_releases_lock(client, tmp_path, monkeypatch):
    from pathlib import Path

    summary = {"built": True, "pictures": True, "ok": True, "pages": []}
    (tmp_path / "gallery.json").write_text(json.dumps(summary))
    (tmp_path / "demo-390.png").write_bytes(b"DEMO old")
    attempts = []

    def build(out_dir=None):
        attempts.append(1)
        d = Path(out_dir or tmp_path)
        (d / "demo-390.png").write_bytes(b"DEMO new")
        if len(attempts) == 1:
            raise TimeoutError("DEMO internal path")
        (d / "gallery.json").write_text(json.dumps(summary))
        (d / "index.html").write_text("DEMO complete")
        return summary

    monkeypatch.setattr(gallery, "build", build)
    failed = client.post(URL)
    assert failed.status_code == 503 and "internal" not in failed.text
    assert not gallery._LOCK.locked()
    assert (tmp_path / "demo-390.png").read_bytes() == b"DEMO old"
    assert gallery.load() == summary
    assert client.post(URL, json={}).json() == summary
    assert (tmp_path / "demo-390.png").read_bytes() == b"DEMO new"
    assert (tmp_path / "index.html").read_text() == "DEMO complete"
    assert client.post(URL).status_code == 200 and len(attempts) == 3
    assert not any(p.is_dir() for p in tmp_path.iterdir())
