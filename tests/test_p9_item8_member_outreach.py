"""P9 #8: in a member workspace, outreach drafts (opener, day 3/7/14 follow-ups, booking ask, sales line 1) are built from THAT member's
profile. Three contrasting members + the same prospect -> materially different openers, each naming its own offer/audience; none says
'grow through webinars' unless the member sells webinars; guard flags empty; no $ figure. The owner workspace keeps its agency line."""
import re, uuid
import pytest
from operator_ai import tenancy, db, workers, outreach_loop as OL
from operator_ai.agents import sales

PW = "correct-horse-battery-1"
PROFILES = {
    "physio": {"business_name": "Back Right Physio", "offer": "a 6-week back pain rehab programme", "avatar": "desk workers with lower back pain",
               "result": "get through the workday without pain", "pain": "another month of painkillers", "price": 450, "deliverables": "weekly sessions, home plan"},
    "spanish": {"business_name": "Hablamos", "offer": "1:1 conversational Spanish lessons", "avatar": "professionals moving to Spain",
                "result": "hold a real conversation in 90 days", "pain": "freezing up when someone replies in Spanish", "price": 300},
    "webinar": {"business_name": "Room Full", "offer": "done-for-you webinar funnels", "avatar": "coaches selling high-ticket programmes",
                "result": "fill their live webinars with buyers", "pain": "empty webinar rooms", "channels": "webinars", "price": "$5,000"},
}
PROSPECT, OBS = "Northside Studio", "their booking page has no prices or reviews"


@pytest.fixture
def ws():
    with db.use(db.DB): db.init()
    t = f"ol{uuid.uuid4().hex[:8]}"
    email = f"{t}@example.invalid"
    tenancy.provision(t, f"Outreach Co {t} (TEST DELETE ME)", "client", owner_username=email, owner_password=PW)
    with tenancy.use(t):
        db.init(); workers.init()
        yield email


def _drafts(prof):
    o = OL.draft_opener(PROSPECT, OBS, profile=prof)
    fus = [OL.draft_followup(PROSPECT, day=d, profile=prof, observation=OBS) for d in (3, 7, 14)]
    bk = OL.draft_booking(PROSPECT, slots=["Tue 10:00 UK", "Wed 14:00 UK"], profile=prof)
    return o, fus, bk


def test_three_members_get_their_own_openers(ws):
    bodies = {}
    for k, prof in PROFILES.items():
        o, fus, bk = _drafts(prof)
        bodies[k] = o["body"]
        for d in [o] + fus + [bk]:
            assert d["guard"]["flags"] == [] and not d["guard"]["blocked"], (k, d["body"], d["guard"])
            assert "$" not in d["body"] and "£" not in d["body"], d["body"]
            assert "programmes like yours" not in d["body"] and "just checking in" not in d["body"].lower()
        assert "?" not in o["body"] and o["body"].count("\n") == 0
        assert prof["avatar"].split()[0].lower() in o["body"].lower(), o["body"]
        if k != "webinar":
            for d in [o] + fus + [bk]: assert "webinar" not in d["body"].lower(), (k, d["body"])
    assert len(set(bodies.values())) == 3
    assert "webinar" in bodies["webinar"].lower()   # it really sells webinars


def test_member_workspace_resolves_its_own_profile_without_being_passed(ws):
    workers.put_profile(ws, PROFILES["spanish"], "test")
    o = OL.draft_opener(PROSPECT, OBS)
    assert o["member"] and "professionals moving to spain" in o["body"].lower() and "grow through" not in o["body"]
    tg = sales.target({"brand": PROSPECT, "bottleneck": "not enough clients"}, "hot")
    assert tg["member"] and sales.target_line(tg) == OL.member_opener_line(PROSPECT, OL.member_voice(PROFILES["spanish"]))
    fus = sales.followups({}, sales.target_line(tg), tg)
    assert len(fus) == 3 and all("programmes like yours" not in f for f in fus)
    rep = sales.shape_reply({"bottleneck": "nervous speaking"}, tg, "hot", ["Tue 19 Nov 10:00 UK", "Tue 19 Nov 14:00 UK"])
    assert "webinar" not in rep.lower() and " ads " not in rep.lower() and "$" not in rep


def test_empty_member_profile_asks_instead_of_guessing(ws):
    o = OL.draft_opener(PROSPECT, OBS, profile={})
    assert o["missing"] == ["offer", "avatar"] and o["ask"].endswith("?") and "grow through" not in o["body"]


def test_money_in_profile_never_reaches_the_draft(ws):
    prof = dict(PROFILES["webinar"], result="add $50k a month in sales", offer="webinar funnels from £2,000")
    o, fus, bk = _drafts(prof)
    for d in [o] + fus + [bk]: assert not re.search(r"[$£€]\s?\d|\d+k\b", d["body"]), d["body"]


def test_owner_workspace_keeps_agency_line():
    with db.use(db.DB):
        o = OL.draft_opener("Acme Coaching", "their webinar replay page")
    assert not o.get("member") and o["body"].startswith("Let me help Acme Coaching grow through")
