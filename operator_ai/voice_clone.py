"""Owner-consented voice clone (28 Oct parity build). Off by default; nothing ships with a voice sample.

The ONLY way in: the workspace OWNER uploads a recording of THEIR OWN voice, ticks "this is my own voice", and types the consent
statement word for word. Then:
  * checks: owner role, consent + statement exact, 30 s to 5 min of audio, no named person in the file name;
  * the pitch demo (and any workspace without the switch) runs every check, records the consent decision and DISCARDS the audio;
  * a real workspace keeps the sample in its own data folder (0600, never in git, never served back) and sends it to the voice
    provider (ElevenLabs instant voice clone) only when live_voice_clone_enabled is ON (box-only switch) and a key is in the vault.
Revoking consent deletes the sample and (live) the provider voice. The voice agent never imitates anyone else: other voices are
the browser's / provider's stock voices."""
import hashlib, json, os, re, subprocess, tempfile, time
from pathlib import Path
from . import db, settings, config

STATEMENT = "I am the person speaking in this recording and I consent to a synthetic copy of my voice for this workspace."
SCHEMA = "CREATE TABLE IF NOT EXISTS voice_consents(id INTEGER PRIMARY KEY, username TEXT, statement TEXT, sha256 TEXT, seconds REAL, stored INTEGER, provider_voice_id TEXT, status TEXT, created REAL, revoked REAL)"
NAMED = re.compile(r"m\s?bang|haynes|jeremy|fladlien|devin|gadzhi|tai\s?lopez|hormozi|obama|trump|musk|celebrity", re.I)

def init(): db.x(SCHEMA)

def _dir():
    from . import connections
    d = connections._dir().parent / "voice_consent"
    d.mkdir(parents=True, exist_ok=True); os.chmod(d, 0o700); return d

def _duration(data, suffix):
    with tempfile.TemporaryDirectory() as tmp:
        f = Path(tmp) / ("s" + suffix); f.write_bytes(data)
        p = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(f)], capture_output=True, text=True, timeout=30)
        try: return float(p.stdout.strip())
        except ValueError:
            p = subprocess.run(["ffmpeg", "-nostdin", "-i", str(f), "-f", "null", "-"], capture_output=True, text=True, timeout=60)
            m = re.findall(r"time=(\d+):(\d+):([\d.]+)", p.stderr)
            if not m: raise ValueError("couldn't read that audio file")
            h, mi, s = m[-1]; return int(h) * 3600 + int(mi) * 60 + float(s)

def gates():
    from . import connections
    r = []
    if settings.get("live_voice_clone_enabled", False) is not True: r.append("owner switch live_voice_clone_enabled is OFF")
    try:
        if not connections.has("voice") or (connections.get("voice", "provider") or "").lower() != "elevenlabs": r.append("no ElevenLabs key in this tenant's vault")
    except Exception: r.append("tenant vault unavailable")
    return {"ok": not r, "reasons": r}

def status():
    init()
    rows = db.q("SELECT id, username, seconds, stored, provider_voice_id IS NOT NULL AS has_voice, status, created, revoked FROM voice_consents ORDER BY id DESC LIMIT 10")
    return {"statement": STATEMENT, "gates": gates()["reasons"], "live": gates()["ok"], "consents": rows,
            "rule": "Owner's own voice only, with typed consent. No sample ships with the app; nobody else's voice is cloned or imitated."}

def submit(user, data: bytes, filename, own_voice: bool, statement: str):
    from . import live_ops
    init()
    if user.get("role") != "owner": raise PermissionError("Only the workspace owner can set up a voice clone, and only of their own voice.")
    if own_voice is not True: raise ValueError("Tick 'this is my own voice' first.")
    if re.sub(r"\s+", " ", (statement or "").strip()) != STATEMENT: raise ValueError("Type the consent statement exactly as shown.")
    if NAMED.search(filename or ""): raise ValueError("That file name names another person. Only your own voice can be used.")
    if not data or len(data) > 25 * 1024 * 1024: raise ValueError("Upload 30 seconds to 5 minutes of your own speech (max 25 MB).")
    suffix = Path(filename or "sample.webm").suffix[:6] or ".webm"
    secs = _duration(data, suffix)
    if secs < 30 or secs > 300: raise ValueError(f"The recording is {secs:.0f} s: it needs 30 seconds to 5 minutes of your own speech.")
    sha = hashlib.sha256(data).hexdigest()
    real = live_ops.real()
    stored = 0
    if real:
        f = _dir() / f"owner_sample{suffix}"; f.write_bytes(data); os.chmod(f, 0o600); stored = 1
    status_ = "consent recorded; sample checked and discarded (DEMO workspace)" if not real else ("consent recorded; ready to create on the provider" if gates()["ok"] else "consent recorded; provider switch OFF")
    cid = db.x("INSERT INTO voice_consents(username,statement,sha256,seconds,stored,status,created) VALUES(?,?,?,?,?,?,?)", (user["username"], STATEMENT, sha, round(secs, 1), stored, status_, time.time()))
    db.audit(user["username"], "voice_clone_consent", f"voice_consent:{cid}", json.dumps({"seconds": round(secs, 1), "stored": bool(stored), "sha256": sha[:12]}))
    return {"id": cid, "seconds": round(secs, 1), "stored": bool(stored), "status": status_, "gates": gates()["reasons"]}

def create_on_provider(user, cid):
    """Owner-only; runs only with the box switch ON + key. Sends the owner's own consented sample to ElevenLabs."""
    from .live import net
    from . import connections
    init()
    if user.get("role") != "owner": raise PermissionError("owner only")
    g = gates()
    if not g["ok"]: raise ValueError("Not live: " + "; ".join(g["reasons"]))
    row = db.q("SELECT * FROM voice_consents WHERE id=? AND revoked IS NULL AND stored=1", (cid,), one=True)
    if not row: raise ValueError("no stored, unrevoked consent with that id")
    f = next(_dir().glob("owner_sample.*"))
    import httpx
    with httpx.Client(transport=net._TRANSPORT, timeout=60) as c:
        resp = c.post("https://api.elevenlabs.io/v1/voices/add", headers={"xi-api-key": connections.get("voice", "api_key")},
                      data={"name": "Workspace owner (consented)", "description": f"Owner consent #{cid}"}, files={"files": (f.name, f.read_bytes())})
    if resp.status_code >= 400: raise ValueError(f"provider said HTTP {resp.status_code}")
    vid = resp.json().get("voice_id")
    db.x("UPDATE voice_consents SET provider_voice_id=?, status='live voice created' WHERE id=?", (vid, cid))
    db.audit(user["username"], "voice_clone_created", f"voice_consent:{cid}", "provider voice created"); return {"ok": True, "status": "live voice created"}

def revoke(user, cid):
    init()
    if user.get("role") != "owner": raise PermissionError("owner only")
    row = db.q("SELECT * FROM voice_consents WHERE id=?", (cid,), one=True)
    if not row: raise KeyError(cid)
    for f in _dir().glob("owner_sample.*"): f.unlink()
    if row.get("provider_voice_id") and gates()["ok"]:
        from .live import net
        from . import connections
        try: net.request("DELETE", f"https://api.elevenlabs.io/v1/voices/{row['provider_voice_id']}", headers={"xi-api-key": connections.get("voice", "api_key")})
        except Exception: pass
    db.x("UPDATE voice_consents SET revoked=?, stored=0, status='revoked: sample deleted' WHERE id=?", (time.time(), cid))
    db.audit(user["username"], "voice_clone_revoked", f"voice_consent:{cid}", "sample deleted"); return {"ok": True, "status": "revoked: sample deleted"}
