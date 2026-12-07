"""OAB-57 P3 (t932u): outbound AI setter call, SKELETON. Nothing here can place a call yet.

Planned stack (Junior, t933u: "we're making our own, so choose the best"):
  Twilio Programmable Voice  outbound call + <Connect><Stream> bidirectional Media Streams over websocket (audio in/out, barge-in via "clear")
  streaming speech-to-text   partial transcripts while the person talks
  our LLM                    the setter brain (same rules as voice_agent.py setter mode)
  low-latency neural TTS     a stock voice, never a cloned or imitated real person
  barge-in                   when the person starts talking, stop playback (send {"event": "clear"} on the stream)

Every dial passes ALL of these checks (fail closed), in request_call():
  1. the owner switch live_phone_enabled is ON (live/twilio.gates) and a Twilio account + number are in the vault
  2. the member's standing Auto-dial approval (Settings > Auto-dial, default OFF). t991u: no per-call approval
  3. prior consent from the person (their registration / form ticked calls) and not opted out / on the do-not-call list
  4. calling hours in the person's own time zone (08:00-21:00, webinar_ops.calling_hours_ok)
  5. a valid E.164 number
When every check passes, the call is still NOT dialled by this skeleton: it returns "ready" with the gates passed, and dial() raises
NotImplementedError until the Media Streams bridge is built and Junior approves the provider spend.

Disclosure: the setter says it's an AI assistant at the START of every call (auto_dial.opening_line), and again whenever asked (UK PECR / US TCPA rules on
artificial voices). It never claims to be a named real person or to be human."""
from __future__ import annotations

import re
import time
from xml.sax.saxutils import quoteattr

E164 = re.compile(r"^\+[1-9]\d{6,14}$")
DISCLOSURE_ON_REQUEST = "I'm an AI assistant calling on behalf of {business}."
ASKED_IF_HUMAN = re.compile(r"\b(?:are|r)\s+(?:you|u)\s+(?:a\s+)?(?:real\s+)?(?:person|human|bot|robot|ai|machine)\b|\bis\s+this\s+(?:a\s+)?(?:bot|robot|ai|recording)\b", re.I)


def stream_twiml(stream_url, call_ref):
    """TwiML that connects the answered call to our Media Streams websocket. Bidirectional: we also send audio back."""
    if not str(stream_url).startswith("wss://"): raise ValueError("stream url must be wss://")
    return ('<?xml version="1.0" encoding="UTF-8"?><Response><Connect>'
            f'<Stream url={quoteattr(stream_url)}><Parameter name="call_ref" value={quoteattr(str(call_ref)[:80])} /></Stream>'
            '</Connect></Response>')


def clear_message(stream_sid):
    """Barge-in: tell Twilio to drop any audio we queued but haven't played."""
    return {"event": "clear", "streamSid": stream_sid}


def disclosure_reply(business="the business", asked_text=""):
    """What to say when the person asks whether they're talking to a person. Always honest."""
    if asked_text and not ASKED_IF_HUMAN.search(asked_text): return None
    return DISCLOSURE_ON_REQUEST.format(business=business or "the business")


def _phone_gate():
    try:
        from .live import twilio
        return twilio.gates("phone")
    except Exception as e:
        return {"ok": False, "reasons": [f"phone gate unavailable ({type(e).__name__})"]}


def _hours(tz, now):
    from . import webinar_ops
    return webinar_ops.calling_hours_ok(tz, now)


def check_gates(req, now=None):
    """req: {to, tz, consent: bool, opted_out: bool, dnc: bool, approved: bool, standing_approval: bool}. Returns (ok, reasons, next_ok_ts)."""
    now = now or time.time(); reasons = []
    g = _phone_gate()
    if not g.get("ok"): reasons += [f"phone: {r}" for r in g.get("reasons") or ["off"]]
    # t991u: no per-call tap. Only the standing Auto-dial approval counts (auto_dial.py), and it defaults OFF.
    if not req.get("standing_approval"): reasons.append("Auto-dial is off (no standing approval)")
    if not req.get("consent"): reasons.append("no prior consent to be called")
    if req.get("opted_out"): reasons.append("the person opted out")
    if req.get("dnc"): reasons.append("the number is on the do-not-call list")
    if not E164.match(str(req.get("to") or "")): reasons.append("no valid phone number")
    ok_hours, local, nxt = _hours(req.get("tz"), now)
    if not ok_hours: reasons.append(f"outside calling hours (their local time {local}; calls 08:00-21:00)")
    return (not reasons), reasons, (None if ok_hours else nxt)


def request_call(req, now=None):
    """Plan an outbound setter call. Never dials. Returns the gate result and what happens next."""
    ok, reasons, nxt = check_gates(req, now)
    return {"status": "ready_not_dialled" if ok else "blocked", "reasons": reasons, "next_allowed": nxt, "dialled": False,
            "note": "Outbound AI calls are a skeleton (OAB-57 P3): no call is placed by this code."}


def dial(req, now=None):
    ok, reasons, _ = check_gates(req, now)
    if not ok: raise PermissionError("; ".join(reasons))
    raise NotImplementedError("The Twilio Media Streams bridge isn't built yet; no call was placed.")
