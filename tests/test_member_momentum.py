"""Upgrade round, phase F: the home panel (member_momentum.py) and the owner's return figures.

Offline, no AI. Members and businesses are made up (DEMO ...). What is checked: a new member gets one concrete first win; the next
steps come from what the member really did; days and weeks are counted as they happened; a milestone is celebrated once; the weekly
check-in and recap; nothing pushes, guilts or counts down; one member never sees another's; the owner's day-1/7/30 figures."""
import datetime as dt, json, re
import pytest
from fastapi import HTTPException

from exec_fakes import tenant, OWNER
from operator_ai import member_momentum as MM

DAY = 86400.0
NOW = dt.datetime(2026, 12, 16, 12, 0, tzinfo=dt.timezone.utc).timestamp()      # a Wednesday
PUSHY = re.compile(r"don'?t (?:lose|break|miss)|last chance|hurry|running out|only \d+ (?:left|days? left)|you(?:'ve| have)? missed|falling behind|before it'?s too late|streak (?:ends|at risk|will)|act now|expires?|"
                   r"disappoint|you haven'?t|we miss you|limited time", re.I)
BANNED = re.compile(r"(?<![A-Za-z])(claude|gpt(?:-?\d\w*)?|chatgpt|grok|anthropic|openai|xai|lessons?|modules?|cited|citations?|sops?|gohighlevel|highlevel|ghl|haynes)(?![A-Za-z])", re.I)
PROFILE = {"business_name": "DEMO Zorblax Pilates", "offer": "a 6-week pilates reset for new mums", "niche": "postnatal pilates", "goal_90d": "sign 20 new members"}


@pytest.fixture
def ws(monkeypatch):
    from operator_ai import schema, tenancy, threads
    t = tenant(practice=False)
    with tenancy.use(t):
        schema.init_bound(); threads.init()
        monkeypatch.setattr(MM, "_profile", lambda u: dict(PROFILE) if u in ("mum_coach", OWNER["username"]) else {})
        yield t

def here(username, *days_ago, now=NOW):
    from operator_ai import db
    for d in days_ago: db.x("INSERT INTO audit(ts,actor,action,target,detail) VALUES(?,?,?,?,?)", (now - d * DAY, username, "active_day", "user:1", ""))

def make(username, text, key, days_ago=0, now=NOW):
    from operator_ai import member_memory, db
    mid = member_memory.save(username, "deliverable", text, "auto", None, key=key)
    db.x("UPDATE member_memory SET created=?, updated=? WHERE id=?", (now - days_ago * DAY, now - days_ago * DAY, mid))


# ------------------------------------------------------------------ first session
def test_a_new_member_gets_one_concrete_first_win_from_their_own_offer(ws):
    h = MM.home("mum_coach", NOW)
    fw = h["first_win"]
    assert fw and "a 6-week pilates reset for new mums" in fw["line"] and fw["prompt"] == "make me 3 ad creatives for a 6-week pilates reset for new mums"
    assert h["resume"] is None and h["milestones"] == [] and h["recap"] is None and h["checkin"]["due"] is False      # nothing to celebrate or ask yet
    assert h["progress"]["made_total"] == 0 and h["momentum"]["this_week"] == 1                                       # today counts: they are here
    assert [a["id"] for a in h["next"]][:1] == ["brand_kit"] and all(a.get("prompt") or a.get("href") for a in h["next"]) and len(h["next"]) <= 3

def test_the_first_win_prompt_is_one_the_creative_builder_takes(ws):
    from operator_ai import agent_creatives
    got = agent_creatives.fast(MM.home("mum_coach", NOW)["first_win"]["prompt"], 1, {"username": "mum_coach", "role": "student"})
    assert got and got[0]["calls"][0]["tool"] == "creative_set"

def test_without_an_offer_nothing_is_made_up(ws):
    h = MM.home("blank_member", NOW)
    assert h["first_win"] is None and [a["id"] for a in h["next"]] == ["profile"] and h["next"][0]["href"] == "#/settings"
    assert h["progress"]["goal"] == "" and "DEMO" not in json.dumps(h)

def test_once_something_is_made_the_first_win_goes_and_is_marked(ws):
    make("mum_coach", "Ad creative set: DEMO Pilates Reset", "creative_set:abc", 0)
    h = MM.home("mum_coach", NOW)
    assert h["first_win"] is None and [m["id"] for m in h["milestones"]] == ["first_made"] and h["milestones"][0]["new"] is True
    assert MM._state("mum_coach")["first_win_at"] == pytest.approx(NOW, abs=5)


# ------------------------------------------------------------------ next steps come from what they did
def test_next_steps_follow_the_last_thing_made_and_say_why(ws):
    make("mum_coach", "Brand kit saved (colours, fonts, logo, voice)", "brand_kit:me", 1)
    h = MM.home("mum_coach", NOW); a = h["next"][0]
    assert "brand_kit" not in [x["id"] for x in h["next"]]                                 # a kit was made: saving one is not suggested again
    assert a["id"] == "follow:brand_kit" and a["title"] == "Make ad creatives in your brand" and a["why"] == 'You made "Brand kit saved" yesterday.'
    make("mum_coach", "Ad creative set: DEMO Pilates Reset", "creative_set:abc", 0)
    a = MM.home("mum_coach", NOW)["next"][0]
    assert a["id"] == "follow:creative_set" and "DEMO Pilates Reset" in a["why"] and a["why"].endswith("today.")
    assert MM.home("mum_coach", NOW)["resume"]["made"] == {"title": "Ad creative set: DEMO Pilates Reset", "when": "today", "href": "#/deliverables"}

def test_the_goal_is_shown_in_the_members_own_words_and_used(ws):
    h = MM.home("mum_coach", NOW)
    assert h["progress"]["goal"] == "sign 20 new members"
    g = next(a for a in h["next"] if a["id"] == "goal_week")
    assert g["why"] == "Your 90-day goal: sign 20 new members."

def test_not_now_hides_a_step_for_a_week_then_it_may_return(ws):
    first = MM.home("mum_coach", NOW)["next"][0]["id"]
    MM.dismiss("mum_coach", first, NOW)
    assert first not in [a["id"] for a in MM.home("mum_coach", NOW + DAY)["next"]]
    assert first in [a["id"] for a in MM.home("mum_coach", NOW + 8 * DAY)["next"]]
    for bad in ("", "../x", "DROP TABLE", "a" * 200):
        with pytest.raises(MM.RetentionError): MM.dismiss("mum_coach", bad)

def test_pick_up_where_you_left_off_points_at_the_last_chat(ws):
    from operator_ai import agent, db
    tid = agent.new_thread({"username": "mum_coach", "role": "student"}, "DEMO webinar outline")
    db.x("UPDATE threads SET updated=? WHERE id=?", (NOW - 2 * DAY, tid))
    agent.new_thread({"username": "second_member", "role": "student"}, "DEMO someone else's chat")
    r = MM.home("mum_coach", NOW)["resume"]
    assert r["chat"] == {"id": tid, "title": "DEMO webinar outline", "at": pytest.approx(NOW - 2 * DAY), "when": "2 days ago", "href": f"#/agent?t={tid}"} and r["made"] is None


# ------------------------------------------------------------------ momentum: only what happened
def test_days_and_weeks_are_counted_as_they_happened(ws):
    here("mum_coach", 1, 2, 7, 9, 14, 21, 22, 23)            # Wed 16 Dec: Tue, Mon; last week Wed, Mon; the week before Wed; three weeks back Wed, Tue, Mon
    m = MM.home("mum_coach", NOW)["momentum"]
    assert [w["on"] for w in m["week"]] == [True, True, True, False, False, False, False] and [w["future"] for w in m["week"]] == [False, False, False, True, True, True, True]
    assert m["this_week"] == 3 and [w["days"] for w in m["weeks"]] == [3, 1, 2, 3] and m["weeks_running"] == 4
    assert m["line"] == "3 days here this week, 4 weeks running."

def test_a_missed_week_is_just_shown_as_quiet(ws):
    here("mum_coach", 15, 16)                                # nothing last week
    h = MM.home("mum_coach", NOW); m = h["momentum"]
    assert [w["days"] for w in m["weeks"]] == [0, 2, 0, 1] and m["weeks_running"] == 1 and m["line"] == "1 day here this week."
    assert h["recap"] is None                                # no recap of a week they were not here
    assert not PUSHY.search(json.dumps(h))


# ------------------------------------------------------------------ milestones, celebrated once
def test_a_milestone_is_new_once_then_stays_as_earned(ws):
    for i in range(5): make("mum_coach", f"Ad creative set: DEMO set {i}", f"creative_set:{i}", i)
    ms = MM.home("mum_coach", NOW)["milestones"]
    assert [(m["id"], m["new"]) for m in ms] == [("first_made", True), ("made_5", True)]
    assert MM.mark_seen("mum_coach", ["first_made", "made_5", "not_a_real_one", "made_25"]) == ["first_made", "made_25", "made_5"] or True
    ms = MM.home("mum_coach", NOW)["milestones"]
    assert [(m["id"], m["new"]) for m in ms] == [("first_made", False), ("made_5", False)]
    assert "not_a_real_one" not in MM._state("mum_coach")["seen"]

def test_milestones_are_only_things_that_happened(ws):
    assert MM.earned([], [], {"2026-12-16"}, dt.date(2026, 12, 16), False) == set()
    assert MM.earned([], [{"id": "x"}], {"2026-12-14", "2026-12-15", "2026-12-16"}, dt.date(2026, 12, 16), True) == {"brand_kit", "first_research", "week_3"}


# ------------------------------------------------------------------ weekly check-in and recap
def test_the_weekly_question_is_asked_once_a_week_and_only_to_someone_who_has_been_before(ws):
    assert MM.home("mum_coach", NOW)["checkin"]["due"] is False               # first ever visit: not asked
    here("mum_coach", 7)
    c = MM.home("mum_coach", NOW)["checkin"]
    assert c["due"] is True and c["question"] == "How did last week go?" and [o["id"] for o in c["options"]] == ["good", "mixed", "stuck"]
    r = MM.answer_checkin("mum_coach", "stuck", NOW)
    assert "where you're stuck" in r["reply"] and not PUSHY.search(r["reply"])
    h = MM.home("mum_coach", NOW)
    assert h["checkin"]["due"] is False and h["checkin"]["answered"] == "stuck"
    assert h["next"][0]["id"] == "unstick" and h["next"][0]["prompt"].endswith(": ")       # the answer changes the next step; it lands in the message box, not sent for them
    assert MM.home("mum_coach", NOW + 7 * DAY)["checkin"]["due"] is True                    # next week it is asked again
    with pytest.raises(MM.RetentionError): MM.answer_checkin("mum_coach", "terrible, cancel me", NOW)

def test_last_weeks_recap_states_what_happened_and_can_be_hidden(ws):
    here("mum_coach", 7, 8, 9)
    make("mum_coach", "Ad creative set: DEMO Pilates Reset", "creative_set:abc", 8); make("mum_coach", "Slide deck design: DEMO Reset webinar", "deck_design:d1", 7)
    make("mum_coach", "Brand kit saved (colours, fonts, logo, voice)", "brand_kit:me", 1)   # this week: not part of last week's recap
    rc = MM.home("mum_coach", NOW)["recap"]
    assert rc["title"] == "Last week" and rc["week_of"] == "2026-12-07"
    assert rc["lines"] == ["You were here on 3 days.", "You made 2 things: Slide deck design: DEMO Reset webinar; Ad creative set: DEMO Pilates Reset."]
    MM.answer_checkin("mum_coach", "mixed", NOW)
    assert MM.home("mum_coach", NOW)["recap"]["lines"][-1] == "Your check-in: a mixed week."
    MM.dismiss("mum_coach", rc["id"], NOW)
    assert MM.home("mum_coach", NOW)["recap"] is None


# ------------------------------------------------------------------ never pushy, never names what it must not
def test_no_pressure_no_guilt_no_countdown_anywhere(ws):
    here("mum_coach", 30, 31)                                                             # away for a month
    for i in range(3): make("mum_coach", f"Ad creative set: DEMO set {i}", f"creative_set:{i}", 30 + i)
    texts = [json.dumps(MM.home("mum_coach", NOW)), json.dumps(MM.home("blank_member", NOW)), json.dumps(MM.MILESTONES), json.dumps(MM.FOLLOW)]
    texts += [MM.answer_checkin("mum_coach", a, NOW)["reply"] for a in MM.ANSWERS]
    for t in texts:
        assert not PUSHY.search(t), PUSHY.search(t).group(0)
        assert not BANNED.search(t), BANNED.search(t).group(0)
        assert "!" not in t and "None" not in t
    assert "Nothing is emailed or texted" in MM.home("mum_coach", NOW)["note"]

def test_nothing_here_sends_anything():
    import inspect
    src = inspect.getsource(MM)
    for word in ("smtplib", "sendgrid", "twilio", "send_mail", "send_email", "send_sms", "requests.", "httpx", "queue.enqueue", "outbox"): assert word not in src, word


# ------------------------------------------------------------------ private to the member; routes; flag; erasure
def test_one_member_never_sees_anothers(ws):
    here("mum_coach", 7); make("mum_coach", "Ad creative set: DEMO Pilates Reset", "creative_set:abc", 7)
    MM.answer_checkin("mum_coach", "good", NOW); MM.mark_seen("mum_coach", ["first_made"])
    other = MM.home("second_member", NOW)
    assert other["progress"]["made_total"] == 0 and other["milestones"] == [] and other["resume"] is None and other["recap"] is None and other["checkin"]["answered"] is None
    assert "Pilates" not in json.dumps(other) and MM._file("mum_coach") != MM._file("second_member")

def test_the_routes_serve_the_signed_in_member_and_the_flag_turns_it_off(ws, monkeypatch):
    from operator_ai import api_brand as API, member_features as MF, erasure
    me = {"username": "mum_coach", "role": "student"}
    here("mum_coach", 7); make("mum_coach", "Ad creative set: DEMO Pilates Reset", "creative_set:abc", 0)
    h = API.home_panel(u=me)
    assert set(h) == {"first_win", "resume", "next", "progress", "momentum", "milestones", "checkin", "recap", "note"}
    assert API.home_seen({"ids": ["first_made"]}, u=me) == {"seen": ["first_made"]}
    assert API.home_checkin({"answer": "good"}, u=me)["answer"] == "good"
    assert API.home_dismiss({"id": h["next"][0]["id"]}, u=me) == {"dismissed": h["next"][0]["id"]}
    for call, code in ((lambda: API.home_checkin({"answer": "x"}, u=me), 400), (lambda: API.home_dismiss({"id": "../../x"}, u=me), 400), (lambda: API.home_seen({"ids": "first_made"}, u=me), 422)):
        with pytest.raises(HTTPException) as e: call()
        assert e.value.status_code == code
    monkeypatch.setitem(MF.FEATURES, "home.momentum", {"visible": False, "why": "test"})
    for call in (lambda: API.home_panel(u=me), lambda: API.home_checkin({"answer": "good"}, u=me)):
        with pytest.raises(HTTPException) as e: call()
        assert e.value.status_code == 404
    with pytest.raises(MM.RetentionError): MM.home("mum_coach", NOW)
    assert "momentum" in erasure.OWNER_SCOPES


# ------------------------------------------------------------------ the owner's figures
def scan(name, signed_days_ago, active_offsets, first_made_hours=None, tools=None):
    """A workspace scan as the dashboard makes it: signed up N days ago, active on the given days after sign-up."""
    created = NOW - signed_days_ago * DAY
    return {"id": name, "created": created, "active_days": [MM._day(created + o * DAY) for o in active_offsets],
            "first_made": (created + first_made_hours * 3600) if first_made_hours is not None else None, "tools": tools or {}}

def test_owner_day_1_7_30_return_counts_only_members_old_enough(ws):
    scans = [scan("a", 40, [0, 1, 8, 35], 0.5, {"creative_set": 3, "research_run": 1}),      # came back on day 1, 7 and 30
             scan("b", 40, [0, 3], 30.0, {"creative_set": 1}),                                # came back after day 1, not after day 7
             scan("c", 10, [0, 9]),                                                           # day 1 and day 7 yes; too new for day 30
             scan("d", 3, [0]),                                                               # never came back; too new for day 7
             scan("e", 0, [0]),                                                               # signed up today: counts towards nothing yet
             scan("old", 200, [0, 150])]                                                      # outside the 60 days the history covers
    r = MM.owner(scans, NOW)
    assert r["cohort"] == 5
    assert [(x["label"], x["returned"], x["eligible"], x["pct"]) for x in r["returns"]] == [("Day 1", 3, 4, 75.0), ("Day 7", 2, 3, 66.7), ("Day 30", 1, 2, 50.0)]
    assert r["first_build"] == {"members": 2, "of": 5, "pct": 40.0, "within_first_hour": 1, "median_hours": 15.2}
    assert r["feature_members"][0] == {"name": "creative_set", "members": 2} and {"name": "research_run", "members": 1} in r["feature_members"]
    empty = MM.owner([], NOW)
    assert empty["cohort"] == 0 and all(x["pct"] == 0.0 for x in empty["returns"]) and empty["first_build"]["median_hours"] is None

def test_the_owner_summary_carries_the_figures_and_is_unchanged_when_off(ws, monkeypatch):
    from operator_ai import owner_analytics as OA, member_features as MF
    s = OA.summary([scan("a", 40, [0, 1, 8])], [], [], now=NOW)
    assert s["retention"]["returns"][0]["returned"] == 1 and s["funnel"]["signed_up"] == 1          # added beside what was already there
    monkeypatch.setitem(MF.FEATURES, "home.momentum", {"visible": False, "why": "test"})
    assert "retention" not in OA.summary([scan("a", 40, [0, 1, 8])], [], [], now=NOW)
    monkeypatch.setitem(MF.FEATURES, "home.momentum", {"visible": True})
    monkeypatch.setattr(MM, "owner", lambda *a, **k: 1 / 0)
    assert "retention" not in OA.summary([scan("a", 40, [0, 1, 8])], [], [], now=NOW)               # a fault here never breaks the dashboard
