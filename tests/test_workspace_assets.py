"""Member assets stay private even when the bundle is already compressed in memory."""
import asyncio
import errno
import gzip
import re

import pytest
from fastapi.testclient import TestClient
from starlette.requests import Request
from starlette.responses import FileResponse

from operator_ai import storage_guard, web_assets
from tests.test_api_exec import app, owner  # noqa: F401


def _get(**headers):
    return Request({
        "type": "http", "method": "GET", "path": "/preview/assets/",
        "headers": [(name.encode(), value.encode()) for name, value in headers.items()],
    })


def test_reused_bytes_have_fresh_privacy_headers_and_invalidate_on_replace(tmp_path):
    path = tmp_path / "chunk-BbC_d-Z8.js"
    path.write_bytes(b"abc" * 4000)
    req = _get(**{"accept-encoding": "br, gzip"})
    private = {"Cache-Control": "private", "Vary": "Cookie"}
    a = web_assets.bundle_response(path, req, private)
    assert gzip.decompress(a.body) == path.read_bytes()
    assert a.headers["content-encoding"] == "gzip"
    assert int(a.headers["content-length"]) == len(a.body)
    assert set(a.headers["vary"].split(", ")) == {"Cookie", "Accept-Encoding"}
    hits = web_assets._gzip.cache_info().hits
    b = web_assets.bundle_response(path, req, {"Cache-Control": "public"})
    assert web_assets._gzip.cache_info().hits == hits + 1
    assert b.headers["vary"] == "Accept-Encoding"
    assert b.headers["cache-control"] == "public" and a.headers["cache-control"] == "private"
    replacement = tmp_path / "new"
    replacement.write_bytes(b"xyz" * 4000)
    replacement.replace(path)
    c = web_assets.bundle_response(path, req, private)
    assert gzip.decompress(c.body) == path.read_bytes() and c.body != a.body


@pytest.mark.parametrize("headers", [
    {}, {"accept-encoding": "br, gzip;q=0"}, {"accept-encoding": "gzip", "range": "bytes=0-2"},
    {"accept-encoding": "gzip", "if-none-match": '"v1"'},
])
def test_other_encodings_ranges_and_conditions_use_file_response(tmp_path, headers):
    path = tmp_path / "styles-ZX8H23V2.css"
    path.write_bytes(b"abc" * 4000)
    assert isinstance(web_assets.bundle_response(path, _get(**headers), {}), FileResponse)


def test_html_and_unversioned_assets_never_enter_byte_cache(tmp_path):
    for name in ("index-ABCDEFGH.html", "config.js", "sw.js", "data-12345678.json"):
        path = tmp_path / name
        path.write_bytes(b"abc" * 4000)
        result = web_assets.bundle_response(path, _get(**{"accept-encoding": "gzip"}), {})
        assert isinstance(result, FileResponse)


def test_cached_workspace_bundle_does_not_bypass_sign_out(app):
    signed_in, _ = owner(app)
    url = re.search(r'src="(/preview/assets/app-[^"]+\.js)"', signed_in.get("/").text)[1]
    req = {"accept-encoding": "gzip"}
    protected = signed_in.get(url, headers=req)
    assert protected.status_code == 200
    assert protected.headers["content-encoding"] == "gzip"
    assert "private" in protected.headers["cache-control"]
    assert {"cookie", "accept-encoding"} <= {v.lower().strip() for v in protected.headers["vary"].split(",")}
    assert TestClient(app).get(url, headers=req).status_code == 404
    assert signed_in.post("/api/auth/logout").is_success
    assert signed_in.get(url, headers=req).status_code == 404


@pytest.mark.parametrize("started", [False, True])
def test_disk_exhaustion_never_starts_a_second_response(started):
    events = []

    async def fail(scope, receive, send):
        if started:
            await send({"type": "http.response.start", "status": 200, "headers": []})
        raise OSError(errno.ENOSPC, "No space left on device")

    async def capture(event):
        events.append(event)

    call = storage_guard._StorageGuard(fail)({"type": "http", "method": "GET", "path": "/"}, None, capture)
    if started:
        with pytest.raises(OSError):
            asyncio.run(call)
    else:
        asyncio.run(call)
    assert [m["status"] for m in events if m["type"] == "http.response.start"] == [200 if started else 507]
