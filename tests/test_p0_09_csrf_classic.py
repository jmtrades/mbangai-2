"""P0-09 follow-up: the CSRF guard refuses a signed-in write that doesn't repeat the opai_csrf cookie in X-CSRF-Token. The web app
sends it (web/src/lib/csrf.ts), but the owner-only classic page (operator_ai/static/index.html, served at /classic/ and as the
fallback for / when the web bundle is missing) has its own request helper and sent nothing, so every write from it was refused.
The test client echoes the token by itself (tests/conftest.py), so only a check of the page's own script can see this."""
import re
from pathlib import Path

PAGE = Path(__file__).resolve().parents[1] / "operator_ai" / "static" / "index.html"


def _writes(src):
    """Every fetch(...) call in the page that can send a write."""
    return [m.group(0) for m in re.finditer(r"fetch\([^;]*?method\s*:\s*[\"'](?:POST|PUT|PATCH|DELETE)[\"'][^;]*", src)]


def test_every_write_the_classic_page_makes_carries_the_token():
    src = PAGE.read_text(encoding="utf-8")
    writes = _writes(src)
    assert writes, "the classic page no longer writes through fetch: update this test to its new request helper"
    for w in writes:
        assert "X-CSRF-Token" in w, f"a classic-page write without the CSRF header is refused 403 when signed in: {w[:160]}"
    assert re.search(r"opai_csrf=\(\[\^;\]\+\)|opai_csrf=", src), "the page never reads the opai_csrf cookie"


def test_the_classic_page_token_reader_matches_the_guard():
    from operator_ai import csrf_guard
    src = PAGE.read_text(encoding="utf-8")
    assert csrf_guard.COOKIE + "=" in src and csrf_guard.HEADER.lower() == "x-csrf-token"
