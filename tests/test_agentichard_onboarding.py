"""agentichard: onboarding action safety (milestones once under concurrent onboarding)."""

def test_onboarding_milestones_once_under_race(monkeypatch):
    import threading
    from operator_ai import retrieval
    monkeypatch.setattr(retrieval, "recall", lambda *a, **k: [])   # the race is in assign(); skip index build
    from operator_ai import db
    from operator_ai.agents import onboarding as ON
    db.init()
    db.x("CREATE TABLE IF NOT EXISTS coach_tasks(id INTEGER PRIMARY KEY, coach TEXT, student_id INTEGER, title TEXT, status TEXT DEFAULT 'open', ts REAL)")
    intake = {"name": "Race Test (demo)", "email": "race.onb@example.org", "niche": "fitness", "offer": "coaching", "goal": "first client", "demo": 1}
    ts = [threading.Thread(target=lambda: ON.run(dict(intake))) for _ in range(4)]
    [t.start() for t in ts]; [t.join() for t in ts]
    sids = [r["id"] for r in db.q("SELECT id FROM students WHERE email=?", ("race.onb@example.org",))]
    assert sids
    for sid in sids:
        assert db.q("SELECT COUNT(*) n FROM coach_tasks WHERE student_id=? AND title='Day 30 review'", (sid,), one=True)["n"] == 1
