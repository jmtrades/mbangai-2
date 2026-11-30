"""Linux review of db3f5bf5, item 3: POST /api/mbang/agent/uploads took the EICAR test file (200) and showed it back in `excerpt`.

A file holding a listed malware signature (operator_ai/upload_guard.py) is refused with 400 on every upload path, nothing is kept on
disk or in a table, and no answer repeats the bytes. This is a refusal list, not antivirus (the module says so).

The signature is assembled from parts here too: the repository must never hold it whole, or a scanner quarantines the checkout."""
import base64, io, zipfile

import pytest
from fastapi.testclient import TestClient

from operator_ai import upload_guard, uploads
from tests.test_api_exec import app, owner  # noqa: F401

SIG = ("X5O!P%@AP[4" + chr(92) + "PZX54(P^)7CC)7}$" + "EICAR" + "-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*").encode("ascii")
MARK = "EICAR-STANDARD"   # a piece no honest refusal would contain
UP = "/api/mbang/agent/uploads"


def _docx(text):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", f"<w:document><w:body><w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:body></w:document>")
    return b.getvalue()


def _files(user):
    return sorted(p.name for p in uploads._dir(user).iterdir())


def test_the_list_holds_the_standard_test_file_and_the_source_does_not():
    assert len(SIG) == 68 and upload_guard.match(SIG) == "EICAR test file"
    assert upload_guard.match(b"x" * 500 + SIG + b"y" * 500) and upload_guard.match(SIG.decode()) and not upload_guard.match(b"plain notes")
    assert not upload_guard.match(SIG[:-1]) and not upload_guard.match(b"") and not upload_guard.match(None)
    import pathlib
    for f in (upload_guard.__file__, __file__):
        assert SIG not in pathlib.Path(f).read_bytes(), f"{f} holds the signature whole"
    assert MARK not in upload_guard.MSG and "X5O" not in upload_guard.MSG


def test_check_file_finds_a_signature_across_a_chunk_boundary(tmp_path):
    p = tmp_path / "big.bin"
    for cut in (1, 30, 67):   # the signature straddles the 4096-byte boundary at every kind of offset
        p.write_bytes(b"a" * (4096 - cut) + SIG + b"b" * 5000)
        with pytest.raises(upload_guard.KnownBad): upload_guard.check_file(p, chunk=4096)
    p.write_bytes(b"a" * 20000); upload_guard.check_file(p, chunk=4096)


@pytest.mark.parametrize("name,ctype", [("eicar.txt", "text/plain"), ("notes.md", ""), ("eicar.com.txt", ""), ("page.html", "text/html"), ("deck.pdf", "application/pdf")])
def test_save_refuses_and_keeps_nothing(name, ctype):
    user = "kb-" + name.replace(".", "-")
    before = _files(user)
    for body in (SIG, b"Call notes from Tuesday.\n" + SIG + b"\nNext steps: follow up."):
        with pytest.raises(uploads.UploadError) as e: uploads.save(user, name, body, ctype)
        assert str(e.value) == upload_guard.MSG and MARK not in str(e.value)
    assert _files(user) == before


def test_save_refuses_a_signature_inside_a_word_file_and_removes_the_stored_copy():
    user = "kb-docx"
    body = _docx(SIG.decode())
    assert SIG not in body                       # compressed: only the text read out of it shows the signature
    with pytest.raises(uploads.UploadError) as e: uploads.save(user, "brief.docx", body, "")
    assert str(e.value) == upload_guard.MSG and _files(user) == []


def test_streamed_video_with_a_signature_is_refused_before_the_probe(monkeypatch):
    from operator_ai import video_ads
    monkeypatch.setattr(video_ads, "probe", lambda p: pytest.fail("a refused file must not reach ffprobe"))
    user = "kb-video"; tmp = uploads._dir(user) / ".in-test"
    tmp.write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 3000 + SIG + b"\x00" * 3000)
    with pytest.raises(uploads.UploadError) as e: uploads.save_video(user, "ad.mp4", tmp)
    assert str(e.value) == upload_guard.MSG and _files(user) == []


def test_a_clean_file_is_still_saved_and_read():
    r = uploads.save("kb-clean", "notes.txt", b"Show rate was 42 percent this week. EICAR is the name of a test, said in words.", "text/plain")
    assert r["kind"] == "text" and r["words"] > 5 and "42 percent" in r["excerpt"]
    assert uploads.load("kb-clean", r["id"])["text"].startswith("Show rate")


def test_http_agent_upload_answers_400_and_never_echoes(app):  # noqa: F811
    c, _ = owner(app)
    assert TestClient(app).post(f"{UP}?name=eicar.txt", content=SIG).status_code == 401
    for name, body, ctype in (("eicar.txt", SIG, "text/plain"), ("eicar.com", SIG, "application/octet-stream"), ("notes.txt", b"hello\n" + SIG, "text/plain"),
                              ("brief.docx", _docx(SIG.decode()), "application/octet-stream"), ("clip.mp4", b"\x00" * 64 + SIG, "video/mp4")):
        r = c.post(f"{UP}?name={name}", content=body, headers={"content-type": ctype})
        assert r.status_code == 400, (name, r.status_code, r.text[:200])
        assert MARK not in r.text and "X5O" not in r.text and "excerpt" not in r.text, (name, r.text[:200])
        assert "known malware test signature" in r.json()["detail"]
    ok = c.post(f"{UP}?name=notes.txt", content=b"Booked 10 calls, 4 showed.", headers={"content-type": "text/plain"})
    assert ok.status_code == 200 and ok.json()["excerpt"] == "Booked 10 calls, 4 showed."


def test_http_other_upload_doors_refuse_too(app):  # noqa: F811
    c, _ = owner(app)
    b64 = base64.b64encode(b"week,booked\n" + SIG + b"\n").decode()
    doors = [("/api/uploads", {"name": "numbers.csv", "data_b64": b64}),
             ("/api/workspace/files", {"name": "numbers.csv", "text": "week,booked\n" + SIG.decode()}),
             ("/api/tenant/kb/upload", {"name": "numbers.csv", "b64": b64}),
             ("/api/agentpc/files/upload", {"name": "numbers.csv", "b64": b64})]
    seen = 0
    for path, body in doors:
        r = c.post(path, json=body)
        if r.status_code in (403, 404): continue   # this account's plan has no such door: nothing was accepted, which is the point
        seen += 1
        assert r.status_code == 400, (path, r.status_code, r.text[:200])
        assert MARK not in r.text and "X5O" not in r.text, (path, r.text[:200])
    assert seen >= 3, f"only {seen} of {len(doors)} upload doors were reachable: too few for this test to mean anything (4 of 4 on 2026-11-30)"
