"""Client packs must stay with the selected profile, even after a new chat or another build."""
import json
import time

import pytest
from fastapi.testclient import TestClient

from operator_ai import client_build, client_forecast, client_memory, db, fulfilment_state as state, tenancy
from operator_ai.agents import fulfilment
from tests.test_api_exec import app, owner  # noqa: F401


@pytest.mark.parametrize("obs, label, measured", [
    ((0, 0, 0), None, None), ((30, 0, 0), "Attendance", "0 of 30 (0.0%)"),
    ((80, 24, 6), "Attendance", "24 of 80 (30.0%)"), ((30, 28, 1), "Close", "1 of 28 (3.6%)"),
    ((40, 38, 26), None, "38 of 40 (95.0%)"),
])
def test_only_observed_conversions_in_diagnosis(obs, label, measured):
    raw = {"observations": dict(zip(("booked", "attended", "sales"), obs)), "model": {"show_rate": .01}}
    result = client_forecast.diagnose(client_forecast.validated(raw))
    assert result["all_below"] == ([label] if label else [])
    if measured:
        assert measured in [s["observed"] for s in result["stages"]]
    else:
        assert result["metrics"] == {}
    if obs[1] == 0:
        assert "close_rate" not in result["metrics"]
    assert "SOP" not in str(result) and "course" not in str(result)


def test_assumptions_are_never_diagnosed_as_real_results():
    baseline = client_forecast.diagnose(client_forecast.validated({"model": {"book_rate": .01}}))
    assert baseline["metrics"] == {} and baseline["stages"] == [] and "Record" in baseline["next_step"]
    small = client_forecast.diagnose(client_forecast.validated({"metrics": {"show_rate": .35}}))
    assert "first check" in small["bottleneck"] and "35.0%" in small["bottleneck"]
    assert fulfilment.money_model(1000, 100, 1, 1, 1, 0)["expected"]["leads"] == 10


@pytest.mark.parametrize("payload", [
    {"model": []}, {"metrics": 42}, {"model": {"close_rate": 35}}, {"model": {"show_rate": 0}},
    {"model": {"cost_per_lead": -1}}, {"model": {"offer_value": 0}}, {"model": {"book_rate": "nan"}},
    {"model": {"monthly_goal": "Infinity"}}, {"metrics": {"show_rate": True}}, {"metrics": {"ctr": 110}},
    {"observations": {"booked": 10}}, {"observations": {"booked": 0, "attended": 3, "sales": 0}},
    {"observations": {"booked": 11.5, "attended": 3, "sales": 0}},
    {"observations": {"booked": 100, "attended": 3, "sales": 4}},
])
def test_invalid_figure_rejected_before_launch(payload):
    with pytest.raises(ValueError):
        client_forecast.validated(payload)


def _save(profile, title, legacy=False):
    data = {"name": profile["name"]}
    if not legacy:
        data.update(client_id=profile["id"], client_source="my_clients")
    return db.x("INSERT INTO runs(agent,subject,title,status,input,output,started,finished) "
                "VALUES('fulfilment',?,?,'done',?,?,?,?)",
                (profile["name"], title, json.dumps(data), json.dumps({"pack": {"client_report": title}}),
                 time.time(), time.time()))


def test_history_follows_profile_id_and_denies_other_workspaces(app, monkeypatch):
    client, tid = owner(app)
    other, _ = owner(app)
    with tenancy.use(tid):
        who = client.get("/api/me").json()["user"]
        a, _ = client_memory.add(who, "DEMO Tideway", research=False)
        b, _ = client_memory.add(who, "DEMO Tideway Studio", research=False)
        _save(a, "First pack", legacy=True)
        _save(b, "Second pack")
    url = "/api/fulfilment/latest?source=my_clients&client_id="
    first = client.get(url + a["id"]).json()
    assert first["title"] == "First pack"
    assert "trace" not in first and "input" not in first and "evidence" not in first["output"]
    assert client.get(url + b["id"]).json()["title"] == "Second pack"
    assert client.get(url + "tideway").status_code == other.get(url + a["id"]).status_code == 404
    assert client.get("/api/fulfilment/latest?source=academy&client_id=1").status_code == 404
    assert TestClient(app).get(url + a["id"]).status_code == 401
    with tenancy.use(tid):
        _save(a, "Latest for the first profile")
        _save(b, "More recent second pack")
        db.x("UPDATE client_profiles SET name=? WHERE id=?", ("DEMO Renamed", a["id"]))
    assert client.get(url + a["id"]).json()["title"] == "Latest for the first profile"
    import operator_ai.app as api
    monkeypatch.setattr(api, "launch", lambda *args: pytest.fail("invalid or stale pack launched"))
    body = {"name": a["name"], "client_source": "my_clients", "client_id": a["id"]}
    assert client.post("/api/fulfilment", json=body).status_code == 409
    assert other.post("/api/fulfilment", json=body).status_code == 404
    assert client.post("/api/fulfilment", json={"name": b["name"], "model": {"show_rate": 0}}).status_code == 422
    with tenancy.use(tid):
        db.x("UPDATE client_profiles SET status='removed' WHERE id=?", (a["id"],))
    assert client.get(url + a["id"]).status_code == 404


def test_batch_lookup_matches_individual_boards_has_a_query_bound_and_preserves_roles(app, monkeypatch):
    _, tid = owner(app)
    who = {"username": "DEMO client manager", "role": "owner"}
    with tenancy.use(tid):
        names = [f"DEMO Workshop {i}" for i in range(808)]
        for name in (names[1], names[-1]):
            state.plan_client(name, who)
        first = state.tasks_for(names[1], who)[0]
        state.block(first["id"], "Waiting on client review", who)
        individual = {name: client_build.board(name, who) for name in (names[0], names[1], names[-1])}
        db.x("UPDATE ful_tasks SET artifacts=? WHERE client=?", ('[null]', names[1]))
        db.x("UPDATE ful_tasks SET tenant='other' WHERE client=?", (names[-1],))
        real = db.q
        queries = []
        def query(sql, *args, **kwargs):
            if "FROM ful_tasks" in sql:
                queries.append(sql)
            return real(sql, *args, **kwargs)
        monkeypatch.setattr(db, "q", query)
        assert client_build.boards([], who) == {}
        boards = client_build.boards(names, who)
        assert len(queries) == 3 and len(boards) == len(names)
        for name in (names[0], names[1]):
            assert boards[name] == individual[name]
        assert not boards[names[-1]]["tasks"] and individual[names[-1]]["tasks"]
        with pytest.raises(state.Forbidden):
            client_build.boards(names, {"role": "guest"})


def test_missing_database_never_looks_like_an_empty_account(app, monkeypatch):
    client, _ = owner(app)
    def unavailable(*args):
        raise RuntimeError("DEMO internal database error")
    monkeypatch.setattr(client_memory, "list_clients", unavailable)
    response = client.get("/api/clients")
    assert response.status_code == 503
    assert "DEMO" not in response.text and "try again" in response.text.lower()


def test_only_confirmed_profile_details_can_supply_the_ad(app, monkeypatch):
    client, tid = owner(app)
    user = client.get("/api/me").json()["user"]
    with tenancy.use(tid):
        profile, _ = client_memory.add(user, "DEMO Tideway Printing", research=False)
        data = {"offer": {"user": "Two colour printing workshop", "web": "Unverified web description"},
                "audience": {"user": "first-time printmakers"}, "notes": [{"text": "private meeting details"}],
                "mechanism": {"user": "Cut the block; Roll two colours; Pull the first proof"},
                "pain": {"web": "Unverified buying objection"}}
        db.x("UPDATE client_profiles SET profile=? WHERE id=?", (json.dumps(data), profile["id"]))
    pinned = {}
    def capture(fn, data):
        pinned.update(data)
        return 1
    import operator_ai.app as api
    monkeypatch.setattr(api, "launch", capture)
    assert client.post("/api/fulfilment", json={"name": profile["name"], "client_id": profile["id"],
                       "client_source": "my_clients", "offer": "another business", "niche": "old niche"}).status_code == 200
    assert all(v not in str(pinned) for v in ("private meeting", "Unverified", "another business", "old niche"))
    from operator_ai import client_pack
    pack = client_pack.drafts(pinned, client_forecast.diagnose(pinned))
    assert len(pack["ad_hooks"]) >= 2
    assert "Two colour printing workshop" in str(pack["ad_hooks"])
    assert "Cut the block" in str(pack["vsl_outline"])
    assert all(not h.startswith(":") for h in pack["ad_hooks"])


def test_no_phantom_hook_or_empty_ad_approval_when_client_has_no_offer(app):
    _, tid = owner(app)
    with tenancy.use(tid):
        res = fulfilment.run({"name": "DEMO Missing offer", "demo": 1,
                              "observations": {"booked": 80, "attended": 24, "sales": 6}})
        assert res["pack"]["ad_hooks"] == []
        assert res["queued"] == [res["report_id"]]
        entries = db.q("SELECT kind, status, body FROM queue WHERE recipient='DEMO Missing offer'")
        assert len(entries) == 1 and entries[0]["kind"] == "client report"
        assert entries[0]["status"] == "pending" and "24 of 80" in entries[0]["body"]


def test_malformed_or_unsupported_generated_copy_cannot_replace_grounded_drafts():
    from operator_ai import client_pack
    brief = client_forecast.validated({"offer": "Intro to block printing", "audience": "first-time printmakers"})
    baseline = client_pack.drafts(brief, client_forecast.diagnose(brief))
    unverified = {"ad_hooks": ["[PROOF: story]", "Stop guessing.", "doubling profit", None],
                  "launch_plan": "not a list", "vsl_outline": ["SOP", [], "First step"],
                  "client_report": "We sold 800 seats."}
    for candidate in [None, [], "not JSON", {}, unverified]:
        assert client_pack.checked_pack(candidate, baseline) == baseline
    assert "DEMO" not in str(baseline)
