"""Live member bugs found on mbangai.com, plus the gaps the same pass opened (a webinar that re-asked
'What result do they get?', and an onboarding gate that saved a thin profile). Each test names the failure."""
import datetime as dt
import json
import os
import subprocess
from pathlib import Path

import pytest

os.environ.setdefault("OPERATOR_DISABLE_LLM", "1")

from operator_ai import agent, client_memory as CM, deep_research as DR, goal_engine as GE, goals, member_face as MF
from operator_ai import member_onboard as MO, task_events as te, tenancy, vslfunnel as V, webinarrun as W, whop_billing as WB
from operator_ai.areas import clients as clients_area
from tests.exec_fakes import OWNER, tenant
from tests.test_entry_points_wiring import FakeTurn

ROOT = Path(__file__).resolve().parents[1]
TODAY = dt.date(2026, 12, 13)  # a Sunday, the day the live test ran


def test_advice_is_answered_by_the_coach_and_is_not_a_goal():
    q = "What should I change first this week?"
    assert GE.advice_not_goal(q)
    assert GE.route_chat(q, 1, OWNER) is None
    d, how = agent.plan(q, None, OWNER)
    assert d["calls"][0]["tool"] == "coach" and how == "rules"
    # a real build request is still a goal, and a how-to is still not one
    built = GE.route_chat("get me 10 qualified booked calls a month for my coaching offer by December", 1, OWNER)
    assert built and built[0]["calls"][0]["tool"] == "goal_engine_intake"
    assert GE.route_chat("how do I get 10 booked calls a month?", 1, OWNER) is None


def test_a_goal_never_gets_todays_date_or_an_invented_success_metric():
    assert GE.chat_deadline("by the end of this week", today=TODAY) is None
    assert GE.chat_deadline("by today", today=TODAY) is None
    # a date the member actually named, in the future, is kept
    assert GE.chat_deadline("by 31 March", today=dt.date(2026, 11, 8)) == "2027-03-31T23:59:00"
    kept = GE._stated_criteria("what I should change in the offer this week", ["1 booking"])
    assert kept == []
    assert GE._stated_criteria("get me 10 qualified booked calls a month", ["10 booked calls a month"]) == ["10 booked calls a month"]


def test_a_coaching_business_does_not_inherit_the_physio_template():
    coaching = {"business": {"name": "Northstar Mindset Coaching", "niche": "mindset coaching for founders"},
                "offer": {"name": "12-week coaching"}}
    pack = GE.qualify_pack(coaching)
    assert pack["clinical"] is False
    blob = json.dumps(pack)
    assert "injury_area" not in blob and "pain_duration" not in blob
    assert "Which area is bothering you?" not in blob
    assert "the clinic's own calendar" not in pack["calendar"]
    physio = {"business": {"name": "Riverside Physio", "niche": "physiotherapy"}, "offer": {"name": "Initial assessment"}}
    clinical = GE.qualify_pack(physio)
    assert clinical["clinical"] is True
    assert "injury_area" in clinical["fields"] and "pain_duration" in clinical["fields"]
    assert clinical["calendar"] == "the clinic's own calendar"
    assert clinical["slot_noun"] == "assessment times"


def test_research_parses_the_business_and_creates_a_client_with_the_dossier():
    raw = "Add new DEMO Northstar Mindset Coaching fictional demo no website"
    target = DR.parse_target(raw)
    assert target["name"] == "DEMO Northstar Mindset Coaching"
    assert target["no_website"] is True
    assert "fictional" not in target["query"].lower() and "add new" not in target["query"].lower()
    # a normal website research is unchanged
    site = DR.parse_target("deep dive on acmecoaching.co.uk")
    assert site["domain"] == "acmecoaching.co.uk"
    # an explicit client name that starts with DEMO is still that name
    tool, args = clients_area.parse("add client DEMO Sam Patel, note: asked about March", OWNER)
    assert tool == "client_add" and args["name"] == "DEMO Sam Patel"
    tool, args = clients_area.parse(raw, OWNER)
    assert tool == "client_add" and args["name"] == "DEMO Northstar Mindset Coaching"
    with tenancy.use(tenant()):
        row, created = CM.add(OWNER, target["name"], None, research=False)
        assert created
        CM.attach_dossier(OWNER, row["id"], "They coach founders. Instagram data belongs to Instagram.",
                          [{"n": 1, "url": "https://instagram.com/northstar", "title": "Profile"}])
        listed = CM.list_clients(OWNER)
        hit = next(c for c in listed if c["id"] == row["id"])
        assert "founders" in hit["dossier"]
        full = CM.get(OWNER, row["id"])
        assert full["profile"]["dossier"]["sources"][0]["url"].startswith("https://instagram.com/")


def test_member_research_never_says_cited_or_a_banned_word_and_keeps_the_source_marker():
    prose = ("Instagram data cited belongs to Instagram. Built in GoHighLevel with a Haynes SOP, "
             "taught as lesson 4 in module 2 by Claude. See [1](https://instagram.com/northstar).")
    out = MF.scrub(prose)
    low = out.lower()
    for banned in ("cited", "gohighlevel", "highlevel", "ghl", "haynes", "lesson", "module", "sop"):
        assert banned not in low
    assert "[1](https://instagram.com/northstar)" in out
    assert MF.for_member({"tenant_id": "t1", "role": "client"}) is True
    assert MF.for_member({"role": "owner"}) is False


def test_checkout_csp_allows_the_wallet_hosts_the_card_frame_asks_for():
    csp = WB.checkout_csp("abc")
    for host in ("https://*.apple.com", "wss://*.apple.com", "https://cdn.plaid.com", "https://api.whop.com",
                 "https://c.paypal.com", "https://api.basistheory.com", "https://assets.braintreegateway.com"):
        assert host in csp
    assert "unsafe-inline" not in csp.split("script-src", 1)[1].split(";", 1)[0]


def test_answering_what_result_they_get_continues_the_build(monkeypatch):
    built = {}

    def fake_build(turn, tid, user, a):
        built["result"] = a.get("result")
        turn.say("The video sales page is ready.")
        return True

    monkeypatch.setattr(V, "_build_turn", fake_build)
    with tenancy.use(tenant()):
        tid = 41
        V._set_pending(tid, OWNER, {"offer": "12-week coaching", "price": "$2,000", "who": "founders"})
        turn = FakeTurn(tid, "They get a clear offer and their first five clients.")
        assert V.chat_turn(turn, tid, OWNER, turn.user_text) is True
        assert built["result"]
        said = " ".join(turn.said).lower()
        assert "result they get" not in said
        assert "ready" in said


def test_a_plain_webinar_answer_fills_the_open_question_and_builds(monkeypatch):
    built = {}

    def fake_build(turn, tid, user, a):
        built.update(a)
        turn.say("Your webinar is ready, including the slides.")
        return True

    monkeypatch.setattr(W, "_build_turn", fake_build)
    with tenancy.use(tenant()):
        tid = 42
        W._set_pending(tid, OWNER, {"topic": "How founders get their first clients"})
        turn = FakeTurn(tid, "It's for founders who have an offer and no clients yet.")
        assert W.chat_turn(turn, tid, OWNER, turn.user_text) is True
        assert built.get("who")
        assert "just need" not in " ".join(turn.said).lower()
        assert "slides" in " ".join(turn.said).lower()


def _gate_steps(steps):
    return [{"id": s["id"], "fields": [{"id": f[0], "required": f[3]} for f in s["fields"]]} for s in steps]

def test_onboarding_gate_collects_and_saves_the_result():
    gate = MO._gate(_gate_steps(MO.STEPS), {})
    fields = [f["id"] for s in gate for f in s["fields"]]
    assert "result" in fields and "niche" in fields and "pain" in fields
    saved = [f for block in gate[1]["saves"] for f in block["fields"]]
    assert "result" in saved and "niche" in saved and "pain" in saved
    # a step list that has no result field is unchanged: the gate stays the two steps the unit test pins
    thin = [{"id": "business", "fields": [{"id": "business_name", "required": True}, {"id": "offer", "required": True}, {"id": "price", "required": False}]},
            {"id": "audience", "fields": [{"id": "avatar", "required": True}]},
            {"id": "goals", "fields": [{"id": "goal_90d", "required": True}]}]
    g2 = MO._gate(thin, {})
    assert [s["id"] for s in g2] == ["business", "gate_who"]
    assert [f["id"] for f in g2[0]["fields"]] == ["business_name", "offer"]
    assert [f["id"] for f in g2[1]["fields"]] == ["avatar", "goal_90d"]


def test_goal_progress_stays_in_the_chat_that_started_it():
    with tenancy.use(tenant()):
        started = goals.start(OWNER, "get me 4 discovery calls a week from gym owners", thread_id=7, test=True)
        rows = te.tasks(None, OWNER["username"], limit=20, reconcile=False)
        goal_rows = [r for r in rows if str(r["task_id"]).startswith("goal:")]
        assert goal_rows and all(str(r["thread_id"]) == "7" for r in goal_rows)
        from operator_ai.api_browser import _in_thread
        assert all(_in_thread(r, "7") for r in goal_rows)
        assert all(not _in_thread(r, "9") for r in goal_rows)
        assert all(not _in_thread(r, "") for r in goal_rows)
        assert started["id"]


def test_member_ui_never_stringifies_an_object(tmp_path):
    card = (ROOT / "web/src/components/GoalCard.tsx").read_text(encoding="utf-8")
    agent_view = (ROOT / "web/src/views/Agent.tsx").read_text(encoding="utf-8")
    assert "map(plain)" in card and "plain(" in agent_view
    assert "String((c.approvals" not in agent_view
    ts = ROOT / "web" / "node_modules" / "typescript"
    if not ts.is_dir(): pytest.skip("web/node_modules/typescript is missing (npm install not run)")
    script = tmp_path / "plain.cjs"
    script.write_text(r"""
const ts = require(process.argv[2] + '/web/node_modules/typescript');
const fs = require('fs');
function load(rel) {
  const src = fs.readFileSync(process.argv[2] + rel, 'utf8');
  const js = ts.transpileModule(src, { compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 } }).outputText;
  const m = { exports: {} }; new Function('module', 'exports', 'require', js)(m, m.exports, require);
  return m.exports;
}
const F = load('/web/src/lib/format.ts');
const M = load('/web/src/components/taskProgressModel.ts');
const approval = { kind: 'plan', version: 2, why: 'Send the first email' };
const shown = F.plain([approval, { subject: 'Connect the calendar' }]);
if (shown.includes('[object Object]')) throw new Error(shown);
if (!shown.includes('plan v2') || !shown.includes('Connect the calendar')) throw new Error(shown);
const display = { label: 'Working', stale: false, final: false, working: true, effects_note: '' };
const tasks = [
  { task_id: 'goal:g1', source: 'goal_engine', final: false, display, thread_id: 7 },
  { task_id: 'goal:g2', source: 'goal', final: false, display, thread_id: 9 },
  { task_id: 'browse-1', source: 'member_browser', final: false, display, thread_id: 7 },
  { task_id: 'browse-2', source: 'member_browser', final: false, display, thread_id: 9 },
];
const here = M.tasksForThread(tasks, 7).map((t) => t.task_id);
const fresh = M.tasksForThread(tasks, null).map((t) => t.task_id);
if (JSON.stringify(here) !== JSON.stringify(['goal:g1', 'browse-1'])) throw new Error(JSON.stringify(here));
if (JSON.stringify(fresh) !== JSON.stringify([])) throw new Error(JSON.stringify(fresh));
console.log(JSON.stringify({ ok: true }));
""")
    r = subprocess.run(["node", str(script), str(ROOT)], capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout)["ok"] is True
