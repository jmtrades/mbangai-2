"""A scanned (image-only) PDF is read page-by-page with the vision model instead of coming back empty."""
import shutil, sys
import pytest
from PIL import Image, ImageDraw


def _scan_pdf(path):
    i = Image.new("RGB", (900, 600), "white"); ImageDraw.Draw(i).multiline_text((40, 40), "Scanned sales page text", fill="black"); i.save(path)
    return open(path, "rb").read()


@pytest.mark.skipif(sys.platform == "win32" and not shutil.which("pdftoppm"),
                    reason="needs poppler (pdftoppm) to turn a PDF page into an image; the production image installs poppler-utils, this Windows machine has none")
def test_scanned_pdf_is_read_with_vision(tmp_path, monkeypatch):
    from operator_ai import uploads, llm
    b = _scan_pdf(tmp_path / "s.pdf")
    assert len(uploads._pdf(b).split()) == 0 and len(uploads._pdf_pages(b)) == 1
    monkeypatch.setattr(llm, "real_available", lambda: True)
    seen = {}
    def fake_vision(sys, prompt, images, max_tokens=900, temperature=0.2):
        seen["n"] = len(images); return "TEXT ON IMAGE: " + " ".join(["word"] * 40)
    monkeypatch.setattr(llm, "vision", fake_vision)
    r = uploads.save("scan-test", "s.pdf", b, "application/pdf")
    assert seen["n"] == 1 and r["words"] >= 40 and r["kind"] == "doc"


def test_scanned_pdf_without_ai_says_so(tmp_path, monkeypatch):
    from operator_ai import uploads, llm
    monkeypatch.setattr(llm, "real_available", lambda: False)
    r = uploads.save("scan-test", "s.pdf", _scan_pdf(tmp_path / "s.pdf"), "application/pdf")
    assert r["words"] == 0 and "scan" in r["note"]
