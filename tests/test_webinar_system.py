"""Webinar system: plan -> build -> schedule -> registrants -> reminders queued for approval -> room -> attendance -> follow-ups queued."""
import io, json, re, time
from fastapi import FastAPI
from fastapi.testclient import TestClient
from operator_ai import webinar_system as W, sites, tenancy, db, exec_hub as hub
from tests.exec_fakes import net, tenant, OWNER  # noqa: F401

REQ = "run a webinar on getting booked calls from Instagram for my offer Client Engine Coaching $2,000 on Thursday at 7pm"

def _app():
    a = FastAPI(); a.include_router(W.router); a.include_router(sites.router); return TestClient(a)

def test_plan_structure_citations_and_no_names_for_members():
    p = W.plan(REQ, {"role": "owner", "username": "boss"}, owner=True)
    assert p["topic"].startswith("getting booked calls") and p["offer"].startswith("Client Engine") and p["price"] == 2000
    keys = [s["key"] for s in p["run_of_show"]]
    assert keys == ["intro", "story", "content", "beliefs", "offer", "close", "qa"] and p["total_min"] == sum(s["minutes"] for s in p["run_of_show"])
    assert len(p["slides"]) >= 12 and all(s["notes"] for s in p["slides"])
    assert any(c["line"] > 0 and c["quote"] for s in p["run_of_show"] for c in s["cites"])          # owner: file + line + quote
    assert "PLACEHOLDER" in json.dumps(p) and "AI-drafted" in p["disclosure"]
    m = W.plan(REQ, {"role": "member", "username": "x"}, owner=False)
    assert not W.NAMES.search(json.dumps(m)) and all(c["line"] == 0 for s in m["run_of_show"] for c in s["cites"])
    assert not re.search(r"\$\d+k|guarantee", json.dumps(m["slides"]), re.I)

def test_schedule_tz_and_ics():
    st, picked = W.parse_start("thursday at 7pm", "Europe/London", now=1793000000)
    assert picked and time.strftime("%H", time.gmtime(st)) in ("19", "18")
    ev = W.create(REQ, {"role": "owner", "username": "boss"}, demo=True)
    ics = W.ics(ev, "https://x.test")
    assert "BEGIN:VEVENT" in ics and "DTSTART:" in ics and f"/w/{ev['id']}/room" in ics and ev["when"]["tz"] == "Europe/London"

def test_deck_files():
    ev = W.create(REQ, {"role": "owner", "username": "boss"})
    h = W.deck_html(ev); assert h.count('<section class="s') == len(ev["plan"]["slides"])
    from pptx import Presentation
    prs = Presentation(io.BytesIO(W.deck_pptx(ev))); assert len(prs.slides) == len(ev["plan"]["slides"])
    assert prs.slides[0].notes_slide.notes_text_frame.text

def test_end_to_end_gated(net):
    t = tenant()
    with tenancy.use(t):
        ev = W.create(REQ, OWNER, demo=True)
        site = sites.build("webinar", OWNER, "# x", ev["plan"]["title"]); ev["site"] = site; W.save(ev)
        c = _app()
        # a real registration through the built page joins the registrant list
        r = c.post(f"/s/{site['slug']}/submit", data={"name": "Real Person", "email": "real@example.com", "_page": "register"}, follow_redirects=False)
        assert r.status_code == 303
        assert W.sync_site(ev["id"]) == 1
        ppl = W.people(ev["id"]); assert len(ppl) == 6 and sum(1 for p in ppl.values() if p["demo"]) == 5
        assert all("(DEMO)" in p["name"] for p in ppl.values() if p["demo"])
        q = W.queue(W.load(ev["id"]), "reminders", OWNER, "https://x.test")
        assert q["status"] == "awaiting" and q["count"] >= 6
        row = db.q("SELECT status FROM queue WHERE id=(SELECT qid FROM ex_actions WHERE id=?)", (q["action"],), one=True)
        assert row and row["status"] == "pending"
        # the room plays (evergreen, slide deck) and records attendance, chat and offer clicks
        ev = W.load(ev["id"]); ev["when"]["starts"] = time.time() - 60; W.save(ev)
        tok = ppl["real@example.com"]["token"]
        h = c.get(f"/w/{ev['id']}/room?r={tok}").text
        # pkg 28: the in-app room is an automated showing of the deck/recording, so it is labelled NOW SHOWING, never LIVE (old assertion encoded the fake-live label)
        assert "NOW SHOWING" in h and not re.search(r"\bLIVE\b", h) and "SL=" in h and "AI-drafted" in h
        assert c.post(f"/w/{ev['id']}/ping", json={"r": tok, "s": 15}).json()["ok"]
        assert c.post(f"/w/{ev['id']}/chat", json={"r": tok, "text": "<b>how much?</b>"}).json()["ok"]
        assert c.post(f"/w/{ev['id']}/offer", json={"r": tok}).json()["ok"]
        assert c.get(f"/w/{ev['id']}/chat").json()["messages"][0]["text"] == "<b>how much?</b>"   # stored raw, escaped on render
        s = W.stats(ev["id"]); assert s["attended"] == 1 and s["offer_clicks"] == 1 and s["no_show"] == 5 and s["chat_messages"] == 1
        assert c.get(f"/w/{ev['id']}/event.ics").headers["content-type"].startswith("text/calendar")
        for seg in ("attended", "no_show"):
            f = W.queue(W.load(ev["id"]), "followup", OWNER, "https://x.test", seg); assert f["status"] == "awaiting"
        assert W.queue(W.load(ev["id"]), "followup", OWNER, "", "bought")["status"] == "empty"
        assert W.by_tenant()[W._tid()]["registrants"] == 6
    assert net.calls == []

def test_send_skips_demo_and_sms():
    from operator_ai.areas import webinar as A
    sent = []
    real = A.em._send_batch
    A.em._send_batch = lambda h, p, ctx, s, b: (sent.append(p["to"][0]) or [{"to": p["to"][0], "id": "stub"}], [])
    try:
        out = A._send(None, {"messages": [{"ch": "email", "to": "d@example.test", "demo": True}, {"ch": "sms", "to": "+447700900000"},
                                          {"ch": "email", "to": "r@example.com", "subject": "s", "body": "b"}]}, {"conn": {}, "mode": "practice"})
        assert sent == ["r@example.com"] and out["sms_not_sent_no_provider"] == 1 and out["skipped_demo_or_unsubscribed"] == 1
    finally:
        A.em._send_batch = real

def test_adapters_off_without_keys(monkeypatch):
    for k in ("ZOOM_ACCOUNT_ID", "ZOOM_CLIENT_ID", "YOUTUBE_OAUTH_TOKEN"): monkeypatch.delenv(k, raising=False)
    a = W.adapters(); assert not a["zoom_webinar"]["on"] and "UNSUPPORTED" in a["youtube_live"]["note"] and a["in_app_room"]["on"]
    # addendum 13 (new policy; was "OFF" without keys / "ON" with keys): the Zoom / YouTube handlers are explicitly unsupported in this build, so
    # keys being present never turns them "on", and the in-app room is never presented as live video hosting
    for k in ("ZOOM_ACCOUNT_ID", "ZOOM_CLIENT_ID", "YOUTUBE_OAUTH_TOKEN"): monkeypatch.setenv(k, "DEMO-not-a-key")
    a = W.adapters(); assert not a["zoom_webinar"]["on"] and not a["youtube_live"]["on"] and a["zoom_webinar"]["keys_present"] and not a["zoom_webinar"]["supported"]
    assert "UNSUPPORTED" in a["zoom_webinar"]["note"] and a["in_app_room"]["live_hosting"] is False and "not live video hosting" in a["in_app_room"]["note"]

def test_all_webinar_ops_gated():
    hub.load_areas()
    assert all(o.get("gate") in hub.GATES for o in hub.AREAS["webinar"]["ops"].values())

def test_proxy_allows_room_only():
    from operator_ai import public_proxy as P
    assert P.WEBINAR_RE.match("/w/abcdef01234567/room") and not P.WEBINAR_RE.match("/w/abcdef01234567/../api") and not P.WEBINAR_RE.match("/api/webinar")

def test_confirm_page_gives_registrant_their_room_link_only(net):
    t = tenant()
    with tenancy.use(t):
        ev = W.create(REQ, OWNER)
        site = sites.build("webinar", OWNER, "# x", ev["plan"]["title"]); ev["site"] = site; W.save(ev); W.link_site(ev, site)
        c = _app()
        r = c.post(f"/s/{site['slug']}/submit", data={"name": "Pat Real", "email": "pat@example.com", "_page": "register"}, follow_redirects=False)
        loc = r.headers["location"]; assert "/confirm?r=" in loc
        tok = loc.split("r=")[1]; assert W.people(ev["id"])["pat@example.com"]["token"] == tok
        h = c.get(loc).text
        assert f"/w/{ev['id']}/room?r={tok}" in h and f"/w/{ev['id']}/event.ics" in h and "Pat" in h
        anon = c.get(f"/s/{site['slug']}/confirm").text
        assert f"/w/{ev['id']}/event.ics" in anon and "room?r=" not in anon
        assert c.get(f"/s/{site['slug']}/confirm?r=forged").text.count("room?r=") == 0
        me = c.get(f"/w/{ev['id']}/me", params={"r": tok}).json()
        assert me["email"] == "pat@example.com" and me["room"].endswith(tok) and "people" not in me
        assert c.get(f"/w/{ev['id']}/me", params={"r": "nope"}).status_code == 404
        assert W.sync_site(ev["id"]) == 0   # already on the list, no duplicate
    assert net.calls == []

def test_deck_is_styled_16x9_with_notes():
    ev = W.create(REQ, {"role": "owner", "username": "boss"})
    h = W.deck_html(ev); assert "--bg:#0b0d12" in h and "aspect-ratio:16/9" in h and "Speaker notes" in h and "@media print" in h
    from pptx import Presentation
    prs = Presentation(io.BytesIO(W.deck_pptx(ev)))
    assert abs(prs.slide_width / prs.slide_height - 16 / 9) < 0.01 and all(s.notes_slide.notes_text_frame.text for s in prs.slides)
    assert any("PLACEHOLDER" in sh.text_frame.text for s in prs.slides for sh in s.shapes if sh.has_text_frame)

def test_ai_polish_merges_good_fields_and_rejects_claims(monkeypatch):
    from operator_ai import llm
    good = {"title": "Get booked calls from Instagram without cold DMs", "hook": "For coaches tired of posting with no calls.",
            "promise": "Leave with a 3-step plan to turn followers into booked calls this week.",
            "shifts": [{"title": f"Shift {i}", "old": "More posts means more clients", "new": "One clear offer post beats ten tips", "example": "A hypothetical coach swaps daily tips for one offer post."} for i in range(3)],
            "objections": [{"q": "I don't have time", "a": "It takes 20 minutes a day."}] * 3, "close": "Book a call using the button below.",}
    bad = dict(good, title="Make $10k a month guaranteed", hook="Mentored by MBang himself")
    monkeypatch.setattr(llm, "budget_zero", lambda: False); monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(llm, "chat", lambda *a, **k: (good, {}))
    p = W.plan(REQ, {"role": "owner", "username": "boss"}, owner=True)
    assert p["copy_source"] == "ai" and p["title"] == good["title"] and p["slides"][4]["bullets"][0].startswith("Old belief")
    monkeypatch.setattr(llm, "chat", lambda *a, **k: (bad, {}))
    p = W.plan(REQ, {"role": "owner", "username": "boss"}, owner=True)
    # addendum 13 (new policy): the default variant is a scheduled showing, so the fallback title is "Free workshop", never "live" (was: "Free live workshop")
    assert "$10k" not in p["title"] and "MBang" not in p["hook"] and p["title"].startswith("Free workshop") and " live " not in f" {p['title'].lower()} "
    assert W.plan(REQ, {"role": "owner", "username": "boss"}, owner=True, variant="live")["title"].startswith("Free live workshop")
