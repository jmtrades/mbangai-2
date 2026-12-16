"""Scenario matrix, route sweep, shard d: every registered HTTP route as owner.

The sweep itself lives in tests/test_massive_scenario_matrix.py (route_role_fuzz); it is split over four files, one role
each, only because the four roles together take the whole 300 s per-file cap. Shards a, b, c run the other roles."""
import pytest

from tests import test_massive_scenario_matrix as M

MINE = ('owner',)


@pytest.mark.parametrize("role", MINE)
def test_route_role_fuzz_matrix(role, monkeypatch):
    M.route_role_fuzz(role, monkeypatch)


def test_the_four_shards_cover_every_role_exactly_once():
    from tests import test_massive_scenario_matrix_routes_a as shard_a
    from tests import test_massive_scenario_matrix_routes_b as shard_b
    from tests import test_massive_scenario_matrix_routes_c as shard_c
    assert sorted(MINE + shard_a.MINE + shard_b.MINE + shard_c.MINE) == sorted(M.ROLES) and len(M.ROLES) == 4
