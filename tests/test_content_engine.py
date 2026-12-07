"""Package 36: content pillars from recorded objections + owned assets + voice; concrete scripts; cadence by resources; repurposed items
resolve to real owned media or are BLOCKED (never 'watched'); companion article before any link; calendar rows are drafts whose approval
does not publish."""
import datetime as dt, json
import pytest
from zoneinfo import ZoneInfo
from operator_ai import db, content_engine as CE, growth_systems as G

U = {"username": "owner", "role": "owner", "id": 1}
Z = ZoneInfo("Europe/London")
NOW = dt.datetime(2026, 11, 9, 10, 0, tzinfo=Z)   # Monday

@pytest.fixture(autouse=True)
def _db():
    db.init(); G._init(); CE._init(); db.x("DELETE FROM content_assets")

class T:
    def __init__(s, txt=""): s.ev = []; s.user_text = txt; s.tid = None; s.deliverables = []
    def say(s, t, pace=True): s.ev.append(("say", t))
    def emit(s, e, save=True): s.ev.append(("emit", e))
    def step(s, sid, **k): s.ev.append(("step", k))
    def said(s): return "\n".join(e[1] for e in s.ev if e[0] == "say")
    def cards(s, k=None): return [e[1] for e in s.ev if e[0] == "emit" and e[1].get("t") == "card" and (k is None or e[1].get("kind") == k)]

A = {"owner_name": "A", "offer": "DEMO 8-week launch programme", "avatar": "course creators", "tone": "direct and blunt"}
B = {"owner_name": "B", "offer": "DEMO puppy training club", "avatar": "new dog owners", "tone": "warm and playful"}

def test_pillars_differ_for_two_members_with_different_objections_and_assets():
    oa = [{"text": "It's too expensive right now", "source": "objection tracker"}, {"text": "I've tried courses before", "source": "member: listed objection"}]
    ob = [{"text": "My puppy is too young", "source": "objection tracker"}]
    va = CE.register_asset("a", "video", "Launch Q&A recording", "https://cdn.example/a/qa.mp4", duration_s=1800)
    pa = CE.pillars_for(A, oa, [va]); pb = CE.pillars_for(B, ob, [])
    assert {p["label"] for p in pa} != {p["label"] for p in pb}
    assert any("too expensive" in p["label"] for p in pa) and any("puppy is too young" in p["label"] for p in pb)
    assert any(p["asset"] == va["id"] for p in pa) and not any(p["asset"] for p in pb)
    assert all(p["voice"] == "direct and blunt" for p in pa) and all(p["voice"] == "warm and playful" for p in pb)
    assert all(p["why"] for p in pa + pb)
    s = CE.script_for(pa[0], A); assert "too expensive" in s["hook"].lower() and s["cta"] and "guarantee" not in s["body"].lower()

def test_missing_or_rightsless_asset_is_blocked_and_nothing_claims_to_have_watched_it():
    va = CE.register_asset(U, "video", "Launch Q&A recording", "https://cdn.example/qa.mp4", duration_s=1800)
    pil = {"key": "repurpose", "label": "Clips from: Launch Q&A recording", "why": "your own long-form recording", "asset": va["id"], "voice": "plain"}
    ok = CE.repurpose_item(va["id"], [va], pil, A, "instagram")
    assert ok["status"] == "draft" and ok["inspected"] is False and "not rendered" in ok["render"] and "WATCH THE RENDER" in ok["script"]["clip_notes"]
    gone = CE.repurpose_item("media:999", [va], pil, A, "instagram"); assert gone["status"] == "BLOCKED" and "not found" in gone["reason"]
    noright = {**va, "id": "media:x", "rights": "unknown"}
    assert CE.repurpose_item("media:x", [noright], pil, A, "instagram")["status"] == "BLOCKED"
    with pytest.raises(ValueError): CE.register_asset(U, "video", "Someone else's talk", "https://youtube.example/v", rights="found_online")
    with pytest.raises(ValueError): CE.register_asset(U, "video", "Licensed talk", "https://x/v.mp4", rights="licensed", rights_evidence="")
    n0 = db.q("SELECT COUNT(*) c FROM queue WHERE agent='content_calendar'", one=True)["c"]
    cal = CE.build_calendar(U, A, days=14, networks=["facebook"], objections=[], assets=[noright], resources={"hours_per_week": 6, "editor": True, "long_form_per_week": 1}, now=NOW)
    assert cal["blocked"] and all(b["status"] == "BLOCKED" for b in cal["blocked"]) and any("BLOCKED" in r[2] for r in cal["rows"])
    n1 = db.q("SELECT COUNT(*) c FROM queue WHERE agent='content_calendar'", one=True)["c"]
    assert n1 - n0 == cal["queued"] == len(cal["items"])                     # blocked rows were never queued
    blob = json.dumps(cal).lower(); assert "watched" not in blob and "rendered successfully" not in blob
    assert all(it.get("inspected") in (None, False) for it in cal["items"])

def test_cadence_adapts_to_resources():
    lo = CE.cadence({"hours_per_week": 1}); mid = CE.cadence({"hours_per_week": 3}); hi = CE.cadence({"hours_per_week": 8, "editor": True, "long_form_per_week": 1})
    assert lo["per_week"] < mid["per_week"] < hi["per_week"] and not lo["clips"] and not mid["clips"] and hi["clips"]
    assert "Clip (30-60s)" in hi["formats"] and "Clip (30-60s)" not in lo["formats"]
    solo_long = CE.cadence({"hours_per_week": 3, "long_form_per_week": 2}); assert not solo_long["clips"]   # a recording with nobody to cut it is not a clip
    r = CE.resources_from_text("plan my content, I have 1 hour a week and no editor"); assert r == {"hours_per_week": 1.0, "editor": False}
    c1 = CE.build_calendar(U, A, days=14, networks=["facebook"], objections=[], assets=[], resources={"hours_per_week": 1}, now=NOW, queue=False)
    c2 = CE.build_calendar(U, A, days=14, networks=["facebook"], objections=[], assets=[], resources={"hours_per_week": 8, "editor": True}, now=NOW, queue=False)
    assert len(c1["items"]) == 4 and len(c2["items"]) == 10 and c1["queued"] == 0

def test_companion_article_must_exist_before_its_link_is_advertised():
    it = {"caption": "Hook\n\nBody\n\nCTA", "status": "draft"}
    b = CE.advertise_link(it, None); assert b["link_status"] == "BLOCKED" and b["link"] is None and "https://" not in b["caption"]
    b = CE.advertise_link(it, {"status": "draft", "url": "https://blog.example/post"}); assert b["link_status"] == "BLOCKED"
    b = CE.advertise_link(it, {"status": "published", "url": "http://blog.example/post"}); assert b["link_status"] == "BLOCKED"
    ok = CE.advertise_link(it, {"status": "published", "url": "https://blog.example/post"}); assert ok["link"] == "https://blog.example/post" and ok["caption"].endswith("https://blog.example/post")
    pg = {"id": "site:abc", "kind": "page", "title": "DEMO launch checklist", "ref": "/s/abc/home", "rights": "owned"}
    cal = CE.build_calendar(U, A, days=14, networks=["facebook"], objections=[], assets=[pg], resources={"hours_per_week": 3}, now=NOW, queue=False,
                            articles=[{"for": "site:abc", "status": "draft", "url": "https://blog.example/p"}])
    linked = [it for it in cal["items"] if it.get("asset") == "site:abc"]
    assert linked and all(it["link_status"] == "BLOCKED" and it.get("link") is None for it in linked)

def test_calendar_rows_are_drafts_whose_approval_does_not_publish():
    cal = CE.build_calendar(U, A, days=14, networks=["instagram", "facebook"], objections=[{"text": "I need to think about it", "source": "call reviews: 3 call(s)"}],
                            assets=[], resources={"hours_per_week": 3}, now=NOW)
    rows = db.q("SELECT * FROM queue WHERE agent='content_calendar' AND kind='social_post' ORDER BY id DESC LIMIT ?", (cal["queued"],))
    assert len(rows) == cal["queued"] >= 7 and all(x["status"] in db.OPEN for x in rows)
    metas = [json.loads(x["meta"]) for x in rows]
    assert all(m.get("scheduled_at") and m.get("why") and "approving marks it ready" in m.get("publish_note", "") for m in metas)
    assert any(m["needs_media"] for m in metas if m.get("calendar") == cal["calendar"]) and all(m.get("inspected") in (None, False) for m in metas)
    assert any("think about it" in m["pillar"].lower() for m in metas)
    from operator_ai.areas import social_schedule as SS
    SS._init()   # the publisher's own queue table, so an empty result means "nothing handed over", not "no table"
    assert db.q("SELECT COUNT(*) c FROM ex_social_queue", one=True)["c"] == 0        # nothing was handed to the publisher
    md = CE.calendar_markdown(cal); assert "## Pillars (and why)" in md and "does not publish" in md

def test_chat_calendar_uses_member_resources_and_recorded_objections():
    t = T("Build me a content calendar for 2 weeks on facebook and schedule the posts. I have 1 hour a week and no editor.")
    r = G.chat_turn(t, t.user_text, U, None)
    assert r is True and "2 posts a week" in t.said() and "Approving a draft doesn't publish it" in t.said()
    card = t.cards("ex_table")[0]; assert card["cols"][-1] == "Hook" and len(card["rows"]) == 4
    a = CE.collect_objections(U, extra=["They keep saying it's too expensive"])
    assert a and a[0]["source"].startswith("member") and "too expensive" in a[0]["text"]
    # recorded objections from call reviews (drills table) feed the pillars with their source
    db.x("CREATE TABLE IF NOT EXISTS drills(id INTEGER PRIMARY KEY, rep TEXT, call_id INTEGER, objection TEXT, drill TEXT, status TEXT DEFAULT 'open', created REAL)")
    db.x("INSERT INTO drills(rep,call_id,objection,drill,created) VALUES('rep',1,'price','{}',0)")
    # addendum-1 item 8: a drill only counts when it belongs to a real (non-practice) reviewed call
    from operator_ai import call_review
    call_review.init(); db.x("DELETE FROM calls WHERE id=1")
    db.x("INSERT INTO calls(id,consent_id,call_ref,rep,source,transcript,result,overall,created,reviewed_by,demo) VALUES(1,1,'c1','rep','transcript','x','{}',5,0,'owner',0)")
    got = CE.collect_objections(U); assert any(o["source"].startswith("call reviews") and "expensive" in o["text"] for o in got)
