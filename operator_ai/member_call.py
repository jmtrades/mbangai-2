"""Package 40 section 9: member-to-agent voice calls and video calls.

A call is a durable record on top of a voice_audio session. The speech path, consent, quota ledger, AI disclosure and barge-in all stay in
voice.py and voice_audio.py. This module adds what a call needs beyond push-to-talk: ringing and its outcomes, one live call per member,
mute and camera state, a capture pause during sensitive work, reconnect that can't bill twice or revive canceled work, and turn latency.

States: ringing -> answered | declined | missed | failed; answered <-> reconnecting; answered | reconnecting -> ended. A second call while
one is live is recorded as busy and starts nothing.

What this is NOT, and capabilities() says so to the member:
  * Not full duplex. It is turn-taking with barge-in and endpointing in the browser.
  * The agent has no video of itself. The video call shows an AI tile, labelled as AI, and speaks through the same audio path.
  * The camera stays in the browser. No frame is uploaded, stored or sent to a model, so the agent can't see the member.
  * Spoken answers come from the voice brains (voice_agent). A request to do something goes through act(), which is agent.post: the same tools,
    approvals, consent and cost limits as chat, in a chat thread the member can read. Saying "approve" on a call approves nothing.
  * Not a telephone line, and not Zoom, Meet or Teams. Never a human.
Nothing here records media. Speaking or showing an action is never an approval: approvals stay in the authenticated queue.
"""
from __future__ import annotations

import json
import threading
import time
import uuid

RING_TTL_S = 45.0
RECONNECT_AFTER_S = 20.0     # no heartbeat for this long: the call shows reconnecting and any in-flight turn stops
DROP_AFTER_S = 120.0         # still gone: the call ends and its minutes are released
LIVE = ("ringing", "answered", "reconnecting")
FINAL = ("declined", "missed", "busy", "failed", "ended")
KINDS = ("voice", "video")
FAIL_REASONS = {"microphone_denied": "Microphone permission was refused.", "camera_denied": "Camera permission was refused.",
                "no_device": "No microphone or camera was found.", "device_error": "The microphone or camera stopped working.",
                "unsupported_browser": "This browser can't run the call."}

VIDEO_CONSENT = ("I agree to turn on my camera for this call. It shows only on my own screen: it is not uploaded, recorded or sent to the AI. "
                 "The agent is an AI, not a person, and it cannot see me.")

SCHEMA = """
CREATE TABLE IF NOT EXISTS member_calls(id TEXT PRIMARY KEY, tenant TEXT, username TEXT, kind TEXT, mode TEXT, goal_id TEXT, state TEXT,
  audio_session TEXT, consent_id INTEGER, video_consent INTEGER DEFAULT 0, muted INTEGER DEFAULT 0, camera_on INTEGER DEFAULT 0,
  capture_paused INTEGER DEFAULT 0, pause_reason TEXT, reconnects INTEGER DEFAULT 0, end_reason TEXT, created REAL, answered REAL,
  ended REAL, last_seen REAL);
CREATE UNIQUE INDEX IF NOT EXISTS member_calls_one_live ON member_calls(tenant, username) WHERE state IN ('ringing','answered','reconnecting');
CREATE INDEX IF NOT EXISTS member_calls_by_member ON member_calls(tenant, username, created);
"""

class CallError(ValueError): pass
class CapturePaused(CallError): pass

_LOCK = threading.Lock()

def _db():
    from . import db
    return db

def init():
    db = _db()
    for s in SCHEMA.strip().split(";"):
        if s.strip(): db.x(s)
    from . import exec_hub
    exec_hub.add_columns("member_calls", ("thread_id INTEGER", "camera_before_pause INTEGER DEFAULT 0"))

def _tenant():
    from . import voice_audio as VA
    return VA._tenant()

def capabilities():
    """The call modes this server has, in plain terms the screen shows before anyone starts."""
    from . import voice_audio as VA
    eng = VA.engine()
    from . import call_media as CM
    media = CM.describe()
    return {"media": media, "voice_call": bool(eng), "video_call": bool(eng), "engine": ({"name": eng.name, "label": eng.label, "controlled": bool(getattr(eng, "controlled", False))} if eng else None),
            "duplex": "full" if media["real_two_way"] else "turn_taking_with_barge_in", "full_duplex": media["real_two_way"], "endpointing": "browser_energy", "agent_video": media["real_two_way"], "camera_uploaded": False,
            "camera_seen_by_agent": False, "recording": False, "same_tools_as_chat": True, "screen_share": False, "telephone": False, "meeting_platforms": False,
            "human_on_the_line": False, "video_consent_statement": VIDEO_CONSENT,
            "text": {"mode": "You and the agent take turns. Speak over it and it stops.",
                     "video": "Your camera shows only on your screen. The agent is an AI: it can't see you, and it appears as a labelled AI tile.",
                     "tools": "Ask the agent to do something and it runs in your chat, with the same tools and approvals. Saying yes on a call doesn't approve anything: approvals stay in your queue.",
                     "no_phone": "This isn't a phone line or a Zoom, Meet or Teams call."}}

def _row(cid, user):
    init()
    r = _db().q("SELECT * FROM member_calls WHERE id=? AND tenant=? AND username=?", (str(cid), _tenant(), user["username"]), one=True)
    if not r: raise KeyError("call not found")   # another member or workspace gets the same answer as a call that doesn't exist
    return r

def _set(cid, **kw):
    _db().x(f"UPDATE member_calls SET {','.join(k + '=?' for k in kw)} WHERE id=?", (*kw.values(), cid))

def _stop_audio(r, user, how="end"):
    from . import voice_audio as VA
    if not r.get("audio_session"): return
    try: (VA.cancel if how == "cancel" else VA.end)(r["audio_session"], user)
    except (KeyError, ValueError): pass

def _finish(r, user, state, reason, how="end"):
    # An old timer must not end a newly answered/reconnected call. Read the
    # session after winning the transition in case it attached concurrently.
    condition = "state IN ('ringing','answered','reconnecting')"
    args = ()
    if state in ("declined", "missed"):
        condition = "state='ringing'"
    elif reason == "connection lost":
        condition = "state='reconnecting' AND last_seen=?"
        args = (r["last_seen"],)
    if not _db().xn(f"""UPDATE member_calls SET state=?,end_reason=?,ended=?,muted=0,
                       camera_on=0,camera_before_pause=0,capture_paused=0,pause_reason=NULL
                       WHERE id=? AND {condition}""", (state, reason, time.time(), r["id"], *args)):
        return
    _stop_audio(_row(r["id"], user), user, how)
    _db().audit(user["username"], "member_call_" + state, f"member_call:{r['id']}", reason)

def _sweep(r, user, now=None):
    """Move a call on by time. Runs on every read, so a call with no heartbeat can't stay live."""
    from . import voice_audio as VA
    now = time.time() if now is None else now
    if r["state"] == "ringing" and now - r["created"] > RING_TTL_S:
        _finish(r, user, "missed", "not answered in time")
    elif r["state"] == "answered" and now - (r["last_seen"] or 0) > RECONNECT_AFTER_S:
        if not _db().xn("UPDATE member_calls SET state='reconnecting' WHERE id=? AND state='answered' AND last_seen=?",
                        (r["id"], r["last_seen"])):
            return _row(r["id"], user)
        try: VA.interrupt(r["audio_session"], user, reason="connection lost")   # an obsolete turn can't finish and act while the member is gone
        except (KeyError, ValueError): pass
    elif r["state"] == "reconnecting" and now - (r["last_seen"] or 0) > DROP_AFTER_S:
        _finish(r, user, "ended", "connection lost")
    return _db().q("SELECT * FROM member_calls WHERE id=?", (r["id"],), one=True)

def _goal_ok(goal_id, user):
    from . import goal_engine as G
    try: return bool(G._goal_for(user, str(goal_id)))   # scoped to this workspace and, for non-owners, to the member who made the goal
    except Exception: return False

def _latency(r):
    """Measured stage times per turn, from the voice_audio turn records. Numbers only: no targets are claimed here."""
    if not r.get("audio_session"): return []
    rows = _db().q("SELECT n, timing FROM voice_audio_turns WHERE session_id=? AND kind='caller' ORDER BY n", (r["audio_session"],)) or []
    return [{"turn": x["n"], **json.loads(x["timing"])} for x in rows if x.get("timing")]

def view(r):
    return {"id": r["id"], "kind": r["kind"], "mode": r["mode"], "goal_id": r["goal_id"], "state": r["state"], "session_id": r["audio_session"],
            "muted": bool(r["muted"]), "camera_on": bool(r["camera_on"]), "capture_paused": bool(r["capture_paused"]), "pause_reason": r["pause_reason"],
            "reconnects": r["reconnects"] or 0, "end_reason": r["end_reason"], "created": r["created"], "answered": r["answered"], "ended": r["ended"],
            "recording": False, "latency": _latency(r)}

def create(user, kind="voice", mode="coach", consent_id=None, goal_id=None, video_statement=None):
    """Member presses Call. No minutes are reserved and nothing is captured until the browser has its device permission and answers."""
    from . import voice as V, voice_audio as VA
    init(); V.init_calls(); VA.init()
    if kind not in KINDS: raise CallError("A call is either voice or video.")
    now = time.time()
    if kind == "video" and video_statement != VIDEO_CONSENT: raise V.ConsentError("Agree to the camera statement before starting a video call.")
    V._consent_row(user, consent_id)   # bound to this member's own live consent, or it raises
    if goal_id is not None and not _goal_ok(goal_id, user): raise KeyError("goal not found")
    if VA.engine() is None: raise V.CapabilityError("No speech engine on this server: type instead.")
    for old in _db().q("SELECT * FROM member_calls WHERE tenant=? AND username=? AND state IN ('ringing','answered','reconnecting')", (_tenant(), user["username"])) or []:
        _sweep(old, user, now)
    cid = uuid.uuid4().hex
    row = (cid, _tenant(), user["username"], kind, mode, None if goal_id is None else str(goal_id), int(consent_id), int(kind == "video"), now, now)
    with _LOCK:
        live = _db().q("SELECT id FROM member_calls WHERE tenant=? AND username=? AND state IN ('ringing','answered','reconnecting')", (_tenant(), user["username"]), one=True)
        state = "busy" if live else "ringing"
        _db().x("INSERT INTO member_calls(id,tenant,username,kind,mode,goal_id,consent_id,video_consent,state,created,last_seen,ended,end_reason) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (*row[:8], state, row[8], row[9], now if live else None, "another call is live" if live else None))
    _db().audit(user["username"], "member_call_" + state, f"member_call:{cid}", json.dumps({"kind": kind, "goal": goal_id}))
    return view(_row(cid, user))

def get(cid, user): return view(_sweep(_row(cid, user), user))

def history(user, limit=20):
    init()
    return [view(r) for r in _db().q("SELECT * FROM member_calls WHERE tenant=? AND username=? ORDER BY created DESC LIMIT ?", (_tenant(), user["username"], max(1, min(int(limit), 100)))) or []]

def answer(cid, user):
    """The browser has its permissions: start the audio session (consent, quota reservation, AI disclosure). Answering twice starts one session."""
    from . import voice_audio as VA
    r = _sweep(_row(cid, user), user)
    now = time.time()
    if not _db().xn("""UPDATE member_calls SET state='answered',answered=?,last_seen=?,camera_on=?
                      WHERE id=? AND state='ringing'""", (now, now, int(r["kind"] == "video"), r["id"])):
        current = _row(cid, user)
        if current["state"] == "answered" and current["audio_session"]:
            return view(current)
        raise CallError("The call has already been picked up or ended.")
    try:
        s = VA.create_session(user, r["consent_id"], mode=r["mode"])
    except Exception:
        _db().xn("""UPDATE member_calls SET state='failed',end_reason=?,ended=?,camera_on=0
                    WHERE id=? AND state IN ('answered','reconnecting')""",
                 ("Audio could not start. Check your call settings and try again.", time.time(), cid))
        raise
    if not _db().xn("""UPDATE member_calls SET audio_session=? WHERE id=? AND audio_session IS NULL
                      AND state IN ('answered','reconnecting')""", (s["session_id"], cid)):
        VA.cancel(s["session_id"], user)
        return view(_row(cid, user))
    _db().audit(user["username"], "member_call_answered", f"member_call:{r['id']}", r["kind"])
    return view(_row(cid, user))

def decline(cid, user):
    r = _sweep(_row(cid, user), user)
    if r["state"] != "ringing": raise CallError(f"This call is {r['state']}.")
    _finish(r, user, "declined", "declined before it was answered")
    return view(_row(cid, user))

def fail(cid, user, reason):
    """A device or permission error in the browser. The member sees the message; no audio was captured and no minutes were taken."""
    r = _sweep(_row(cid, user), user)
    if r["state"] in FINAL: return view(r)
    _finish(r, user, "failed", FAIL_REASONS.get(str(reason), "The call couldn't start."), how="cancel")
    return view(_row(cid, user))

def leave(cid, user):
    r = _row(cid, user)
    if r["state"] in LIVE: _finish(r, user, "ended", "member left")
    return view(_row(cid, user))

def heartbeat(cid, user):
    r = _sweep(_row(cid, user), user)
    if r["state"] == "answered": _set(r["id"], last_seen=time.time())
    return view(_row(cid, user))

def reconnect(cid, user):
    """Same call, same audio session, same reservation: no new minutes. An interrupted turn stays interrupted; a final call stays final."""
    r = _sweep(_row(cid, user), user)
    if r["state"] == "answered": _set(r["id"], last_seen=time.time()); return view(_row(cid, user))
    if r["state"] != "reconnecting": raise CallError(f"This call is {r['state']}: start a new one.")
    if not _db().xn("""UPDATE member_calls SET state='answered',last_seen=?,reconnects=coalesce(reconnects,0)+1
                       WHERE id=? AND state='reconnecting'""", (time.time(), cid)):
        return view(_row(cid, user))
    _db().audit(user["username"], "member_call_reconnected", f"member_call:{r['id']}", "")
    return view(_row(cid, user))

def act(cid, user, text):
    """A request made on a call, through the one chat pipeline. Nothing here decides anything itself: tools, approvals, consent, cost limits and no-replay are all agent.post's."""
    r = _need_live(cid, user)
    if r["capture_paused"]: raise CallError("Listening is paused on this call, so nothing was taken as a request.")
    text = str(text or "").strip()[:2000]
    if not text: raise ValueError("Say what you'd like done.")
    from . import agent, threads
    tid = _db().q("SELECT thread_id FROM member_calls WHERE id=?", (r["id"],), one=True)["thread_id"]
    if not tid:
        threads.init(); tid = threads.create(user, f"From your {r['kind']} call", source=agent.SOURCE); _set(r["id"], thread_id=tid)
    out = agent.post(tid, user, text)
    return {"thread_id": tid, "message_id": (out or {}).get("id") or (out or {}).get("message_id") if isinstance(out, dict) else out,
            "note": "Working on it in your chat. Anything that needs approval waits in your queue; nothing said on this call approves it."}

def _need_live(cid, user):
    r = _sweep(_row(cid, user), user)
    if r["state"] not in ("answered", "reconnecting"): raise CallError(f"This call is {r['state']}.")
    return r

def set_muted(cid, user, on):
    from . import voice_audio as VA
    r = _need_live(cid, user); _set(r["id"], muted=int(bool(on)))
    if on and r["audio_session"]: VA.discard_pending(r["audio_session"], user)
    return view(_row(cid, user))

def set_camera(cid, user, on):
    r = _need_live(cid, user)
    if r["kind"] != "video" and on: raise CallError("This is a voice call. Start a video call to use the camera.")
    if on and r["capture_paused"]: raise CapturePaused("The camera stays off during this sensitive step.")
    _db().xn("""UPDATE member_calls SET camera_on=? WHERE id=? AND state IN ('answered','reconnecting')
                AND capture_paused=0""", (int(bool(on)), cid))
    return view(_row(cid, user))

def pause_capture(cid, user, reason="sensitive step"):
    """Stop capture for a login, password, OTP or payment step: uploads are refused, half-sent audio and any in-flight turn are dropped."""
    from . import voice_audio as VA
    r = _need_live(cid, user)
    if not _db().xn("""UPDATE member_calls SET capture_paused=1,pause_reason=?,camera_before_pause=camera_on,
                       camera_on=0 WHERE id=? AND state IN ('answered','reconnecting') AND capture_paused=0""",
                    (str(reason)[:80], cid)):
        return view(_row(cid, user))
    if r["audio_session"]:
        VA.discard_pending(r["audio_session"], user)
        try: VA.interrupt(r["audio_session"], user, reason="capture paused")
        except (KeyError, ValueError): pass
    _db().audit(user["username"], "member_call_capture_paused", f"member_call:{r['id']}", str(reason)[:80])
    return view(_row(cid, user))

def resume_capture(cid, user):
    r = _need_live(cid, user)
    _db().xn("""UPDATE member_calls SET capture_paused=0,pause_reason=NULL,camera_on=camera_before_pause,
                camera_before_pause=0 WHERE id=? AND state IN ('answered','reconnecting') AND capture_paused=1""",
             (r["id"],))
    return view(_row(cid, user))

def pause_for_member(user, reason):
    """The member's computer took over for a login: pause any live call they have. Never fails the takeover itself."""
    try:
        init()
        for r in _db().q("SELECT id FROM member_calls WHERE tenant=? AND username=? AND state IN ('answered','reconnecting')", (_tenant(), user["username"])) or []:
            pause_capture(r["id"], user, reason)
    except Exception: pass

def resume_for_member(user, reason):
    """Only lifts a pause this same step placed; a pause the member chose stays."""
    try:
        init()
        for r in _db().q("SELECT id FROM member_calls WHERE tenant=? AND username=? AND capture_paused=1 AND pause_reason=?", (_tenant(), user["username"], str(reason)[:80])) or []:
            resume_capture(r["id"], user)
    except Exception: pass

def check_capture(session_id):
    """voice_audio.upload_segment asks this first. A session with no call behind it (plain push-to-talk) is not affected."""
    init()
    r = _db().q("SELECT state, muted, capture_paused FROM member_calls WHERE audio_session=?", (session_id,), one=True)
    if not r: return
    if r["capture_paused"]: raise CapturePaused("Listening is paused for a sensitive step: nothing was captured.")
    if r["muted"]: raise CallError("You're muted: nothing was captured.")
    if r["state"] != "answered": raise CallError(f"This call is {r['state']}: nothing was captured.")
