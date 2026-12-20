"""Render recovery must never initiate another purchase or follow a redirect."""
import httpx
import pytest
from operator_ai import higgsfield as hf, media_providers as mp, render_files as files, workspace
from operator_ai.live import net


@pytest.fixture
def reads(monkeypatch):
    calls, responses = [], []

    def read(req):
        calls.append(req)
        return responses.pop(0)

    monkeypatch.setattr(net, "_TRANSPORT", httpx.MockTransport(read))
    monkeypatch.setattr(net, "_SLEEP", lambda _: None)
    return calls, responses


URL = "https://cdn.higgsfield.ai/media/file?signature=DEMO"


def test_delayed_file_only_retries_anonymous_reads(reads, tmp_path):
    calls, responses = reads
    responses.extend([httpx.Response(404), httpx.Response(503), httpx.Response(200, content=b"DEMO")])
    assert mp.download(URL, tmp_path / "image").read_bytes() == b"DEMO"
    assert [r.method for r in calls] == ["GET"] * 3
    assert all("authorization" not in r.headers and "cookie" not in r.headers for r in calls)


def test_checked_storage_ip_preserves_tls_host(monkeypatch, reads):
    calls, responses = reads
    responses.append(httpx.Response(200, content=b"DEMO"))
    monkeypatch.setattr(workspace, "check_pinned", lambda _: (None, "1.1.1.1"))
    assert hf._fetch("https://media.example.org/storage/file") == b"DEMO"
    assert calls[0].url.host == "1.1.1.1"
    assert calls[0].headers["host"] == calls[0].extensions["sni_hostname"] == "media.example.org"


@pytest.mark.parametrize("url", ["http://cdn.higgsfield.ai/file", "https://127.0.0.1/file",
                                 "https://localhost/file", "https://someone@cdn.higgsfield.ai/file",
                                 "https://cdn.higgsfield.ai:4000/file"])
def test_bad_media_address_never_requested(reads, url):
    with pytest.raises(ValueError, match="could not be retrieved"):
        files.retrieve(url)
    assert not reads[0]


@pytest.mark.parametrize("response", [httpx.Response(307, headers={"Location": URL}),
                                      httpx.Response(200, content=b"12345"),
                                      httpx.Response(401)])
def test_reject_large_redirect_or_denied_without_leaking_link(monkeypatch, reads, response, tmp_path):
    calls, responses = reads
    responses.append(response)
    monkeypatch.setattr(files, "MAX_FILE", 4)
    with pytest.raises(ValueError) as exc:
        mp.download(URL, tmp_path / "video")
    assert len(calls) == 1 and "signature" not in str(exc.value)
    assert not (tmp_path / "video").exists()


@pytest.fixture
def job(monkeypatch):
    row = dict(model="image_flare", status="queued", request_id="DEMO-1")
    monkeypatch.setattr(hf, "job", lambda jid: row)
    monkeypatch.setattr(hf, "complete", lambda jid, data: data)
    return row


def test_wait_for_status_and_matching_file(monkeypatch, job):
    polls = []

    def status(verb, path, **kw):
        assert verb == "GET" and path == "/requests/DEMO-1/status"
        polls.append(verb)
        if len(polls) == 1:
            raise hf.HFError("Pending", status=404)
        return dict(status="completed", request_id="DEMO-1", images=[] if len(polls) == 2 else [{"url": URL}])

    monkeypatch.setattr(hf, "_call", status)
    assert hf.poll(1, sleep=lambda _: None)["images"][0]["url"] == URL
    assert len(polls) == 3


def test_different_request_never_fulfilled(monkeypatch, job):
    monkeypatch.setattr(hf, "_call", lambda *a, **kw: dict(status="completed", request_id="DEMO-2"))
    with pytest.raises(hf.HFError, match="different job"):
        hf.poll(1)


def test_no_http_for_invalid_or_final_job(monkeypatch, job):
    monkeypatch.setattr(hf, "_call", lambda *a, **kw: pytest.fail("unexpected request"))
    job["status"] = "completed"
    assert hf.poll(1) is job
    job.update(status="queued", request_id="../jobs")
    with pytest.raises(hf.HFError):
        hf.poll(1)


def test_long_retry_after_stops_instead_of_retrying_early(monkeypatch):
    monkeypatch.setattr(mp, "_hdr", lambda _: {})
    monkeypatch.setattr(hf, "_log", lambda *a, **kw: None)
    monkeypatch.setattr(hf, "_http", lambda *a, **kw: httpx.Response(429, headers={"Retry-After": "90"}))
    with pytest.raises(hf.HFError) as exc:
        hf._call("GET", "/requests/DEMO/status", sleep=lambda _: pytest.fail("unexpected retry"))
    assert exc.value.retry_after == 90


def test_pending_404_cannot_mark_service_unavailable(monkeypatch):
    monkeypatch.setattr(mp, "_hdr", lambda _: {})
    monkeypatch.setattr(hf, "_set_state", lambda _: pytest.fail("temporary 404 changed service health"))
    monkeypatch.setattr(hf, "_http", lambda *a, **kw: httpx.Response(404))
    with pytest.raises(hf.HFError) as exc:
        hf._call("GET", "/requests/DEMO/status")
    assert exc.value.status == 404 and exc.value.retryable
