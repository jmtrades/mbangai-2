"""Regression: the amount-continuation pattern in meaning_guard once contained literal backspace characters (an escaping slip
turned \\b into \\x08), so a unit after a protected price ("per month") was never part of the protected span. These tests pin
the intended continuation and forbid control characters in source files, where they silently break regular expressions."""
import pathlib
import pytest
from operator_ai import meaning_guard as M

ROOT = pathlib.Path(__file__).resolve().parents[1]

@pytest.mark.parametrize("text,want", [
    ("1,500 per month", "1,500 per month"),
    (",500/mo", ",500/mo"),
    ("k/mo", "k/mo"),
    (".5k a month", ".5k a month"),
    (" per week.", " per week"),
    (", but never", ""),          # trailing punctuation is not part of an amount
    (" and more", ""),            # nor a bare space before an unrelated word
])
def test_amount_continuation_covers_digits_suffix_and_unit_only(text, want):
    m = M._EXTEND.match(text)
    assert (m.group(0) if m else "") == want

def test_no_control_characters_in_source_files():
    bad = []
    for d in ("operator_ai", "tests", "scripts"):
        for p in (ROOT / d).rglob("*.py"):
            b = p.read_bytes()
            if any(c in b for c in (b"\x08", b"\x0b", b"\x0c", b"\x00")): bad.append(str(p.relative_to(ROOT)))
    assert not bad, f"control characters in source (likely a mangled escape such as \\b): {bad}"
