"""Audit 1 Nov: wrong-typed chat/voice fields are a 4xx, never a 500."""
import pytest
from fastapi import HTTPException
from operator_ai import validate as V

def _parse(p):
    text = V.s(p, "text", maxlen=60000).strip()
    ups = [x for x in (V.i({"id": v}, "id", label="upload_ids") for v in V.l(p, "upload_ids")) if x is not None][:5]
    return text, ups

def test_good_input():
    assert _parse({"text": " hi ", "upload_ids": ["3", 4]}) == ("hi", [3, 4])

@pytest.mark.parametrize("p", [{"text": {"a": 1}}, {"text": ["x"]}, {"text": "x", "upload_ids": "12"}, {"text": "x", "upload_ids": ["abc"]}, {"text": "x", "upload_ids": [{}]}])
def test_bad_types_are_4xx(p):
    with pytest.raises(HTTPException) as e: _parse(p)
    assert 400 <= e.value.status_code < 500

def test_routes_use_validation():
    src = open(__import__("operator_ai.api_v3", fromlist=["x"]).__file__).read()
    assert '(p.get("text") or "").strip()' not in src
