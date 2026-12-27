"""Two independent connections can open the same workspace during signup."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from operator_ai import db, goals


def test_concurrent_goal_init_keeps_older_workspace_rows(tmp_path):
    path = tmp_path / "DEMO.sqlite"
    with db.use(path):
        db.x(goals.SCHEMA[0])
        db.x("INSERT INTO goal_runs(id, goal) VALUES('demo', 'Keep this plan')")
        assert "goal_id" not in {
            row["name"] for row in db.q("PRAGMA table_info(goal_runs)")
        }
    start = Barrier(4)

    def initialise():
        with db.use(path):
            start.wait(timeout=10)
            goals.init()
            return db.q("SELECT goal,goal_id FROM goal_runs WHERE id='demo'", one=True)

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = [pool.submit(initialise) for _ in range(4)]
        for future in results:
            assert future.result(timeout=20) == {
                "goal": "Keep this plan",
                "goal_id": None,
            }
    with db.use(path):
        for table, field, _ in goals.MIGRATIONS:
            assert [row["name"] for row in db.q(f"PRAGMA table_info({table})")].count(
                field
            ) == 1
