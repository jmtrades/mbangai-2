from io import BytesIO
import subprocess
import zipfile

import pytest

from operator_ai import build_kit, deliverable_export as export, mbang, system_builder


@pytest.mark.parametrize("name, expected", [
    ("DEMO Forest", 2), ("DEMO F", None), ("DEMO", None), ("DEMO Lake", None), ("latest", 1),
])
def test_pick(name, expected, monkeypatch):
    docs = [{"id": 1, "title": "DEMO River proposal"}, {"id": 2, "title": "DEMO Forest proposal"}]
    monkeypatch.setattr(mbang, "deliverables", lambda *a, **kw: docs)
    got = export.pick(f"Export my {name} proposal as a PDF", {"role": "owner"})
    assert (got or {}).get("id") == expected


def test_list_formats():
    blocks = export.md_blocks("1. alpha\n    2. beta\n- [x] DEMO finished\n- [ ] pending", "DEMO")
    assert ("li", "alpha") in blocks and ("check", "pending") in blocks
    assert blocks[2][1].indent > blocks[1][1].indent
    with zipfile.ZipFile(BytesIO(build_kit.docx_bytes(blocks, "DEMO"))) as z:
        xml = z.read("word/document.xml").decode()
    assert all(x in xml for x in ("1. alpha", "2. beta", "☑", "☐"))
    pdf = build_kit.pdf_bytes(blocks, "DEMO", cta=False)
    body = subprocess.check_output(["pdftotext", "-", "-"], input=pdf).decode()
    for x in ("1. alpha", "2. beta", "[x] DEMO finished", "[ ] pending"):
        assert x in body
    preview = system_builder.preview_html({"title": "DEMO"}, blocks)
    assert b"&#9745;" in preview and b"&#9744;" in preview and b"2. beta" in preview


def test_unicode_fallback(monkeypatch):
    monkeypatch.setattr(mbang, "deliverable", lambda i: {"title": "DEMO", "markdown": "مرحبا DEMO"})
    monkeypatch.setattr(system_builder, "save", lambda *args: {"id": 1})
    result = export.export({"role": "owner"}, {"id": 1})
    assert {f["fmt"] for f in result["files"]} == {"DOCX", "Preview"}
