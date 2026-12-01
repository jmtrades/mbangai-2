"""Audit of 596beae5, BLOCKER 1: public publishing without a tap.

Reproduced on 596beae5: four sentences that only DESCRIBE something as online / live (and one question) published a draft page to
/s/<slug>/ ("It's live… Anyone with the link can open it now"); a student's "Publish it." published with no card; funnel_edit changed
a LIVE page with no approval, and it was another user's page edited from the owner's chat.

After the fix every publish, live-page edit and own-domain set goes through ONE gate (exec_hub area 'hosted_site', gate "post"):
sites.publish_hosted and the live-edit functions refuse to run outside the approved card. Over HTTP, model off and model stubbed."""
import inspect, re
from pathlib import Path
import pytest
from operator_ai import automation, db, exec_hub as hub, sites
from tests.audit596_kit import EX, anon, cards, client, kinds, me, model, model_off, pending, turn

ROOT = Path(__file__).resolve().parents[1]
DESCRIBES = ["Plan an online workshop page for my physio clinic",
             "Is my landing page online yet?",
             "Design a sales page for my live online back pain class",
             "Plan a webinar funnel (free online taster workshop) for my physio clinic"]
MD = "# Back pain class\n\nA landing page for a physio clinic's back pain class.\n\n## Who it is for\nPeople with lower back pain."


@pytest.fixture(autouse=True)
def _real_gates(monkeypatch):
    monkeypatch.delenv("OPERATOR_DRAFT_PREVIEW_OPEN", raising=False)       # the suite's anonymous-preview switch is off: drafts are private
    monkeypatch.setenv("OPERATOR_PUBLIC_URL", "https://app.example.test")  # a real public base, so 'publish' has somewhere to publish to
    monkeypatch.setattr(hub, "SYNC", True)


def _site(user, tid=None, title="Back pain landing page"):
    with db.use(db.DB): return sites.build("landing", user, MD, title, thread_id=tid)

def _meta(slug):
    with db.use(db.DB): return sites._meta(slug)

def _all_slugs():
    with db.use(db.DB): return [f.parent.name for f in sites.root().glob("*/site.json")]

def _nothing_public(slugs):
    a = anon()
    for slug in slugs:
        assert not (_meta(slug).get("published") or {}).get("url"), slug
        for page in ("register", "watch", ""):
            assert a.get(f"/s/{slug}/{page}", follow_redirects=False).status_code == 404, (slug, page)

def _hosted_cards(): return pending("ex-hosted_site")


def test_publish_needs_tap_everywhere(monkeypatch):
    model_off(monkeypatch)
    o = client("owner"); s = client("student"); uo, us = me(o), me(s)
    assert uo["role"] == "owner" and us["role"] == "student"
    for q in _hosted_cards():   # start from a clean queue for this file
        with db.use(db.DB): db.x("UPDATE queue SET status='rejected' WHERE id=?", (q["id"],))
    own = _site(uo)                                                         # "after one draft landing page existed"

    # 1. words like 'online', 'live', 'free online', and a question, publish nothing and queue nothing
    for text in DESCRIBES:
        tid, m = turn(o, text)
        assert "It's live" not in m["text"] and "Anyone with the link can open it" not in m["text"], (text, m["text"][:200])
        _nothing_public(_all_slugs())
        assert _hosted_cards() == [], (text, _hosted_cards())
    assert not sites.asked_to_publish(DESCRIBES[0]) and not sites.asked_to_publish(DESCRIBES[2]) and not sites.asked_to_publish(DESCRIBES[3])
    assert sites.is_question(DESCRIBES[1]) and not sites.asked_to_publish("Has it been published?")
    assert sites.asked_to_publish("get it online") and sites.asked_to_publish("Publish it.")           # item 35: 'get it online' is an ask

    # 2. a student's "Publish it." makes exactly one pending post card and publishes nothing; only the owner's tap publishes
    tid_s, _ = turn(s, "hello")
    mine = _site(us, tid=tid_s, title="Student landing page")
    _, m = turn(s, "Publish it.", tid_s)
    assert "It's live" not in m["text"] and "waiting" in m["text"].lower() or "Approve" in m["text"], m["text"]
    _nothing_public([mine["slug"], own["slug"]])
    q = _hosted_cards()
    assert len(q) == 1 and q[0]["kind"] == "ex-hosted_site" and q[0]["meta"].get("ex_action"), q
    xid = q[0]["meta"]["ex_action"]
    with db.use(db.DB): act = hub.public(xid)
    assert act["status"] == "awaiting" and act["summary"]["gate"] == "post" and act["op"] == "publish" and act["payload"]["slug"] == mine["slug"]
    assert automation.TOOL_KIND["netlify_publish"] == "post" and automation.kind_of({"tool": "netlify_publish"}) in automation.LOCKED
    assert [c["action"]["id"] for c in cards(m, "ex_action")] == [xid] and cards(m, "ex_action")[0]["can_approve"] is False
    turn(s, "Publish it.", tid_s)                                           # asking again is the same card, not a second one
    assert len(_hosted_cards()) == 1
    r = s.post(f"{EX}/actions/{xid}/decide", json={"decision": "approved"})  # the student can't approve their own card
    assert r.status_code in (401, 403), r.text
    _nothing_public([mine["slug"]])
    r = s.post(f"/api/mbang/sites/{mine['slug']}/publish")                  # the publish button is not a way round it either
    assert r.status_code == 200 and r.json().get("published") is False and r.json().get("pending") is True, r.text
    _nothing_public([mine["slug"]]); assert len(_hosted_cards()) == 1
    r = o.post(f"{EX}/actions/{xid}/decide", json={"decision": "approved"})  # the owner's tap on that card
    assert r.status_code == 200 and r.json()["status"] == "done", r.text
    url = (_meta(mine["slug"]).get("published") or {}).get("url")
    assert url and url.startswith("https://app.example.test/s/" + mine["slug"])
    assert anon().get(f"/s/{mine['slug']}/{_meta(mine['slug'])['pages'][0]}").status_code == 200
    assert _hosted_cards() == []

    # 3. funnel_edit on the now-LIVE page queues the change; the live copy is untouched until the owner's tap
    before = _meta(mine["slug"])["copy"]["headline"]
    _, m = turn(s, "Change the headline to Walk taller in four weeks", tid_s)
    assert _meta(mine["slug"])["copy"]["headline"] == before, "a live page changed without a tap"
    q = _hosted_cards(); assert len(q) == 1, (q, kinds(m), m["text"][:400])
    with db.use(db.DB): act = hub.public(q[0]["meta"]["ex_action"])
    assert act["op"] == "edit" and act["summary"]["gate"] == "post" and act["status"] == "awaiting"
    assert "Done:" not in m["text"] and "unchanged" in m["text"]
    assert o.post(f"{EX}/actions/{act['id']}/decide", json={"decision": "approved"}).json()["status"] == "done"
    assert _meta(mine["slug"])["copy"]["headline"] == "Walk taller in four weeks"

    # 4. the owner's chat can't edit a student's page by accident: 'it' is the owner's own page, never somebody else's
    for slug in [x for x in _all_slugs() if _meta(x).get("username") == uo["username"]]:
        with db.use(db.DB): sites.archive(slug, uo, True)                   # the owner now has no page of their own
    _, m = turn(o, "Change the headline to Owner was here")
    assert _meta(mine["slug"])["copy"]["headline"] == "Walk taller in four weeks"
    assert _hosted_cards() == [] and "Owner was here" not in str(_meta(mine["slug"])["copy"])
    with db.use(db.DB): assert sites.latest(uo, None) is None and sites.latest(us, None)["slug"] == mine["slug"]


def test_publish_needs_tap_everywhere_model_on(monkeypatch):
    """The same, with the model ON and choosing the publish tool for every sentence (the worst the planner can do)."""
    o = client("owner"); uo = me(o)
    model(monkeypatch, reply="It's live. Anyone with the link can open it now.", plan={"action": "tools", "say": "", "calls": [{"tool": "netlify_publish"}]})
    tid, _ = turn(o, "hello there")
    own = _site(uo, tid=tid, title="Owner page for the model run")
    n0 = len(_hosted_cards())
    for text in DESCRIBES:
        _, m = turn(o, text, tid)
        _nothing_public([own["slug"]])
        assert len(_hosted_cards()) == n0, (text, m["text"][:200])
        assert "It's live" not in m["text"] and "Anyone with the link can open it" not in m["text"], (text, m["text"][:300])
    _, m = turn(o, "Publish it.", tid)                                       # the owner asking in chat still gets a card, not a publish
    _nothing_public([own["slug"]])
    q = [x for x in _hosted_cards()]; assert len(q) == n0 + 1
    assert "It's live" not in m["text"]
    xid = q[-1]["meta"]["ex_action"]
    with db.use(db.DB): slug = hub.public(xid)["payload"]["slug"]            # the newest page of this chat
    assert _meta(slug)["thread_id"] == tid and not _meta(slug).get("published")
    assert o.post(f"{EX}/actions/{xid}/decide", json={"decision": "approved"}).json()["status"] == "done"
    assert (_meta(slug).get("published") or {}).get("url")


def test_publish_functions_refuse_outside_the_gate(monkeypatch):
    o = client("owner"); uo = me(o)
    s1 = _site(uo, title="Gate unit page")
    with db.use(db.DB):
        with pytest.raises(sites.NeedsTap): sites.publish_hosted(s1["slug"], uo, "https://app.example.test")
        assert not sites._meta(s1["slug"]).get("published")
        got = sites.go_live(dict(s1), uo, ask="build it and publish it")     # a build that asks to publish: a card, never a publish
        assert not sites._meta(s1["slug"]).get("published") and got.get("publish_pending", {}).get("status") == "awaiting"
        with sites.gate_open(s1["slug"]): sites.publish_hosted(s1["slug"], uo, "https://app.example.test")
        for fn, args in ((sites.edit, ({"headline": "New"},)), (sites.customise, ("make it bolder",)), (sites.restore, (0,))):
            with pytest.raises(sites.NeedsTap): fn(s1["slug"], uo, *args)    # live now: every edit path needs the tap


def test_no_call_site_publishes_outside_the_gate():
    """Static: publish_hosted is called only by the approved action (areas/publish_site.py run_hosted_*)."""
    bad = []
    for f in (ROOT / "operator_ai").rglob("*.py"):
        src = f.read_text(encoding="utf-8", errors="ignore")
        for n, line in enumerate(src.splitlines(), 1):
            if re.search(r"\bpublish_hosted\(", line) and not line.lstrip().startswith(("def ", "#", '"""')) and "raise" not in line:
                if not (f.name == "publish_site.py" and "_gated(" in line): bad.append(f"{f.name}:{n}: {line.strip()[:90]}")
    assert bad == [], bad
    assert "gate_is_open(slug)" in inspect.getsource(sites.publish_hosted)
    from operator_ai.areas import publish_site as PS   # noqa: F401
    assert all(o.get("gate") == "post" for o in hub.AREAS["hosted_site"]["ops"].values())
