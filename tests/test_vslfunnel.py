"""vslfn: the done-for-you VSL funnel. One intake card -> built, hosted, QA-scored pages -> approval tap -> live.
Public pages are driven through the real routes (TestClient): apply one question per screen, routing both ways, the lead
inbox, drafts in the approval queue (never sent), pixel events only on a qualified confirm. No network, no AI."""
import json, re, zipfile, io, pytest
from fastapi.testclient import TestClient
from operator_ai import tenancy, sites, db, vslfunnel as V, llm
from tests.exec_fakes import tenant, OWNER
from tests.test_agent_exec import T

@pytest.fixture(autouse=True)
def _preconfirmed(monkeypatch):   # these tests are about the built pages; the cost card / Go ahead step has its own tests (test_phase2_pause_resume)
    from operator_ai import paused_builds
    monkeypatch.setattr(paused_builds, "needs_confirm", lambda action: 0.0)


@pytest.fixture(autouse=True)
def _offline(monkeypatch):
    monkeypatch.setattr(llm, "budget_zero", lambda: True)
    monkeypatch.setattr(V.oauth_connect if hasattr(V, "oauth_connect") else __import__("operator_ai.oauth_connect").oauth_connect, "public_base", lambda r=None: "https://pub.example")

@pytest.fixture(scope="module")
def client():
    from operator_ai.app import app
    return TestClient(app)

ANS = ("VSL funnel answers\nOffer: 12-week 1:1 fat-loss coaching\nPrice: £3,000\nWho: busy dads over 35\nResult: lose 10 kg and keep it off\n"
       "Not for: people looking for a quick fix\nProof: not yet\nBooking: \nVideo: Launch text-only first, add the video later")

def _build(tid=901):
    t1 = T("build me a VSL funnel", tid); assert V.chat_turn(t1, tid, OWNER, t1.user_text)
    card = t1.cards("vsl_intake")[0]; assert len({f["q"] for f in card["fields"]}) <= 5 and [f["key"] for f in card["fields"] if f.get("required")] == ["offer", "price", "who", "result"]
    t2 = T(ANS, tid); assert V.chat_turn(t2, tid, OWNER, ANS)
    f = t2.cards("vsl_funnel")[0]["funnel"]
    return f, t2

def test_intent():
    assert V.wants_funnel("build my VSL funnel") and V.wants_funnel("I need a video sales letter funnel for my coaching")
    assert not V.wants_funnel("write my VSL script") and not V.wants_funnel("review my VSL") and not V.wants_funnel("build a webinar funnel")

def test_build_qa_and_publish_gate():
    t = tenant()
    with tenancy.use(t):
        f, t2 = _build()
        m = sites._meta(f["slug"])
        assert m["kind"] == "vslf" and not m.get("published") and f["qa"]["score"] >= 85 and f["qa"]["can_publish"]
        sc = f["script"][f["copy"]["length"]]; assert len(sc) == 9 and len(f["script"]["long"]) == 9 and any("[" in s["say"] for s in sc)   # proof is a marked placeholder, never invented
        txt = json.dumps(m["copy"])
        assert not re.search(r"guarantee|only \d+ spots|limited time|mbang|haynes", txt, re.I)
        assert "Approve" in " ".join(t2.said) and "Nothing is sent" in " ".join(t2.said)
        # a fake claim via settings is refused
        r = V.settings_(f["slug"], OWNER, {"brand": "Dad Strong"}); m = sites._meta(f["slug"])
        assert not r["errors"] and m["copy"]["brand"] == "Dad Strong" and "Your business" not in json.dumps(m["copy"])
        assert V.settings_(f["slug"], OWNER, {"brand": "Jeremy Haynes Coaching"})["errors"]
        lt = " ".join(x["p"] for x in m["copy"]["letter"]); assert "[" not in lt and "Answer each" not in lt
        assert all(b.get("answer") for b in m["copy"]["confirm"]["breakouts"])
        r = V.settings_(f["slug"], OWNER, {"headline": "Make £10k a month guaranteed"}); assert r["errors"] and "guaranteed" not in sites._meta(f["slug"])["copy"]["headline"]
        st = V.request_publish(f["slug"], OWNER)
        assert sites._meta(f["slug"])["published"]["url"].endswith(f"/s/{f['slug']}/watch") and st["live_url"]
        q = db.q("SELECT * FROM queue WHERE kind='funnel-publish'", one=True); assert q["status"] == "approved"

def test_public_flow_routing_leads_and_drafts(client):
    t = tenant()
    with tenancy.use(t):
        f, _ = _build(902); slug = f["slug"]
        V.request_publish(slug, OWNER)
    w = client.get(f"/s/{slug}/watch?utm_source=fb&utm_campaign=c1")
    assert w.status_code == 200 and "noindex" in w.headers.get("x-robots-tag", "") and "Preview" not in w.text   # fix prompt v2: /watch is noindex even when live
    assert "<script" not in w.text.lower()
    a = client.get(f"/s/{slug}/apply?utm_source=fb"); assert a.status_code == 200 and 'name="email"' in a.text

    def apply(name, email, answers):
        r = client.post(f"/s/{slug}/submit", data={"_page": "apply", "name": name, "email": email, "phone": "", "utm_source": "fb"}, follow_redirects=False)
        assert r.status_code == 303; loc = r.headers["location"]; tok = re.search(r"[?&]t=([^&]+)", loc).group(1)
        for i, (k, v) in enumerate(answers):
            pg = client.get(loc); assert pg.status_code == 200 and "<script" not in pg.text.lower()
            r = client.post(f"/s/{slug}/submit", data={"_page": "apply", "_step": str(i + 2), "t": tok, "a": v}, follow_redirects=False); loc = r.headers["location"]
        return tok, loc
    qa = V._questions(sites._meta(slug)["copy"])
    good = [(q["key"], q["opts"][0] if q.get("opts") else "I keep restarting diets") for q in qa[1:]]
    tok, loc = apply("Demo Lead A", "demo.a@example.com", good)
    assert "/book" in loc, loc
    r = client.post(f"/s/{slug}/submit", data={"_page": "book", "t": tok, "booked": "1"}, follow_redirects=False)
    assert "/confirm" in r.headers["location"]
    c = client.get(r.headers["location"]); assert c.status_code == 200 and "facebook.com/tr" not in c.text   # no pixel id set: no tracking tags at all
    assert client.get(f"/s/{slug}/confirm").status_code in (302, 303, 307, 200) and "Your call is booked" not in client.get(f"/s/{slug}/confirm", follow_redirects=True).text
    bad = [(q["key"], q["opts"][-1] if q.get("opts") else "just curious") for q in qa[1:]]
    tok2, loc2 = apply("Demo Lead B", "demo.b@example.com", bad)
    assert "/received" in loc2, loc2
    with tenancy.use(t):
        L = V.leads(slug, OWNER); assert {l["email"] for l in L} == {"demo.a@example.com", "demo.b@example.com"}
        drafts = db.q("SELECT * FROM queue WHERE agent='vsl_funnel' AND kind!='funnel-publish'") or []
        assert drafts and all(d["status"] in ("pending", "blocked_guardrail") for d in drafts)   # drafts only: never auto-sent
        z = zipfile.ZipFile(io.BytesIO(V.download_zip(sites._meta(slug)))); assert "index.html" in z.namelist()

def test_pixel_only_on_qualified_confirm(client):
    t = tenant()
    with tenancy.use(t):
        f, _ = _build(903); slug = f["slug"]
        V.settings_(slug, OWNER, {"pixel": "123456789012345"}); V.request_publish(slug, OWNER)
        m = {**sites._meta(slug), "published": {"url": "https://example.test/demo"}}   # tags only ever go on a published page, for a visitor who opted in
        # a PROVIDER-CONFIRMED qualified booking (signed webhook -> booking_state record) fires Schedule. New policy (addendum 12): an owner-set
        # time is 'owner_reported', not provider-confirmed, so it fires Lead but never Schedule (old assertion: owner-set fired Schedule).
        # The lead's own 'I've booked' click (booked=1, no time, no booking record) is only a claim: no Schedule/CompleteRegistration.
        from operator_ai import booking_state as BS
        rec = BS.confirm_from_provider(kind="webhook_signature", verified=True, provider="calendly", event_id="evt-903", readback={}, attendee="q@example.com",
                                       start="2031-03-04T15:00:00+00:00", account_id="cal-acct", generation="g1")
        h_conf = V.render_page(m, "confirm", {"lead": {"route": "Q", "px": {}, "token": "t" * 16, "answers": {}, "booking_id": rec["id"]}, "utm": {}, "tracking_consent": True})
        h_owner = V.render_page(m, "confirm", {"lead": {"route": "Q", "px": {}, "token": "t" * 16, "answers": {}, "booked": 1, "booked_at": "2031-03-04T15:00"}, "utm": {}, "tracking_consent": True})
        h_claim = V.render_page(m, "confirm", {"lead": {"route": "Q", "px": {}, "token": "t" * 16, "answers": {}, "booked": 1}, "utm": {}, "tracking_consent": True})
        h_rec = V.render_page(m, "received", {"lead": {"route": "H", "px": {}, "token": "t" * 16, "answers": {}}, "utm": {}, "tracking_consent": True})
    assert "ev=Schedule" in h_conf and "ev=CompleteRegistration" not in h_conf   # a call booking is not a registration: objectives are never mixed (journey.TRACKING_MATRIX)
    assert "ev=Lead" in h_owner and "ev=Schedule" not in h_owner and "ev=CompleteRegistration" not in h_owner and "as arranged with the team" in h_owner
    assert "ev=Lead" in h_claim and "ev=Schedule" not in h_claim and "ev=CompleteRegistration" not in h_claim
    assert "ev=Schedule" not in h_rec and "ev=CompleteRegistration" not in h_rec


def test_t228u_wording_fixes():
    """Template pages say 'edit anytime' (never 'rewrite it before you publish'); the build opener reads as plain English."""
    from operator_ai import sites, agent
    assert "before you publish" not in sites.TEMPLATE_NOTE + sites.TEMPLATE_PUB and "anytime" in sites.TEMPLATE_NOTE and "anytime" in sites.TEMPLATE_PUB
    h = sites._shell({"brand": "X"}, "t", "<p>x</p>")
    pub = sites.finish({"ai": False, "kind": "vsl", "copy": {}, "published": True}, h)
    assert "before you publish" not in pub and "drafted with AI" not in pub
    assert agent._say_name("Client acquisition & outreach") == "client acquisition and outreach plan"
    assert "&" not in agent._say_name("Webinar plan & script") and agent._say_name("VSL script") == "VSL script"


def test_implied_track_record_is_dropped():
    from operator_ai import vslfunnel as v
    c = {"price": "£1,800"}
    assert v.clean_line("One simple habit that helped every dad I’ve coached.", c) == ""
    assert v.clean_line("I have coached hundreds of men. Here is a simple habit.", c) == "Here is a simple habit."
    assert v.clean_line("A simple habit for busy dads.", c) == "A simple habit for busy dads."
    assert v.clean_line("One simple change that helped a dad lose the first 3 kg.", c) == ""
    assert v.clean_line("One client of mine dropped 4 kg. Try this.", c) == "Try this."
    assert v.clean_line("This habit can help you lose the first 3 kg.", c) != ""


def test_request_windows_never_say_booked_on_the_public_route(client):
    """Package 13: a request-a-time lead (no calendar embed) is a REQUEST on every path the public route touches: the confirm page says
    'Request received' (never booked), the pixel fires no Schedule/CompleteRegistration, the drafts are 'request received' (no
    confirmation / selfie prompt), and there is no ICS to download. (This was the submit->_queue_finish 'booked' wording defect.)"""
    t = tenant()
    with tenancy.use(t):
        f, _ = _build(904); slug = f["slug"]
        V.settings_(slug, OWNER, {"pixel": "123456789012345", "booking_url": ""}); V.request_publish(slug, OWNER)
        _m = sites._meta(slug); _m["published"] = {"url": "https://example.test/demo"}; V._save(_m)
        qa = V._questions(sites._meta(slug)["copy"]); ws = V.windows(sites._meta(slug)["copy"])[:2]
    client.cookies.set(V.tracking_cookie(slug), "1")   # this visitor opted in to ad tracking
    r = client.post(f"/s/{slug}/submit", data={"_page": "apply", "name": "Demo Req", "email": "demo.req@example.com", "phone": ""}, follow_redirects=False)
    loc = r.headers["location"]; tok = re.search(r"[?&]t=([^&]+)", loc).group(1)
    for i, q in enumerate(qa[1:]):
        r = client.post(f"/s/{slug}/submit", data={"_page": "apply", "_step": str(i + 2), "t": tok, "a": q["opts"][0] if q.get("opts") else "I keep restarting diets"}, follow_redirects=False)
    assert "/book" in r.headers["location"]
    b = client.get(r.headers["location"]); assert "Request my call" in b.text and "I&#39;ve booked" not in b.text
    r = client.post(f"/s/{slug}/submit", data={"_page": "book", "t": tok, "w": [ws[0], ws[1]]}, follow_redirects=False)
    assert "/confirm" in r.headers["location"]
    c = client.get(r.headers["location"]); assert c.status_code == 200
    assert "Request received" in c.text and "Your call is booked" not in c.text and "Thanks for booking" not in c.text and "nothing is booked until then" in c.text.lower()
    assert "ev=PageView" in c.text and "ev=Lead" in c.text and "ev=Schedule" not in c.text and "ev=CompleteRegistration" not in c.text
    assert client.get(f"/s/{slug}/ics?t={tok}").status_code == 404
    with tenancy.use(t):
        lead = V._lead(sites._meta(slug), tok); assert lead["windows"] == ws and not lead["booked"] and not lead["px"].get("sched") and lead["px"].get("lead")
        assert V.booking_truth(lead)["state"] == "requested"
        rows = [dict(x) for x in db.q("SELECT * FROM queue WHERE agent='vsl_funnel' AND meta LIKE ?", (f'%"lead": "{tok}"%',))]
        kinds = {x["kind"] for x in rows}
        assert "vsl-request-received" in kinds and "vsl-time-request" in kinds and "vsl-confirmation" not in kinds and "vsl-selfie-prompt" not in kinds and "vsl-reminder" not in kinds
        assert all(x["status"] in ("pending", "blocked_guardrail") for x in rows)
        for x in rows:
            assert "Thanks for booking" not in x["body"] and "Your call is booked" not in (x["subject"] or "")   # value emails say nothing about a booking either way
        assert "Nothing is booked yet" in [x for x in rows if x["kind"] == "vsl-request-received"][0]["body"]
        crm = db.q("SELECT message FROM leads WHERE id=?", (lead["lead_id"],), one=True); assert "requested, not yet confirmed" in crm["message"]
        L = V.leads(slug, OWNER); me = [l for l in L if l["token"] == tok][0]; assert me["booking"]["state"] == "requested" and me["when"].endswith("UK time")
