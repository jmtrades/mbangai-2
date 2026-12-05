"""t945 (Meta Ads via chat): named pause, budget up/down, resume, scheduled launch. Every Meta write is an approval card (spend_guard);
nothing changes in the ad account before the owner's tap. Practice Graph only (fake network)."""
import datetime as dt
import pytest
from operator_ai import tenancy, meta_ads, agent_meta as AM
from tests.test_meta_run_ads import env, tenant, launch, posts, _run_days, OWNER  # noqa: F401


def _live(env):
    _, a = launch(env, q=[0.95, 0.05]); meta_ads.decide(a["id"], "approved", OWNER); _run_days(env, 4)
    return meta_ads.performance()


def test_rows_named_picks_test_number_and_headline(env):
    with tenancy.use(tenant()):
        rows = _live(env)["rows"]
        assert [r["name"] for r in meta_ads.rows_named("pause the Headline 1 ad set", rows)] == ["Headline 1"]
        assert len(meta_ads.rows_named("pause everything", rows)) == 2 and meta_ads.rows_named("pause the other one", rows) == []


def test_budget_lower_and_raise_are_cards_and_run_after_tap(env):
    with tenancy.use(tenant()):
        p = _live(env); row = [r for r in p["rows"] if r["name"] == "Headline 0"]
        n = len(posts(env["fake"]))
        down = meta_ads.request_budget(row, 10, OWNER, p["mode"])
        assert down["status"] == "approval" and not down["up"] and down["action"]["status"] == "awaiting"
        assert down["action"]["summary"]["direction"] == "down" and len(posts(env["fake"])) == n      # nothing changed before the tap
        assert meta_ads.decide(down["action"]["id"], "approved", OWNER)["status"] == "done"
        assert [x["args"]["daily_budget"] for x in posts(env["fake"])[n:]] == ["1000"]
        up = meta_ads.request_budget([r for r in meta_ads.performance()["rows"] if r["name"] == "Headline 0"], 12, OWNER, p["mode"])
        assert up["up"] and up["action"]["status"] == "awaiting"
        assert meta_ads.request_budget([r for r in meta_ads.performance()["rows"] if r["name"] == "Headline 0"], 10, OWNER, p["mode"]) == {"status": "same"}


def test_resume_is_a_card_with_known_daily(env):
    with tenancy.use(tenant()):
        p = _live(env)
        a = meta_ads.request_pause([p["rows"][1]], OWNER, "test", p["mode"]); meta_ads.decide(a["id"], "approved", OWNER)
        paused = [r for r in meta_ads.performance()["rows"] if r["status"] != "ACTIVE"]
        r = meta_ads.request_resume(paused, OWNER, p["mode"])
        assert r["status"] == "awaiting" and r["summary"]["daily_txt"] == "£25/day"
        assert meta_ads.decide(r["id"], "approved", OWNER)["status"] == "done"
        assert all(x["status"] == "ACTIVE" for x in meta_ads.performance()["rows"])


def test_start_date_parsing():
    today = dt.date(2026, 12, 5)   # a Saturday
    assert meta_ads.start_date("launch them starting Monday at £20/day", today) == "2026-12-07"
    assert meta_ads.start_date("schedule it to start 14 Dec", today) == "2026-12-14"
    assert meta_ads.start_date("go live tomorrow", today) == "2026-12-06"
    assert meta_ads.start_date("run these at £20/day", today) is None and meta_ads.start_date("start on 1 Jan", today) == "2027-01-01"
    assert meta_ads.start_date("start 2027-06-01", today) is None   # over 60 days out


def test_scheduled_launch_starts_on_that_day(env):
    with tenancy.use(tenant()):
        day = (dt.date.today() + dt.timedelta(days=3)).isoformat()
        spec, a = launch(env, text=f"run these at £50/day for 7 days starting {day} to https://acme.test/apply")
        assert spec["start_date"] == day and a["summary"]["start_txt"] and a["status"] == "awaiting"
        meta_ads.decide(a["id"], "approved", OWNER)
        sets = [x["args"] for x in posts(env["fake"]) if x["path"].endswith("adsets")]
        assert sets and all(s["start_time"].startswith(day + "T09:00") for s in sets)


@pytest.mark.parametrize("text,tool", [
    ("set the budget to £15 a day", "meta_budget"), ("lower my ad budget to £10/day", "meta_budget"), ("raise the Test 2 budget to £30", "meta_budget"),
    ("turn Test 2 back on", "meta_resume"), ("resume my ads", "meta_resume"), ("pause Test 2 ad set", "meta_pause"),
    ("launch these ads starting Monday at £20/day", "meta_launch"),
])
def test_chat_routes(text, tool):
    r = AM.fast(text, 1, OWNER)
    assert r and r[0]["calls"][0]["tool"] == tool, (text, r)


def test_email_budget_is_not_meta():
    assert AM.fast("set my email budget to £10", 1, OWNER) is None


def test_rows_named_distinct_word():
    rows = [{"name": "Glow serum", "adset_id": "1"}, {"name": "Calm serum", "adset_id": "2"}]
    assert [r["adset_id"] for r in meta_ads.rows_named("pause glow", rows)] == ["1"]
    assert meta_ads.rows_named("pause 2", [{"name": "Headline 1", "adset_id": "a"}, {"name": "Headline 2", "adset_id": "b"}]) == []
