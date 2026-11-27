"""No request shape may produce a 5xx: every write route with every junk body, role = 'student'.
Split out of tests/test_robustness.py (one role per file) so each stays inside the 300 s per-file cap."""
from tests import test_robustness as R


def test_no_5xx_on_wrong_shaped_bodies_student():
    R.no_5xx_on_wrong_shaped_bodies('student')
