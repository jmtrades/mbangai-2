"""Scenario matrix, route sweep, shard b: every registered HTTP route as free_unpaid.

The sweep itself lives in tests/test_massive_scenario_matrix.py (route_role_fuzz); it is split over four files, one role
each, only because the four roles together take the whole 300 s per-file cap. Shards a, c, d run the other roles."""
import pytest

from tests import test_massive_scenario_matrix as M

MINE = ('free_unpaid',)


@pytest.mark.parametrize("role", MINE)
def test_route_role_fuzz_matrix(role, monkeypatch):
    M.route_role_fuzz(role, monkeypatch)


def test_the_four_shards_cover_every_role_exactly_once():
    from tests import test_massive_scenario_matrix_routes_a as shard_a
    from tests import test_massive_scenario_matrix_routes_c as shard_c
    from tests import test_massive_scenario_matrix_routes_d as shard_d
    assert sorted(MINE + shard_a.MINE + shard_c.MINE + shard_d.MINE) == sorted(M.ROLES) and len(M.ROLES) == 4
