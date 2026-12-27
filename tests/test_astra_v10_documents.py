from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from operator_ai import buyer, db, request_scope, uploads
from tests.test_opus_v7_docx import docx, p


@pytest.fixture
def knowledge(tmp_path, monkeypatch):
    monkeypatch.setattr(buyer, "_kb_dir", lambda: tmp_path)
    monkeypatch.setattr(buyer.tenancy, "current", lambda: {"id": "DEMO"})
    monkeypatch.setattr(db, "audit", lambda *a: None)
    return tmp_path


@pytest.mark.parametrize("threads", [1, 4])
def test_unique(knowledge, threads):
    def save(i):
        return buyer._write_doc("DEMO " + "a" * 55 + str(i), ("DEMO material " * 10) + str(i), "pasted")
    with ThreadPoolExecutor(threads) as pool:
        rows = list(pool.map(save, range(4)))
    assert len(set(r["name"] for r in rows)) == 4
    for i, row in enumerate(rows):
        assert (knowledge / row["name"]).read_text().strip().endswith(str(i))


def test_limit(knowledge):
    text = "DEMO " * (buyer.KB_MAX_CHARS // 5 - 1) + "FINAL"
    assert buyer._write_doc("DEMO A", text, "pasted")["name"] == "DEMO_A.md"
    with pytest.raises(HTTPException):
        buyer._write_doc("DEMO B", text + "X", "pasted")
    assert not (knowledge / "DEMO_B.md").exists()


@pytest.mark.parametrize("data", [
    docx(p("word " * 12500 + "EXCLUDE DEMO LAND")),
    docx(p("DEMO"), **{f"header{i}": p("DEMO heading") for i in range(61)}),
], ids=["long body", "header limit"])
def test_partial_word(data):
    meta = uploads.save("demo", "DEMO.docx", data)
    assert meta.get("partial") and "limit" in uploads.read_note(meta).lower()


def test_csv_size():
    meta = uploads.save("demo", "DEMO.csv", b"spend,leads\n" + b"10,2\n" * 13000)
    answer = request_scope.csv_facts(SimpleNamespace(atts=[meta]), {"username": "demo"})
    assert "too large" in answer and "incomplete" not in answer
