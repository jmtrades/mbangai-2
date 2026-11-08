"""Webinar hosting providers (Zoom Webinar, YouTube Live): the internal interface, jobs, error/recovery and approval package (A9 / P28).

STATUS IN THIS BUILD: UNSUPPORTED. describe() reports supported=False and on=False for both providers; webinar_system.adapters() reads that.
Nothing here is wired to a chat tool or a hub card, nothing is created on any provider, and no live call is made by importing or describing.
The code below is the finished internal interface so that, once the owner approves the package in docs/WEBINAR_HOSTING_PACKAGE.md and a real
authorised test broadcast proves it, switching support on is a policy decision, not a build.

Every WRITE (create_event, add_registrant, end_event, delete_event) is refused ({"state": "blocked", "why": ...}) unless ALL of:
  1. outgoing_allowed(): the production guard (live_ops.production()) allows outgoing hosting writes;
  2. the provider connection exists in this workspace's vault (connections.has) and vault values were handed in (`conn`);
  3. an exec_hub-style approval record for EXACTLY this provider + op + canonical payload + connection generation + workspace is supplied
     (approval_record()); it is single-use;
  4. at call time the connection is still the same grant (exec_hub.conn_block on the approval's conn stamp: not revoked, not reconnected,
     same account, integer generation unchanged) and the binding recomputes to the same hash (generation hash unchanged, payload unchanged).
A remote PAUSED / draft / private object is a write like any other: YouTube broadcasts are never inserted "privately first" to skip the tap.
DEMO events and DEMO registrants are never sent to a provider.

Unknown outcome after a write (the request went out, no answer came back): {"state": "unknown"} and the SAME durable note exec_hub._run leaves:
the action row (when the approval id is an ex_actions row) is held as status 'unknown' and an 'ex_unknown' audit line is written. No retry, no
invented id. Recovery is read-only: event_readback()/attendance_readback() (exec_hub.reconcile's pattern).

All HTTP goes through exec_hub.Http (the hub's one outbound client: requests.request, 429/5xx backoff, error mapping, unknown-outcome
detection). tests/exec_fakes.FakeNet intercepts it.

Zoom (REST v2, base https://api.zoom.us/v2; Server-to-Server OAuth) - read from the official reference on 2026-11-08:
  https://developers.zoom.us/docs/internal-apps/s2s-oauth/            token: POST https://zoom.us/oauth/token, form grant_type=account_credentials&account_id=...,
                                                                      header Authorization: Basic base64(client_id:client_secret); response access_token, token_type
                                                                      "bearer", expires_in (3600), scope, api_url; no refresh token (repeat the request).
  https://developers.zoom.us/docs/api/meetings/  (Webinars + Reports tags)
     Create a webinar            POST /users/{userId}/webinars         scopes webinar:write / webinar:write:admin (granular webinar:write:webinar[:admin]);
                                                                      prerequisite "A Pro or higher plan with a Webinar plan add-on"; rate limit LIGHT, 100/day per host;
                                                                      body topic, type 5|6|9 (default 5 = scheduled webinar), start_time, duration (min), timezone, agenda,
                                                                      settings.approval_type 0|1|2 (default 2), settings.registration_type 1|2|3 (default 1),
                                                                      settings.auto_recording local|cloud|none; 201 -> id, uuid, join_url, registration_url, start_url,
                                                                      occurrences, settings, created_at; 400 code 200 = webinar plan missing.
     Add a webinar registrant    POST /webinars/{webinarId}/registrants  scopes webinar:write / webinar:write:admin (granular webinar:write:registrant[:admin]);
                                                                      query occurrence_ids (comma-separated); body email (req), first_name (req), last_name, ...;
                                                                      201 -> id, registrant_id, join_url, start_time, topic, status approved|pending, occurrences.
     Get a webinar               GET  /webinars/{webinarId}            scopes webinar:read / webinar:read:admin; 200 -> id, uuid, topic, type, start_time, duration,
                                                                      timezone, join_url, registration_url, start_url, host_id, host_email, settings, occurrences.
     Delete a webinar            DELETE /webinars/{webinarId}          scopes webinar:write / webinar:write:admin (granular webinar:delete:webinar[:admin]);
                                                                      query cancel_webinar_reminder (default false); 204, no body.
     Webinar participant report  GET  /report/webinars/{webinarId}/participants  scope report:read:admin (granular report:read:list_webinar_participants:admin);
                                                                      prerequisite "A Pro or a higher plan with Webinar add-on enabled"; query page_size (default 30),
                                                                      next_page_token (15 min), include_fields=registrant_id; 200 -> participants[] {id, user_id,
                                                                      participant_user_id, registrant_id, name, user_email, join_time, leave_time, duration, status
                                                                      in_meeting|in_waiting_room}, next_page_token, page_count, page_size, total_records.
  TODO (not verified on the official page, so not implemented): ending a running webinar (PUT /webinars/{webinarId}/status action=end is the
  meetings-style shape; unconfirmed for webinars) -> end_event() for Zoom returns state "unsupported"; rescheduling (PATCH /webinars/{webinarId})
  is left to webinarrun's reschedule contract and not called here; recurring webinars (type 9 + recurrence) are refused ("single showings only").

YouTube Live (Data API v3, base https://www.googleapis.com/youtube/v3; OAuth user grant) - read on 2026-11-08:
  https://developers.google.com/youtube/v3/live/docs/liveBroadcasts/insert      POST /liveBroadcasts?part=snippet,contentDetails,status; body snippet.title (1-100),
                                                                                snippet.scheduledStartTime (ISO 8601, future), status.privacyStatus (required),
                                                                                contentDetails.enableAutoStart/enableAutoStop/monitorStream.enableMonitorStream;
                                                                                scopes youtube or youtube.force-ssl.
  https://developers.google.com/youtube/v3/live/docs/liveStreams/insert         POST /liveStreams?part=snippet,cdn,contentDetails,status; body snippet.title (1-128),
                                                                                cdn.frameRate 30fps|60fps|variable, cdn.ingestionType rtmp|dash|hls, cdn.resolution
                                                                                240p..2160p|variable; scopes youtube or youtube.force-ssl.
  https://developers.google.com/youtube/v3/live/docs/liveBroadcasts/bind        POST /liveBroadcasts/bind?id=...&part=...&streamId=...; no body; omitting streamId unbinds.
  https://developers.google.com/youtube/v3/live/docs/liveBroadcasts/transition  POST /liveBroadcasts/transition?broadcastStatus=testing|live|complete&id=...&part=...;
                                                                                no body; the bound stream's streamStatus must be "active" for testing/live;
                                                                                errors errorStreamInactive, invalidTransition, redundantTransition (403), liveBroadcastNotFound (404).
  https://developers.google.com/youtube/v3/live/docs/liveBroadcasts/list        GET /liveBroadcasts?part=...&id=...|mine=true|broadcastStatus=...; youtube.readonly accepted.
  https://developers.google.com/youtube/v3/live/docs/liveBroadcasts             status.lifeCycleStatus: complete, created, live, liveStarting, ready, revoked, testStarting,
                                                                                testing; status.privacyStatus: private, public, unlisted; snippet.actualStartTime/actualEndTime;
                                                                                contentDetails.boundStreamId.
  https://developers.google.com/youtube/v3/live/docs/liveStreams                cdn.ingestionInfo.streamName / ingestionAddress / backupIngestionAddress;
                                                                                status.streamStatus: active, created, error, inactive, ready.
  TODO (not on the pages read): quota cost per method (the pages did not state it); snippet.scheduledEndTime (listed optional, but an error
  "scheduledEndTimeRequired" exists: test on the nominated account before relying on either); liveBroadcasts.delete (DELETE /liveBroadcasts?id=)
  is implemented from the resource pattern but its page was not read - verify before the first live rollback; the Data API exposes no
  per-viewer attendance (only statistics.totalChatCount on the broadcast), so attendance_readback() for YouTube returns "unsupported" (YouTube
  Analytics API would be a separate scope and package). Token refresh (POST https://oauth2.googleapis.com/token grant_type=refresh_token) follows
  the shape oauth_connect/areas already use for Google.
"""
from __future__ import annotations
import base64, hashlib, json, os, re, secrets, time
from datetime import datetime, timezone
from typing import Any, TypedDict
from urllib.parse import quote
from . import connections, db, exec_hub as hub, live_ops

# ------------------------------------------------------------------ connections (vault entries; same registration pattern as operator_ai/areas/*)
F = connections.F
ZOOM_CID, YT_CID = "zoom_webinar", "youtube_live"
ZOOM_SCOPES = ["webinar:write:admin", "webinar:read:admin", "report:read:admin"]      # classic scopes named on the operations above
YT_SCOPES = ["https://www.googleapis.com/auth/youtube"]                               # or youtube.force-ssl; list accepts youtube.readonly
HUB_AREA = "webinar"   # the hub area whose Http we borrow (labels are re-written to the provider's below)

def _t_unsupported(_c):
    """connections.test hook: no provider call in this build (the test procedure is the owner-run one in docs/WEBINAR_HOSTING_PACKAGE.md)."""
    return False, "UNSUPPORTED in this build: no connection test is sent to the provider"

connections.CONN.setdefault(ZOOM_CID, dict(
    label="Zoom Webinar (live hosting)", rows=[], login="Zoom account owner/admin with a Webinar licence (Marketplace: Server-to-Server OAuth app)",
    how="Zoom Marketplace > Develop > Server-to-Server OAuth app; add scopes webinar:write:admin, webinar:read:admin, report:read:admin; activate it; "
        "paste Account ID, Client ID and Client Secret. The host user needs a Zoom Webinar licence (Pro or higher plan with the Webinar add-on). "
        "UNSUPPORTED in this build: nothing is created even when connected.",
    fields=[F("account_id", "Zoom account id", False), F("client_id", "Server-to-Server OAuth client id", False), F("client_secret", "Server-to-Server OAuth client secret"),
            F("host_user_id", "Host userId or email the webinars are created for (default: me)", False, False)], test=_t_unsupported))
connections.CONN.setdefault(YT_CID, dict(
    label="YouTube Live (live hosting)", rows=[], login="Google account that owns a YouTube channel with live streaming enabled",
    how="Google Cloud project > OAuth client (Web) with the youtube scope; consent once with the channel owner to get a refresh token. The channel "
        "must have live streaming enabled (YouTube verifies the channel; first-time enablement can take 24 hours). UNSUPPORTED in this build: nothing is created.",
    fields=[F("client_id", "OAuth client id", False), F("client_secret", "OAuth client secret"), F("refresh_token", "OAuth refresh token (youtube scope)"),
            F("channel_id", "Channel id (optional, for the readback check)", False, False)], test=_t_unsupported))

# ------------------------------------------------------------------ typed results
STATES = ("created", "ok", "blocked", "failed", "unknown", "unsupported")

class Result(TypedDict, total=False):
    state: str            # one of STATES
    provider: str         # zoom_webinar | youtube_live
    op: str
    why: str              # blocked / failed / unknown / unsupported: the plain reason
    provider_id: str      # created: the provider's own id (Zoom webinar id / YouTube broadcast id); never invented
    data: dict            # provider-shaped detail (urls, ids) or readback
    calls: list           # [{method, url}] actually attempted (no headers, no tokens)
    error: dict           # exec_hub.ExError.public() when state is failed / unknown
    created_so_far: dict  # a multi-step create that stopped half way: what exists at the provider (for rollback)

def _res(state, provider, op, **kw) -> Result:
    assert state in STATES
    r: Result = {"state": state, "provider": provider, "op": op}; r.update({k: v for k, v in kw.items() if v is not None}); return r

# ------------------------------------------------------------------ production guard
OUTGOING_ENV = "OPERATOR_WEBINAR_HOSTING_OUTGOING"
def outgoing_allowed():
    """The production guard for outgoing hosting writes. In production (live_ops.production(): OPERATOR_ENV=production|prod|live) they are OFF
    unless OPERATOR_WEBINAR_HOSTING_OUTGOING=1 is set explicitly; a future live_ops.outgoing_allowed(kind) is honoured first if it appears."""
    fn = getattr(live_ops, "outgoing_allowed", None)
    if callable(fn):
        try: return bool(fn("webinar_hosting"))
        except TypeError: return bool(fn())
    if live_ops.production(): return (os.environ.get(OUTGOING_ENV) or "").strip().lower() in ("1", "true", "on", "yes")
    return True

# ------------------------------------------------------------------ approval records (exec_hub-style binding; single use)
def _canon(payload): return hub._canon(payload)
def payload_sha(payload): return hashlib.sha256(_canon(payload).encode()).hexdigest()[:32]

def binding(provider, op, payload, by, session=None, tenant=None, gen=None):
    """exec_hub.binding's recipe for a hosting write: sha256(tenant, actor, session, area, op, canonical payload, connection generation hash, supplier)."""
    cid = PROVIDERS[provider].cid
    parts = [tenant if tenant is not None else hub._tenant_id(), str(by or ""), session or "", f"webinar_hosting:{provider}", op, _canon(payload),
             gen if gen is not None else hub.generation(cid), f"{hub.CRED_SUPPLIER}:{cid}"]
    return hashlib.sha256("|".join(parts).encode()).hexdigest()

def approval_record(provider, op, payload, user, session=None, action_id=None):
    """The record an owner's tap produces for exactly one hosting write (what exec_hub stores on an ex_actions row: binding + conn stamp +
    generation + tenant). Pass `action_id` when the tap was an ex_actions row so an unknown outcome is held on that row."""
    if provider not in PROVIDERS: raise KeyError(provider)
    cid = PROVIDERS[provider].cid; by = hub._who(user)
    rec = {"id": action_id or "wh_" + secrets.token_hex(5), "provider": provider, "op": op, "by": by, "session": session, "tenant": hub._tenant_id(),
           "conn_gen": hub.generation(cid), "conn": hub.conn_stamp(cid), "payload_sha": payload_sha(payload), "at": time.time()}
    rec["binding"] = binding(provider, op, payload, by, session, rec["tenant"], rec["conn_gen"]); return rec

_USED: set = set()   # (approval id, op) that already produced a write (created / unknown): a second use is refused

def _gate(provider, op, payload, conn, approval):
    """None when the write may go out, else the plain reason it may not. Order: production guard, connection, approval, binding, generation."""
    p = PROVIDERS[provider]; cid = p.cid
    if not outgoing_allowed(): return f"the production guard has outgoing webinar hosting switched off ({OUTGOING_ENV} is not set)"
    if not conn: return f"{p.label} is not connected in this workspace"
    try: has = connections.has(cid)
    except Exception: has = False
    if not has: return f"{p.label} is not connected in this workspace (no complete connection in the vault)"
    if not isinstance(approval, dict) or not approval.get("binding"): return "no approval record was supplied: a hosting write needs the owner's tap for exactly this action"
    if approval.get("provider") != provider or approval.get("op") != op: return "the approval is for a different provider or operation"
    if approval.get("tenant") is not None and approval["tenant"] != hub._tenant_id(): return "the approval belongs to a different workspace"
    if (approval["id"], op) in _USED: return "this approval was already used for a write (one tap, one write)"
    why = hub.conn_block(cid, approval.get("conn") or None, "live")   # revoked / expired / reconnected / different account / generation moved
    if why: return why
    if approval.get("payload_sha") and approval["payload_sha"] != payload_sha(payload): return "what it would do changed after it was approved (the payload differs)"
    now = binding(provider, op, payload, approval.get("by"), approval.get("session"), approval.get("tenant"))
    if now != approval["binding"]:
        if hub.generation(cid) != approval.get("conn_gen"): return f"the {p.label} connection changed after it was approved"
        return "what it would do changed after it was approved"
    return None

# ------------------------------------------------------------------ HTTP (exec_hub.Http, relabelled to the provider)
class _Http(hub.Http):
    def __init__(self, provider):
        hub.load_areas()
        super().__init__(HUB_AREA, "live", None, bound=None)   # bound=None: the hosting connection is re-checked by _gate / _still_same, not by the webinar area's email conn
        self.provider_label = PROVIDERS[provider].label
    def _unknown(self, e):
        return hub.ExError(f"{self.provider_label} didn't answer in time, so it's unknown whether this went through ({type(e).__name__}).",
                           f"Check {self.provider_label} before trying again, so nothing is created twice.", "unknown")

def _relabel(h, e):
    pub = e.public(); hub_label = hub.AREAS[HUB_AREA]["label"]
    for k in ("message", "fix"):
        if isinstance(pub.get(k), str): pub[k] = pub[k].replace(hub_label, h.provider_label)
    return pub

def _still_same(provider, approval):
    """Re-checked before every live request of a multi-step write (bind after insert): a disconnect mid-action stops the next call."""
    return hub.conn_block(PROVIDERS[provider].cid, (approval or {}).get("conn") or None, "live")

def _hold_unknown(approval, provider, op, h, err):
    """The durable note exec_hub._run leaves for an unknown outcome (reused, not reinvented): status 'unknown' on the action row when the
    approval id is an ex_actions row, plus the 'ex_unknown' audit line. No retry, no invented id; the owner reconciles by readback."""
    try:
        hub._init()
        db.x("UPDATE ex_actions SET status='unknown', error=?, calls=? WHERE id=? AND status='running'", (json.dumps(err), json.dumps(h.calls), approval["id"]))
    except Exception: pass
    db.audit("exec_hub", "ex_unknown", approval["id"], f"webinar_hosting:{provider}.{op} live calls={len(h.calls)}")
    _USED.add((approval["id"], op))

def _iso_utc(ts):
    return datetime.fromtimestamp(float(ts), tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

# ------------------------------------------------------------------ event / registrant normalisation (webinarrun + webinar_system contracts)
def event_fields(event):
    """One shape from the three event dicts in the repo: webinarrun's site record (m['event'], m['demo']), webinar_system's ev (plan/when) or a flat
    {title, starts, duration_min, tz, agenda, mode, schedule_kind, demo}."""
    ev = event or {}
    if isinstance(ev.get("event"), dict):   # webinarrun
        e = ev["event"]
        return {"title": str(ev.get("title") or (ev.get("copy") or {}).get("web", {}).get("title") or "Webinar"), "starts": e.get("starts"), "duration_min": e.get("duration_min"),
                "tz": ev.get("tz") or "UTC", "agenda": "", "mode": e.get("mode"), "schedule_kind": e.get("schedule_kind") or "single", "demo": bool(ev.get("demo"))}
    if isinstance(ev.get("plan"), dict) and isinstance(ev.get("when"), dict):   # webinar_system
        return {"title": str(ev["plan"].get("title") or "Webinar"), "starts": ev["when"].get("starts"), "duration_min": ev["plan"].get("total_min"), "tz": ev["when"].get("tz") or "UTC",
                "agenda": str(ev["plan"].get("promise") or ""), "mode": ev.get("mode"), "schedule_kind": ev.get("schedule_kind") or "single", "demo": bool(ev.get("demo"))}
    return {"title": str(ev.get("title") or "Webinar"), "starts": ev.get("starts"), "duration_min": ev.get("duration_min"), "tz": ev.get("tz") or "UTC",
            "agenda": str(ev.get("agenda") or ""), "mode": ev.get("mode"), "schedule_kind": ev.get("schedule_kind") or "single", "demo": bool(ev.get("demo"))}

def _event_refusal(f, mode):
    if f["demo"]: return "this is a DEMO webinar: DEMO events are never created on a provider"
    if f.get("mode") not in (None, mode): return f"the event's mode is '{f.get('mode')}', not '{mode}': the provider must match the event contract (webinarrun MODES)"
    if f.get("schedule_kind") != "single": return "only a single scheduled showing can be hosted live; automated / on-demand showings are recordings and are never called live"
    try: float(f["starts"])
    except (TypeError, ValueError): return "the event has no start time"
    if not f["title"].strip(): return "the event has no title"
    return None

def registrant_fields(reg):
    r = reg or {}; name = str(r.get("name") or "").strip(); first, _, last = name.partition(" ")
    return {"email": str(r.get("email") or "").strip(), "first_name": (r.get("first_name") or first or "Guest")[:64], "last_name": (r.get("last_name") or last or "")[:64],
            "demo": bool(r.get("demo"))}

_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

# ------------------------------------------------------------------ provider interface
class Provider:
    id = ""; cid = ""; label = ""
    def describe(self) -> dict: raise NotImplementedError
    def create_event(self, event, *, conn, approval) -> Result: raise NotImplementedError
    def add_registrant(self, provider_event_id, registrant, *, conn, approval, occurrence_ids=None) -> Result: raise NotImplementedError
    def event_readback(self, provider_event_id, *, conn) -> Result: raise NotImplementedError
    def attendance_readback(self, provider_event_id, *, conn) -> Result: raise NotImplementedError
    def end_event(self, provider_event_id, *, conn, approval) -> Result: raise NotImplementedError
    def delete_event(self, provider_event_id, *, conn, approval) -> Result: raise NotImplementedError
    # shared plumbing
    def _blocked(self, op, why, **kw): return _res("blocked", self.id, op, why=why, calls=[], **kw)
    def _keys_present(self): return False
    def _connected(self):
        try: return bool(connections.has(self.cid))
        except Exception: return False
    def _base_describe(self, **kw):
        return {"provider": self.id, "label": self.label, "supported": False, "on": False, "connected": self._connected(), "keys_present": self._keys_present(),
                "embedded_video_note": "An embedded external video (YouTube/Zoom link pasted into the room) is NOT provisioned live hosting: nothing is created, "
                                       "scheduled or read back on the provider; it is a player on the page.",
                "proven_only_by": "A real, authorised test broadcast on an owner-controlled account: create -> native readback shows the event with the same start "
                                  "time -> a person joins -> attendance readback lists that person -> delete. Until then supported stays False.", **kw}

class ZoomWebinarProvider(Provider):
    id, cid, label = ZOOM_CID, ZOOM_CID, "Zoom Webinar"
    API = "https://api.zoom.us/v2"; TOKEN = "https://zoom.us/oauth/token"
    def _keys_present(self): return bool(os.environ.get("ZOOM_ACCOUNT_ID") and os.environ.get("ZOOM_CLIENT_ID")) or self._connected()
    def describe(self):
        k = self._keys_present()
        return self._base_describe(
            note="UNSUPPORTED in this build: no Zoom webinar is created" + (" even though Zoom keys are present." if k else ". Live video would need a Zoom Webinar licence + Server-to-Server OAuth app and a supported adapter."),
            needs={"plan": "Zoom Pro or higher plan WITH the Webinar add-on licence on the host user (price from provider page, to be filled by Builder)",
                   "app": "Server-to-Server OAuth app in the Zoom Marketplace, activated, owned by the account admin", "scopes": list(ZOOM_SCOPES),
                   "rights": "Account owner/admin to create the app; the host user must hold the Webinar licence; registrants' consent to be registered on Zoom"},
            operations={"create_event": "POST /users/{userId}/webinars (type 5)", "add_registrant": "POST /webinars/{webinarId}/registrants[?occurrence_ids=]",
                        "event_readback": "GET /webinars/{webinarId}", "attendance_readback": "GET /report/webinars/{webinarId}/participants",
                        "end_event": "TODO unverified endpoint: returns unsupported", "delete_event": "DELETE /webinars/{webinarId}"},
            todo=["end a running webinar (endpoint not verified on the official page)", "recurring webinars (type 9) refused: single showings only",
                  "reschedule stays with webinarrun (PATCH /webinars/{webinarId} not called)"])
    # -- token
    def _token(self, h, conn):
        if conn.get("access_token"): return conn["access_token"]   # a fresh token handed in by the caller (oauth_connect.fresh style): no token call
        basic = base64.b64encode(f"{conn.get('client_id', '')}:{conn.get('client_secret', '')}".encode()).decode()
        j = h.req("POST", self.TOKEN, data={"grant_type": "account_credentials", "account_id": conn.get("account_id", "")},
                  headers={"Authorization": f"Basic {basic}", "Content-Type": "application/x-www-form-urlencoded"})
        tok = j.get("access_token")
        if not tok: raise hub.ExError("Zoom did not return an access token.", "Check the Server-to-Server OAuth app is activated and the account id is right.", "auth", 401)
        return tok
    def _hdr(self, tok): return {"Authorization": f"Bearer {tok}", "Content-Type": "application/json"}
    def _host(self, conn): return quote(str(conn.get("host_user_id") or "me"), safe="@")
    # -- writes
    def create_event(self, event, *, conn, approval):
        op = "create_event"; f = event_fields(event)
        why = _event_refusal(f, "zoom")
        if why: return self._blocked(op, why)
        body = {"topic": f["title"][:200], "type": 5, "start_time": _iso_utc(f["starts"]), "duration": int(f.get("duration_min") or 80), "timezone": "UTC",
                "agenda": f["agenda"][:2000], "settings": {"approval_type": 0, "registration_type": 1, "auto_recording": "none"}}
        why = _gate(self.id, op, body, conn, approval)
        if why: return self._blocked(op, why)
        h = _Http(self.id)
        try:
            tok = self._token(h, conn)
            why = _still_same(self.id, approval)
            if why: return self._blocked(op, why, calls=h.calls)
            j = h.req("POST", f"{self.API}/users/{self._host(conn)}/webinars", headers=self._hdr(tok), json_body=body, ok=(201,))
        except hub.ExError as e:
            err = _relabel(h, e)
            if e.kind == "unknown": _hold_unknown(approval, self.id, op, h, err); return _res("unknown", self.id, op, why=err["message"], error=err, calls=h.calls)
            return _res("failed", self.id, op, why=err["message"], error=err, calls=h.calls)
        _USED.add((approval["id"], op))
        pid = str(j.get("id") or "")
        if not pid: return _res("unknown", self.id, op, why="Zoom answered 201 without a webinar id", calls=h.calls, data=j)
        return _res("created", self.id, op, provider_id=pid, calls=h.calls,
                    data={"uuid": j.get("uuid"), "join_url": j.get("join_url"), "registration_url": j.get("registration_url"), "start_url_present": bool(j.get("start_url")),
                          "start_time": j.get("start_time"), "topic": j.get("topic")})   # start_url is a host credential: never stored, only noted as present
    def add_registrant(self, provider_event_id, registrant, *, conn, approval, occurrence_ids=None):
        op = "add_registrant"; r = registrant_fields(registrant)
        if r["demo"]: return self._blocked(op, "DEMO registrant: test people are never registered on a provider")
        if not _EMAIL.match(r["email"]): return self._blocked(op, "the registrant has no valid email address")
        if not str(provider_event_id or "").strip(): return self._blocked(op, "no provider event id")
        body = {"email": r["email"], "first_name": r["first_name"], "last_name": r["last_name"]}
        payload = {"webinar_id": str(provider_event_id), "occurrence_ids": occurrence_ids or None, **body}
        why = _gate(self.id, op, payload, conn, approval)
        if why: return self._blocked(op, why)
        h = _Http(self.id)
        try:
            tok = self._token(h, conn)
            why = _still_same(self.id, approval)
            if why: return self._blocked(op, why, calls=h.calls)
            j = h.req("POST", f"{self.API}/webinars/{quote(str(provider_event_id))}/registrants", headers=self._hdr(tok), json_body=body,
                      params={"occurrence_ids": occurrence_ids} if occurrence_ids else None, ok=(201,))
        except hub.ExError as e:
            err = _relabel(h, e)
            if e.kind == "unknown": _hold_unknown(approval, self.id, op, h, err); return _res("unknown", self.id, op, why=err["message"], error=err, calls=h.calls)
            return _res("failed", self.id, op, why=err["message"], error=err, calls=h.calls)
        _USED.add((approval["id"], op))
        return _res("created", self.id, op, provider_id=str(j.get("registrant_id") or ""), calls=h.calls,
                    data={"join_url_present": bool(j.get("join_url")), "status": j.get("status"), "occurrences": j.get("occurrences")})
    def end_event(self, provider_event_id, *, conn, approval):
        return _res("unsupported", self.id, "end_event", why="ending a running Zoom webinar by API is not verified on the official page (TODO in the module docstring); end it from the Zoom host controls", calls=[])
    def delete_event(self, provider_event_id, *, conn, approval):
        op = "delete_event"; payload = {"webinar_id": str(provider_event_id or "")}
        if not payload["webinar_id"]: return self._blocked(op, "no provider event id")
        why = _gate(self.id, op, payload, conn, approval)
        if why: return self._blocked(op, why)
        h = _Http(self.id)
        try:
            tok = self._token(h, conn)
            why = _still_same(self.id, approval)
            if why: return self._blocked(op, why, calls=h.calls)
            h.req("DELETE", f"{self.API}/webinars/{quote(payload['webinar_id'])}", headers=self._hdr(tok), params={"cancel_webinar_reminder": "false"}, ok=(204,))
        except hub.ExError as e:
            err = _relabel(h, e)
            if e.kind == "unknown": _hold_unknown(approval, self.id, op, h, err); return _res("unknown", self.id, op, why=err["message"], error=err, calls=h.calls)
            return _res("failed", self.id, op, why=err["message"], error=err, calls=h.calls)
        _USED.add((approval["id"], op))
        return _res("ok", self.id, op, provider_id=payload["webinar_id"], calls=h.calls)
    # -- reads (no approval: GET only after the token)
    def _read(self, op, conn, fn):
        if not conn: return self._blocked(op, f"{self.label} is not connected in this workspace")
        h = _Http(self.id)
        try:
            tok = self._token(h, conn); return fn(h, tok)
        except hub.ExError as e:
            err = _relabel(h, e); return _res("failed", self.id, op, why=err["message"], error=err, calls=h.calls)
    def event_readback(self, provider_event_id, *, conn):
        op = "event_readback"
        def go(h, tok):
            j = h.req("GET", f"{self.API}/webinars/{quote(str(provider_event_id))}", headers=self._hdr(tok))
            return _res("ok", self.id, op, provider_id=str(j.get("id") or provider_event_id), calls=h.calls,
                        data={k: j.get(k) for k in ("uuid", "topic", "type", "start_time", "duration", "timezone", "join_url", "registration_url", "host_id", "created_at")})
        return self._read(op, conn, go)
    def attendance_readback(self, provider_event_id, *, conn):
        op = "attendance_readback"
        def go(h, tok):
            people, tok_next, pages = [], None, 0
            while pages < 20:
                params = {"page_size": 300, "include_fields": "registrant_id"}
                if tok_next: params["next_page_token"] = tok_next
                j = h.req("GET", f"{self.API}/report/webinars/{quote(str(provider_event_id))}/participants", headers=self._hdr(tok), params=params)
                for p in j.get("participants") or []:
                    people.append({k: p.get(k) for k in ("id", "user_id", "participant_user_id", "registrant_id", "name", "user_email", "join_time", "leave_time", "duration", "status")})
                tok_next = j.get("next_page_token"); pages += 1
                if not tok_next: break
            return _res("ok", self.id, op, provider_id=str(provider_event_id), calls=h.calls, data={"participants": people, "count": len(people), "pages": pages})
        return self._read(op, conn, go)

class YouTubeLiveProvider(Provider):
    id, cid, label = YT_CID, YT_CID, "YouTube Live"
    API = "https://www.googleapis.com/youtube/v3"; TOKEN = "https://oauth2.googleapis.com/token"
    def _keys_present(self): return bool(os.environ.get("YOUTUBE_OAUTH_TOKEN")) or self._connected()
    def describe(self):
        k = self._keys_present()
        return self._base_describe(
            note="UNSUPPORTED in this build: no YouTube Live broadcast is created" + (" even though a token is present." if k else ". True live streaming would need a YouTube channel with live enabled and a supported adapter."),
            needs={"plan": "A YouTube channel with live streaming enabled (no paid plan; channel verification and a 24-hour first-time enablement apply; price from provider page, to be filled by Builder if any)",
                   "app": "Google Cloud project with the YouTube Data API v3 enabled and an OAuth client; consent by the channel owner", "scopes": list(YT_SCOPES),
                   "rights": "The channel owner's own grant; the authorised user must be permitted to stream live on YouTube"},
            operations={"create_event": "liveBroadcasts.insert -> liveStreams.insert -> liveBroadcasts.bind (three writes, one approval)",
                        "add_registrant": "unsupported: YouTube has no registrant API (registration stays on the MBang AI page)",
                        "event_readback": "liveBroadcasts.list?id=", "attendance_readback": "unsupported in the Data API (no per-viewer attendance)",
                        "end_event": "liveBroadcasts.transition?broadcastStatus=complete", "delete_event": "liveBroadcasts.delete (TODO verify page)"},
            todo=["quota cost per method not stated on the pages read", "scheduledEndTime: optional vs scheduledEndTimeRequired, test on the nominated account",
                  "liveBroadcasts.delete page not read: verify before the first live rollback", "attendance needs the YouTube Analytics API (separate scope/package)"])
    def _token(self, h, conn):
        if conn.get("access_token"): return conn["access_token"]
        j = h.req("POST", self.TOKEN, data={"grant_type": "refresh_token", "client_id": conn.get("client_id", ""), "client_secret": conn.get("client_secret", ""),
                                            "refresh_token": conn.get("refresh_token", "")})
        tok = j.get("access_token")
        if not tok: raise hub.ExError("Google did not return an access token.", "Reconnect the YouTube channel.", "auth", 401)
        return tok
    def _hdr(self, tok): return {"Authorization": f"Bearer {tok}", "Content-Type": "application/json"}
    def create_event(self, event, *, conn, approval, privacy="unlisted"):
        op = "create_event"; f = event_fields(event)
        why = _event_refusal(f, "youtube")
        if why: return self._blocked(op, why)
        if privacy not in ("private", "unlisted", "public"): return self._blocked(op, "privacyStatus must be private, unlisted or public")
        bcast = {"snippet": {"title": f["title"][:100], "scheduledStartTime": _iso_utc(f["starts"]), "description": f["agenda"][:5000]},
                 "status": {"privacyStatus": privacy, "selfDeclaredMadeForKids": False},
                 "contentDetails": {"enableAutoStart": False, "enableAutoStop": False, "monitorStream": {"enableMonitorStream": True}}}
        stream = {"snippet": {"title": f["title"][:128]}, "cdn": {"frameRate": "30fps", "ingestionType": "rtmp", "resolution": "720p"}}
        payload = {"broadcast": bcast, "stream": stream}   # one approval covers the three writes; a private/unlisted broadcast is still a write
        why = _gate(self.id, op, payload, conn, approval)
        if why: return self._blocked(op, why)
        h = _Http(self.id); made = {}
        try:
            tok = self._token(h, conn); hd = self._hdr(tok)
            why = _still_same(self.id, approval)
            if why: return self._blocked(op, why, calls=h.calls)
            b = h.req("POST", f"{self.API}/liveBroadcasts", headers=hd, params={"part": "snippet,contentDetails,status"}, json_body=bcast)
            made["broadcast_id"] = str(b.get("id") or "")
            _USED.add((approval["id"], op))   # the first write went out: this approval is spent whatever happens next
            if not made["broadcast_id"]: return _res("unknown", self.id, op, why="YouTube answered without a broadcast id", calls=h.calls, data=b)
            why = _still_same(self.id, approval)
            if why: return _res("failed", self.id, op, why=why, calls=h.calls, created_so_far=made)
            s = h.req("POST", f"{self.API}/liveStreams", headers=hd, params={"part": "snippet,cdn,contentDetails,status"}, json_body=stream)
            made["stream_id"] = str(s.get("id") or "")
            why = _still_same(self.id, approval)
            if why: return _res("failed", self.id, op, why=why, calls=h.calls, created_so_far=made)
            bound = h.req("POST", f"{self.API}/liveBroadcasts/bind", headers=hd, params={"id": made["broadcast_id"], "part": "id,contentDetails,status", "streamId": made["stream_id"]})
        except hub.ExError as e:
            err = _relabel(h, e)
            if e.kind == "unknown":
                _hold_unknown(approval, self.id, op, h, err)
                return _res("unknown", self.id, op, why=err["message"], error=err, calls=h.calls, created_so_far=made or None)
            return _res("failed", self.id, op, why=err["message"], error=err, calls=h.calls, created_so_far=made or None)
        ing = ((s.get("cdn") or {}).get("ingestionInfo") or {})
        return _res("created", self.id, op, provider_id=made["broadcast_id"], calls=h.calls,
                    data={"stream_id": made["stream_id"], "bound_stream_id": ((bound.get("contentDetails") or {}).get("boundStreamId")),
                          "life_cycle_status": ((bound.get("status") or {}).get("lifeCycleStatus")), "privacy": privacy,
                          "watch_url": f"https://www.youtube.com/watch?v={made['broadcast_id']}", "ingestion_address_present": bool(ing.get("ingestionAddress")),
                          "stream_key_present": bool(ing.get("streamName"))})   # the stream key is a credential: never stored or shown, only noted as present
    def add_registrant(self, provider_event_id, registrant, *, conn, approval, occurrence_ids=None):
        return _res("unsupported", self.id, "add_registrant", why="YouTube Live has no registrant API; registration stays on the MBang AI registration page", calls=[])
    def _transition(self, op, provider_event_id, status, conn, approval):
        payload = {"broadcast_id": str(provider_event_id or ""), "broadcastStatus": status}
        if not payload["broadcast_id"]: return self._blocked(op, "no provider event id")
        why = _gate(self.id, op, payload, conn, approval)
        if why: return self._blocked(op, why)
        h = _Http(self.id)
        try:
            tok = self._token(h, conn)
            why = _still_same(self.id, approval)
            if why: return self._blocked(op, why, calls=h.calls)
            j = h.req("POST", f"{self.API}/liveBroadcasts/transition", headers=self._hdr(tok), params={"broadcastStatus": status, "id": payload["broadcast_id"], "part": "id,status"})
        except hub.ExError as e:
            err = _relabel(h, e)
            if e.kind == "unknown": _hold_unknown(approval, self.id, op, h, err); return _res("unknown", self.id, op, why=err["message"], error=err, calls=h.calls)
            return _res("failed", self.id, op, why=err["message"], error=err, calls=h.calls)
        _USED.add((approval["id"], op))
        return _res("ok", self.id, op, provider_id=payload["broadcast_id"], calls=h.calls, data={"life_cycle_status": (j.get("status") or {}).get("lifeCycleStatus")})
    def end_event(self, provider_event_id, *, conn, approval): return self._transition("end_event", provider_event_id, "complete", conn, approval)
    def delete_event(self, provider_event_id, *, conn, approval):
        op = "delete_event"; payload = {"broadcast_id": str(provider_event_id or "")}
        if not payload["broadcast_id"]: return self._blocked(op, "no provider event id")
        why = _gate(self.id, op, payload, conn, approval)
        if why: return self._blocked(op, why)
        h = _Http(self.id)
        try:
            tok = self._token(h, conn)
            why = _still_same(self.id, approval)
            if why: return self._blocked(op, why, calls=h.calls)
            h.req("DELETE", f"{self.API}/liveBroadcasts", headers=self._hdr(tok), params={"id": payload["broadcast_id"]}, ok=(204,))
        except hub.ExError as e:
            err = _relabel(h, e)
            if e.kind == "unknown": _hold_unknown(approval, self.id, op, h, err); return _res("unknown", self.id, op, why=err["message"], error=err, calls=h.calls)
            return _res("failed", self.id, op, why=err["message"], error=err, calls=h.calls)
        _USED.add((approval["id"], op))
        return _res("ok", self.id, op, provider_id=payload["broadcast_id"], calls=h.calls)
    def event_readback(self, provider_event_id, *, conn):
        op = "event_readback"
        if not conn: return self._blocked(op, f"{self.label} is not connected in this workspace")
        h = _Http(self.id)
        try:
            tok = self._token(h, conn)
            j = h.req("GET", f"{self.API}/liveBroadcasts", headers=self._hdr(tok), params={"part": "id,snippet,status,contentDetails", "id": str(provider_event_id)})
        except hub.ExError as e:
            err = _relabel(h, e); return _res("failed", self.id, op, why=err["message"], error=err, calls=h.calls)
        items = j.get("items") or []
        if not items: return _res("ok", self.id, op, provider_id=str(provider_event_id), calls=h.calls, data={"found": False})
        it = items[0]; sn, st, cd = it.get("snippet") or {}, it.get("status") or {}, it.get("contentDetails") or {}
        return _res("ok", self.id, op, provider_id=str(it.get("id") or provider_event_id), calls=h.calls,
                    data={"found": True, "title": sn.get("title"), "scheduled_start": sn.get("scheduledStartTime"), "actual_start": sn.get("actualStartTime"),
                          "actual_end": sn.get("actualEndTime"), "life_cycle_status": st.get("lifeCycleStatus"), "privacy": st.get("privacyStatus"),
                          "recording_status": st.get("recordingStatus"), "bound_stream_id": cd.get("boundStreamId")})
    def attendance_readback(self, provider_event_id, *, conn):
        return _res("unsupported", self.id, "attendance_readback", why="the YouTube Data API exposes no per-viewer attendance for a broadcast; a YouTube Analytics API package would be needed", calls=[])

PROVIDERS: dict[str, Provider] = {ZOOM_CID: ZoomWebinarProvider(), YT_CID: YouTubeLiveProvider()}

def provider(pid) -> Provider:
    if pid not in PROVIDERS: raise KeyError(pid)
    return PROVIDERS[pid]

def describe():
    """Capability status per provider (never a live call). webinar_system.adapters() reads this; both say supported False / on False in this build."""
    return {pid: p.describe() for pid, p in PROVIDERS.items()}
