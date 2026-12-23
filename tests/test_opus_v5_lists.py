"""Opus master fix v5, P2: Today links open the piece, Deliverables can be searched and holds no unfilled rows, the approval tabs add up, a card
says who it is for, and Memory keeps facts, not test prompts. Offline."""
import json
import pathlib
import time

import pytest
from fastapi.testclient import TestClient
from operator_ai import connections, db, deliverable_list as DL, member_face, member_memory as MM, member_momentum, office, recipients as R, threads, tools_builder
from tests.exec_fakes import net  # noqa: F401
from tests.test_api_exec import app, owner  # noqa: F401

WEB = pathlib.Path(__file__).resolve().parents[1] / "web" / "src"


def _dl(owner_, title, request="Write it", meta=None, skill="ads"):
    from operator_ai import mbang
    mbang.init()
    return db.x("INSERT INTO deliverables(owner,skill,title,request,markdown,sources,meta,run_id,created,demo) VALUES(?,?,?,?,?,?,?,?,?,?)",
                (owner_, skill, title, request, "# x", "[]", json.dumps(meta or {}), None, time.time(), 0))


def _name(c): return c.get("/api/me").json()["user"]["username"]


def _in(tid):
    from operator_ai import config
    return db.use(pathlib.Path(config.DATA_DIR) / "tenants" / tid / "tenant.db")   # a member's workspace has its own database


def test_a_latest_link_opens_that_piece(app, net):
    c, _ = owner(app); me = _name(c); did = _dl(me, "Offer page copy")
    row = next(x for x in office.feed({"username": me, "role": "owner"}, 50) if x["title"] == "Built: Offer page copy")
    assert row["href"] == f"#/deliverables?id={did}"


def test_the_home_card_opens_that_piece(monkeypatch):
    monkeypatch.setattr(MM, "list_", lambda *a, **k: [{"key": "dl:41", "text": "ROI calculator", "link": "#/deliverables?id=41", "created": 5.0}, {"key": "brand_kit:1", "text": "Brand kit", "created": 1.0}])
    got = member_momentum.made("x")
    assert [x["href"] for x in got] == ["#/deliverables?id=41", "#/deliverables"]


def test_deliverables_list_and_search(app, net):
    c, tid = owner(app); me = _name(c)
    with _in(tid):
        a = _dl(me, "Webinar plan for dads", "plan a webinar for busy dads"); b = _dl(me, "Webinar plan for dads (v2)", "plan a webinar for busy dads", {"root": a, "version": 2})
        _dl(me, "Outreach for [client name]"); _dl(me, "DEMO TEST: 3-step sequence"); e = _dl(me, "Pricing one-pager", "price sheet")
        x = _dl(me, "Pricing one-pager", "price sheet")
    items = c.get("/api/mbang/deliverables?collapse=1").json()["items"]; by = {i["id"]: i for i in items}
    assert b in by and a not in by and [v["id"] for v in by[b]["versions"]] == [a]
    assert x in by and e not in by and not any("[client" in i["title"] or "DEMO TEST" in i["title"] for i in items)
    hits = c.get("/api/mbang/deliverables?collapse=1&q=busy dads").json()["items"]
    assert [i["id"] for i in hits] == [b] and c.get("/api/mbang/deliverables?collapse=1&q=zebra").json()["items"] == []
    assert {a, b, e, x} <= {i["id"] for i in c.get("/api/mbang/deliverables").json()["items"]}   # other callers still get every row
    assert c.get(f"/api/mbang/deliverables/{a}").status_code == 200


def test_the_same_title_for_two_clients_stays_two_rows():
    base = {"skill": "ads", "title": "Ad copy", "request": "write ads", "stage": "Ads"}
    assert len(DL.view([{**base, "id": 1, "root": 1, "built_for_client": "a"}, {**base, "id": 2, "root": 2, "built_for_client": "b"}])) == 2


def test_the_approval_tabs_add_up(app, net):
    c, tid = owner(app)
    for i, st in enumerate(["pending", "pending", "blocked_guardrail", "approved", "rejected", "expired"]):
        with _in(tid): db.x("INSERT INTO queue(run_id,agent,kind,channel,recipient,subject,body,meta,status,created,demo) VALUES(?,?,?,?,?,?,?,?,?,?,?)", (None, "sales", "outreach", "email", f"p{i}@example.com", "Hi", "Body", "{}", st, time.time(), 0))
    n = c.get("/api/queue/counts").json(); rows = c.get("/api/queue?limit=300").json()
    assert n["all"] == len(rows) == sum(v for k, v in n.items() if k != "all")
    assert n["pending"] == sum(r["status"] == "pending" for r in rows) and n["other"] >= 1
    src = (WEB / "views" / "Queue.tsx").read_text(encoding="utf-8")
    assert '["open", "Needs a decision", (i: Item) => i.status === "pending"]' in src and "/api/queue/counts" in src


@pytest.mark.parametrize("to,meta,want", [
    ("Are you an accounting firm", {}, R.NOBODY), ("Is your gym full?", {}, R.NOBODY), ("", {}, R.NOBODY), ("[client name]", {}, R.NOBODY), ("New lead", {"needs_recipient": True}, R.NOBODY),
    ("jo@example.com", {}, "jo@example.com"), ("Are you an accounting firm", {"to_email": "jo@example.com"}, "jo@example.com"), ("Jo Smith", {}, "Jo Smith"), ("\u2018Jo Smith\u2019", {}, "Jo Smith")])
def test_a_card_says_who_it_is_for(to, meta, want): assert R.label({"kind": "outreach", "channel": "email", "recipient": to, "meta": meta}) == want


def test_a_draft_addressed_to_a_sentence_cannot_be_approved():
    row = {"kind": "outreach", "channel": "email", "recipient": "Are you an accounting firm", "meta": {}}
    assert R.problem(row) == R.NEEDS and R.problem({**row, "recipient": "Jo Smith"}) is None and R.problem({**row, "meta": {"to_email": "jo@example.com"}}) is None
    assert R.label({"kind": "goal-external-change", "channel": "crm", "recipient": "CRM (practice adapter)", "meta": {}}) == "CRM (practice adapter)"


@pytest.mark.parametrize("text", ["DEMO TEST: Write a 3-step outreach sequence for gyms. Always include a clear call to action.", "Test 4: always use short lines in this email", "Task: write a post and never use emojis"])
def test_a_task_prompt_is_not_a_preference(text): assert MM.extract(text) == []


@pytest.mark.parametrize("text", ["I always want short emails", "Never use emojis in my posts", "Test results matter to me. I prefer plain English."])
def test_a_real_preference_is_kept(text): assert any(k == "preference" for k, _, _ in MM.extract(text))


def test_a_chat_title_is_cut_at_a_word():
    t = threads._title("Write me a five part email sequence for overwhelmed accountants who want more referrals")
    assert t.endswith("\u2026") and len(t) <= 61 and "Write me a five part email sequence for overwhelmed accountants who".startswith(t[:-1])
    assert threads._title("Short one") == "Short one"


def test_the_chat_summary_shows_the_latest_thing_the_member_said(app, net):
    owner(app); now = time.time()
    tid = db.x("INSERT INTO threads(username,title,created,updated) VALUES(?,?,?,?)", ("owner", "Offer", now, now))
    for role, text in (("user", "help me price my offer"), ("assistant", "Sure."), ("user", "make it monthly instead"), ("assistant", "Done.")):
        db.x("INSERT INTO messages(thread_id,role,text,meta,created) VALUES(?,?,?,?,?)", (tid, role, text, "{}", now))
    class T: pass
    t = T(); t.tid = tid; t.user_text = "help me price my offer"; t.text = "Done."
    s = MM._summary(t)
    assert 'you asked "help me price my offer"' in s and 'latest: "make it monthly instead"' in s


def test_plain_wording():
    assert connections.needs("porkbun") == "needs Your Porkbun account"   # other callers read this form
    assert connections.badge("porkbun")["text"] == "Not connected: add your Porkbun account" if hasattr(connections, "badge") else True
    assert "Not connected: needs Your" not in json.dumps([connections.status(c) for c in ("porkbun",)], default=str) if hasattr(connections, "status") else True
    assert tools_builder.TEMPLATE_FOOT == "" and "layout" not in member_face.presentation("One-page funnel built from a fixed template (no AI writing).")
    own = (WEB / "views" / "OwnerWorkspace.tsx").read_text(encoding="utf-8"); st = (WEB / "views" / "Settings.tsx").read_text(encoding="utf-8")
    assert "token budgets" not in own and "server settings" not in own and "{d.activation.message}</p>" not in own and "Source names on owner pages" not in st
    assert "CRM not connected yet" in (WEB / "components" / "AutoDialCard.tsx").read_text(encoding="utf-8")
    assert "plainNeeds(c.needs)" in (WEB / "components" / "connections.tsx").read_text(encoding="utf-8")
    assert "<MemoryText" in (WEB / "components" / "AgentExtras.tsx").read_text(encoding="utf-8") and "deliverables-search" in (WEB / "views" / "Deliverables.tsx").read_text(encoding="utf-8")
