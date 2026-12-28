from operator_ai import member_memory as mm, memory_facts as mf
from tests.audit596_kit import client


def test_scoped_goals():
    user = "demo-v11"
    one = mm.save(user, "fact", "my DEMO test goal is to hit £12k a month by April for DEMO Peak Studio", "added")
    two = mm.save(user, "goal", "I want to hit £20k/mo with a £2", "added", key="goal")
    for value in ("£12k a month by April", "£15k a month by June"):
        mf.save(user, "my Q2 goal: hit " + value)
        rows = mm.list_(user)
        assert len(rows) == 3
        row, = [x for x in rows if x["id"] not in (one, two)]
        assert row["kind"] == "goal" and value in row["text"]
        assert mm._head(user, "goal", "goal:q2")["id"] == row["id"]
    assert mm.delete(user, row["id"])
    assert {x["id"] for x in mm.list_(user)} == {one, two}


def test_cache():
    c = client("owner")
    try:
        for path in ("", "/all", "/style"):
            r = c.get("/api/mbang/agent/memory" + path)
            assert r.status_code == 200 and "no-store" in r.headers.get("cache-control", "")
    finally:
        c.__exit__(None, None, None)


def test_auto_goal_scopes_and_legacy_lineage():
    from operator_ai import db
    name = "demo-legacy-v11"
    for subject, key in (("Q2 goal", "goal:q2"), ("Q3 goal", "goal:q3"), ("goal for April", "goal:april"),
                         ("annual goal", "goal:annual"), ("goal for DEMO Peak Studio", "goal:demo peak studio")):
        line = f"My {subject} is to book 20 calls"
        assert mf.storage_key(line) == key
        assert mm.extract(line, name) == [("goal", line, key)]
    assert mf.storage_key("my main goal is to book 8 calls") == "goal"
    assert mf.storage_key("my goal is to book 8 calls for DEMO Peak Studio") != "goal"
    old = mm.save(name, "fact", "my Q3 goal: 12 calls", "added")
    new = mm.save(name, "goal", "my Q2 goal: 10 calls", "added", key="goal")
    db.x("UPDATE member_memory SET lineage=?, superseded_by=? WHERE id=?", (new, new, old))
    assert mm.delete(name, new)
    assert db.q("SELECT id FROM member_memory WHERE id=?", (old,), one=True)
