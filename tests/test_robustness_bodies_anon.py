"""No request shape may produce a 5xx: every write route with every junk body, role = None.
Split out of tests/test_robustness.py (one role per file) so each stays inside the 300 s per-file cap."""
from tests import test_robustness as R


def test_no_5xx_on_wrong_shaped_bodies_anon():
    R.no_5xx_on_wrong_shaped_bodies(None)


def test_every_role_has_its_own_file():
    from pathlib import Path
    here = Path(__file__).parent
    for role in R.BODY_ROLES:
        f = here / f"test_robustness_bodies_{role or 'anon'}.py"
        assert f.is_file() and f"no_5xx_on_wrong_shaped_bodies({role!r})" in f.read_text(encoding="utf-8"), f.name
    assert len(list(here.glob("test_robustness_bodies_*.py"))) == len(R.BODY_ROLES)
