"""Additional DEMO upload checks. Use the repository's isolated fixtures. Model calls replaced."""

import io
import json
import zipfile
import subprocess
import pytest
from PIL import Image
from operator_ai import llm, member_method
from tests.test_chat_media_edits import chat, post, photo  # noqa: F401

API = "/api/assistant/agent/uploads"
MARK = "DEMO Alpine Cup"
LABELS = "Headline: DEMO Alpine Cup\nColor: Green\nPrice: $48\nShop: Online\nSize: Small\nMaterial: Ceramic\nOrigin: UK"


def pdf():
    content = f"BT /F1 14 Tf 80 710 Td ({MARK}) Tj ET\n".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length %d >>\nstream\n" % len(content) + content + b"endstream",
    ]
    raw = b"%PDF-1.4\n"
    offsets = []
    for index, body in enumerate(objects, 1):
        offsets.append(len(raw))
        raw += b"%d 0 obj\n" % index + body + b"\nendobj\n"
    at = len(raw)
    return (
        raw
        + b"xref\n0 6\n0000000000 65535 f \n"
        + b"".join(b"%010d 00000 n \n" % x for x in offsets)
        + b"trailer\n<< /Root 1 0 R /Size 6 >>\nstartxref\n%d\n%%%%EOF\n" % at
    )


def data(ext):
    if ext == "pdf":
        return pdf()
    buf = io.BytesIO()
    if ext == "docx":
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr(
                "[Content_Types].xml",
                '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>',
            )
            z.writestr(
                "_rels/.rels",
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>',
            )
            z.writestr(
                "word/document.xml",
                f'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>{MARK}</w:t></w:r></w:p></w:body></w:document>',
            )
    else:
        im = Image.open(io.BytesIO(photo((45, 99, 11))))
        im.save(buf, format=ext.upper())
    return buf.getvalue()


@pytest.mark.parametrize("ext", ["pdf", "docx", "png", "jpeg", "webp"])
def test_upload_to_chat(chat, monkeypatch, ext):
    seen = []

    def answer(guidance, system, user, **kw):
        if isinstance(user, dict):
            assert user["material"]["photo_reading"] == LABELS
            seen.append(
                dict(
                    current_request=user["question"],
                    attachment_data=user["material"]["photo_reading"],
                )
            )
        else:
            seen.append(json.loads(user))
        return "The name is DEMO Alpine Cup.", {}

    monkeypatch.setattr(llm, "real_available", lambda: True)
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(llm, "vision", lambda *a, **kw: LABELS)
    monkeypatch.setattr(member_method, "writer_chat", answer)
    resp = chat.post(API + "?name=DEMO." + ext, content=data(ext))
    assert resp.status_code == 200
    if ext not in ("pdf", "docx"):
        assert "850×860" in resp.json()["label"]
    q = "What product name appears in the attached file?"
    _, m = post(chat, q, [resp.json()["id"]])
    assert seen and seen[-1]["current_request"] == q
    assert MARK in seen[-1]["attachment_data"]
    assert MARK in m["text"] and "transcript" not in m["text"]


@pytest.mark.parametrize(
    "ext,mime",
    [("m4v", "video/x-m4v"), ("mov", "video/quicktime"), ("mp4", "video/mp4")],
)
def test_streamed_file(chat, tmp_path, ext, mime):
    src = tmp_path / ("DEMO." + ext)
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=720x720:rate=24:duration=3",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-f",
            "mov" if ext == "mov" else "mp4",
            str(src),
        ],
        check=True,
    )
    r = chat.post(
        API + "?original=true&name=" + src.name,
        headers={"Content-Type": mime},
        content=src.read_bytes(),
    )
    assert r.status_code == 200
    info = r.json()
    assert info["video"] and info["ext"] == ext and abs(info["secs"] - 3) < 0.1
    assert chat.get(API + "/" + info["id"]).content == src.read_bytes()
