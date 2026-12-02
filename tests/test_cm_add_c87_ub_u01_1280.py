"""Addendum c87a9f85 U-01 at 1280 px: member pages have no horizontal overflow (split from tests/test_cm_add_c87_ub.py, B-03:
CI 300 s per-file cap; the shared server is tests/_c87_member.py)."""
import pytest

from tests import _c87_member as _m


@pytest.fixture(scope="module")
def msrv():
    s = _m.start_member_server()
    yield s
    s.close()


@pytest.mark.timeout(900)
def test_u01_member_pages_have_no_horizontal_overflow_at_1280(msrv, monkeypatch):
    _m.overflow(msrv, monkeypatch, "w1280", 1280, 800)
