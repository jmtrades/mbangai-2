"""The two-way media path for member calls, behind one provider-neutral interface.

Today's calls are HTTP turns with barge-in. A real two-way call needs a media server and a worker that joins the room as the agent. The chosen route is
docs/CALL_MEDIA_ROUTE.md: self-hosted LiveKit, with the agent publishing its own video track, so no bespoke avatar and no paid provider are required.

What exists here:
  * MediaSession: the call rules, whichever provider carries the media. Member audio and agent audio flow at once, the member's speech cuts the agent off,
    the minutes are capped, camera frames need the video consent and are counted and dropped, never stored.
  * ControlledMedia: a labelled stand-in provider for tests. Its frames are placeholders, nobody hears or sees anything, and it's never selected unless a test selects it.
  * LiveKitRoute: room tokens (signed here, no SDK) and a readiness list. It says what's missing and it can't switch itself on.

Nothing in this file activates a provider, starts a server or spends money. capabilities() reports full duplex only when a real provider is ready.
"""
from __future__ import annotations

import base64, hashlib, hmac, importlib.util, json, time

_provider = None


def use_provider(p):
    """Tests only: select a provider for this process."""
    global _provider
    _provider = p


def provider(): return _provider


class ControlledMedia:
    name = "controlled"; controlled = True; ready = True
    label = "CONTROLLED TEST MEDIA (placeholder frames: no real audio or video)"
    frame_ms = 20

    def agent_frames(self, text):
        n = max(1, len(text or "") // 4)
        return [{"t": "agent_audio", "seq": i, "ms": self.frame_ms} for i in range(n)], [{"t": "agent_video", "seq": i, "label": "AI"} for i in range(max(1, n // 5))]


class MediaSession:
    def __init__(self, media, *, quota_s=600.0, video_consent=False, answer=None):
        self.media, self.quota_s, self.video_consent, self.answer = media, float(quota_s), bool(video_consent), answer
        self.used_s = 0.0; self.speaking = []; self.video_out = []; self.camera_frames_seen = 0; self.stored_bytes = 0
        self.ended = None; self.silence_ms = 0; self.heard = False; self.barge_ins = 0; self.heard_text = []

    def member_audio(self, ms, speech=False, text=None):
        """One frame from the member. Returns what the agent sends back in the same instant: this is what makes it two-way."""
        if self.ended: return [{"t": "ended", "why": self.ended}]
        self.used_s += ms / 1000.0
        if self.used_s >= self.quota_s:
            self.ended = "quota"; self.speaking = []; self.video_out = []
            return [{"t": "ended", "why": "quota"}]
        out = []
        if speech:
            if self.speaking:   # barge-in: everything the agent hadn't said yet is dropped, not delayed
                self.speaking = []; self.video_out = []; self.barge_ins += 1; out.append({"t": "agent_stopped"})
            self.heard = True; self.silence_ms = 0
            if text: self.heard_text.append(str(text)[:2000])
        elif self.heard:
            self.silence_ms += ms
            if self.silence_ms >= 400:
                said = " ".join(self.heard_text); self.heard = False; self.silence_ms = 0; self.heard_text = []
                reply = (self.answer(said) if self.answer else said) or ""
                self.speaking, self.video_out = self.media.agent_frames(reply)
        if self.speaking: out.append(self.speaking.pop(0))
        if self.video_out: out.append(self.video_out.pop(0))
        return out

    def camera_frame(self, data=b""):
        """Refused without the video consent. Accepted frames are counted and dropped: nothing is stored or sent to a model."""
        if not self.video_consent: return {"t": "camera_refused", "why": "no video consent"}
        self.camera_frames_seen += 1
        return {"t": "camera_ok", "stored": False, "sent_to_model": False}


def _b64(b): return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


class LiveKitRoute:
    """The chosen real route. Needs a self-hosted server, its keys in this workspace's vault, and the worker SDK on the host. None of that is here yet."""
    name = "livekit"; controlled = False

    def __init__(self, url=None, api_key=None, api_secret=None, sdk_installed=None):
        self.url, self.api_key, self.api_secret = url, api_key, api_secret
        self.sdk = importlib.util.find_spec("livekit") is not None if sdk_installed is None else sdk_installed

    def missing(self):
        out = []
        if not self.url: out.append("a LiveKit server address you run (owner decision: host and TURN)")
        if not self.api_key or not self.api_secret: out.append("the server's API key and secret, in the vault")
        if not self.sdk: out.append("the worker SDK (pip install livekit livekit-api) on the host, and livekit-client in the web build: installs need approval")
        return out

    @property
    def ready(self): return not self.missing()

    def join_token(self, tenant, call_id, identity, can_publish=True, ttl_s=600, now=None):
        """A room token good for this one call and this one member, signed with the server's secret. Room names carry the workspace, so a token can't reach another workspace's call."""
        if not self.api_key or not self.api_secret: raise PermissionError("No LiveKit key is configured.")
        t = int(now if now is not None else time.time()); room = f"{tenant}.{call_id}"
        claims = {"iss": self.api_key, "sub": identity, "nbf": t, "exp": t + int(ttl_s), "video": {"room": room, "roomJoin": True, "canPublish": bool(can_publish), "canSubscribe": True}}
        head = _b64(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode()); body = _b64(json.dumps(claims, separators=(",", ":"), sort_keys=True).encode())
        sig = hmac.new(self.api_secret.encode(), f"{head}.{body}".encode(), hashlib.sha256).digest()
        return f"{head}.{body}.{_b64(sig)}"


def describe():
    """What the screen and the status page may say. Only a real, ready provider turns any of this on."""
    p = provider(); real = bool(p and getattr(p, "ready", False) and not getattr(p, "controlled", False))
    return {"provider": getattr(p, "name", None), "label": getattr(p, "label", None), "controlled": bool(p and getattr(p, "controlled", False)), "real_two_way": real,
            "route": "docs/CALL_MEDIA_ROUTE.md", "missing": LiveKitRoute().missing() if not real else []}
