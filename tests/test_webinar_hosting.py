"""Webinar hosting providers (A9 / P28): the internal Zoom / YouTube interface is finished but UNSUPPORTED; every write is gated on the production
guard, a complete connection, an exec_hub-style approval for exactly this payload and an unchanged connection generation. Offline: FakeNet only,
DEMO data only, nothing is ever created anywhere."""
import json
import pytest, requests
from operator_ai import connections, db, exec_hub as hub, live_ops, tenancy, webinar_hosting as WH, webinar_system as W
from tests.exec_fakes import net, tenant, OWNER, Resp, FakeNet  # noqa: F401

ZCONN = {"account_id": "DEMO-account", "client_id": "DEMO-client", "client_secret": "DEMO-not-a-secret", "host_user_id": "host@example.test"}
YCONN = {"client_id": "DEMO-client", "client_secret": "DEMO-not-a-secret", "refresh_token": "DEMO-refresh"}
EVENT = {"title": "DEMO webinar: booked calls from Instagram", "starts": 1800000000.0, "duration_min": 80, "tz": "Europe/London", "mode": "zoom",
         "schedule_kind": "single", "agenda": "Three pillars, then the offer.", "demo": False}
ZOOM = WH.provider(WH.ZOOM_CID); YT = WH.provider(WH.YT_CID)

@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    WH._USED.clear(); monkeypatch.delenv(WH.OUTGOING_ENV, raising=False); monkeypatch.delenv("OPERATOR_ENV", raising=False)

@pytest.fixture
def ws():
    """A real client workspace with the Zoom and YouTube hosting connections saved (DEMO values; nothing is real)."""
    t = tenant()
    with tenancy.use(t):
        connections.save(WH.ZOOM_CID, ZCONN, "test"); connections.save(WH.YT_CID, YCONN, "test")
        yield t

def approve(provider, op, payload, action_id=None):
    return WH.approval_record(provider, op, payload, OWNER, action_id=action_id)

def zoom_create_payload(ev=EVENT):
    f = WH.event_fields(ev)
    return {"topic": f["title"][:200], "type": 5, "start_time": WH._iso_utc(f["starts"]), "duration": 80, "timezone": "UTC", "agenda": f["agenda"][:2000],
            "settings": {"approval_type": 0, "registration_type": 1, "auto_recording": "none"}}

# ------------------------------------------------------------------ describe / adapters
def test_describe_is_unsupported_and_names_the_dependencies(monkeypatch):
    for k in ("ZOOM_ACCOUNT_ID", "ZOOM_CLIENT_ID", "YOUTUBE_OAUTH_TOKEN"): monkeypatch.delenv(k, raising=False)
    d = WH.describe()
    for pid in (WH.ZOOM_CID, WH.YT_CID):
        x = d[pid]
        assert x["supported"] is False and x["on"] is False and "UNSUPPORTED" in x["note"]
        assert x["needs"]["scopes"] and x["needs"]["plan"] and x["needs"]["rights"] and "to be filled by Builder" in x["needs"]["plan"]
        assert "real" in x["proven_only_by"] and "NOT provisioned live hosting" in x["embedded_video_note"]
    assert "webinar:write:admin" in d[WH.ZOOM_CID]["needs"]["scopes"] and "Webinar add-on" in d[WH.ZOOM_CID]["needs"]["plan"]
    assert "https://www.googleapis.com/auth/youtube" in d[WH.YT_CID]["needs"]["scopes"] and "live streaming enabled" in d[WH.YT_CID]["needs"]["plan"]

def test_adapters_reads_describe_and_stays_honest(monkeypatch):
    for k in ("ZOOM_ACCOUNT_ID", "ZOOM_CLIENT_ID", "YOUTUBE_OAUTH_TOKEN"): monkeypatch.setenv(k, "DEMO-not-a-key")
    a = W.adapters()
    assert a["zoom_webinar"]["keys_present"] and not a["zoom_webinar"]["on"] and not a["zoom_webinar"]["supported"] and "UNSUPPORTED" in a["zoom_webinar"]["note"]
    assert not a["youtube_live"]["on"] and not a["youtube_live"]["supported"] and a["in_app_room"]["live_hosting"] is False
    assert a["zoom_webinar"]["needs"]["scopes"] == WH.ZOOM_SCOPES and "proven_only_by" in a["youtube_live"]
    seen = {}; real = WH.describe()
    def fake_describe():
        seen["called"] = True
        return {WH.ZOOM_CID: {**real[WH.ZOOM_CID], "note": "UNSUPPORTED marker-z"}, WH.YT_CID: {**real[WH.YT_CID], "note": "UNSUPPORTED marker-y"}}
    monkeypatch.setattr(WH, "describe", fake_describe)
    a = W.adapters(); assert seen["called"] and a["zoom_webinar"]["note"] == "UNSUPPORTED marker-z" and a["youtube_live"]["note"] == "UNSUPPORTED marker-y"

def test_describe_makes_no_network_call(net):
    WH.describe(); W.adapters(); assert net.calls == []

# ------------------------------------------------------------------ gates
def test_no_connection_is_blocked(net):
    t = tenant()
    with tenancy.use(t):
        r = ZOOM.create_event(EVENT, conn=None, approval=None)
        assert r["state"] == "blocked" and "not connected" in r["why"]
        r = ZOOM.create_event(EVENT, conn=dict(ZCONN), approval=approve(WH.ZOOM_CID, "create_event", zoom_create_payload()))   # values handed in, but nothing in the vault
        assert r["state"] == "blocked" and "not connected" in r["why"]
        r = YT.create_event({**EVENT, "mode": "youtube"}, conn=None, approval=None)
        assert r["state"] == "blocked"
    assert net.calls == []

def test_connection_without_approval_is_blocked_and_nothing_sent(net, ws):
    r = ZOOM.create_event(EVENT, conn=connections.get(WH.ZOOM_CID), approval=None)
    assert r["state"] == "blocked" and "approval" in r["why"]
    r = ZOOM.add_registrant("987", {"name": "Dee Demo", "email": "dee@example.test"}, conn=connections.get(WH.ZOOM_CID), approval={})
    assert r["state"] == "blocked"
    r = YT.create_event({**EVENT, "mode": "youtube"}, conn=connections.get(WH.YT_CID), approval=None)
    assert r["state"] == "blocked" and "approval" in r["why"]
    assert net.calls == []

def test_approval_for_different_payload_or_changed_generation_is_blocked(net, ws):
    conn = connections.get(WH.ZOOM_CID)
    other = approve(WH.ZOOM_CID, "create_event", zoom_create_payload({**EVENT, "title": "A different webinar"}))
    r = ZOOM.create_event(EVENT, conn=conn, approval=other)
    assert r["state"] == "blocked" and "changed" in r["why"]
    wrong_op = approve(WH.ZOOM_CID, "add_registrant", zoom_create_payload())
    assert ZOOM.create_event(EVENT, conn=conn, approval=wrong_op)["state"] == "blocked"
    ok = approve(WH.ZOOM_CID, "create_event", zoom_create_payload())
    connections.save(WH.ZOOM_CID, {"client_secret": "DEMO-rotated"}, "test")      # the owner re-saved the connection: generation moved
    r = ZOOM.create_event(EVENT, conn=connections.get(WH.ZOOM_CID), approval=ok)
    assert r["state"] == "blocked" and "changed" in r["why"]
    connections.clear(WH.ZOOM_CID, "test"); connections.save(WH.ZOOM_CID, ZCONN, "test")
    stale = {**approve(WH.ZOOM_CID, "create_event", zoom_create_payload()), "tenant": "someone-else"}
    assert ZOOM.create_event(EVENT, conn=connections.get(WH.ZOOM_CID), approval=stale)["state"] == "blocked"
    assert net.calls == []

def test_demo_event_mode_mismatch_and_recurring_are_refused(net, ws):
    conn = connections.get(WH.ZOOM_CID)
    assert "DEMO" in ZOOM.create_event({**EVENT, "demo": True}, conn=conn, approval=None)["why"]
    assert "mode" in ZOOM.create_event({**EVENT, "mode": "youtube"}, conn=conn, approval=None)["why"]
    assert "single" in ZOOM.create_event({**EVENT, "schedule_kind": "automated"}, conn=conn, approval=None)["why"]
    r = ZOOM.add_registrant("987", {"name": "Dee Demo", "email": "dee@example.test", "demo": True}, conn=conn, approval=None)
    assert r["state"] == "blocked" and "DEMO" in r["why"]
    assert net.calls == []

def test_production_guard_blocks_outgoing(net, ws, monkeypatch):
    monkeypatch.setattr(live_ops, "production", lambda: True)
    assert WH.outgoing_allowed() is False
    conn = connections.get(WH.ZOOM_CID)
    r = ZOOM.create_event(EVENT, conn=conn, approval=approve(WH.ZOOM_CID, "create_event", zoom_create_payload()))
    assert r["state"] == "blocked" and "production guard" in r["why"]
    r = YT.end_event("bc1", conn=connections.get(WH.YT_CID), approval=approve(WH.YT_CID, "end_event", {"broadcast_id": "bc1", "broadcastStatus": "complete"}))
    assert r["state"] == "blocked" and "production guard" in r["why"]
    assert net.calls == []
    monkeypatch.setenv(WH.OUTGOING_ENV, "1"); assert WH.outgoing_allowed() is True   # explicit switch, not inferred

# ------------------------------------------------------------------ the documented request shapes (FakeNet answers; nothing real)
def test_zoom_create_matches_documented_endpoint(net, ws):
    net.on("POST", "zoom.us/oauth/token", {"access_token": "DEMO-token", "token_type": "bearer", "expires_in": 3600})
    net.on("POST", "api.zoom.us/v2/users/host@example.test/webinars", Resp(201, {"id": 98765, "uuid": "u==", "join_url": "https://zoom.us/j/98765", "start_url": "https://zoom.us/s/x",
                                                                            "registration_url": "https://zoom.us/webinar/register/x", "start_time": "2027-01-15T08:00:00Z", "topic": EVENT["title"]}))
    conn = connections.get(WH.ZOOM_CID); ap = approve(WH.ZOOM_CID, "create_event", zoom_create_payload())
    r = ZOOM.create_event(EVENT, conn=conn, approval=ap)
    assert r["state"] == "created" and r["provider_id"] == "98765" and r["data"]["join_url"].startswith("https://zoom.us/j/")
    assert "https://zoom.us/s/x" not in json.dumps(r) and r["data"]["start_url_present"] is True      # host credential (start_url) never kept
    assert len(net.calls) == 2
    tok, cr = net.calls
    assert tok["url"] == "https://zoom.us/oauth/token" and tok["data"] == {"grant_type": "account_credentials", "account_id": "DEMO-account"}
    assert tok["headers"]["Authorization"].startswith("Basic ") and tok["headers"]["Content-Type"] == "application/x-www-form-urlencoded"
    assert cr["method"] == "POST" and cr["url"] == "https://api.zoom.us/v2/users/host@example.test/webinars" and cr["headers"]["Authorization"] == "Bearer DEMO-token"
    assert cr["json"] == {"topic": EVENT["title"], "type": 5, "start_time": "2027-01-15T08:00:00Z", "duration": 80, "timezone": "UTC", "agenda": "Three pillars, then the offer.",
                          "settings": {"approval_type": 0, "registration_type": 1, "auto_recording": "none"}}
    assert r["calls"] == [{"method": "POST", "url": "https://zoom.us/oauth/token"}, {"method": "POST", "url": "https://api.zoom.us/v2/users/host@example.test/webinars"}]
    r2 = ZOOM.create_event(EVENT, conn=conn, approval=ap)       # one tap, one write
    assert r2["state"] == "blocked" and "already used" in r2["why"] and len(net.calls) == 2

def test_zoom_registrant_matches_documented_endpoint(net, ws):
    net.on("POST", "/webinars/98765/registrants", Resp(201, {"id": 98765, "registrant_id": "reg_1", "join_url": "https://zoom.us/w/98765?tk=x", "status": "approved",
                                                              "occurrences": [{"occurrence_id": "o1", "start_time": "2027-01-15T08:00:00Z", "duration": 80, "status": "available"}]}))
    conn = {**connections.get(WH.ZOOM_CID), "access_token": "DEMO-fresh"}      # a fresh token handed in: no token call
    reg = {"name": "Dee Demo", "email": "dee@example.test", "demo": False}
    payload = {"webinar_id": "98765", "occurrence_ids": "o1", "email": "dee@example.test", "first_name": "Dee", "last_name": "Demo"}
    r = ZOOM.add_registrant("98765", reg, conn=conn, approval=approve(WH.ZOOM_CID, "add_registrant", payload), occurrence_ids="o1")
    assert r["state"] == "created" and r["provider_id"] == "reg_1" and r["data"]["status"] == "approved" and "tk=x" not in json.dumps(r["data"])   # personal join link never kept
    assert len(net.calls) == 1
    c = net.calls[0]
    assert c["url"] == "https://api.zoom.us/v2/webinars/98765/registrants" and c["params"] == {"occurrence_ids": "o1"} and c["headers"]["Authorization"] == "Bearer DEMO-fresh"
    assert c["json"] == {"email": "dee@example.test", "first_name": "Dee", "last_name": "Demo"}
    bad = ZOOM.add_registrant("98765", {"name": "No Mail", "email": "nope"}, conn=conn, approval=None)
    assert bad["state"] == "blocked" and "email" in bad["why"] and len(net.calls) == 1

def test_zoom_readbacks_are_get_only(net, ws):
    net.on("GET", "api.zoom.us/v2/webinars/98765", {"id": 98765, "uuid": "u==", "topic": EVENT["title"], "type": 5, "start_time": "2027-01-15T08:00:00Z", "duration": 80,
                                                     "timezone": "UTC", "join_url": "https://zoom.us/j/98765", "registration_url": "r", "host_id": "h", "start_url": "secret"})
    net.on("GET", "/report/webinars/98765/participants",
           {"participants": [{"id": "a", "name": "Dee Demo", "user_email": "dee@example.test", "join_time": "t1", "leave_time": "t2", "duration": 600, "status": "in_meeting", "registrant_id": "reg_1"}], "next_page_token": "p2"},
           {"participants": [{"id": "b", "name": "Bo Demo", "user_email": "bo@example.test", "join_time": "t1", "leave_time": "t2", "duration": 60, "status": "in_meeting"}], "next_page_token": ""})
    conn = {**connections.get(WH.ZOOM_CID), "access_token": "DEMO-fresh"}
    e = ZOOM.event_readback("98765", conn=conn)
    assert e["state"] == "ok" and e["provider_id"] == "98765" and e["data"]["start_time"] == "2027-01-15T08:00:00Z" and "secret" not in json.dumps(e)
    a = ZOOM.attendance_readback("98765", conn=conn)
    assert a["state"] == "ok" and a["data"]["count"] == 2 and a["data"]["pages"] == 2 and a["data"]["participants"][0]["registrant_id"] == "reg_1"
    assert all(c["method"] == "GET" for c in net.calls) and len(net.calls) == 3
    assert net.calls[1]["params"]["include_fields"] == "registrant_id" and net.calls[2]["params"]["next_page_token"] == "p2"
    assert ZOOM.event_readback("98765", conn=None)["state"] == "blocked"
    assert ZOOM.end_event("98765", conn=conn, approval=None)["state"] == "unsupported"

def test_zoom_delete_is_the_documented_rollback(net, ws):
    net.on("DELETE", "api.zoom.us/v2/webinars/98765", Resp(204, None))
    conn = {**connections.get(WH.ZOOM_CID), "access_token": "DEMO-fresh"}
    assert ZOOM.delete_event("98765", conn=conn, approval=None)["state"] == "blocked" and net.calls == []
    r = ZOOM.delete_event("98765", conn=conn, approval=approve(WH.ZOOM_CID, "delete_event", {"webinar_id": "98765"}))
    assert r["state"] == "ok" and len(net.calls) == 1 and net.calls[0]["method"] == "DELETE" and net.calls[0]["params"] == {"cancel_webinar_reminder": "false"}

class ResetNet(FakeNet):
    """Records the request, then the connection drops after the body went out: the provider may or may not have created the thing."""
    def __call__(self, method, url, **kw):
        self.calls.append({"method": method, "url": url, **kw}); raise requests.ConnectionError("Connection reset by peer")

def test_network_error_after_post_is_unknown_with_one_request_and_a_durable_note(ws, monkeypatch):
    n = ResetNet(); monkeypatch.setattr(requests, "request", n); monkeypatch.setattr(hub, "SLEEP", lambda s: None)
    conn = {**connections.get(WH.ZOOM_CID), "access_token": "DEMO-fresh"}
    xid = "ex_demo_unknown"; hub._init()
    db.x("INSERT INTO ex_actions(id,area,op,status,mode,payload,summary,idem,created,by,calls) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
         (xid, "webinar", "zoom_create", "running", "live", "{}", "{}", "i", 0, "boss", "[]"))
    ap = approve(WH.ZOOM_CID, "create_event", zoom_create_payload(), action_id=xid)
    r = ZOOM.create_event(EVENT, conn=conn, approval=ap)
    assert r["state"] == "unknown" and "unknown whether" in r["why"] and "provider_id" not in r
    assert len(n.calls) == 1 and n.calls[0]["url"].endswith("/users/host@example.test/webinars")          # no retry, nothing invented
    assert db.q("SELECT status FROM ex_actions WHERE id=?", (xid,), one=True)["status"] == "unknown"       # exec_hub's own hold
    assert db.q("SELECT 1 FROM audit WHERE action='ex_unknown' AND target=?", (xid,), one=True)
    assert ZOOM.create_event(EVENT, conn=conn, approval=ap)["state"] == "blocked" and len(n.calls) == 1   # held: the same approval never re-sends

def test_provider_refusal_is_failed_not_unknown(net, ws):
    net.on("POST", "api.zoom.us/v2/users/host@example.test/webinars", Resp(400, {"code": 200, "message": "Webinar plan is missing. You must subscribe to the webinar plan."}))
    conn = {**connections.get(WH.ZOOM_CID), "access_token": "DEMO-fresh"}
    r = ZOOM.create_event(EVENT, conn=conn, approval=approve(WH.ZOOM_CID, "create_event", zoom_create_payload()))
    assert r["state"] == "failed" and "Zoom Webinar" in r["error"]["message"] and "Webinar plan is missing" in r["error"]["message"] and len(net.calls) == 1
    assert "Webinar sends" not in json.dumps(r)

# ------------------------------------------------------------------ YouTube
def test_youtube_create_binds_stream_with_documented_calls(net, ws):
    net.on("POST", "oauth2.googleapis.com/token", {"access_token": "DEMO-ya29"})
    net.on("POST", "youtube/v3/liveBroadcasts?", Resp(200, {"id": "bc1"}))   # never matched (params are separate); kept to show the path form
    net.on("POST", "youtube/v3/liveBroadcasts/bind", {"id": "bc1", "contentDetails": {"boundStreamId": "st1"}, "status": {"lifeCycleStatus": "ready"}})
    net.on("POST", "youtube/v3/liveStreams", {"id": "st1", "cdn": {"ingestionInfo": {"streamName": "KEY", "ingestionAddress": "rtmp://a.rtmp.youtube.com/live2"}}})
    net.on("POST", "youtube/v3/liveBroadcasts", {"id": "bc1", "status": {"lifeCycleStatus": "created"}})
    ev = {**EVENT, "mode": "youtube"}; conn = connections.get(WH.YT_CID)
    f = WH.event_fields(ev)
    payload = {"broadcast": {"snippet": {"title": f["title"][:100], "scheduledStartTime": "2027-01-15T08:00:00Z", "description": f["agenda"]},
                             "status": {"privacyStatus": "unlisted", "selfDeclaredMadeForKids": False},
                             "contentDetails": {"enableAutoStart": False, "enableAutoStop": False, "monitorStream": {"enableMonitorStream": True}}},
               "stream": {"snippet": {"title": f["title"][:128]}, "cdn": {"frameRate": "30fps", "ingestionType": "rtmp", "resolution": "720p"}}}
    assert YT.create_event(ev, conn=conn, approval=None)["state"] == "blocked" and net.calls == []        # an unlisted broadcast is still a write
    r = YT.create_event(ev, conn=conn, approval=approve(WH.YT_CID, "create_event", payload))
    assert r["state"] == "created" and r["provider_id"] == "bc1" and r["data"]["stream_id"] == "st1" and r["data"]["bound_stream_id"] == "st1"
    assert r["data"]["stream_key_present"] is True and "KEY" not in json.dumps(r)
    urls = [c["url"] for c in net.calls]
    assert urls == ["https://oauth2.googleapis.com/token", "https://www.googleapis.com/youtube/v3/liveBroadcasts", "https://www.googleapis.com/youtube/v3/liveStreams",
                    "https://www.googleapis.com/youtube/v3/liveBroadcasts/bind"]
    assert net.calls[0]["data"]["grant_type"] == "refresh_token"
    assert net.calls[1]["params"] == {"part": "snippet,contentDetails,status"} and net.calls[1]["json"]["status"]["privacyStatus"] == "unlisted"
    assert net.calls[1]["json"]["snippet"]["scheduledStartTime"] == "2027-01-15T08:00:00Z" and net.calls[1]["headers"]["Authorization"] == "Bearer DEMO-ya29"
    assert net.calls[2]["params"] == {"part": "snippet,cdn,contentDetails,status"} and net.calls[2]["json"]["cdn"] == {"frameRate": "30fps", "ingestionType": "rtmp", "resolution": "720p"}
    assert net.calls[3]["params"] == {"id": "bc1", "part": "id,contentDetails,status", "streamId": "st1"} and net.calls[3]["json"] is None

def test_youtube_end_readback_and_unsupported_ops(net, ws):
    net.on("POST", "liveBroadcasts/transition", {"id": "bc1", "status": {"lifeCycleStatus": "complete"}})
    net.on("GET", "youtube/v3/liveBroadcasts", {"items": [{"id": "bc1", "snippet": {"title": "t", "scheduledStartTime": "2027-01-15T08:00:00Z", "actualStartTime": "a"},
                                                          "status": {"lifeCycleStatus": "live", "privacyStatus": "unlisted"}, "contentDetails": {"boundStreamId": "st1"}}]})
    conn = {**connections.get(WH.YT_CID), "access_token": "DEMO-ya29"}
    r = YT.end_event("bc1", conn=conn, approval=approve(WH.YT_CID, "end_event", {"broadcast_id": "bc1", "broadcastStatus": "complete"}))
    assert r["state"] == "ok" and r["data"]["life_cycle_status"] == "complete"
    assert net.calls[0]["params"] == {"broadcastStatus": "complete", "id": "bc1", "part": "id,status"} and net.calls[0]["json"] is None
    e = YT.event_readback("bc1", conn=conn)
    assert e["state"] == "ok" and e["data"]["found"] and e["data"]["life_cycle_status"] == "live" and e["data"]["bound_stream_id"] == "st1"
    assert net.calls[1]["method"] == "GET" and net.calls[1]["params"] == {"part": "id,snippet,status,contentDetails", "id": "bc1"}
    assert YT.add_registrant("bc1", {"email": "dee@example.test"}, conn=conn, approval=None)["state"] == "unsupported"
    assert YT.attendance_readback("bc1", conn=conn)["state"] == "unsupported"
    assert len(net.calls) == 2

def test_youtube_unknown_mid_sequence_reports_what_exists(ws, monkeypatch):
    calls = []
    def flaky(method, url, **kw):
        calls.append(url)
        if url.endswith("/liveStreams"): raise requests.ConnectionError("Connection reset by peer")
        return Resp(200, {"id": "bc1"})
    monkeypatch.setattr(requests, "request", flaky); monkeypatch.setattr(hub, "SLEEP", lambda s: None)
    ev = {**EVENT, "mode": "youtube"}; conn = {**connections.get(WH.YT_CID), "access_token": "DEMO-ya29"}
    f = WH.event_fields(ev)
    payload = {"broadcast": {"snippet": {"title": f["title"][:100], "scheduledStartTime": "2027-01-15T08:00:00Z", "description": f["agenda"]},
                             "status": {"privacyStatus": "unlisted", "selfDeclaredMadeForKids": False},
                             "contentDetails": {"enableAutoStart": False, "enableAutoStop": False, "monitorStream": {"enableMonitorStream": True}}},
               "stream": {"snippet": {"title": f["title"][:128]}, "cdn": {"frameRate": "30fps", "ingestionType": "rtmp", "resolution": "720p"}}}
    r = YT.create_event(ev, conn=conn, approval=approve(WH.YT_CID, "create_event", payload))
    assert r["state"] == "unknown" and r["created_so_far"] == {"broadcast_id": "bc1"} and len(calls) == 2     # broadcast exists for rollback; no retry of the stream

# ------------------------------------------------------------------ contracts
def test_event_fields_reads_webinarrun_and_webinar_system_shapes():
    wr = {"title": "Brand: webinar", "demo": True, "event": {"starts": 1800000000.0, "duration_min": 80, "mode": "zoom", "schedule_kind": "single"}}
    f = WH.event_fields(wr); assert f["demo"] and f["mode"] == "zoom" and f["starts"] == 1800000000.0 and f["duration_min"] == 80
    ws_ = {"plan": {"title": "T", "total_min": 60, "promise": "P"}, "when": {"starts": 1800000000.0, "tz": "Europe/London"}, "demo": False}
    f = WH.event_fields(ws_); assert f["title"] == "T" and f["duration_min"] == 60 and f["tz"] == "Europe/London" and f["agenda"] == "P"
    assert WH.registrant_fields({"name": "Dee Demo", "email": " dee@example.test "}) == {"email": "dee@example.test", "first_name": "Dee", "last_name": "Demo", "demo": False}

def test_connections_are_registered_but_their_test_sends_nothing(net):
    for cid in (WH.ZOOM_CID, WH.YT_CID):
        c = connections.CONN[cid]; ok, msg = c["test"]({})
        assert ok is False and "UNSUPPORTED" in msg and "UNSUPPORTED" in c["how"]
    assert net.calls == []
