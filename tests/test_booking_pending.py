"""Package 12/13 (matrix row 13 gap): a funnel booking stays PENDING until an authenticated provider confirmation.
Only a verified webhook signature or an authenticated API read-back (live connection) confirms. The lead's own "I've booked" click,
the calendar's redirect back to us, a ?booked=1 query string and a visit to the thank-you page all stay pending, and everything
member-visible follows that: page copy, CRM status, finish drafts, reminders, the ICS and the pixel Schedule event.
Offline: Calendly answers come from tests/exec_fakes.FakeNet; webhooks are signed here with a test key (DEMO data)."""
import csv, hashlib, hmac, io, json, time
import pytest
from fastapi.testclient import TestClient
from operator_ai import tenancy, sites, db, connections, booking_state as BS, vslfunnel as V, exec_hub as hub
from tests.exec_fakes import net, tenant, OWNER, Resp  # noqa: F401
from tests.test_vslfunnel import _offline   # noqa: F401  (autouse: offline, no AI, fixed public base)
from tests.test_vsl_funnel_complete import _mk, _apply, GOOD, ANS_A

KEY = "test-signing-key-DEMO"
CAL = "https://calendly.com/acme-demo/strategy-call"
EV = "https://api.calendly.com/scheduled_events/EVDEMO1"

@pytest.fixture(scope="module")
def client():
    from operator_ai.app import app
    return TestClient(app)

def _funnel(t, key=KEY):
    with tenancy.use(t):
        m = _mk(ANS_A); slug = m["slug"]
        V.settings_(slug, OWNER, {"booking_url": CAL, "pixel": "123456789012345"}); V.request_publish(slug, OWNER)
        _m = sites._meta(slug); _m["published"] = {"url": "https://example.test/demo"}; V._save(_m)
        if key: connections.save("calendly", {"webhook_signing_key": key}, "boss")
    return slug

def _signed(body, key=KEY, t=None):
    raw = json.dumps(body).encode(); t = str(int(t or time.time()))
    return raw, f"t={t},v1=" + hmac.new(key.encode(), t.encode() + b"." + raw, hashlib.sha256).hexdigest()

def _created(email, tok=None, start="2031-03-04T15:00:00Z", end="2031-03-04T15:30:00Z"):
    return {"event": "invitee.created", "payload": {"email": email, "name": "Demo Lead", "timezone": "Europe/London", "tracking": {"utm_content": tok},
                                                    "scheduled_event": {"uri": EV, "start_time": start, "end_time": end, "status": "active"}}}

def _lead(t, slug, tok):
    with tenancy.use(t): return V._lead(V.load(slug), tok)

def _truth(t, L):
    with tenancy.use(t): return V.booking_truth(L)   # a linked booking record lives in the funnel's own workspace DB

def _drafts(t, kind):
    with tenancy.use(t): return db.q("SELECT * FROM queue WHERE agent='vsl_funnel' AND kind=?", (kind,)) or []

def _assert_pending(t, slug, tok, client):
    L = _lead(t, slug, tok); truth = V.booking_truth(L)
    assert truth["state"] == "requested" and not truth["booked"] and not truth["reminders"]
    assert not L["booked"] and L["status"] != "Booked" and not (L.get("px") or {}).get("sched")
    c = client.get(f"/s/{slug}/confirm?t={tok}")
    assert c.status_code == 200 and "ev=Schedule" not in c.text and "ev=CompleteRegistration" not in c.text
    assert "Your call is booked" not in c.text and "You&#39;re booked" not in c.text and "Thanks for booking" not in c.text
    assert client.get(f"/s/{slug}/ics?t={tok}").status_code == 404 or "STATUS:CONFIRMED" not in client.get(f"/s/{slug}/ics?t={tok}").text
    assert _drafts(t, "vsl-reminder") == [] and _drafts(t, "vsl-confirmation") == []
    return L, truth

# ---------------------------------------------------------------- browser-produced signals stay pending
def test_self_reported_click_stays_pending_everywhere(client):
    t = tenant(); slug = _funnel(t)
    tok, loc = _apply(client, slug, GOOD, email="demo.self@example.com")
    r = client.post(f"/s/{slug}/submit", data={"_page": "book", "t": tok, "booked": "1"}, follow_redirects=False)
    assert "/confirm" in r.headers["location"]
    client.cookies.set(V.tracking_cookie(slug), "1")   # this visitor opted in to ad tracking
    c = client.get(r.headers["location"]); assert "confirming your booking" in c.text and "ev=Lead" in c.text
    L, truth = _assert_pending(t, slug, tok, client)
    assert L["self_reported"] and truth["source"] == "self_reported" and truth["label"].startswith("lead says they booked")
    req = _drafts(t, "vsl-request-received"); assert req and "isn't confirmed on our side yet" in req[0]["body"] and "Nothing" not in req[0]["subject"]
    note = _drafts(t, "vsl-booking-reported"); assert note and "PENDING" in note[0]["body"] and note[0]["channel"] == "internal"
    with tenancy.use(t):
        row = [x for x in V.leads(slug, OWNER) if x["token"] == tok][0]
        assert row["booking"]["booked"] is False and row["booking"]["state"] == "requested"
        rows = list(csv.reader(io.StringIO(V.leads_csv(slug, OWNER)))); i = rows[0].index("booked")
        assert [r[i] for r in rows[1:]] == ["no"]
        assert V.state(V.load(slug))["stats"]["booked"] == 0

def test_calendar_redirect_query_string_and_thank_you_page_stay_pending(client):
    t = tenant(); slug = _funnel(t)
    tok, _ = _apply(client, slug, GOOD, email="demo.redirect@example.com")
    for url in (f"/s/{slug}/confirm?t={tok}&booked=1",                       # the calendar's redirect back / a query-string claim
                f"/s/{slug}/confirm?t={tok}&booked=1&event_type_uuid=x&invitee_uuid=y",
                f"/s/{slug}/thanks?t={tok}&booked=1", f"/s/{slug}/thank-you?t={tok}"):   # thank-you page aliases
        r = client.get(url, follow_redirects=True); assert r.status_code == 200 and "ev=Schedule" not in r.text
    L = _lead(t, slug, tok); assert V.booking_truth(L)["state"] == "none" and not L["booked"] and not L.get("self_reported")
    assert _drafts(t, "vsl-reminder") == []

def test_legacy_embed_row_booked_without_a_time_or_record_is_pending():
    lead = {"route": "Q", "booked": 1, "booked_at": None, "token": "t" * 16}
    tr = V.booking_truth(lead); assert tr["state"] == "requested" and not tr["booked"] and tr["source"] == "self_reported"
    assert V.pixel_events("confirm", "Q", tr["state"]) == ["PageView", "Lead"]

def test_booking_state_refuses_every_unauthenticated_signal():
    for kind in BS.PENDING_SIGNALS + ("webhook_signature", "api_readback", "made_up"):
        verified = kind not in BS.AUTH_SIGNALS   # an auth kind that did NOT verify is refused too
        with pytest.raises(BS.NotConfirmed):
            BS.confirm_from_provider(kind=kind, verified=False if kind in BS.AUTH_SIGNALS else verified, provider="calendly", event_id=EV, readback={},
                                     attendee="x@example.com", start="2031-03-04T15:00:00Z", account_id="a", generation="1")
    assert BS.signal_confirms("webhook_signature", True) and BS.signal_confirms("api_readback", True)
    assert not any(BS.signal_confirms(k, True) for k in BS.PENDING_SIGNALS)

# ---------------------------------------------------------------- signed webhook
def test_webhook_with_bad_missing_or_stale_signature_changes_nothing(client):
    t = tenant(); slug = _funnel(t)
    tok, _ = _apply(client, slug, GOOD, email="demo.badsig@example.com")
    client.post(f"/s/{slug}/submit", data={"_page": "book", "t": tok, "booked": "1"})
    raw, sig = _signed(_created("demo.badsig@example.com", tok), key="not-the-members-key")
    assert client.post(f"/api/webhooks/vslfunnel/{slug}/calendly", content=raw, headers={"Calendly-Webhook-Signature": sig}).status_code == 401
    assert client.post(f"/api/webhooks/vslfunnel/{slug}/calendly", content=raw).status_code == 401                     # unsigned
    raw, sig = _signed(_created("demo.badsig@example.com", tok), t=time.time() - 3600)                                     # replayed, an hour old
    assert client.post(f"/api/webhooks/vslfunnel/{slug}/calendly", content=raw, headers={"Calendly-Webhook-Signature": sig}).status_code == 401
    raw, sig = _signed(_created("demo.badsig@example.com", tok)); tampered = raw.replace(b"15:00", b"16:00")
    assert client.post(f"/api/webhooks/vslfunnel/{slug}/calendly", content=tampered, headers={"Calendly-Webhook-Signature": sig}).status_code == 401
    _assert_pending(t, slug, tok, client)
    with tenancy.use(t): assert BS.list_bookings() == []

def test_webhook_without_a_configured_key_is_refused(client):
    t = tenant(); slug = _funnel(t, key=None)
    tok, _ = _apply(client, slug, GOOD, email="demo.nokey@example.com")
    raw, sig = _signed(_created("demo.nokey@example.com", tok))
    assert client.post(f"/api/webhooks/vslfunnel/{slug}/calendly", content=raw, headers={"Calendly-Webhook-Signature": sig}).status_code == 401
    assert V.booking_truth(_lead(t, slug, tok))["state"] == "none"

def test_verified_webhook_confirms_and_everything_follows(client):
    t = tenant(); slug = _funnel(t)
    tok, _ = _apply(client, slug, GOOD, email="demo.signed@example.com")
    client.post(f"/s/{slug}/submit", data={"_page": "book", "t": tok, "booked": "1"})
    _assert_pending(t, slug, tok, client)
    raw, sig = _signed(_created("demo.signed@example.com", tok))
    r = client.post(f"/api/webhooks/vslfunnel/{slug}/calendly", content=raw, headers={"Calendly-Webhook-Signature": sig})
    assert r.status_code == 200 and r.json()["state"] == "confirmed"
    L = _lead(t, slug, tok); tr = _truth(t, L)
    assert tr["booked"] and tr["source"] == "booking_state" and tr["reminders"] and L["status"] == "Booked"
    with tenancy.use(t):
        rec = BS.get(L["booking_id"]); assert rec["state"] == "confirmed" and rec["provider_event_id"] == EV and rec["readback"]["_signal"] == "webhook_signature"
    client.cookies.set(V.tracking_cookie(slug), "1")   # this visitor opted in to ad tracking
    c = client.get(f"/s/{slug}/confirm?t={tok}"); assert "ev=Schedule" in c.text
    assert "STATUS:CONFIRMED" in client.get(f"/s/{slug}/ics?t={tok}").text
    assert _drafts(t, "vsl-confirmation")
    # the same webhook again (Calendly retries) changes nothing and makes no second booking
    r2 = client.post(f"/api/webhooks/vslfunnel/{slug}/calendly", content=raw, headers={"Calendly-Webhook-Signature": sig}); assert r2.status_code == 200
    with tenancy.use(t): assert len(BS.list_bookings()) == 1
    # a signed cancellation stops it
    raw, sig = _signed({"event": "invitee.canceled", "payload": {"email": "demo.signed@example.com", "tracking": {"utm_content": tok}, "scheduled_event": {"uri": EV}}})
    assert client.post(f"/api/webhooks/vslfunnel/{slug}/calendly", content=raw, headers={"Calendly-Webhook-Signature": sig}).json()["state"] == "cancelled"
    L = _lead(t, slug, tok); assert _truth(t, L)["cancelled"] and not _truth(t, L)["reminders"]

def test_one_workspaces_key_cannot_confirm_another_workspaces_lead(client):
    ta, tb = tenant(), tenant()
    slug_a = _funnel(ta, key="key-of-workspace-A"); slug_b = _funnel(tb, key="key-of-workspace-B")
    tok_b, _ = _apply(client, slug_b, GOOD, email="demo.cross@example.com")
    raw, sig = _signed(_created("demo.cross@example.com", tok_b), key="key-of-workspace-A")
    assert client.post(f"/api/webhooks/vslfunnel/{slug_b}/calendly", content=raw, headers={"Calendly-Webhook-Signature": sig}).status_code == 401
    ok = client.post(f"/api/webhooks/vslfunnel/{slug_a}/calendly", content=raw, headers={"Calendly-Webhook-Signature": sig})
    assert ok.status_code == 200 and ok.json()["matched"] is False      # A's funnel has no such lead; B's lead untouched
    assert V.booking_truth(_lead(tb, slug_b, tok_b))["state"] == "none"

# ---------------------------------------------------------------- authenticated API read-back
def test_practice_readback_never_confirms(client):
    t = tenant(); slug = _funnel(t)
    tok, _ = _apply(client, slug, GOOD, email="demo.practice@example.com")
    client.post(f"/s/{slug}/submit", data={"_page": "book", "t": tok, "booked": "1"})
    with tenancy.use(t): r = V.readback_booking(slug, tok, OWNER)
    assert r["confirmed"] is False and "live calendar" in r["why"]
    _assert_pending(t, slug, tok, client)

def test_live_authenticated_readback_confirms_and_cross_member_is_denied(net, client):
    net.on("GET", "/users/me", {"resource": {"uri": "https://api.calendly.com/users/DEMOOWNER", "name": "Demo", "scheduling_url": CAL}})
    net.on("GET", "/scheduled_events", {"collection": [{"uri": EV, "start_time": "2031-03-04T15:00:00Z", "end_time": "2031-03-04T15:45:00Z", "status": "active", "name": "Strategy"}]})
    t = tenant("calendly", {"token": "cal_tok_DEMO"}, live=True); slug = _funnel(t)
    with tenancy.use(t): assert hub.mode("calendly") == "live"
    tok, _ = _apply(client, slug, GOOD, email="demo.live@example.com")
    client.post(f"/s/{slug}/submit", data={"_page": "book", "t": tok, "booked": "1"})
    other = tenant()
    with tenancy.use(other):
        with pytest.raises(Exception) as e: V.readback_booking(slug, tok, OWNER)   # another workspace's owner: not their funnel
        assert getattr(e.value, "status_code", None) in (403, 404)
    assert not [c for c in net.calls if "/scheduled_events" in c["url"]]
    with tenancy.use(t): r = V.readback_booking(slug, tok, OWNER)
    assert r["confirmed"] is True and [c for c in net.calls if "/scheduled_events" in c["url"]][0]["params"]["invitee_email"] == "demo.live@example.com"
    assert all(c["method"] == "GET" for c in net.calls)                          # a read-back only reads
    L = _lead(t, slug, tok); assert _truth(t, L)["booked"] and _truth(t, L)["source"] == "booking_state" and L["status"] == "Booked"
    with tenancy.use(t): assert BS.get(L["booking_id"])["readback"]["_signal"] == "api_readback" and BS.get(L["booking_id"])["minutes"] == 45

def test_live_readback_with_no_event_stays_pending(net, client):
    net.on("GET", "/users/me", {"resource": {"uri": "https://api.calendly.com/users/DEMOOWNER"}}); net.on("GET", "/scheduled_events", {"collection": []})
    t = tenant("calendly", {"token": "cal_tok_DEMO"}, live=True); slug = _funnel(t)
    tok, _ = _apply(client, slug, GOOD, email="demo.none@example.com")
    client.post(f"/s/{slug}/submit", data={"_page": "book", "t": tok, "booked": "1"})
    with tenancy.use(t): r = V.readback_booking(slug, tok, OWNER)
    assert r["confirmed"] is False and "no active booking" in r["why"]
    _assert_pending(t, slug, tok, client)

# ---------------------------------------------------------------- chain.py: a lead is booked only on the calendar's own answer
class _Cal:
    """A labelled fake calendar (DEMO): answers the create with whatever the test says, sends nothing."""
    mode = "local"
    def __init__(self, ans): self.ans = ans
    def create_event(self, eid, *a, **k): return {"html_link": None, "duplicate": False, "mode": "local", "invite_sent": False, **self.ans(eid)}

@pytest.mark.parametrize("answer", [lambda eid: {"id": None}, lambda eid: {"id": "someone-elses-event"}, lambda eid: {"id": eid, "status": "cancelled"}])
def test_chain_invite_without_the_calendars_matching_answer_stays_a_request(monkeypatch, answer):
    from operator_ai import chain
    from operator_ai.live import gcal
    t = tenant()
    with tenancy.use(t):
        chain.init()
        lid = db.x("INSERT INTO chain_leads(leadgen_id,name,email,stage,created,updated) VALUES(?,?,?,?,?,?)", (f"lg-{time.time()}", "Demo Lead", "demo.chain@example.com", "invite_proposed", time.time(), time.time()))
        qid = db.enqueue(None, "booking", "calendar-invite", "calendar (local)", "demo.chain@example.com", "Call", "DEMO call", meta={"chain_lead": lid})
        bid = db.x("INSERT INTO chain_bookings(lead_id,queue_id,event_id,start,end,tz,attendee,mode,status,created,updated) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                   (lid, qid, f"evdemo{lid}x{int(time.time() * 1000)}", "2031-03-04T15:00:00+00:00", "2031-03-04T15:30:00+00:00", "Europe/London", "demo.chain@example.com", "local", "proposed", time.time(), time.time()))
        db.x("UPDATE queue SET status='approved' WHERE id=?", (qid,))
        monkeypatch.setattr(gcal, "for_tenant", lambda: _Cal(answer))
        b = chain.execute_booking(bid, by="boss", queue_id=qid)
        assert b["status"] == "unknown" and not chain.is_booked(lid)
        assert db.q("SELECT stage FROM chain_leads WHERE id=?", (lid,), one=True)["stage"] != "booked"
        with pytest.raises(ValueError): chain.mark_outcome(lid, "showed")
        monkeypatch.setattr(gcal, "for_tenant", lambda: _Cal(lambda eid: {"id": eid, "status": "confirmed"}))
        db.x("UPDATE chain_bookings SET status='proposed' WHERE id=?", (bid,))
        # Package 12 (new policy): the matching answer came from the IN-APP LOCAL calendar (no provider connected), so it is recorded locally,
        # never booked: no booked stage, no show-up ladder, no outcome marking. (Old assertion: status 'created' + is_booked.)
        b = chain.execute_booking(bid, by="boss", queue_id=qid)
        assert b["status"] == "recorded_local" and not chain.is_booked(lid)
        assert db.q("SELECT stage FROM chain_leads WHERE id=?", (lid,), one=True)["stage"] == "recorded_local"
        with pytest.raises(ValueError): chain.mark_outcome(lid, "showed")
