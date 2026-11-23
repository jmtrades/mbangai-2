"""CLAUDE_WIRING_TEST_ACCOUNTS_2026-11-23 section 2: residual checks on NEW-06 / NEW-07 after push C, with the JI-04 default (found leads
are only "suggested" until a member approves each one). The NEW-06 / NEW-07 suites cover the approved-lead flow; these cover the default
and assert that every production inbound path really calls the opt-out hook (not only a unit test of on_reply)."""
import pathlib, re, uuid
import pytest
from operator_ai import tenancy, db, lead_search, prospect_finder, member_context, erasure

ROOT = pathlib.Path(__file__).resolve().parents[1] / "operator_ai"
PW = "correct-horse-battery-1"
ROWS = [
    {"name": "Coach Ana | Online Fitness Coach", "handle": "coachana", "platform": "instagram", "url": "https://instagram.com/coachana", "fit": 70, "niche_match": True, "reasons": ["online fitness coach"]},
    {"name": "Coach Ben | Online Fitness Coach", "handle": "coachben", "platform": "instagram", "url": "https://instagram.com/coachben", "fit": 66, "niche_match": True, "reasons": ["online fitness coach"]},
]
PROFILE = {"offer": "12-week strength coaching for busy parents", "audience": "online fitness coaches", "what_you_sell": "coaching",
           "who_for": "online fitness coaches"}


@pytest.fixture
def ws(monkeypatch):
    with db.use(db.DB): db.init()
    t = f"s2r{uuid.uuid4().hex[:8]}"
    tenancy.provision(t, "S2 residual Co (TEST DELETE ME)", "client", owner_username="boss", owner_password=PW)
    monkeypatch.setattr(prospect_finder, "find", lambda icp, plats, limit=10, enrich_pages=False, search=None: [dict(r) for r in ROWS])
    monkeypatch.setattr(lead_search, "opener_text", lambda r, prof, mt="": f"Hi {r.get('handle')}, saw your client wins.")
    monkeypatch.setattr(member_context, "profile", lambda *a, **k: PROFILE)
    with tenancy.use(t):
        yield t


def _find(): return lead_search.find("find 2 online fitness coaches", n=2, user={"username": "boss"}, save=True, search_fn=lambda *a, **k: [])


@pytest.mark.parametrize("module, needle", [
    ("channels.py", 'on_inbound_reply("email"'), ("channels.py", 'on_inbound_reply("sms"'), ("channels_ext.py", 'on_inbound_reply("whatsapp"'),
    ("flows.py", "on_inbound_reply(channel"), ("chain.py", "lead_search.on_reply(")])
def test_every_inbound_prospect_path_calls_the_opt_out_hook(module, needle):
    code = "\n".join(l.split("#", 1)[0] for l in (ROOT / module).read_text(encoding="utf-8").splitlines())
    assert needle in code, (module, needle)


def test_default_found_leads_are_suggested_and_get_no_opener(ws):
    assert lead_search.auto_add() is False                        # JI-04 default: Junior hasn't signed off auto-add
    out = _find()
    st = sorted(r["status"] for r in db.q("SELECT status FROM leads"))
    assert st == ["suggested", "suggested"] and out["openers"] == [], (st, out["message"])
    assert "Nobody has been contacted" in out["message"]


def test_please_stop_from_a_suggested_lead_suppresses_it_and_it_is_never_suggested_again(ws):
    from operator_ai import flows
    _find()
    flows.on_inbound("instagram", "@coachana", "Please stop messaging me", f"m-{uuid.uuid4().hex[:6]}")
    rows = {r["name"]: r["status"] for r in db.q("SELECT name, status FROM leads")}
    assert rows["Coach Ana | Online Fitness Coach"] == "do_not_contact" and rows["Coach Ben | Online Fitness Coach"] == "suggested", rows
    assert erasure.is_profile_erased("https://instagram.com/coachana")
    db.x("DELETE FROM leads")
    names = [s["name"] for s in _find()["saved"]]
    assert not any("Ana" in n for n in names) and any("Ben" in n for n in names), names


def test_approving_a_suggested_lead_that_has_opted_out_meanwhile_refuses_it(ws):
    _find()
    ana = [r for r in db.q("SELECT id, name FROM leads") if "Ana" in r["name"]][0]
    lead_search.on_reply("https://instagram.com/coachana", "no thanks")
    out = lead_search.approve(ana["id"], "boss")
    assert out["status"] == "do_not_contact", out
    assert db.q("SELECT status FROM leads WHERE id=?", (ana["id"],), one=True)["status"] == "do_not_contact"


def test_goal_prospects_respect_the_default_and_the_goal_drafts_no_opener_for_a_suggested_lead(ws, monkeypatch):
    """NEW-06 + JI-04: the goal path inserts through lead_search._save_lead (so the default applies) and tool_openers skips suggested leads."""
    from operator_ai import goals
    src = (ROOT / "goals.py").read_text(encoding="utf-8")
    body = src[src.index("def tool_prospects"):src.index("def tool_openers")]
    assert "lead_search._save_lead(" in body and "INSERT INTO leads" not in body
    ob = src[src.index("def tool_openers"):]
    ob = ob[:ob.index("\ndef ", 1)]
    assert '"suggested"' in ob and "with_opt_out" in ob
