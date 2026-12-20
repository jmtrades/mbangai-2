"""Read-only provider checks must prove what they claim. No external calls."""
import base64
from concurrent.futures import ThreadPoolExecutor
import json
import time
import pytest

from operator_ai import connections, higgsfield as H
from operator_ai.live import ghl_http
from tests.test_higgsfield_layer import keys, R, _sign, _card  # noqa: F401


@pytest.mark.parametrize("answer,expected", [
    ({}, False), ([], False), ({"location": None}, False), ({"location": {"name": "Studio"}}, False),
    ({"location": {"id": "requested"}, "error": "unauthorized"}, False),
    ({"location": {"id": "requested"}, "success": False}, False),
    ({"location": {"id": "other"}}, False), ({"location": {"id": "requested"}}, True)
])
def test_verify_exact_ghl_location(monkeypatch, answer, expected):
    monkeypatch.setattr(ghl_http, "call", lambda *a, **k: (200, answer))
    ok, message = connections._t_ghl({"location_id": "requested", "private_token": "test"})
    assert ok is expected and "requested" not in message


@pytest.mark.parametrize("code,body,want", [
    (200, {"time_series": []}, "usage_verified"), (200, {}, "unexpected_response"), (401, {}, "invalid_credentials"),
    (403, {}, "usage_unavailable"), (429, {}, "rate_limited"), (503, {}, "unavailable")
])
def test_higgsfield_usage_only(keys, monkeypatch, code, body, want):
    def http(method, url, **kw):
        assert method == "GET" and url.endswith("/models/usage") and kw["allow_redirects"] is False
        return R(code, body)
    monkeypatch.setattr(H, "_http", http)
    assert H.usage_check() == {"ok": want == "usage_verified", "state": want}


def test_progress_and_download_retry(keys, monkeypatch):
    import httpx
    from operator_ai import workspace
    from operator_ai.live import net

    reads, cleanups = [], []

    def cleanup(method, url, **kw):
        cleanups.append((method, url))
        return R(200)

    monkeypatch.setattr(H, "_http", cleanup)

    def download(request):
        assert request.method == "GET" and request.url.host == "1.1.1.1"
        assert request.headers["host"] == request.extensions["sni_hostname"] == "example.org"
        assert "authorization" not in request.headers and "cookie" not in request.headers
        reads.append(request.url.path)
        return httpx.Response(503) if len(reads) <= 3 else httpx.Response(200, content=b"output")

    monkeypatch.setattr(workspace, "check_pinned", lambda _: (None, "1.1.1.1"))
    monkeypatch.setattr(net, "_TRANSPORT", httpx.MockTransport(download))
    monkeypatch.setattr(net, "_SLEEP", lambda _: None)
    raw = b"webhook-test-fixture"
    monkeypatch.setenv("OPERATOR_HIGGSFIELD_WEBHOOK_SECRET", "whsec_" + base64.b64encode(raw).decode())
    H._save_job({"id": "one", "request_id": "r1", "status": "queued", "card": "card", "member": "m", "model": "image_flare"})
    def send(status):
        body = json.dumps({"request_id": "r1", "status": status, "images": [{"url": "https://example.org/sample"}]}).encode()
        return H.webhook(_sign(raw, "evt_" + status, int(time.time()), body), body)
    assert send("in_progress") == (200, "pending")
    assert H.job("one")["status"] == "queued"
    with pytest.raises(H.HFError):
        send("completed")
    assert H.job("one")["status"] == "queued"
    assert reads == ["/sample"] * 3
    assert cleanups == []
    monkeypatch.setattr(H, "store_asset", lambda *a, **kw: {"id": "a1"})
    assert send("completed") == (200, "ok")
    assert send("completed") == (200, "duplicate")
    assert H.job("one")["assets"] == ["a1"]
    assert reads == ["/sample"] * 4
    assert cleanups == [("DELETE", H.API + "/requests/r1")]


def test_poller_and_webhook_race(keys, monkeypatch):
    calls = []
    def fetch(url):
        calls.append(url)
        time.sleep(0.05)
        return b"output"
    monkeypatch.setattr(H, "store_asset", lambda *a, **kw: {"id": "a1"})
    monkeypatch.setattr(H, "_http", lambda *a, **kw: R(200))
    H._save_job({"id": "two", "request_id": "r2", "status": "queued", "card": "card", "member": "m", "model": "image_flare"})
    d = {"request_id": "r2", "status": "completed", "images": [{"url": "https://example.org/test"}]}
    with ThreadPoolExecutor(max_workers=6) as workers:
        results = list(workers.map(lambda _: H.complete("two", d, fetch=fetch), range(12)))
    assert len(calls) == 1 and all(j["status"] == "completed" for j in results)


def test_partial_batch_settles_only_accepted_work(keys, monkeypatch):
    card = _card(keys, monkeypatch, "1.50", n=2)
    replies = iter([{"request_id": "r1"}, {}])
    monkeypatch.setattr(H, "_call", lambda *a, **kw: next(replies))
    monkeypatch.setattr(H, "_http", lambda *a, **kw: R(200))
    with pytest.raises(H.HFError):
        H.approve(card["id"], "m1")
    saved = H._read("cards.json", {})[card["id"]]
    assert len(saved["jobs"]) == 1 and saved["state"] == "partial"
    monkeypatch.setattr(H, "store_asset", lambda *a, **kw: {"id": "a1"})
    H.complete(saved["jobs"][0], {"status": "completed", "images": [{"url": "https://example.org/test"}]}, fetch=lambda _: b"output")
    assert H._caps()["members"]["m1"] == 1.5 and not H._caps()["reserved"]


def test_split_higgsfield_settings(monkeypatch):
    from operator_ai import media_providers as mp
    fields = {"HIGGSFIELD_API_KEY": "test-id", "HIGGSFIELD_API_SECRET": "test-value"}
    monkeypatch.setattr(mp, "_secret", lambda k: fields.get(k, ""))
    assert mp.credentials() == "test-id:test-value"
    fields["HIGGSFIELD_API_KEY"] = "combined:format"
    assert mp.credentials() == "combined:format"
