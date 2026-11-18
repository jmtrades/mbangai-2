"""P9 #7: a member's next action never reads the owner's live data (lead tracker, send log, Skool); every member-reachable route that
touches live_data / live_ops is owner-only or tenant-scoped. P9 #10: an owner-role member with no student record checks in (200), reads
their history, gets targets from THEIR goal and price (no skool_ key), and a missed week reads 'no record'."""
import inspect, re, time, uuid
import pytest
from operator_ai import tenancy, db, live_data, member_journey as MJ, workers, auth

PW = "correct-horse-battery-1"


@pytest.fixture
def member():
    with db.use(db.DB): db.init()
    t = f"mj{uuid.uuid4().hex[:8]}"
    email = f"{t}@example.invalid"
    tenancy.provision(t, f"Journey Co {t} (TEST DELETE ME)", "client", owner_username=email, owner_password=PW)
    with tenancy.use(t):
        db.init(); workers.init()
        yield {"username": email, "role": "owner", "display": "Sam"}


def _spy(monkeypatch):
    calls = []
    for name in ("diagnostic", "_rows"):
        if hasattr(live_data, name):
            orig = getattr(live_data, name)
            monkeypatch.setattr(live_data, name, lambda *a, _o=orig, _n=name, **k: calls.append(_n) or _o(*a, **k))
    return calls


# ------------------------------------------------------------------------------------------------ item 7
def test_member_next_action_never_reads_live_data(member, monkeypatch):
    from operator_ai import studio, api_v4
    calls = _spy(monkeypatch)
    monkeypatch.setattr("operator_ai.live_ops.real", lambda: True)   # production-like: real() is true for every non-demo database
    out = api_v4.studio_next(member)
    assert calls == [] and out["source"] == "your own logged data"
    assert "lead tracker" not in str(out).lower()
    assert studio.next_action(member)["source"] == "your own logged data"


def test_live_data_paths_are_dead_in_a_member_workspace(member):
    for f in (live_data.TRACKER, live_data.SEND_LOG, live_data.DOSSIERS, live_data.SKOOL, live_data.PAUSE):
        assert str(f()).startswith(("/nonexistent", "\\nonexistent"))


def test_owner_brief_is_hidden_from_members():
    assert "brief" in auth.TENANT_HIDE


def test_every_route_touching_owner_data_is_owner_only_or_tenant_scoped():
    """Walk every API route; if its endpoint touches live_data / live_ops / a /workspace path, it must be gated by a feature members
    don't get (TENANT_HIDE) or check tenancy.is_client() itself."""
    from operator_ai import app as A
    bad, routes = [], []
    def walk(rs):   # include_router mounts nest: walk them all (the top level alone is ~35 of 250+ routes)
        for r in rs:
            if getattr(r, "endpoint", None) is not None: routes.append(r); continue
            for k in ("routes", "router", "original_router"):
                sub = getattr(r, k, None)
                if sub is not None and sub is not r: walk(sub if isinstance(sub, list) else getattr(sub, "routes", [])); break
    walk(A.app.routes)
    assert len(routes) > 200
    for r in routes:
        fn = getattr(r, "endpoint", None)
        if fn is None: continue
        try: src = inspect.getsource(fn)
        except (OSError, TypeError): continue
        if not re.search(r"\blive_data\.|\blive_ops\.(?!real\b)|['\"]/workspace/", src): continue
        if not A.client_path_ok(getattr(r, "path", "")): continue   # deny-by-default: a member session can't reach this path at all
        feats = set(re.findall(r'R\("(\w+)"\)', src))
        scoped = "is_client" in src or "_owner_only" in src or "_member_self" in src
        if not scoped and not (feats and feats <= auth.TENANT_HIDE | {"live", "console"}):
            bad.append((getattr(r, "path", "?"), sorted(feats)))
    assert not bad, bad


def test_studio_next_action_member_branch_has_no_live_data_import():
    from operator_ai import studio
    src = inspect.getsource(studio.next_action)
    member_part = src.split('"""', 2)[2].split("if _real():")[0]   # code only, not the docstring
    assert "is_client()" in member_part and "live_data" not in member_part


# ------------------------------------------------------------------------------------------------ item 10
def test_owner_role_member_can_check_in_and_read_history(member):
    from operator_ai import app as A
    r = A.checkin({"outreach": "20", "calls_made": "5", "conversations": "6", "booked": "2", "shown": "1", "closed": "0", "mood": "4", "blockers": "time"}, u=member)
    assert r["ok"] and r["checkin"]["outreach"] == 20 and r["response"]["next"]["source"] == "your own logged data"
    g = A.my_checkins(0, u=member)
    assert g["self"] and g["checkins"][0]["calls_booked"] == 2
    with pytest.raises(Exception): A.checkin({"booked": "1", "shown": "3"}, u=member)


def test_missed_week_reads_no_record(member):
    wk = MJ.weeks_view(member["username"], 3)
    assert all(w.get("record") == "no record" for w in wk)
    assert MJ.nudge(member["username"])["sent"] is False


def test_targets_differ_by_goal_and_price_and_have_no_skool(member):
    workers.put_profile(member["username"], {"goal_90d": "6 new clients", "price": 2000, "capacity": 10}, "test")
    a = MJ.targets(member["username"])
    workers.put_profile(member["username"], {"goal_90d": "30 new clients", "price": 300}, "test")
    b = MJ.targets(member["username"])
    assert a["targets"] != b["targets"] and b["targets"]["outreach"] > a["targets"]["outreach"]
    assert "assumption, not your data" in str(a["assumptions"]) and "Not programme benchmarks" in a["label"]
    from operator_ai import app as A
    s = A.acc_summary(member)
    assert "skool" not in str(s).lower() and s["targets"] == b["targets"]


def test_no_goal_means_no_targets_and_one_question(member):
    t = MJ.targets(member["username"])
    assert t["targets"] == {} and t["missing"] == ["goal_90d"] and t["ask"].endswith("?")


def test_member_targets_from_revenue_goal(member):
    workers.put_profile(member["username"], {"goal_90d": "£6,000 a month", "price": 1500}, "test")
    t = MJ.targets(member["username"])
    assert t["clients_90d"] == 12   # 4 a month x 3


def test_web_checkin_has_member_mode():
    src = open("web/src/views/Checkin.tsx", encoding="utf-8").read()
    assert "!!me.tenant" in src and "SELF_FIELDS" in src
