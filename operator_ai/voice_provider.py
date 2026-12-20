"""J10 / D9: provider-neutral live-voice adapter. One place answers "is live voice connected, and may members see voice?".

  OPERATOR_VOICE_PROVIDER   which speech provider live voice uses (any adapter name; unset = not connected). Read from env only.
  OPERATOR_VOICE_MEMBERS    1 = members may see and use the voice agent. Default OFF: voice stays hidden from members until it ships.

A provider counts as connected only when it is named AND every env name its adapter needs is present (names checked, values never
read into any response). Until then every state is an honest "not connected": nothing pretends to speak with a provider voice, and the
browser's own stock voice is labelled as such. Members never see a provider name (section 2 hard rule); the owner sees it."""
import os

# adapter name -> env names it needs (names only). Adding a provider is one line here plus its client code.
ADAPTERS = {
    "livekit": ("OPERATOR_LIVEKIT_URL", "OPERATOR_LIVEKIT_API_KEY", "OPERATOR_LIVEKIT_API_SECRET"),
}
NOT_CONNECTED = "Live voice isn't connected yet. You can type, and replies can be read aloud by your browser's own voice."


def _on(name):
    return (os.environ.get(name) or "").strip().lower() in ("1", "true", "on", "yes")


def members_on():
    """Voice for members: off unless OPERATOR_VOICE_MEMBERS=1 (Junior's switch, J10)."""
    return _on("OPERATOR_VOICE_MEMBERS")


def status(for_member=False):
    name = (os.environ.get("OPERATOR_VOICE_PROVIDER") or "").strip().lower()
    need = ADAPTERS.get(name)
    if not name: state, missing = "not_connected", []
    elif need is None: state, missing = "unknown_provider", []
    else:
        missing = [n for n in need if not (os.environ.get(n) or "").strip()]
        state = "connected" if not missing else "not_connected"
    out = {"state": state, "connected": state == "connected", "members_enabled": members_on(),
           "message": "Live voice is connected." if state == "connected" else NOT_CONNECTED}
    if not for_member:   # owner view: which adapter and which env NAMES are missing (never values)
        out.update(provider=name or None, missing_env=missing, adapters=sorted(ADAPTERS),
                   switch="OPERATOR_VOICE_PROVIDER=<adapter> plus its env names; OPERATOR_VOICE_MEMBERS=1 shows voice to members")
    return out


def member_blocked():
    """True when a member workspace must not reach the voice agent (the default)."""
    try:
        from . import tenancy
        t = tenancy.current() or {}
        is_member = t.get("kind") == "client" and not t.get("legacy")
    except Exception:
        is_member = False
    return is_member and not members_on()



def require_member_access():
    """Use one member launch switch for typed, hands-free and local video calls."""
    if member_blocked():
        from fastapi import HTTPException
        raise HTTPException(403, "The voice agent isn't available yet.")
