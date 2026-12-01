"""goal_adapters.SystemAdapter against this workspace's REAL connection state, through the live adapters at the network boundary
(tests/fakes.Wire: fake Google / fake GoHighLevel on httpx.MockTransport; any other host is a hard failure). DEMO data only, offline.

Defect-first: no connection -> unavailable / not logged in, never invented; a connected fixture calendar -> availability read through
live/gcal.py with the connection stamp; a generation change between inspect() and the write -> the existing swap refusal fires;
create_crm_field never writes without the owner-approved, payload-bound card."""
import json, time, uuid
import datetime as dt
import httpx, pytest
from operator_ai import tenancy, db, settings, connections, exec_hub, goal_adapters as GA, goal_engine as GE, browser_service as BS
from tests.exec_fakes import tenant
from tests.fakes import Wire

NOW = dt.datetime(2026, 10, 26, 8, 0, tzinfo=dt.timezone.utc)      # a Monday
GCAL = {"client_id": "cid.apps.googleusercontent.com", "client_secret": "csecret", "calendar_id": "primary"}   # every field connections.has() requires
GHL_CREDS = {"private_token": "pit-DEMO-token", "location_id": "loc_DEMO"}


class FakeGHL:
    """services.leadconnectorhq.com for one DEMO location: custom fields (list / create) and pipelines."""
    def __init__(self):
        self.requests = []
        self.fields = [{"id": "cf_email", "name": "Email", "fieldKey": "contact.email", "dataType": "TEXT"}]
    def handle(self, req: httpx.Request):
        body = json.loads(req.content) if req.content else None
        self.requests.append({"method": req.method, "path": req.url.path, "json": body, "auth": req.headers.get("authorization", "")})
        if req.url.path.endswith("/customFields") and req.method == "GET": return httpx.Response(200, json={"customFields": list(self.fields)})
        if req.url.path.endswith("/customFields") and req.method == "POST":
            f = {"id": f"cf_{len(self.fields)}_DEMO", "name": body["name"], "fieldKey": f"contact.{body['name']}", "dataType": body["dataType"]}
            self.fields.append(f); return httpx.Response(201, json={"customField": f})
        if req.url.path.endswith("/opportunities/pipelines"):
            return httpx.Response(200, json={"pipelines": [{"id": "p1", "name": "DEMO Sales", "stages": [{"id": "s1", "name": "New enquiry"}, {"id": "s2", "name": "Qualified"}]}]})
        return httpx.Response(404, json={"error": "no fake route"})
    def posts(self): return [r for r in self.requests if r["method"] == "POST"]


class CrmWire(Wire):
    def __init__(self):
        super().__init__(); self.ghl = FakeGHL()
    def __call__(self, req):
        if req.url.host == "services.leadconnectorhq.com": return self.ghl.handle(req)
        return super().__call__(req)


@pytest.fixture
def wire():
    w = CrmWire().install(); yield w; Wire.uninstall()


def _no_fetch(*a, **k): raise AssertionError("the guarded fetch must not run here")


def connect_calendar(wire, busy=()):
    rt = f"1//{uuid.uuid4().hex}"; wire.google.add_account(rt, "csecret", busy=busy)
    connections.save("google_calendar", {**GCAL, "refresh_token": rt}, "test")
    connections.set_identity("google_calendar", "google", "bookings-DEMO@example.com", True)
    return rt


def connect_crm(live):
    connections.save("ghl", GHL_CREDS, "test")
    connections.set_identity("ghl", "ghl", "loc_DEMO", True)
    settings.put("live_ghl_enabled", live, "test"); settings.put("ex_live_ghl_full", live, "test")   # sandbox run S9: one live switch (the owner's) for both GoHighLevel paths


def card(a, payload, by="boss", status="approved"):
    """The approval card goal_engine._item_approval raises for one CRM change: kind goal-external-change, bound to payload hash + stamp."""
    ph = GE._h(payload); stamp = a.stamps()
    qid = db.enqueue(None, "goal:test", GA.SystemAdapter.APPROVAL_KIND, "crm", str(stamp["crm"]["account"]), "create CRM field(s) budget_band",
                     "DEMO approval card for one CRM change", meta={"payload_hash": ph, "stamp": stamp, "prospect_facing": False, "opener": False})
    db.x("UPDATE queue SET status=?, decided=?, decided_by=? WHERE id=?", (status, time.time(), by, qid))
    return qid, ph


# ---------------------------------------------------------------- no connection: unavailable, not logged in, nothing invented
def test_no_connection_is_unavailable_and_nothing_is_invented(wire, monkeypatch):
    monkeypatch.setattr(BS, "_get", _no_fetch)
    t = tenant()
    with tenancy.use(t):
        a = GA.get("system")
        assert a.controlled is False and GA.describe(a)["name"] == "system"
        assert a.availability(NOW.timestamp()) is None
        assert a.calendar_status() == {"state": "unavailable", "why": "no calendar connected", "connected": False}
        s = a.crm_session(); assert s["logged_in"] is False and s["account"] is None
        assert a.crm_status()["why"] == "no CRM connected"
        assert a.crm_field_exists("email") is False
        assert a.stamps() == {"calendar": {"account": None, "generation": 0}, "crm": {"account": None, "generation": 0}}
        snap = a.inspect()
        assert snap["controlled"] is False and snap["source"] == "system"
        assert snap["calendar"]["connected"] is False and snap["calendar"]["availability"] == "unavailable" and snap["calendar"]["availability_note"] == "no calendar connected"
        assert snap["crm"]["connected"] is False and snap["crm"]["login_required"] is False and snap["crm"]["fields"] is None and snap["crm"]["stages"] is None
        # media: the SSRF guard refuses private links; a public link is NOT checked while the live web-read switch is off (and never fetched)
        assert a.media_status("http://localhost:8080/replay.mp4")["state"] == "refused"
        assert a.media_status("https://10.0.0.5/replay.mp4")["state"] == "refused"
        st = a.media_status("https://media.example.com/replay-DEMO.mp4")
        assert st["state"] == "unknown" and "live_web_read_enabled" in st["why"]
        assert a.media_accessible("https://media.example.com/replay-DEMO.mp4") is False
        # the one write refuses without an approved card
        with pytest.raises(PermissionError): a.create_crm_field("budget_band", "text", GE._h({"create_fields": ["budget_band"], "account": None}))
    assert wire.google.requests == [] and wire.ghl.requests == [] and wire.stray == []


def test_calendar_credentials_without_the_live_switch_yield_no_slots(wire):
    """Creds in the vault but live_calendar_enabled OFF: the gate is named, availability is None, and the tenant's LOCAL calendar is never
    read for slots (its working-hour times would be invented for a real workspace)."""
    t = tenant()
    with tenancy.use(t):
        connect_calendar(wire)
        a = GA.get("system")
        cs = a.calendar_status()
        assert cs["state"] == "unavailable" and cs["connected"] is True and "live_calendar_enabled" in cs["why"]
        assert a.availability(NOW.timestamp()) is None
        snap = a.inspect(); assert snap["calendar"]["connected"] is True and snap["calendar"]["availability"] == "unavailable"
        # revoked grant: has() is False, so it is simply 'no calendar connected'
        settings.put("live_calendar_enabled", True, "test"); connections.set_state("google_calendar", "revoked", "test", "disconnected")
        assert a.calendar_status()["state"] == "unavailable" and a.availability(NOW.timestamp()) is None
    assert wire.google.requests == [] and wire.stray == []


# ---------------------------------------------------------------- connected calendar: read through live/gcal.py, bound to the stamp
def test_connected_calendar_reads_through_the_live_adapter_with_the_connection_stamp(wire):
    busy = [{"start": "2026-10-27T10:00:00Z", "end": "2026-10-27T12:00:00Z"}]      # Tue 10:00-12:00 UTC (= UK time after BST ends)
    t = tenant()
    with tenancy.use(t):
        connect_calendar(wire, busy=busy); settings.put("live_calendar_enabled", True, "test")
        a = GA.get("system")
        assert a.calendar_status()["state"] == "available"
        st = a.stamps()["calendar"]
        assert st["generation"] == connections.generation("google_calendar") == 1 and st["account"] == exec_hub._acct_fp("bookings-DEMO@example.com")
        av = a.availability(NOW.timestamp())
        assert av is not None and av["account"] == st["account"] and av["generation"] == st["generation"] and av["source"] == "google_calendar:freeBusy"
        assert av["as_of"] == NOW.timestamp() and av["tz"] == "Europe/London"
        assert av["slots"] and all(s.endswith("Z") for s in av["slots"])
        assert "2026-10-26T10:00:00Z" not in av["slots"]                                   # < 12h ahead
        assert "2026-10-27T10:00:00Z" not in av["slots"] and "2026-10-27T11:00:00Z" not in av["slots"]   # the account's real busy block
        assert "2026-10-27T14:00:00Z" in av["slots"]
        fb = [r for r in wire.google.requests if r["path"].endswith("/freeBusy")]
        assert len(fb) == 1 and fb[0]["json"]["items"] == [{"id": "primary"}]
        snap = a.inspect(); assert snap["calendar"]["connected"] is True and snap["calendar"]["availability"] == "available" and snap["calendar"]["generation"] == 1
        binding = {"calendar": dict(st), "crm": dict(a.stamps()["crm"])}
        assert GE.binding_drift(a, binding, {}) is None
        # reconnect with another grant: the generation moves, the engine's re-check names the swap, new slots carry the new stamp
        rt2 = f"1//{uuid.uuid4().hex}"; wire.google.add_account(rt2, "csecret")
        connections.save("google_calendar", {"refresh_token": rt2}, "test")
        assert a.stamps()["calendar"]["generation"] == 2
        assert "calendar account changed" in GE.binding_drift(a, binding, {})
        av2 = a.availability(NOW.timestamp()); assert av2["generation"] == 2 and av2["account"] == st["account"]
        # the switch goes off again: no slots at all, no further provider call
        settings.put("live_calendar_enabled", False, "test"); n = len(wire.google.requests)
        assert a.availability(NOW.timestamp()) is None and len(wire.google.requests) == n
    assert wire.stray == []


def test_provider_failure_yields_no_slots_not_a_guess(wire):
    t = tenant()
    with tenancy.use(t):
        connect_calendar(wire); settings.put("live_calendar_enabled", True, "test")
        wire.google.fail_next = [(403, {"error": {"code": 403}}, {})] * 6          # the token exchange / freeBusy keep failing
        a = GA.get("system")
        assert a.availability(NOW.timestamp()) is None
    assert wire.stray == []


# ---------------------------------------------------------------- CRM session: the real connection, never a DEMO list
def test_crm_session_reports_the_real_connection(wire):
    t = tenant()
    with tenancy.use(t):
        connect_crm(live=False)
        a = GA.get("system"); s = a.crm_session()
        assert s["logged_in"] is True and s["account"] == exec_hub._acct_fp("loc_DEMO") and s["live"] == "connected_no_live"
        assert "live_ghl_enabled" in a.crm_status()["why"]
        assert a.crm_field_exists("email") is False                     # not readable without the live switch: never MockGHL's DEMO data
        snap = a.inspect()
        assert snap["crm"]["connected"] is True and snap["crm"]["login_required"] is False and snap["crm"]["fields"] is None and snap["crm"]["stages"] is None
        assert snap["crm"]["account"] == s["account"] and snap["crm"]["generation"] == 1
        connections.set_state("ghl", "refresh_failed", "test", "token refresh failed")
        s2 = a.crm_session(); assert s2["logged_in"] is False and s2["account"] == s["account"]
        assert a.inspect()["crm"]["login_required"] is True             # connected but the grant needs the member: sign in again
        connections.clear("ghl", "test")
        s3 = a.crm_session(); assert s3["logged_in"] is False and s3["account"] is None
    assert wire.ghl.requests == [] and wire.stray == []


def test_live_crm_reads_go_through_the_ghl_adapter(wire):
    t = tenant()
    with tenancy.use(t):
        connect_crm(live=True)
        a = GA.get("system")
        assert a.crm_status()["state"] == "available" and a.crm_session()["logged_in"] is True
        assert a.crm_field_exists("email") is True and a.crm_field_exists("Email") is True and a.crm_field_exists("budget_band") is False
        snap = a.inspect()
        assert "email" in snap["crm"]["fields"] and "Qualified" in snap["crm"]["stages"] and snap["crm"]["live"] == "available"
        paths = {r["path"] for r in wire.ghl.requests}
        assert paths == {"/locations/loc_DEMO/customFields", "/opportunities/pipelines"} and wire.ghl.posts() == []
        assert all(r["auth"].startswith("Bearer ") for r in wire.ghl.requests)
    assert wire.stray == []


# ---------------------------------------------------------------- the write: never without the owner's payload-bound approval
def test_create_crm_field_never_writes_without_owner_approval(wire):
    t = tenant()
    with tenancy.use(t):
        connect_crm(live=True)
        a = GA.get("system")
        payload = {"create_fields": ["budget_band"], "account": a.stamps()["crm"]["account"]}; ph = GE._h(payload)
        with pytest.raises(PermissionError): a.create_crm_field("budget_band", "text", ph)                   # no card at all
        qid, _ = card(a, payload, status="pending")
        with pytest.raises(PermissionError): a.create_crm_field("budget_band", "text", ph)                   # card still pending
        db.x("UPDATE queue SET status='approved', decided_by='coach' WHERE id=?", (qid,))
        with pytest.raises(PermissionError): a.create_crm_field("budget_band", "text", ph)                   # approved by a non-owner
        db.x("UPDATE queue SET status='rejected', decided_by='boss' WHERE id=?", (qid,))
        with pytest.raises(PermissionError): a.create_crm_field("budget_band", "text", ph)                   # declined
        card(a, {"create_fields": ["other_field"], "account": payload["account"]})                           # another payload's approval
        with pytest.raises(PermissionError): a.create_crm_field("budget_band", "text", ph)
        assert wire.ghl.posts() == []
        assert a.crm_field_exists("budget_band") is False
    assert wire.stray == []


def test_approved_write_runs_through_the_live_ghl_adapter_and_reads_back(wire):
    t = tenant()
    with tenancy.use(t):
        connect_crm(live=True)
        a = GA.get("system")
        payload = {"create_fields": ["budget_band"], "account": a.stamps()["crm"]["account"]}
        qid, ph = card(a, payload)
        r = a.create_crm_field("budget_band", "text", ph)
        assert r["mode"] == "live" and r["id"] == "cf_1_DEMO" and r["approval"] == qid
        posts = wire.ghl.posts()
        assert len(posts) == 1 and posts[0]["path"] == "/locations/loc_DEMO/customFields" and posts[0]["json"] == {"name": "budget_band", "dataType": "TEXT"}
        assert a.crm_field_exists("budget_band") is True
        assert any(x["action"] == "crm_field_created" for x in db.q("SELECT action FROM audit"))
    assert wire.stray == []


def test_generation_change_between_inspect_and_write_is_refused(wire):
    t = tenant()
    with tenancy.use(t):
        connect_crm(live=True)
        a = GA.get("system")
        snap = a.inspect(); stamp0 = a.stamps()
        assert snap["crm"]["generation"] == stamp0["crm"]["generation"] == 1
        payload = {"create_fields": ["budget_band"], "account": stamp0["crm"]["account"]}
        qid, ph = card(a, payload)                                              # approved on generation 1
        connections.save("ghl", {"private_token": "pit-DEMO-other-token"}, "test")   # reconnected in between: generation 2
        assert a.stamps()["crm"]["generation"] == 2
        with pytest.raises(PermissionError) as e: a.create_crm_field("budget_band", "text", ph)
        assert "changed after it was approved" in str(e.value)
        assert "CRM account changed" in GE.binding_drift(a, {"calendar": stamp0["calendar"], "crm": stamp0["crm"]}, {})
        # a fresh card on the new generation, then the ACCOUNT behind the grant changes: refused too
        qid2, ph2 = card(a, {"create_fields": ["budget_band"], "account": a.stamps()["crm"]["account"]})
        connections.set_identity("ghl", "ghl", "loc_OTHER", True)
        with pytest.raises(PermissionError) as e2: a.create_crm_field("budget_band", "text", ph2)
        assert "account changed" in str(e2.value)
        assert wire.ghl.posts() == []
        assert a.crm_field_exists("budget_band") is False
    assert wire.stray == []


def test_without_a_live_write_path_an_approved_field_is_only_proposed(wire):
    t = tenant()
    with tenancy.use(t):
        connect_crm(live=False)
        a = GA.get("system")
        payload = {"create_fields": ["budget_band"], "account": a.stamps()["crm"]["account"]}
        qid, ph = card(a, payload)
        r = a.create_crm_field("budget_band", "text", ph)
        assert r["id"] is None and r["state"] == "proposed" and r["proposal"] and r["approval"] == qid and "live_ghl_enabled" in r["why"]
        row = db.q("SELECT * FROM queue WHERE id=?", (r["proposal"],), one=True)
        meta = json.loads(row["meta"])
        assert row["kind"] == "ghl-change" and row["status"] in ("pending", "blocked_guardrail") and "Nothing was written" in row["body"]
        assert meta["ghl_action"] == {"action": "create_custom_field", "args": {"name": "budget_band", "kind": "text"}} and meta["approval_card"] == qid
        assert a.crm_field_exists("budget_band") is False
    assert wire.ghl.requests == [] and wire.stray == []


# ---------------------------------------------------------------- media: SSRF guard + the owner switch; only an opened link counts
def test_media_check_uses_the_guarded_fetch_only_when_live_web_reads_are_on(wire, monkeypatch):
    seen = []
    def fake_get(url, check_robots=True, max_bytes=0, timeout=0, **_):
        seen.append(url)
        if url.endswith("gone.mp4"): raise BS.BrowseError("That page didn't answer.", "network")
        return {"url": url, "final_url": url, "status": 200 if url.endswith("ok.mp4") else 404, "headers": {}, "text": "", "hops": 0}
    monkeypatch.setattr(BS, "_get", fake_get)
    t = tenant()
    with tenancy.use(t):
        a = GA.get("system")
        assert a.media_accessible("https://media.example.com/ok.mp4") is False and seen == []        # switch OFF: not checked, not promised
        settings.put("live_web_read_enabled", True, "test")
        assert a.media_accessible("https://media.example.com/ok.mp4") is True
        assert a.media_status("https://media.example.com/missing.mp4") == {"state": "unreachable", "why": "HTTP 404 from https://media.example.com/missing.mp4"}
        assert a.media_status("https://media.example.com/gone.mp4")["state"] == "unreachable"
        assert a.media_accessible("http://127.0.0.1/ok.mp4") is False and a.media_accessible("ftp://media.example.com/ok.mp4") is False
        assert a.media_accessible("") is False
        assert seen == ["https://media.example.com/ok.mp4", "https://media.example.com/missing.mp4", "https://media.example.com/gone.mp4"]
    assert wire.stray == []


# ---------------------------------------------------------------- the controlled fixture adapter is untouched by any of this
def test_controlled_adapter_contract_is_unchanged():
    fx = {"calendar": {"connected": True, "account": "cal-DEMO", "generation": "g1", "availability": ["2999-01-04T10:00:00Z"], "busy": []},
          "crm": {"connected": True, "account": "crm-DEMO", "generation": "c1", "fields": ["email"]}, "recording": {"accessible_urls": ["https://x.example/ok"]}}
    c = GA.ControlledAdapter("ctl-DEMO", fx)
    assert c.controlled is True and c.label == GA.CONTROLLED_LABEL
    assert c.availability()["slots"] == ["2999-01-04T10:00:00Z"] and c.crm_session() == {"logged_in": True, "account": "crm-DEMO"}
    assert c.crm_field_exists("email") and not c.crm_field_exists("budget_band") and c.media_accessible("https://x.example/ok")
    assert c.create_crm_field("budget_band", "text", "h") == {"id": "fld_budget_band_DEMO"} and c.crm_field_exists("budget_band")
    with pytest.raises(ValueError): GA.register("sys2", GA.SystemAdapter())
